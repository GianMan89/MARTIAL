"""Offline, scenario-balanced S6 reports and a narrowly scoped review export.

No function in this module constructs a model client or changes a selected
artifact. Historical studies are read only. The original reporting module owns
the score definitions; this module adds the follow-up's explicit baseline
policy, repetition averaging, retrieval audit, and export boundary.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
import re
from statistics import mean
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile

import yaml

from . import __version__
from .analysis import _api_usage, _usage_totals
from .reporting import METRICS, STAGES, _aggregates, _interval, _load, _read, _summary, _value
from .util import write_json, write_text


CONDITIONS = {"S2", "S4", "S6"}
CURRENT_BASELINES = {"fixed_reference_retest", "fresh_control", "in_study"}
QUESTION_COLUMNS = ["study_source", "baseline_mode", "phase", "artifact_id", "condition", "optimizer",
                    "target", "repetition", "candidate_id", "question_id", "case_id", "stage", "planned",
                    "answer_present", "generation_status", "judge_status", "scoreable", "criterion_score",
                    "fully_correct", "source_fidelity_error", "has_error", "answer_file", "generation_call_id",
                    "reused_from", "mock"]
EFFECT_COLUMNS = ["contrast", "baseline_mode", "baseline_source", "optimizer", "target", "stage", "metric",
                  "repetition", "comparison_status", "unavailable_reason", "n_repetitions", "n_planned_pairs",
                  "n_pairs", "pair_coverage", "n_unique_paired_questions", "n_planned_cases", "n_paired_cases",
                  "n_complete_repetition_cases", "n_unique_baseline_answer_records", "n_unique_s6_answer_records",
                  "mean_difference", "ci_low", "ci_high", "resampling_unit", "mock"]
PAIR_COLUMNS = ["contrast", "baseline_mode", "baseline_source", "optimizer", "target", "repetition", "stage",
                "metric", "question_id", "case_id", "s6_artifact_id", "baseline_artifact_id", "s6_value",
                "baseline_value", "jointly_scorable", "difference", "unavailable_reason", "s6_answer_file",
                "baseline_answer_file", "s6_record_id", "baseline_record_id", "mock"]


def _json_if(path: Path) -> dict:
    return _read(path) if path.is_file() else {}


def _csv(path: Path, records: list[dict], columns: list[str]) -> None:
    fields = list(dict.fromkeys([*columns, *(key for row in records for key in row)]))
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(records)


def _baseline_path(study: Path, metadata: dict, supplied: str | Path | None) -> Path | None:
    value = supplied if supplied is not None else metadata.get("baseline_study")
    if not value:
        return None
    path = Path(value).expanduser()
    return (path if path.is_absolute() else study / path).resolve()


def _load_source(path: Path, source: str, allowed_conditions: set[str] | None = None) -> tuple[list[dict], list[dict], list[str]]:
    rows, cells, warnings = _load(path)
    allowed = CONDITIONS if allowed_conditions is None else allowed_conditions
    rows = [r for r in rows if r["condition"] in allowed]
    cells = [c for c in cells if c.get("condition") in allowed]
    metadata = {(c["phase"], c["artifact_id"], c["target"]): c for c in cells}
    for row in rows:
        cell = metadata.get((row["phase"], row["artifact_id"], row["target"]), {})
        if row.get("answer_file"):
            parts = Path(row["answer_file"]).parts
            expected = (parts[1], parts[2], parts[3])
            record = _read(path / row["answer_file"])
            if (row["phase"], row["artifact_id"], row["target"]) != expected or any(
                    row.get(k) != cell.get(k) for k in ("condition", "optimizer", "repetition", "candidate_id")) or any(
                    record.get(k) != row.get(k) for k in ("question_id", "case_id", "stage") if k in record):
                raise ValueError(f"Saved answer identity differs from its evaluation cell: {source}/{row['answer_file']}")
        row["study_source"] = source
        row["artifact_source"] = cell.get("source")
        row["eligible_for_refinement"] = cell.get("eligible_for_refinement")
    for cell in cells:
        cell["study_source"] = source
    return rows, cells, [f"{source}: {warning}" for warning in warnings]


def _historical_validation(study: Path, baseline: Path, metadata: dict, warnings: list[str]) -> dict:
    """Bind an explicit/relocated history to the sources frozen at preparation."""
    configured = metadata.get("comparison_policy") or {}
    conditions = {c for c in ("S2", "S4") if configured.get(c, "historical") == "historical"}
    result = {"status": "verified", "verified_skills": 0, "verified_inputs": 0, "verified_result_files": 0,
              "missing_files": [], "unavailable_artifacts": [], "unavailable_conditions": []}
    sources = [s for s in metadata.get("sources", []) if s.get("condition") in conditions]
    if conditions and not sources:
        result["status"] = "unverified_legacy"
        warnings.append("Historical source hashes are absent from followup.json; identity cannot be verified against preparation-time sources.")
    for source in sources:
        aid = source.get("artifact_id")
        if not isinstance(aid, str) or not re.fullmatch(r"[A-Za-z0-9_]+", aid):
            raise ValueError("Invalid historical source artifact identity in followup.json")
        skill, artifact_file = baseline / "artifacts" / aid / "skill.md", baseline / "artifacts" / aid / "artifact.json"
        if not skill.is_file() or not artifact_file.is_file():
            result["unavailable_artifacts"].append(aid)
            result["missing_files"].append(f"artifacts/{aid}/skill.md or artifact.json")
            continue
        artifact = _read(artifact_file)
        if any(artifact.get(k) != source.get(k) for k in ("condition", "optimizer", "repetition")) or artifact.get("artifact_id") != aid:
            raise ValueError(f"Historical artifact identity differs from the frozen source: {aid}")
        if "source_candidate" in source and source["source_candidate"] != artifact.get("candidate_id"):
            raise ValueError(f"Historical selected candidate differs from the frozen source: {aid}")
        # Matches the original runner's universal-newline text loading on Windows.
        actual = hashlib.sha256(skill.read_text(encoding="utf-8").encode("utf-8")).hexdigest()
        if source.get("sha256") != actual:
            raise ValueError(f"Historical skill differs from the frozen imported source: {aid}. Select the original historical study.")
        result["verified_skills"] += 1
    for relative, expected in (metadata.get("input_hashes") or {}).items():
        relative = relative.replace("\\", "/")
        shared = relative in {"models.yaml", "split.json", "inputs/doctrine/pages.json"} or \
            relative.startswith("inputs/data/") or relative in {f"inputs/prompts/{name}" for name in PROMPT_NAMES[:-1]}
        if not shared or not conditions:
            continue
        current, historical = study / relative, baseline / relative
        if not current.resolve().is_relative_to(study) or not historical.resolve().is_relative_to(baseline):
            raise ValueError("Historical input fingerprint points outside its study")
        if not current.is_file() or hashlib.sha256(current.read_bytes()).hexdigest() != expected:
            raise ValueError(f"A frozen follow-up input changed or is unavailable: {relative}")
        if not historical.is_file():
            result["missing_files"].append(relative)
            result["unavailable_conditions"] = sorted(conditions)
            continue
        equal = (_read(current) == _read(historical)) if relative in {"split.json", "inputs/doctrine/pages.json"} else \
            hashlib.sha256(historical.read_bytes()).hexdigest() == expected
        if not equal:
            raise ValueError(f"Historical protocol/input differs from the frozen follow-up source: {relative}")
        result["verified_inputs"] += 1
    hashes = metadata.get("baseline_hashes") or {}
    if conditions and sources and not hashes:
        warnings.append("Historical answer fingerprints were not saved at preparation; unchanged skills do not prove unchanged historical answers.")
        result["status"] = "skills_verified_results_unverified"
    for relative, expected in hashes.items():
        relative = relative.replace("\\", "/")
        parts = Path(relative).parts
        if len(parts) < 5 or parts[:2] != ("evaluations", "test"):
            raise ValueError("Historical result fingerprint is outside the allowed test-record paths")
        aid = parts[2]
        source = next((s for s in sources if s["artifact_id"] == aid), None)
        if not source:
            continue  # A historical S4 source is irrelevant to an explicitly fresh S4 control.
        path = baseline / relative
        if not path.resolve().is_relative_to(baseline):
            raise ValueError("Historical result fingerprint points outside the historical study")
        if not path.is_file():
            result["missing_files"].append(relative)
            if path.name == "cell.json":
                result["unavailable_artifacts"].append(aid)
            continue
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError(f"Historical result differs from its preparation-time fingerprint: {relative}")
        result["verified_result_files"] += 1
    if hashes and sources:
        frozen = {relative.replace("\\", "/") for relative in hashes}
        for relative in sorted(frozen):
            parts = Path(relative).parts
            if len(parts) == 5 and parts[-1] == "cell.json" and any(s["artifact_id"] == parts[2] for s in sources):
                for path in (baseline / relative).parent.glob("answers/*.json"):
                    if path.relative_to(baseline).as_posix() not in frozen:
                        raise ValueError(f"Historical answers were added after the frozen preparation snapshot: {path.relative_to(baseline).as_posix()}")
    if result["missing_files"]:
        result["status"] = "partial"
        warnings.append(f"Historical verification: {len(result['missing_files'])} frozen source files are unavailable; affected comparisons remain partial or unavailable.")
    return result


def _context(study: Path, baseline_study: str | Path | None) -> dict:
    if not study.is_dir():
        raise ValueError(f"Study directory does not exist: {study}")
    metadata = _json_if(study / "followup.json")
    rows, cells, warnings = _load_source(study, "current")
    baseline = _baseline_path(study, metadata, baseline_study)
    historical, historical_cells = [], []
    validation = {"status": "not_selected", "unavailable_artifacts": [], "unavailable_conditions": []}
    if baseline is not None:
        if baseline != study and study.is_relative_to(baseline):
            raise ValueError("The follow-up must be outside the read-only historical study")
        if baseline == study:
            warnings.append("The historical baseline path is the follow-up itself; historical comparisons are unavailable.")
        elif baseline.is_dir():
            validation = _historical_validation(study, baseline, metadata, warnings)
            conditions = {c for c in ("S2", "S4") if (metadata.get("comparison_policy") or {}).get(c, "historical") == "historical"}
            historical, historical_cells, extra = _load_source(baseline, "historical", conditions)
            warnings.extend(extra)
        else:
            warnings.append(f"Historical baseline directory is unavailable: {baseline}")
    configured = metadata.get("comparison_policy") or {}
    policy = {}
    for condition in ("S2", "S4"):
        mode = configured.get(condition)
        if mode is None:
            current_exists = any(r["condition"] == condition and r["phase"] == "test" for r in rows)
            old_exists = any(r["condition"] == condition and r["phase"] == "test" for r in historical)
            mode = "ambiguous" if current_exists and old_exists else "in_study" if current_exists else \
                   "historical" if old_exists else "unavailable"
            if mode == "ambiguous":
                warnings.append(f"{condition}: both current and historical records exist without a comparison policy; no arms were mixed.")
        policy[condition] = mode
    for row in rows:
        row["baseline_mode"] = "followup" if row["condition"] == "S6" else policy.get(row["condition"], "unrelated")
    for row in historical:
        row["baseline_mode"] = "historical"
    return {"metadata": metadata, "rows": rows, "cells": cells, "historical": historical,
            "historical_cells": historical_cells, "baseline": baseline, "historical_validation": validation,
            "policy": policy, "warnings": warnings}


def _final(rows: list[dict]) -> list[dict]:
    return [r for r in rows if r["phase"] == "test" and r["planned"] and r["condition"] in CONDITIONS]


def _baseline_rows(context: dict, condition: str) -> tuple[list[dict], str, str]:
    mode = context["policy"][condition]
    if mode == "historical":
        rows, source = context["historical"], "historical"
        validation = context["historical_validation"]
        if condition in validation.get("unavailable_conditions", []):
            return [], source, "Frozen historical protocol inputs are unavailable; source compatibility cannot be verified."
        rows = [r for r in rows if r["artifact_id"] not in validation.get("unavailable_artifacts", [])]
    elif mode in CURRENT_BASELINES:
        rows, source = context["rows"], "current"
    else:
        return [], "unavailable", f"Baseline policy is {mode!r}; no comparison arm was selected."
    selected = [r for r in _final(rows) if r["condition"] == condition]
    if mode == "fresh_control":
        selected = [r for r in selected if r.get("artifact_source") != "published_reference" and
                    r.get("eligible_for_refinement") is not False]
    elif mode == "fixed_reference_retest" and condition == "S4":
        selected = [r for r in selected if r.get("artifact_source") not in {"optimized", "fresh_control"}]
    return selected, source, "" if selected else f"No planned {condition} test records are available for {mode}."


def _absolute(rows: list[dict], bootstrap: int) -> list[dict]:
    groups = defaultdict(list)
    for row in rows:
        if row["stage"] in STAGES:
            groups[tuple(row.get(k) for k in ("study_source", "baseline_mode", "condition", "optimizer", "target", "stage"))].append(row)
    output = []
    for key, records in sorted(groups.items(), key=lambda item: str(item[0])):
        metadata = dict(zip(("study_source", "baseline_mode", "condition", "optimizer", "target", "stage"), key))
        repetitions = sorted({r["repetition"] for r in records}, key=str)
        for repetition in [*repetitions, "all"]:
            selected = records if repetition == "all" else [r for r in records if r["repetition"] == repetition]
            by_case_rep = defaultdict(list)
            artifacts = defaultdict(set)
            for row in selected:
                by_case_rep[(row["case_id"], row["repetition"])].append(row)
                artifacts[row["repetition"]].add(row["artifact_id"])
            ambiguous = any(len(ids) > 1 for ids in artifacts.values())
            result = {**metadata, "repetition": repetition, **_summary(selected),
                      "n_repetitions": len({r["repetition"] for r in selected}),
                      "n_planned_cases": len({r["case_id"] for r in selected}),
                      "n_scored_cases": len({r["case_id"] for r in selected if r["scoreable"]}),
                      "ambiguous_artifacts": ambiguous, "resampling_unit": "test_scenario",
                      "mock": any(r["mock"] for r in selected)}
            for metric in METRICS:
                by_case = defaultdict(list)
                for (case, _), question_rows in by_case_rep.items():
                    observed = [_value(r, metric) for r in question_rows]
                    observed = [value for value in observed if value is not None]
                    if observed and case is not None and not ambiguous:
                        by_case[case].append(mean(observed))
                values = [mean(v) for v in by_case.values()]
                result[metric] = mean(values) if values else None
                result[metric + "_cases"] = len(values)
                result[metric + "_complete_repetition_cases"] = sum(len(v) == result["n_repetitions"] for v in by_case.values())
                result[metric + "_ci_low"], result[metric + "_ci_high"] = \
                    _interval(values, bootstrap) if repetition == "all" else (None, None)
            output.append(result)
    return output


def _record_id(row: dict | None) -> str:
    if not row or not row.get("answer_present"):
        return ""
    identity = row.get("generation_call_id") or row.get("reused_from") or row.get("answer_file")
    return f"{row['study_source']}:{identity}"


def _paired(context: dict, bootstrap: int) -> tuple[list[dict], list[dict], list[dict]]:
    left = [r for r in _final(context["rows"]) if r["condition"] == "S6" and r["stage"] in STAGES]
    keys = ("optimizer", "target", "repetition", "stage")
    left_groups = defaultdict(list)
    for row in left:
        left_groups[tuple(row[k] for k in keys)].append(row)
    questions, effects, availability = [], [], []
    for condition in ("S2", "S4"):
        baselines, source, missing_reason = _baseline_rows(context, condition)
        right_groups = defaultdict(list)
        for row in baselines:
            if row["stage"] in STAGES:
                right_groups[tuple(row[k] for k in keys)].append(row)
        contrast, mode = f"S6-{condition}", context["policy"][condition]
        condition_questions = []
        for key, s6_rows in sorted(left_groups.items(), key=lambda item: str(item[0])):
            baseline_rows = right_groups.get(key, [])
            ambiguous = len({r["artifact_id"] for r in s6_rows}) > 1 or len({r["artifact_id"] for r in baseline_rows}) > 1
            lhs = {r["question_id"]: r for r in s6_rows}
            rhs = {r["question_id"]: r for r in baseline_rows} if not ambiguous else {}
            reason = "Multiple artifacts occupy the same comparison cell; pairing is unavailable." if ambiguous else \
                     missing_reason or ("No baseline with matching optimizer, target, repetition, and stage." if not rhs else "")
            for qid in sorted(lhs.keys() | rhs.keys()):
                a, b = lhs.get(qid), rhs.get(qid)
                same_case = bool(a and b and a["case_id"] is not None and a["case_id"] == b["case_id"])
                for metric in METRICS:
                    av, bv = _value(a, metric) if a else None, _value(b, metric) if b else None
                    paired = bool(not ambiguous and same_case and av is not None and bv is not None)
                    row = {"contrast": contrast, "baseline_mode": mode, "baseline_source": source,
                           **dict(zip(keys, key)), "metric": metric, "question_id": qid,
                           "case_id": (a or b)["case_id"], "s6_artifact_id": (a or {}).get("artifact_id"),
                           "baseline_artifact_id": (b or {}).get("artifact_id"), "s6_value": av, "baseline_value": bv,
                           "jointly_scorable": paired, "difference": av - bv if paired else None,
                           "unavailable_reason": reason or ("" if paired else "Missing/unscorable metric or mismatched scenario."),
                           "s6_answer_file": (a or {}).get("answer_file", ""),
                           "baseline_answer_file": (b or {}).get("answer_file", ""),
                           "s6_record_id": _record_id(a), "baseline_record_id": _record_id(b),
                           "mock": bool((a or {}).get("mock") or (b or {}).get("mock"))}
                    condition_questions.append(row)
        questions.extend(condition_questions)
        groups = defaultdict(list)
        for row in condition_questions:
            groups[tuple(row[k] for k in ("optimizer", "target", "stage", "metric"))].append(row)
        for key, records in sorted(groups.items(), key=lambda item: str(item[0])):
            reps = sorted({r["repetition"] for r in records}, key=str)
            for repetition in [*reps, "all"]:
                selected = records if repetition == "all" else [r for r in records if r["repetition"] == repetition]
                paired = [r for r in selected if r["jointly_scorable"]]
                by_case_rep = defaultdict(list)
                for row in paired:
                    by_case_rep[(row["case_id"], row["repetition"])].append(row["difference"])
                by_case = defaultdict(list)
                for (case, _), values in by_case_rep.items():
                    by_case[case].append(mean(values))
                values = [mean(v) for v in by_case.values()]
                n_repetitions = len({r["repetition"] for r in selected})
                effect = {"contrast": contrast, "baseline_mode": mode, "baseline_source": source,
                          **dict(zip(("optimizer", "target", "stage", "metric"), key)),
                          "repetition": repetition, "comparison_status": "available" if len(paired) == len(selected) else
                          "partial" if paired else "unavailable",
                          "unavailable_reason": "" if paired else missing_reason or "; ".join(sorted({r["unavailable_reason"] for r in selected})),
                          "n_repetitions": n_repetitions, "n_planned_pairs": len(selected), "n_pairs": len(paired),
                          "pair_coverage": len(paired) / len(selected) if selected else 0,
                          "n_unique_paired_questions": len({(r["case_id"], r["question_id"]) for r in paired}),
                          "n_planned_cases": len({r["case_id"] for r in selected}), "n_paired_cases": len(by_case),
                          "n_complete_repetition_cases": sum(len(v) == n_repetitions for v in by_case.values()),
                          "n_unique_baseline_answer_records": len({r["baseline_record_id"] for r in paired if r["baseline_record_id"]}),
                          "n_unique_s6_answer_records": len({r["s6_record_id"] for r in paired if r["s6_record_id"]}),
                          "mean_difference": mean(values) if values else None, "ci_low": None, "ci_high": None,
                          "resampling_unit": "test_scenario", "mock": any(r["mock"] for r in selected)}
                if repetition == "all":
                    effect["ci_low"], effect["ci_high"] = _interval(values, bootstrap)
                effects.append(effect)
        criterion = [r for r in condition_questions if r["metric"] == "criterion_score"]
        paired_count = sum(r["jointly_scorable"] for r in criterion)
        availability.append({"contrast": contrast, "baseline_mode": mode, "baseline_source": source,
                             "status": "available" if criterion and paired_count == len(criterion) else
                             "partial" if paired_count else "unavailable", "n_planned_pairs": len(criterion),
                             "n_pairs": paired_count, "reason": "" if paired_count else missing_reason or
                             ("No jointly scorable, uniquely matching test pairs." if left else "No planned S6 test cells.")})
    return effects, questions, availability


def _configured_optimizers(metadata: dict) -> list[str]:
    """Read the optimizer list while retaining legacy single-optimizer reports."""
    values = metadata.get("optimizers")
    if values is None:
        values = [metadata.get("optimizer")]
    return list(dict.fromkeys(value for value in values if isinstance(value, str) and value))


def _sessions(study: Path, metadata: dict) -> list[dict]:
    states = []
    conditions = set(metadata.get("refinement_conditions", ["S6", "S4"]))
    for path in sorted((study / "sessions").glob("*/state.json")):
        state = _read(path)
        if state.get("condition") in conditions & {"S6", "S4"}:
            states.append({"seed_artifact_id": None, **state})
    return states


def _outcomes(study: Path, states: list[dict], metadata: dict) -> list[dict]:
    result, seen = [], set()
    for state in states:
        sid = state["session_id"]
        seen.add(sid)
        selection = _json_if(study / "selections" / f"{sid}.json")
        artifact = _json_if(study / "artifacts" / sid / "artifact.json")
        initial = study / "sessions" / sid / "revisions/r000.md"
        chosen = study / "artifacts" / sid / "skill.md"
        cid = selection.get("chosen_candidate_id", artifact.get("candidate_id"))
        if not chosen.is_file() and cid and selection:
            chosen = study / "sessions" / sid / "candidates" / cid / "skill.md"
        outcome = "unavailable"
        if initial.is_file() and chosen.is_file() and (selection or artifact):
            outcome = "retained_initial" if initial.read_bytes() == chosen.read_bytes() else "revised"
        elif artifact.get("reuse_seed"):
            outcome = "retained_initial"
        result.append({"session_id": sid, "condition": state.get("condition"), "optimizer": state.get("optimizer"),
                       "repetition": state.get("repetition"), "status": state.get("status"),
                       "stop_reason": state.get("stop_reason"), "optimization_outcome": state.get("optimization_outcome"),
                       "selection_outcome": outcome, "chosen_candidate_id": cid,
                       "n_candidates": len(state.get("candidates", [])),
                       "n_completed_candidates": sum(c.get("status") == "complete" for c in state.get("candidates", [])),
                       "n_saved_revisions": len(list((study / "sessions" / sid / "revisions").glob("r*.md"))),
                       "mock": bool(state.get("mock"))})
    for condition in metadata.get("refinement_conditions", []):
        for optimizer in _configured_optimizers(metadata):
            for repetition in metadata.get("repetitions", []):
                if not isinstance(repetition, int):
                    continue
                sid = f"{condition}_{optimizer}_r{repetition:02d}"
                if sid not in seen:
                    result.append({"session_id": sid, "condition": condition, "optimizer": optimizer,
                                   "repetition": repetition, "status": "not_started", "selection_outcome": "unavailable",
                                   "chosen_candidate_id": None, "n_candidates": 0, "n_completed_candidates": 0,
                                   "n_saved_revisions": 0, "mock": bool(metadata.get("mock"))})
    return result


def _jsonl(path: Path, warnings: list[str]) -> list[dict]:
    records = []
    if not path.is_file():
        return records
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            warnings.append(f"Skipped incomplete audit line {number}: {path.name}")
            continue
        if isinstance(value, dict):
            records.append(value)
    return records


def _retrieval(study: Path, states: list[dict], warnings: list[str]) -> list[dict]:
    output = []
    for state in states:
        if state.get("condition") != "S6":
            continue
        directory = study / "sessions" / state["session_id"]
        journal = directory / "retrieval_audit.jsonl"
        records = _jsonl(journal, warnings)
        if not journal.is_file():
            for kind, subdir in (("read", "doctrine_reads"), ("write", "doctrine_writes")):
                records.extend({"event": kind, **_read(p)} for p in sorted((directory / subdir).glob("*.json")))
        unique = {}
        for record in records:
            key = record.get("event_id") or record.get("audit_id") or json.dumps(record, sort_keys=True)
            unique[str(key)] = record
        counts = Counter()
        sources = set()
        read_pages, cited_pages = set(), set()
        for record in unique.values():
            kind = str(record.get("event", record.get("kind", record.get("action", record.get("type", "unknown")))))
            if "read" in kind:
                counts["read"] += 1
                counts["successful_read"] += record.get("successful") is True
                counts["full_page_read"] += record.get("full_page") is True
                if record.get("successful") is True and record.get("pdf_page") is not None:
                    read_pages.add(record["pdf_page"])
            elif "write" in kind:
                counts["write"] += 1
                counts["compliant_write"] += record.get("compliant") is True
            else:
                counts["other"] += 1
            if record.get("accepted") is False or record.get("compliant") is False or record.get("status") in {"rejected", "failed"}:
                counts["rejected"] += 1
            if record.get("pdf_page") is not None:
                sources.add(f"pdf_page:{record['pdf_page']}")
            for page in [*(record.get("cited_doctrine_pages") or []), *(record.get("complete_fresh_pages") or [])]:
                sources.add(f"pdf_page:{page}")
            cited_pages.update(record.get("cited_doctrine_pages") or [])
            for span in record.get("source_spans") or []:
                if isinstance(span, dict) and span.get("pdf_page") is not None:
                    sources.add(f"pdf_page:{span['pdf_page']}")
            for value in record.get("source_ids", record.get("sources", [])) or []:
                sources.add(json.dumps(value, sort_keys=True) if isinstance(value, dict) else str(value))
        proposals = [_read(p) for p in sorted((directory / "proposals").glob("p*.json"))]
        accepted = [p for p in proposals if p.get("accepted")]
        receipts = sum(bool(p.get("doctrine_gate") or p.get("doctrine_receipt")) for p in accepted)
        output.append({"session_id": state["session_id"], "condition": "S6", "optimizer": state.get("optimizer"),
                       "repetition": state.get("repetition"), "audit_available": bool(journal.is_file() or records),
                       "n_events": len(unique), "n_duplicate_events": len(records) - len(unique),
                       "n_read_events": counts["read"], "n_write_events": counts["write"],
                       "n_successful_read_events": counts["successful_read"], "n_full_page_read_events": counts["full_page_read"],
                       "n_compliant_write_events": counts["compliant_write"],
                       "n_other_events": counts["other"], "n_rejected_events": counts["rejected"],
                       "n_unique_source_identifiers": len(sources), "n_proposals": len(proposals),
                       "n_unique_successfully_read_pages": len(read_pages), "n_unique_cited_pages": len(cited_pages),
                       "n_accepted_proposals": len(accepted), "n_accepted_proposals_with_receipt": receipts,
                       "all_accepted_proposals_have_receipt": receipts == len(accepted) if accepted else None,
                       "doctrine_compliance": json.dumps(state.get("doctrine_compliance"), sort_keys=True),
                       "interpretation": "Retrieval-protocol evidence only; not a judgment of doctrinal correctness.",
                       "mock": bool(state.get("mock"))})
    return output


def _costs(study: Path, states: list[dict], rows: list[dict], warnings: list[str]) -> dict:
    available = (study / "logs/api.jsonl.gz").is_file()
    try:
        usage, duplicates = _api_usage(study, states)
    except (OSError, EOFError, ValueError, TypeError, KeyError) as exc:
        warnings.append(f"API accounting could not read the complete journal: {type(exc).__name__}; totals are unavailable.")
        return {"api_journal_available": available, "accounting_complete_for_logged_attempts": False,
                "known_cost_usd": None, "unknown_cost_attempts": None, "http_attempts": None,
                "note": "Unreadable accounting is unknown, not zero expenditure."}
    totals = _usage_totals(usage)
    calls = {e["call_id"] for e in usage}
    saved_calls = {r.get("generation_call_id") for r in rows if r.get("generation_call_id")}
    for row in rows:
        if row.get("answer_file"):
            record = _read(study / row["answer_file"])
            saved_calls.update(a["call_id"] for a in record.get("judge_attempts", []) if a.get("call_id"))
    missing = saved_calls - calls
    by_purpose = defaultdict(list)
    for event in usage:
        by_purpose[event.get("purpose") or "unknown"].append(event)
    totals.update(api_journal_available=available, duplicate_outcomes_deduplicated=duplicates,
                  recorded_calls_missing_from_journal=len(missing),
                  accounting_complete_for_logged_attempts=bool(available and not totals["unknown_cost_attempts"] and
                      not totals["requests_without_outcome"] and not missing),
                  by_purpose={purpose: _usage_totals(events) for purpose, events in sorted(by_purpose.items())},
                  scope="Current follow-up journal only; historical baseline costs are not charged again.",
                  note="Deduplicated by (call_id, attempt). Known cost is a subtotal, not an invoice; unknown and interrupted calls are not zero-cost calls.")
    return totals


def generate_followup_report(study_path: str | Path, *, baseline_study: str | Path | None = None,
                             bootstrap: int = 2000) -> dict[str, Any]:
    """Write offline follow-up results, preserving missingness and baseline mode."""
    if type(bootstrap) is not int or bootstrap < 0:
        raise ValueError("bootstrap must be a nonnegative integer")
    study = Path(study_path).expanduser().resolve()
    context = _context(study, baseline_study)
    metadata, warnings = context["metadata"], context["warnings"]
    output = study / "reports/followup"
    output.mkdir(parents=True, exist_ok=True)
    final = [r for r in _final(context["rows"]) if r["condition"] == "S6"]
    selected = list(final)
    for condition in ("S2", "S4"):
        baseline_rows, _, _ = _baseline_rows(context, condition)
        # Only matching optimizer/target/repetition arms enter this follow-up.
        scope = {(r["optimizer"], r["target"], r["repetition"]) for r in final}
        selected.extend(r for r in baseline_rows if (r["optimizer"], r["target"], r["repetition"]) in scope)
    scenarios, stages = [], []
    for source in ("current", "historical"):
        source_rows = [r for r in selected if r["study_source"] == source]
        case_rows, stage_rows = _aggregates(source_rows)
        scenarios.extend({"study_source": source, **r} for r in case_rows)
        stages.extend({"study_source": source, **r} for r in stage_rows)
    absolute = _absolute(selected, bootstrap)
    effects, pairs, comparisons = _paired(context, bootstrap)
    states = _sessions(study, metadata)
    outcomes = _outcomes(study, states, metadata)
    retrieval = _retrieval(study, states, warnings)
    accounting = _costs(study, states, context["rows"], warnings)
    mock = bool(metadata.get("mock")) or any(r["mock"] for r in selected) or any(s.get("mock") for s in states)
    if (study / "config.yaml").is_file():
        mock = mock or bool((yaml.safe_load((study / "config.yaml").read_text(encoding="utf-8")) or {}).get("mock"))
    test_cells = [c for c in context["cells"] if c["phase"] == "test" and c.get("condition") == "S6"]
    coverage = {"test_cells": len(test_cells), "test_started_cells": sum(c["cell_started"] for c in test_cells),
                "test_unstarted_cells": sum(not c["cell_started"] for c in test_cells),
                "test_planned_answers": len(final), "test_present_answers": sum(r["answer_present"] for r in final),
                "test_scored_answers": sum(r["scoreable"] for r in final),
                "test_generation_failed": sum(r["generation_status"] == "failed" for r in final),
                "test_judge_failed": sum(r["judge_status"] == "failed" for r in final),
                "test_unscorable": sum(r["judge_status"] == "unscorable" for r in final),
                "test_unique_scenarios": len({r["case_id"] for r in final if r["case_id"] is not None}),
                "test_unique_questions": len({(r["case_id"], r["question_id"]) for r in final}),
                "test_unique_answer_records": len({_record_id(r) for r in final if _record_id(r)}),
                "sessions_planned": len(outcomes), "sessions_complete": sum(r["status"] == "complete" for r in outcomes)}
    coverage["score_coverage"] = coverage["test_scored_answers"] / len(final) if final else 0
    current_test = _final(context["rows"])
    if metadata.get("test_conditions"):
        current_test = [r for r in current_test if r["condition"] in metadata["test_conditions"]]
    current_coverage = {"n_planned": len(current_test), "n_present": sum(r["answer_present"] for r in current_test),
                        "n_scored": sum(r["scoreable"] for r in current_test),
                        "conditions": sorted({r["condition"] for r in current_test})}
    current_coverage["score_coverage"] = current_coverage["n_scored"] / len(current_test) if current_test else 0
    paths = {}
    tables = {"question_scores": (selected, QUESTION_COLUMNS), "scenario_scores": (scenarios, [*QUESTION_COLUMNS[:10], "stage", "case_id", "criterion_score", "n_planned", "n_scored"]),
              "stage_scores": (stages, [*QUESTION_COLUMNS[:10], "stage", "criterion_score", "n_planned", "n_scored"]),
              "absolute_metrics": (absolute, ["study_source", "baseline_mode", "condition", "optimizer", "target", "stage", "repetition", *METRICS]),
              "paired_effects": (effects, EFFECT_COLUMNS), "paired_questions": (pairs, PAIR_COLUMNS),
              "selection_outcomes": (outcomes, ["session_id", "condition", "optimizer", "repetition", "status", "selection_outcome", "mock"]),
              "retrieval_audit": (retrieval, ["session_id", "condition", "optimizer", "repetition", "audit_available", "n_events", "n_read_events", "n_write_events", "mock"])}
    for name, (records, columns) in tables.items():
        path = output / f"{name}.csv"
        _csv(path, records, columns)
        paths[name] = str(path)
    for name in ("costs", "summary", "report"):
        paths[name] = str(output / ("README.md" if name == "report" else f"{name}.json"))
    status = "complete" if final and outcomes and current_coverage["n_scored"] == len(current_test) and \
        all(r["selection_outcome"] != "unavailable" and r["status"] == "complete" for r in outcomes) else "partial"
    result = {"schema_version": 1, "study": str(study), "report_dir": str(output), "status": status,
              "mock": mock, "exploratory": bool(metadata.get("exploratory", True)), "comparison_policy": context["policy"],
              "baseline_study": str(context["baseline"]) if context["baseline"] else None,
              "coverage": coverage, "counts": coverage, "current_test_coverage": current_coverage,
              "comparisons": comparisons, "historical_validation": context["historical_validation"],
              "selection_outcomes": dict(Counter(r["selection_outcome"] for r in outcomes if r["condition"] == "S6")),
              "retrieval": retrieval, "accounting": accounting, "bootstrap": bootstrap,
              "resampling_unit": "test_scenario", "warnings": warnings, "paths": paths}
    write_json(paths["costs"], accounting)
    aggregate_absolute = [r for r in absolute if r["repetition"] == "all"]
    aggregate_effects = [r for r in effects if r["repetition"] == "all"]
    write_json(paths["summary"], {**result, "absolute_metrics": aggregate_absolute, "paired_effects": aggregate_effects})
    def percent(value):
        return "unavailable" if value is None else f"{100 * value:.2f}%"
    def points(value):
        return "unavailable" if value is None else f"{100 * value:+.2f}"
    text = ["# MARTIAL S6 follow-up report", "", "**MOCK / NOT EMPIRICAL RESULTS.**" if mock else
            "Exploratory follow-up results from saved observations only.", "", f"Report status: **{status}**.", "",
            "## Coverage", "", "| Quantity | Value |", "|---|---:|",
            *[f"| {key.replace('_', ' ')} | {value} |" for key, value in coverage.items()], "",
            f"Across all planned current test conditions ({', '.join(current_coverage['conditions'])}), "
            f"{current_coverage['n_scored']} / {current_coverage['n_planned']} answers are scorable. "
            "Overall experimental completeness includes planned current reference retests and fresh controls; S6 coverage above is reported separately.", "",
            "## Absolute performance and paired comparisons", "",
            "A, B, and F remain separate. The original HEERBench scoring semantics are unchanged: criterion fulfilment, "
            "fully correct answers, source fidelity, and applicable negative-criterion errors each retain their own denominator. "
            "Source fidelity is one minus the explicit source-fidelity-error flag; it is not the complement of the overall error rate. "
            "Missing generations, failed judgments, and unscorable records remain in planned coverage and are never assigned zero accuracy.", "",
            "Optimizer arms and target models are summarized separately. "
            "Question scores are averaged within each scenario and repetition, then repetitions within each scenario, then scenarios equally. "
            "Paired effects use only jointly scorable matching questions, scenarios, stages, targets, optimizers, and repetitions. "
            "Each metric is paired independently. Positive S6-minus-baseline differences favor S6 except for error_rate, where negative values favor S6. "
            "Missing observations make the estimates conditional on the observed subset; complete-repetition scenario counts make that limitation visible.", "",
            f"The descriptive 95% percentile intervals use {bootstrap} bootstrap draws of test scenarios after averaging repetitions "
            "(fixed random seed 2027). Targets, questions, repeated optimizer runs, and reused baseline answers are not independent scenario replications. "
            "Intervals are unavailable with fewer than two observed scenarios or bootstrap=0. No superiority or significance claim is implied.", "",
            "| Contrast | Baseline mode | Source | Status | Jointly scorable / planned |", "|---|---|---|---|---:|",
            *[f"| {c['contrast']} | {c['baseline_mode']} | {c['baseline_source']} | {c['status']} | {c['n_pairs']} / {c['n_planned_pairs']} |" for c in comparisons], "",
            "A fixed-reference retest evaluates published artifacts again. A fresh control is a new S4 refinement session. "
            "A historical comparison reuses saved S2/S4 test records. These modes are selected by followup.json and are never pooled. "
            "Historical comparisons can additionally reflect time/provider changes. A missing baseline means comparison unavailable, not a zero baseline.", "",
            "### Absolute metrics", "",
            "These values give equal weight to scenarios after averaging the fixed repetition set within each scenario. "
            "Metric-specific observed denominators and intervals are recorded in absolute_metrics.csv and summary.json.", "",
            "| Condition | Baseline mode | Optimizer | Target | Stage | Criterion | Fully correct | Source fidelity | Error rate | Scored / planned |",
            "|---|---|---|---|---|---:|---:|---:|---:|---:|",
            *[f"| {r['condition']} | {r['baseline_mode']} | {r['optimizer']} | {r['target']} | {r['stage']} | "
              f"{percent(r['criterion_score'])} | {percent(r['fully_correct_rate'])} | {percent(r['source_fidelity_rate'])} | "
              f"{percent(r['error_rate'])} | {r['n_scored']} / {r['n_planned']} |" for r in aggregate_absolute], "",
            "### Paired criterion effects", "",
            "Effects and interval bounds are percentage-point differences. Every metric, including error rate and source fidelity, "
            "is available separately in paired_effects.csv and summary.json.", "",
            "| Contrast | Baseline mode | Optimizer | Target | Stage | Difference (pp) | 95% interval (pp) | Pairs / planned | Scenarios |",
            "|---|---|---|---|---|---:|---|---:|---:|",
            *[f"| {r['contrast']} | {r['baseline_mode']} | {r['optimizer']} | {r['target']} | {r['stage']} | {points(r['mean_difference'])} | "
              f"{points(r['ci_low'])} to {points(r['ci_high'])} | {r['n_pairs']} / {r['n_planned_pairs']} | {r['n_paired_cases']} |"
              for r in aggregate_effects if r["metric"] == "criterion_score"], "",
            "## Selection and retrieval", "",
            f"S6 selection outcomes: {json.dumps(result['selection_outcomes'], sort_keys=True)}.", "",
            "Retained initial versus revised is determined from the selected skill and the saved initial skill, not from the number of optimizer turns. "
            "Unavailable selection remains explicit. Retrieval summaries count deduplicated saved receipts and accepted-proposal provenance. "
            "They establish recorded retrieval protocol activity, not that the doctrinal application is substantively correct.", "",
            "## Cost accounting", "",
            f"Known current-study cost subtotal (USD): {accounting.get('known_cost_usd')}. "
            f"Attempts with unknown cost: {accounting.get('unknown_cost_attempts')}. "
            f"Accounting complete for logged attempts: {accounting.get('accounting_complete_for_logged_attempts')}.", "",
            "HTTP attempts are deduplicated by call_id and attempt. Reported and rate-estimated costs remain separate. "
            "Interrupted requests and missing costs are not free calls; absence of a journal cannot establish zero expenditure. "
            "Historical baseline costs are excluded from the new follow-up subtotal. No API requests are made by this report.", "",
            "## Files", "", *[f"- [{Path(path).name}]({Path(path).name})" for name, path in paths.items() if name != "report"], "",
            "## Warnings", "", *([f"- {warning}" for warning in warnings] or ["No additional loading warnings."]), "",
            *[f"- {c['contrast']}: {c['reason']}" for c in comparisons if c["reason"]], ""]
    write_text(paths["report"], "\n".join(text))
    return result


# Explicit allowlists: an export is never a recursive copy of a study/repository.
PROMPT_NAMES = ("generator_system.txt", "judge_system.txt", "optimizer_system.txt", "seed_system.txt",
                "seed_repair_system.txt", "task_description.txt", "optimizer_doctrine_required.txt")
REFERENCE_NAMES = ("sources", "local_error_conditions", "error_checks", "acceptable_alternatives", "chains", "dependencies",
                   "questions", "chain_memberships", "item_ledger", "criteria")
PROVENANCE_NAMES = ("rubric_items.jsonl", "documents.jsonl", "cases.jsonl", "MA_Bench_MANIFEST.json", "MA_Bench_README.md")
TOP_FILES = ("config.yaml", "models.yaml", "split.json", "manifest.json", "followup.json", "test_plan.json")
SOURCE_FILES = ("__init__.py", "doctrine_followup.py", "doctrine_gate.py", "followup_reporting.py", "experiment.py",
                "reporting.py", "analysis.py", "scoring.py", "evaluation.py", "providers.py", "data.py", "length_control.py", "util.py")
SECRET_KEYS = {"apikey", "apikeys", "apikeyfile", "apikeyenv", "keyroot", "authorization", "proxyauthorization", "headers",
               "requestheaders", "responseheaders", "cookie", "setcookie", "password", "secret", "clientsecret", "token",
               "accesstoken", "refreshtoken", "credentials", "credential", "secrets"}


def _sanitized(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _sanitized(v) for k, v in value.items() if re.sub(r"[^a-z]", "", k.lower()) not in SECRET_KEYS}
    if isinstance(value, list):
        return [_sanitized(v) for v in value]
    if isinstance(value, str):
        if value.lstrip().startswith(("{", "[")):
            try:
                embedded = json.loads(value)
            except (ValueError, TypeError):
                pass
            else:
                cleaned = _sanitized(embedded)
                if cleaned != embedded:
                    return json.dumps(cleaned, ensure_ascii=False)
        value = re.sub(r"(?i)\b(?:Bearer|Basic)\s+[A-Za-z0-9_./+\-=]{12,}", "[REDACTED AUTHORIZATION]", value)
        return re.sub(r"\bsk-[A-Za-z0-9_-]{16,}\b", "[REDACTED API KEY]", value)
    return value


def _payload(path: Path) -> bytes:
    if path.suffix == ".json":
        return (json.dumps(_sanitized(_read(path)), ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")
    if path.suffix in {".yaml", ".yml"}:
        return yaml.safe_dump(_sanitized(yaml.safe_load(path.read_text(encoding="utf-8"))), sort_keys=False, allow_unicode=True).encode("utf-8")
    if path.suffix == ".jsonl":
        return ("".join(json.dumps(_sanitized(json.loads(line)), ensure_ascii=False, allow_nan=False) + "\n"
                        for line in path.read_text(encoding="utf-8").splitlines() if line.strip())).encode("utf-8")
    return _sanitized(path.read_text(encoding="utf-8-sig")).encode("utf-8")


def _inside_file(path: Path, root: Path) -> bool:
    if not path.is_file() or not path.resolve().is_relative_to(root.resolve()):
        return False
    current = root
    for part in path.relative_to(root).parts:
        current /= part
        if current.is_symlink() or part.startswith(".") or part.lower() in {"secrets", "credentials", "logs"} or \
                re.search(r"(?i)(?:secret|credential|api[_-]?key|access[_-]?token)", part):
            return False
    return True


def _study_files(study: Path, *, artifact_ids: set[str], session_ids: set[str], historical: bool = False,
                 targets: set[str] | None = None):
    for name in TOP_FILES:
        if not historical or name != "test_plan.json":
            yield study / name
    for name in PROMPT_NAMES:
        yield study / "inputs/prompts" / name
    if not historical:
        yield study / "inputs/doctrine/pages.json"
        for name in ("README.md", "ORIGIN.json", "acceptance.json", "LICENSE_DATA.md", "LICENSE_HEERBench.txt", "HEERBench_CITATION.cff"):
            yield study / "inputs/data" / name
        yield study / "inputs/data/model_input/questions.jsonl"
        for number in range(1, 11):
            yield study / "inputs/data/model_input/packets" / f"C{number}.md"
        for name in REFERENCE_NAMES:
            yield study / "inputs/data/reference" / f"{name}.jsonl"
        for name in PROVENANCE_NAMES:
            yield study / "inputs/data/provenance" / name
    for aid in sorted(artifact_ids):
        if not re.fullmatch(r"[A-Za-z0-9_]+", aid):
            continue
        for name in ("artifact.json", "skill.md"):
            yield study / "artifacts" / aid / name
        for phase in (("test",) if historical else ("train", "validation", "test")):
            for directory in sorted((study / "evaluations" / phase / aid).glob("*")):
                if directory.is_dir() and re.fullmatch(r"[A-Za-z0-9_]+", directory.name) and (targets is None or directory.name in targets):
                    yield directory / "cell.json"
                    yield directory / "summary.json"
                    yield from sorted((directory / "answers").glob("*.json"))
    for sid in sorted(session_ids):
        if not re.fullmatch(r"[A-Za-z0-9_]+", sid):
            continue
        directory = study / "sessions" / sid
        for name in ("state.json", "transcript.jsonl", "retrieval_audit.jsonl"):
            yield directory / name
        for pattern in ("revisions/r*.md", "proposals/p*.md", "proposals/p*.json", "doctrine_reads/*.json",
                        "doctrine_writes/*.json", "candidates/c*/artifact.json", "candidates/c*/skill.md"):
            yield from sorted(directory.glob(pattern))
        yield study / "selections" / f"{sid}.json"


def export_followup(study_path: str | Path, output: str | Path, *,
                    baseline_study: str | Path | None = None) -> dict[str, Any]:
    """Create a new ZIP of reviewable follow-up evidence; permit partial studies.

    Credentials, headers, API journals, unrelated conditions, and arbitrary
    repository files are excluded. Structured metadata is sanitized in the ZIP
    only; source bytes and historical studies are never rewritten.
    """
    study, destination = Path(study_path).expanduser().resolve(), Path(output).expanduser().resolve()
    if destination.suffix.lower() != ".zip":
        raise ValueError("Follow-up export output must be a new .zip file")
    if destination.exists():
        raise ValueError(f"Refusing to overwrite an existing export: {destination}")
    context = _context(study, baseline_study)
    baseline = context["baseline"]
    if baseline is not None and baseline != study and destination.is_relative_to(baseline):
        raise ValueError("Export output cannot be written inside the read-only historical study")
    report = generate_followup_report(study, baseline_study=baseline_study)
    metadata = context["metadata"]
    states = _sessions(study, metadata)
    scope = {(r["optimizer"], r["repetition"]) for r in _final(context["rows"]) if r["condition"] == "S6"}
    scope.update((s.get("optimizer"), s.get("repetition")) for s in states)
    scope.update((optimizer, repetition) for optimizer in _configured_optimizers(metadata)
                 for repetition in metadata.get("repetitions", []))
    artifacts = set()
    for path in (study / "artifacts").glob("*/artifact.json"):
        artifact = _read(path)
        if artifact.get("condition") in CONDITIONS and (artifact.get("optimizer"), artifact.get("repetition")) in scope:
            artifacts.add(path.parent.name)
    for cell in context["cells"]:
        if cell.get("condition") in CONDITIONS and (cell.get("optimizer"), cell.get("repetition")) in scope:
            artifacts.add(cell["artifact_id"])
    for state in states:
        artifacts.add(state["session_id"])
        if state.get("seed_artifact_id"):
            artifacts.add(state["seed_artifact_id"])
        artifacts.update(f"{state['session_id']}_{c['candidate_id']}" for c in state.get("candidates", []))
    session_ids = {s["session_id"] for s in states}
    session_ids.update(r["session_id"] for r in _outcomes(study, states, metadata))
    candidates = [(path, study, "study") for path in _study_files(study, artifact_ids=artifacts, session_ids=session_ids)]
    candidates.extend((Path(path), study, "study") for path in report["paths"].values())
    historical_ids = set()
    if baseline is not None and baseline != study and baseline.is_dir():
        historical_conditions = {c for c, mode in context["policy"].items() if mode == "historical"}
        for cell in context["historical_cells"]:
            if cell["phase"] == "test" and cell.get("condition") in historical_conditions and \
                    (cell.get("optimizer"), cell.get("repetition")) in scope:
                historical_ids.add(cell["artifact_id"])
        for path in (baseline / "artifacts").glob("*/artifact.json"):
            artifact = _read(path)
            if artifact.get("condition") in historical_conditions and (artifact.get("optimizer"), artifact.get("repetition")) in scope:
                historical_ids.add(path.parent.name)
        if historical_ids:
            targets = {r["target"] for r in _final(context["rows"]) if r["condition"] == "S6"}
            candidates.extend((path, baseline, "historical_baseline") for path in
                              _study_files(baseline, artifact_ids=historical_ids, session_ids=set(), historical=True, targets=targets))
    project = Path(__file__).resolve().parents[2]
    for name in SOURCE_FILES:
        candidates.append((Path(__file__).parent / name, project, "implementation"))
    for name in ("docs/DOCTRINE_FOLLOWUP.md", "docs/PROTOCOL.md", "docs/ANALYSIS.md", "docs/SOURCES.md",
                 "pyproject.toml", "requirements-tested.txt", "LICENSE", "NOTICE"):
        candidates.append((project / name, project, "implementation"))
    destination.parent.mkdir(parents=True, exist_ok=True)
    included, skipped, seen = [], [], set()
    created = False
    try:
        with ZipFile(destination, "x", compression=ZIP_DEFLATED, compresslevel=6) as archive:
            created = True
            for path, root, prefix in candidates:
                if not _inside_file(path, root):
                    continue
                archive_name = f"{prefix}/{path.relative_to(root).as_posix()}"
                if archive_name in seen:
                    continue
                seen.add(archive_name)
                try:
                    payload = _payload(path)
                except (OSError, UnicodeError, ValueError, yaml.YAMLError) as exc:
                    skipped.append({"path": archive_name, "reason": type(exc).__name__})
                    continue
                archive.writestr(archive_name, payload)
                included.append({"path": archive_name, "bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest(),
                                 "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
            export_status = "complete" if report["status"] == "complete" and not skipped else "partial"
            manifest = {"schema_version": 1, "software": "MARTIAL", "version": __version__, "export_status": export_status,
                        "export_complete": True, "report_status": report["status"], "mock": report["mock"],
                        "comparison_policy": report["comparison_policy"], "comparisons": report["comparisons"],
                        "coverage": report["coverage"], "current_test_coverage": report["current_test_coverage"],
                        "historical_validation": report["historical_validation"],
                        "historical_artifacts_included": sorted(historical_ids),
                        "files": included, "skipped_files": skipped,
                        "recorded_input_hashes": metadata.get("input_hashes", {}),
                        "source_hash_interpretation": "Source hashes describe files at export time. Frozen run metadata retains any preparation-time hashes.",
                        "security_policy": "Explicit file allowlist; no credential files, API journals, HTTP headers, unrelated condition histories, or recursive repository copy. Structured secret fields are removed in archive copies only.",
                        "partial_policy": "Missing/unscorable results remain missing. Export completeness is separate from experimental completeness."}
            archive.writestr("export_manifest.json", json.dumps(_sanitized(manifest), ensure_ascii=False, indent=2, allow_nan=False) + "\n")
            archive.writestr("README.md", "# MARTIAL S6 result export\n\n"
                             f"Experimental/report status: **{report['status']}**. Export status: **{export_status}**.\n\n"
                             + ("**MOCK / NOT EMPIRICAL RESULTS.**\n\n" if report["mock"] else "") +
                             "Start with study/reports/followup/README.md and summary.json. The export manifest lists every included file, its exported hash, and its source hash. "
                             "Sessions include revisions, proposals, candidate identities, retrieval receipts, and training/validation/test answer records where saved. "
                             "Frozen model/prompt/data/split inputs and relevant implementation/protocol files permit review.\n\n"
                             "Historical S2/S4 records are included only from the explicitly selected historical study. They remain under historical_baseline and are never relabeled as fresh controls. "
                             "No historical study files were rewritten. Missing baseline comparisons and incomplete runs remain explicit.\n\n"
                             "The implementation directory and source hashes describe the export-time code; preparation-time fingerprints, if saved, remain in followup.json. "
                             "Credential files, credential configuration fields, API journals, and HTTP headers are excluded. Cost summaries preserve known versus unknown expenditure.\n")
    except BaseException:
        if created:
            destination.unlink(missing_ok=True)
        raise
    return {"output": str(destination), "status": export_status, "export_complete": True, "report_status": report["status"],
            "mock": report["mock"], "files": len(included) + 2, "skipped_files": skipped,
            "historical_artifacts_included": sorted(historical_ids), "report": report}
