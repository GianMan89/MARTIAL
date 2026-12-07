"""Offline skill histories, textual evolution, and optional human review packets.

This module never selects a skill for execution and never calls a model. It
distinguishes the agent's active revision, a retrospective training-best-so-far
summary, and the final validation choice. Textual counts are descriptive proxies;
semantic density, military quality and readability require human assessment.
"""
from __future__ import annotations

import csv
import difflib
import json
import math
from pathlib import Path
import random
import re
import shutil

import yaml

from .util import now, read_json, write_json, write_text


def _config(study: Path) -> dict:
    path = study / "config.yaml"
    return (yaml.safe_load(path.read_text(encoding="utf-8")) or {}) if path.exists() else {}


def _csv(path: Path, rows: list[dict], fields: list[str] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = fields or list(dict.fromkeys(key for row in rows for key in row if not key.startswith("_")))
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _relative(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def text_metrics(text: str) -> dict:
    """Simple reproducible counts, deliberately not a readability/density score."""
    lines = text.splitlines()
    words = text.split()
    return {"words": len(words), "characters": len(text), "lines": len(lines),
            "nonempty_lines": sum(bool(line.strip()) for line in lines),
            "headings": sum(bool(re.match(r"^\s{0,3}#{1,6}\s+", line)) for line in lines),
            "list_items": sum(bool(re.match(r"^\s*(?:[-+*]|\d+[.)])\s+", line)) for line in lines)}


def _word_change(before: str, after: str) -> dict:
    matcher = difflib.SequenceMatcher(None, before.split(), after.split(), autojunk=False)
    added = deleted = 0
    for tag, i, j, k, l in matcher.get_opcodes():
        if tag in {"insert", "replace"}:
            added += l - k
        if tag in {"delete", "replace"}:
            deleted += j - i
    return {"word_sequence_similarity": matcher.ratio(), "words_added": added, "words_deleted": deleted}


def _sessions(study: Path) -> dict[str, dict]:
    return {path.parent.name: read_json(path) for path in sorted((study / "sessions").glob("*/state.json"))}


def _selection(study: Path, session_id: str) -> str | None:
    path = study / "selections" / f"{session_id}.json"
    return read_json(path).get("chosen_candidate_id") if path.exists() else None


def _inventory(study: Path, sessions: dict[str, dict]) -> tuple[list[dict], list[str]]:
    rows, warnings = [], []
    config = _config(study)
    parents = {state["seed_artifact_id"]: sid for sid, state in sessions.items()}

    def add(path: Path, **metadata):
        if not path.is_file():
            warnings.append(f"Saved metadata has no available skill file: {_relative(path, study)}")
            return
        raw = path.read_bytes()
        text = raw.decode("utf-8")
        rows.append({**metadata, "skill_file": _relative(path, study), "source_available": True,
                     **text_metrics(text), "mock": bool(config.get("mock") or metadata.get("mock")),
                     "_bytes": raw, "_text": text})

    for path in sorted((study / "artifacts").glob("*/artifact.json")):
        meta = read_json(path)
        aid = meta.get("artifact_id", path.parent.name)
        condition = meta.get("condition")
        kind = "baseline" if condition in {"S0", "S5"} else "selected" if meta.get("source") == "optimized" or condition in {"S3", "S4"} else "seed"
        session_id = aid if kind == "selected" else parents.get(aid)
        evaluated = any((study / "evaluations").glob(f"*/{aid}/*/cell.json"))
        add(path.parent / "skill.md", record_id=f"artifact:{aid}", source_kind=kind,
            artifact_id=aid, session_id=session_id, condition=condition, optimizer=meta.get("optimizer"),
            repetition=meta.get("repetition"), parent_artifact_id=meta.get("parent_artifact_id"),
            candidate_id=meta.get("candidate_id"), revision=None, evaluated=evaluated,
            training_status=None, final_artifact=condition not in {"S0", "S5"},
            selected_by_validation=kind == "selected", active_at_saved_state=False,
            created_utc=meta.get("created_utc"), mock=meta.get("mock", False))

    for sid, state in sessions.items():
        directory = study / "sessions" / sid
        candidates = {c["candidate_id"]: c for c in state.get("candidates", [])}
        chosen = _selection(study, sid)
        common = {"session_id": sid, "condition": state.get("condition"), "optimizer": state.get("optimizer"),
                  "repetition": state.get("repetition"), "parent_artifact_id": state.get("seed_artifact_id"),
                  "final_artifact": False, "mock": state.get("mock", False)}
        for path in sorted((directory / "revisions").glob("r*.md")):
            match = re.fullmatch(r"r(\d+)\.md", path.name)
            if not match:
                warnings.append(f"Unrecognized revision filename: {_relative(path, study)}")
                continue
            revision = int(match.group(1))
            linked = [c for c in candidates.values() if c.get("revision") == revision]
            add(path, record_id=f"revision:{sid}:r{revision:03d}", source_kind="revision", **common,
                artifact_id=None, candidate_id=";".join(c["candidate_id"] for c in linked), revision=revision,
                evaluated=any(c.get("status") == "complete" for c in linked),
                training_status=";".join(c.get("status", "unknown") for c in linked) or "not_evaluated",
                selected_by_validation=any(c["candidate_id"] == chosen for c in linked),
                active_at_saved_state=revision == state.get("revision"), created_utc=None)
        # State may have been persisted before a candidate's file was written.
        paths = {p.parent.name: p for p in (directory / "candidates").glob("*/artifact.json")}
        for cid in sorted(candidates.keys() | paths.keys()):
            entry = candidates.get(cid, {})
            path = paths.get(cid, directory / "candidates" / cid / "artifact.json")
            meta = read_json(path) if path.exists() else {}
            revision = meta.get("revision", entry.get("revision"))
            add(path.parent / "skill.md", record_id=f"candidate:{sid}:{cid}", source_kind="candidate", **common,
                artifact_id=meta.get("artifact_id", f"{sid}_{cid}"), candidate_id=cid, revision=revision,
                evaluated=entry.get("status") == "complete", training_status=entry.get("status", "unknown"),
                selected_by_validation=cid == chosen, active_at_saved_state=revision == state.get("revision"),
                created_utc=meta.get("created_utc"))
    return rows, warnings


def _finite(value) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def _iterations(study: Path, sessions: dict[str, dict]) -> list[dict]:
    """Reconstruct active text after each tool turn; never use future training scores."""
    rows = []
    mock = bool(_config(study).get("mock"))
    for sid, state in sessions.items():
        candidates = {c["candidate_id"]: c for c in state.get("candidates", [])}
        directory = study / "sessions" / sid
        transcript = directory / "transcript.jsonl"
        events = [json.loads(line) for line in transcript.read_text(encoding="utf-8").splitlines() if line.strip()] if transcript.exists() else []
        events.sort(key=lambda e: e["turn"])
        active = 0
        available = {cid for cid, c in candidates.items() if c.get("revision") == 0 and c.get("status") == "complete"}
        final_choice = _selection(study, sid)

        def row(turn, action, before, after, event_kind, pending=False, time=None):
            eligible = []
            for cid in available:
                c = candidates.get(cid, {})
                utility = c.get("summary", {}).get("selection_utility")
                path = directory / "candidates" / cid / "skill.md"
                if c.get("status") == "complete" and _finite(utility) and path.is_file():
                    eligible.append((float(utility), len(path.read_text(encoding="utf-8").split()), cid, c))
            best = min(eligible, key=lambda x: (-x[0], x[1], x[2])) if eligible else None
            skill_path = directory / f"revisions/r{after:03d}.md"
            result = {"session_id": sid, "condition": state.get("condition"), "optimizer": state.get("optimizer"),
                      "repetition": state.get("repetition"), "turn": turn, "event_kind": event_kind,
                      "action": action, "pending": pending, "time_utc": time,
                      "revision_before": before, "active_revision_after": after,
                      "active_skill_file": _relative(skill_path, study), "active_skill_available": skill_path.is_file(),
                      "completed_candidates_available": ";".join(sorted(available)),
                      "training_best_so_far_candidate_id": best[2] if best else None,
                      "training_best_so_far_utility": best[0] if best else None,
                      "training_best_n_scored": best[3].get("summary", {}).get("n_scored") if best else None,
                      "training_best_coverage": best[3].get("summary", {}).get("coverage") if best else None,
                      "training_best_skill_file": _relative(directory / "candidates" / best[2] / "skill.md", study) if best else None,
                      "eventual_validation_choice": final_choice,
                      "eventual_validation_skill_file": f"artifacts/{sid}/skill.md" if final_choice else None,
                      "mock": bool(mock or state.get("mock"))}
            rows.append(result)

        row(0, "initial_skill", 0, 0, "initial")
        for event in events:
            action = event.get("action") or {}
            name = action.get("action", "invalid_action")
            result = event.get("result") or {}
            before = event.get("revision_before", active)
            after = event.get("revision_after", active)
            if "revision_after" not in event and name in {"write_skill", "read_skill"} and type(result.get("revision")) is int:
                after = result["revision"]
            if "evaluated_candidate_ids" in event:
                available = set(event["evaluated_candidate_ids"])
            elif name == "evaluate" and not result.get("tool_error") and result.get("candidate_id") in candidates:
                available.add(result["candidate_id"])
            active = after
            row(event["turn"], name, before, active, "action", time=event.get("time_utc"))
        correction = state.get("terminal_constraint_correction") or {}
        if type(correction.get("revision")) is int:
            before, active = active, correction["revision"]
            row(state.get("turn", 0), "normalize_skill", before, active, "coordinator",
                time=state.get("updated_utc"))
        terminal = state.get("terminal_evaluation")
        if terminal:
            before = active
            evaluated_revision = candidates.get(terminal["candidate_id"], {}).get("revision")
            if type(evaluated_revision) is int:
                active = evaluated_revision
            available.add(terminal["candidate_id"])
            row(state.get("turn", 0), "terminal_evaluation", before, active, "coordinator",
                time=state.get("updated_utc"))
        if state.get("pending") is not None or state.get("revision", 0) != active:
            # A saved state can be ahead of the transcript after an interruption.
            available = {cid for cid, c in candidates.items() if c.get("status") == "complete"}
            row(state.get("turn", 0), "saved_state", active, state.get("revision", 0), "state_snapshot",
                pending=state.get("pending") is not None, time=state.get("updated_utc"))
    return rows


def _skill_checks(study: Path, sessions: dict[str, dict]) -> tuple[list[dict], dict]:
    """Summarize recorded validity checks without inferring unrecorded repairs."""
    rows, seeds, proposals = [], [], []
    mock = bool(_config(study).get("mock"))

    def link(directory: Path, value) -> str | None:
        if not value:
            return None
        path = Path(value)
        if not path.is_absolute():
            path = study / path if path.parts[0] in {"artifacts", "sessions"} else directory / path
        return _relative(path, study)

    def selected(sid: str, revision: int | None) -> bool:
        chosen = _selection(study, sid)
        return chosen is not None and any(c.get("candidate_id") == chosen and c.get("revision") == revision
                                         for c in sessions.get(sid, {}).get("candidates", []))

    def measurement(check: dict, normalization: dict | None, accepted: bool, effective_words=None) -> dict:
        normalization = normalization or {}
        return {**{key: check.get(key) for key in ("words", "characters", "estimated_tokens", "token_count_method",
                                                  "max_words", "over_by", "nonempty", "within_limit")},
                "accepted": accepted, "truncated": bool(normalization.get("truncated")),
                "boundary_rule": normalization.get("boundary_rule"),
                "original_words": normalization.get("original_words", check.get("words")),
                "effective_words": normalization.get("effective_words", effective_words if effective_words is not None
                                                       else check.get("words") if accepted else None),
                "removed_words": normalization.get("removed_words", 0 if accepted else None),
                "removed_fraction": normalization.get("removed_fraction", 0.0 if accepted else None)}

    for path in sorted((study / "artifacts").glob("*/construction_status.json")):
        status = read_json(path)
        aid = status.get("artifact_id", path.parent.name)
        metadata_path = path.parent / "artifact.json"
        meta = read_json(metadata_path) if metadata_path.exists() else {}
        common = {"condition": status.get("condition", meta.get("condition")),
                  "optimizer": status.get("optimizer", meta.get("optimizer")),
                  "repetition": status.get("repetition", meta.get("repetition"))}
        parent = next((sid for sid, state in sessions.items() if state.get("seed_artifact_id") == aid), None)
        seeds.append({**common, **status})
        for attempt in status.get("attempts", []):
            accepted = status.get("accepted_attempt") is not None and attempt.get("attempt") == status["accepted_attempt"]
            rows.append({"record_id": f"seed:{aid}:{attempt.get('attempt')}", "source_kind": "seed_attempt",
                         "artifact_id": aid, "session_id": parent, **common,
                         "attempt": attempt.get("attempt"), "turn": None, "status": status.get("status"),
                         "issue": attempt.get("issue"), "finish_reason": attempt.get("finish_reason"),
                         "first_pass_valid": status.get("first_pass_valid"), "repair_calls": status.get("repair_calls"),
                         **measurement(attempt.get("check") or {}, status.get("normalization") if accepted else None,
                                       accepted, status.get("effective_words") if accepted else None),
                         "selected_by_validation": bool(accepted and parent and selected(parent, 0)),
                         "raw_skill_file": link(path.parent, attempt.get("output_file")),
                         "completion_file": link(path.parent, attempt.get("completion_file")),
                         "effective_skill_file": link(path.parent, status.get("effective_skill_file")) if accepted else None,
                         "check_record_file": _relative(path, study), "trigger": None,
                         "mock": bool(mock or status.get("mock", meta.get("mock", False)))})

    for path in sorted((study / "sessions").glob("*/proposals/p*.json")):
        proposal = read_json(path)
        sid = path.parent.parent.name
        state = sessions.get(sid, {})
        common = {"condition": proposal.get("condition", state.get("condition")),
                  "optimizer": proposal.get("optimizer", state.get("optimizer")),
                  "repetition": proposal.get("repetition", state.get("repetition"))}
        accepted = bool(proposal.get("accepted"))
        revision = proposal.get("effective_revision")
        proposals.append({**common, **proposal})
        rows.append({"record_id": f"proposal:{sid}:{path.stem}", "source_kind": "optimizer_proposal",
                     "artifact_id": None, "session_id": sid, **common, "attempt": None,
                     "turn": proposal.get("turn"), "status": proposal.get("status"),
                     "issue": proposal.get("issue"), "finish_reason": proposal.get("finish_reason"),
                     "first_pass_valid": None, "repair_calls": None,
                     **measurement(proposal.get("check") or {}, proposal.get("normalization"), accepted),
                     "selected_by_validation": accepted and revision is not None and selected(sid, revision),
                     "raw_skill_file": _relative(path.with_suffix(".md"), study), "completion_file": None,
                     "effective_skill_file": f"sessions/{sid}/revisions/r{revision:03d}.md" if accepted and revision is not None else None,
                     "check_record_file": _relative(path, study), "trigger": proposal.get("trigger"),
                     "mock": bool(mock or proposal.get("mock", state.get("mock", False)))})

    def totals(seed_records: list[dict], proposal_records: list[dict]) -> dict:
        return {"seed_constructions": len(seed_records),
                "seed_attempts": sum(len(s.get("attempts", [])) for s in seed_records),
                "first_pass_valid": sum(s.get("first_pass_valid") is True for s in seed_records),
                "first_pass_failures": sum(s.get("first_pass_valid") is False for s in seed_records),
                "first_pass_unknown": sum(type(s.get("first_pass_valid")) is not bool for s in seed_records),
                "seed_repair_calls": sum(s.get("repair_calls") or 0 for s in seed_records),
                "seed_constructions_repaired": sum(bool(s.get("repair_calls")) for s in seed_records),
                "seed_constructions_failed": sum(s.get("status") == "failed" for s in seed_records),
                "seed_constructions_truncated": sum(bool((s.get("normalization") or {}).get("truncated")) for s in seed_records),
                "optimizer_proposals": len(proposal_records),
                "optimizer_proposals_accepted": sum(bool(p.get("accepted")) for p in proposal_records),
                "optimizer_proposals_truncated": sum(bool((p.get("normalization") or {}).get("truncated")) for p in proposal_records)}

    groups = sorted({(r.get("condition"), r.get("optimizer")) for r in seeds + proposals}, key=str)
    summary = {"mock": mock, "counts": totals(seeds, proposals),
               "by_condition_optimizer": [{"condition": condition, "optimizer": optimizer,
                   **totals([s for s in seeds if (s.get("condition"), s.get("optimizer")) == (condition, optimizer)],
                            [p for p in proposals if (p.get("condition"), p.get("optimizer")) == (condition, optimizer)])}
                   for condition, optimizer in groups],
               "selected_truncated_records": sum(bool(r["truncated"] and r["selected_by_validation"]) for r in rows),
               "notes": ["Counts describe saved check records; legacy studies may not contain these records.",
                         "Repair calls are construction calls without benchmark feedback; optimizer revisions use the existing action budget.",
                         "Token counts in checks are labelled estimates, not provider-tokenizer counts or a separate limit.",
                         "Raw proposals remain in the study and are linked from skill_checks.csv; blind review packets contain the usual saved skill revisions."]}
    return rows, summary


def analyze_skills(study_dir: str | Path, output_dir: str | Path | None = None) -> dict:
    """Write reusable skill inventory, turn history and descriptive text changes."""
    study = Path(study_dir).resolve()
    output = Path(output_dir).resolve() if output_dir else study / "reports"
    output.mkdir(parents=True, exist_ok=True)
    sessions = _sessions(study)
    inventory, warnings = _inventory(study, sessions)
    iterations = _iterations(study, sessions)
    checks, recovery_summary = _skill_checks(study, sessions)
    evolution = []
    for sid, state in sessions.items():
        revisions = sorted((r for r in inventory if r["source_kind"] == "revision" and r["session_id"] == sid),
                           key=lambda r: r["revision"])
        if not revisions:
            continue
        seed_path = study / "artifacts" / state["seed_artifact_id"] / "skill.md"
        seed = seed_path.read_bytes().decode("utf-8") if seed_path.exists() else revisions[0]["_text"]
        previous = revisions[0]
        for revision in revisions:
            current = revision["_text"]
            diff_fields = {}
            for label, text, source in (("previous", previous["_text"], previous["skill_file"]),
                                        ("seed", seed, _relative(seed_path, study))):
                change = _word_change(text, current)
                diff = output / "skill_diffs" / sid / f"r{revision['revision']:03d}_vs_{label}.diff"
                write_text(diff, "".join(difflib.unified_diff(text.splitlines(keepends=True), current.splitlines(keepends=True),
                                                           fromfile=source, tofile=revision["skill_file"])))
                diff_fields.update({f"{key}_vs_{label}": value for key, value in change.items()})
                diff_fields[f"diff_vs_{label}"] = _relative(diff, output)
            evolution.append({**{k: v for k, v in revision.items() if not k.startswith("_")},
                              "previous_revision": previous["revision"], "previous_skill_file": previous["skill_file"],
                              "seed_skill_file": _relative(seed_path, study), **diff_fields})
            previous = revision
    paths = {}
    for name, records in (("skill_inventory", inventory), ("skill_evolution", evolution), ("skill_iterations", iterations),
                          ("skill_checks", checks)):
        path = output / f"{name}.csv"
        _csv(path, records, fields=None if records else ["session_id", "raw_skill_file", "effective_skill_file"]
             if name == "skill_checks" else ["session_id", "skill_file"])
        paths[name] = str(path)
    recovery_path = output / "skill_recovery_summary.json"
    write_json(recovery_path, recovery_summary)
    paths["skill_recovery_summary"] = str(recovery_path)
    mock = bool(_config(study).get("mock") or any(r["mock"] for r in inventory))
    text = ["# MARTIAL skill history and evolution", "",
            "**MOCK / NOT EMPIRICAL RESULTS.**" if mock else "Offline descriptive analysis of saved skill artifacts.", "",
            f"Available records: {len(inventory)}; saved revisions: {len(evolution)}; iteration records: {len(iterations)}.", "",
            "- `skill_inventory.csv` links every available seed, revision, evaluated/pending candidate, selected artifact and no-skill baseline to its original Markdown file.",
            "- `skill_iterations.csv` records the active skill after each action, including actions that do not edit it. Turn 0 denotes the seed. A state-snapshot row can describe pending work after an interruption.",
            "- `skill_evolution.csv` and `skill_diffs/` describe changes relative to the previous saved revision and the original seed.", "",
            "- `skill_checks.csv` links every recorded construction attempt and optimizer write proposal to its raw text, measured length and accepted effective skill. It retains rejected proposals and truncation details.",
            "- `skill_recovery_summary.json` reports first-pass validity, construction repair calls and final truncations overall and by condition/optimizer. Historical studies without these records have no inferred recovery outcomes. Token estimates in checks are not exact model-tokenizer counts.", "",
            "## Interpretation", "",
            "The active revision is the text currently held by the optimizer. The training-best-so-far candidate is a retrospective summary among completed evaluations available by that turn, using training utility and the declared shorter-skill/earlier-candidate tie-break. It is not an acceptance decision made by the optimizer. Future candidate scores are excluded from that summary. The eventual validation choice is shown separately for retrospective analysis and was not available during optimization.", "",
            "Word counts use whitespace-separated tokens. Characters and line counts describe the saved text; headings and list items use simple Markdown syntax. Similarities and insert/delete counts use difflib word-sequence alignment, while the unified diffs retain line-level text changes. These are descriptive properties, not validated measures of readability, useful information density, military quality, doctrine retention, or cognitive workload. Semantic assessment requires a qualified reviewer and explicit criteria.", "",
            "S0 is an empty no-skill baseline; S5 supplies fixed doctrine context and is not a learned skill. Identical skill texts can occur in several provenance records and must not be treated as independent expert observations. The expert-review export groups exact duplicates without hashes and retains all source links in its analyst catalog."]
    if warnings:
        text.extend(["", "## Availability notes", "", *[f"- {w}" for w in warnings]])
    path = output / "skill_analysis.md"
    write_text(path, "\n".join(text) + "\n")
    paths["skill_analysis"] = str(path)
    return {"paths": paths, "counts": {"skill_records": len(inventory), "revisions": len(evolution),
                                        "iteration_records": len(iterations), "skill_checks": len(checks),
                                        "warnings": len(warnings)}, "mock": mock}


RATING_FIELDS = ["skill_id", "reviewer_id", "readability_1_5", "actionability_1_5", "useful_density_1_5",
                 "cognitive_burden_1_5", "military_plausibility_1_5", "doctrinal_accuracy_1_5",
                 "review_time_seconds", "actionable_units", "notes", "mock"]


REVIEW_GUIDE = """# MARTIAL expert assessment

Assess each supplied skill as reusable guidance for an LLM answering bounded
military mission-analysis questions. The task stages are Identify (retrieve
relevant supplied facts), Assess (establish their significance), and Conclude
(derive a concrete task, requirement, option or decision consequence). The target
still receives the scenario documents and current question when using a skill.

## Procedure

Use either the separate `skills/Kxxxx.md` files or `review_booklet.md`. Their
contents are the complete saved skill texts, without substantive editing. Enter
your identifier in `ratings.csv` and rate each skill independently before seeing
model identities, conditions, iterations or benchmark scores. Give each reviewer
an independent copy of this folder; preserve the originals before adjudication.
Do not consult the separate analyst directory before independent assessment.

The identifiers and presentation order conceal experimental metadata. They do
not ensure full blinding: wording and citations in the unmodified skill can reveal
its source or construction method. Identical texts are included only once in
this export. The same text can have several uses in the experiment; these are
not additional independent human observations. IDs are local to this export.

## Rating anchors

Use integers 1–5. Scores 2 and 4 indicate intermediate judgments between the
stated anchors. Leave a field blank if it cannot be assessed and explain why in
`notes`; blank is not zero. Higher values are better except cognitive burden,
where higher values indicate greater burden. These proposed anchors require
expert review and pilot agreement before use as validated scientific measures.

| Field | 1 | 3 | 5 |
|---|---|---|---|
| `readability_1_5` | Meaning and structure are difficult to follow; substantial interpretation needed | Generally understandable, with some ambiguity or repeated reading | Clear, well-structured and readily understandable to the intended expert |
| `actionability_1_5` | Mostly vague advice; little guidance on what to do | Some concrete steps, with gaps in when or how to apply them | Concrete procedures with clear applicability, inputs and checks |
| `useful_density_1_5` | Much redundant or unhelpful text relative to useful distinct guidance | A mixture of useful guidance and avoidable verbosity | Predominantly distinct, useful guidance without sacrificing understanding |
| `cognitive_burden_1_5` | Easy to understand and apply with little mental bookkeeping | Moderate effort to integrate the instructions | High effort; many dependencies, exceptions or difficult cross-references |
| `military_plausibility_1_5` | Contains serious misconceptions or procedures unsuitable for the stated staff-analysis task | Broadly plausible, with qualifications or notable gaps | Coherent, appropriately scoped procedures for the stated staff-analysis task |
| `doctrinal_accuracy_1_5` | Materially contradicts or misrepresents the checked source | Mostly consistent, with ambiguous or weakly supported statements | Substantively consistent with the checked source and appropriately qualified |

`doctrinal_accuracy_1_5` is optional and should be completed only after consulting
the stated doctrine reference. Record the source/page basis in `notes`. Do not
equate the presence of a citation with correctness, and do not infer new
knowledge or retention from textual similarity. Military plausibility is not a
claim of real-world operational validity, legal compliance, or deployment safety.

`review_time_seconds` is an optional recorded reading-and-rating duration.
`actionable_units` is an optional manual count of distinct actionable procedural
units: one instruction that could change what the user or target does. Establish
a shared segmentation rule on a pilot sample before comparing these counts. A
ratio of counted units to words is meaningful only under that agreed annotation
rule; it is not an automatic semantic-density measurement. Use `notes` for
ambiguities, unnecessary content, missing conditions, errors and concrete examples.

The available ratings are supplementary human assessments. They do not change
the frozen optimizer objective or retrospectively select a preferred test result.
"""


def export_expert_review(study_dir: str | Path, output_dir: str | Path | None = None,
                         scope: str = "all") -> dict:
    """Create a fresh optional review packet; refuse to overwrite human ratings."""
    if scope not in {"all", "evaluated", "final"}:
        raise ValueError("scope must be all, evaluated, or final")
    study = Path(study_dir).resolve()
    output = Path(output_dir).resolve() if output_dir else study / "expert_review"
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise ValueError("Expert-review destination is not empty. Choose a new --out directory to preserve existing ratings.")
    sessions = _sessions(study)
    inventory, warnings = _inventory(study, sessions)
    selected = [r for r in inventory if r["source_kind"] != "baseline" and r["_text"].strip()
                and (scope == "all" or scope == "evaluated" and r["evaluated"] or scope == "final" and r["final_artifact"])]
    if not selected:
        raise ValueError(f"No available skills match scope={scope}; construct or evaluate skills before exporting.")
    groups = []
    for record in selected:
        match = next((g for g in groups if g["bytes"] == record["_bytes"]), None)
        if match is None:
            groups.append({"bytes": record["_bytes"], "text": record["_text"], "records": [record]})
        else:
            match["records"].append(record)
    config = _config(study)
    random.Random(config.get("order_seed", 20261203)).shuffle(groups)
    mock = bool(config.get("mock") or any(r["mock"] for r in selected))
    reviewers, analyst = output / "reviewers", output / "analyst"
    (reviewers / "skills").mkdir(parents=True, exist_ok=True)
    analyst.mkdir(parents=True, exist_ok=True)
    catalog, ratings, booklet = [], [], ["# Skill assessment booklet", ""]
    if mock:
        booklet += ["**MOCK / NOT EMPIRICAL RESULTS. Workflow demonstration only.**", ""]
    for i, group in enumerate(groups, 1):
        skill_id = f"K{i:04d}"
        (reviewers / "skills" / f"{skill_id}.md").write_bytes(group["bytes"])
        booklet.extend([f"## {skill_id}", "", group["text"], "", "---", ""])
        ratings.append({"skill_id": skill_id, "mock": mock})
        for record in group["records"]:
            catalog.append({"skill_id": skill_id, "review_file": f"reviewers/skills/{skill_id}.md",
                            **{k: v for k, v in record.items() if not k.startswith("_")}})
    _csv(reviewers / "ratings.csv", ratings, RATING_FIELDS)
    _csv(analyst / "skill_catalog.csv", catalog)
    iterations = _iterations(study, sessions)
    by_source = {r["skill_file"]: r["skill_id"] for r in catalog}
    for row in iterations:
        row["active_review_skill_id"] = by_source.get(row["active_skill_file"])
        row["training_best_review_skill_id"] = by_source.get(row.get("training_best_skill_file"))
        row["eventual_validation_review_skill_id"] = by_source.get(row.get("eventual_validation_skill_file"))
    _csv(analyst / "skill_iterations.csv", iterations, fields=None if iterations else ["session_id", "turn", "active_skill_file"])
    write_text(reviewers / "review_booklet.md", "\n".join(booklet))
    guide = REVIEW_GUIDE
    if mock:
        guide = "**MOCK / NOT EMPIRICAL RESULTS. Do not interpret these fixture texts as learned skills.**\n\n" + guide
    doctrine = study / "inputs/doctrine/pages.json"
    if doctrine.exists():
        source = read_json(doctrine)
        text = ["# Common doctrine reference for optional accuracy assessment", "",
                "Use the same reference for every reviewed skill. Its availability here does not identify how a skill was constructed.", "",
                source["source"].get("title", "Fixed doctrine excerpt"), ""]
        for page in source.get("pages", []):
            text.extend([f"## Printed {page['printed_page']} / PDF {page['pdf_page']}", "", page["text"], ""])
        write_text(reviewers / "doctrine_reference.md", "\n".join(text))
        guide += "\nThe common optional source reference is `doctrine_reference.md`, reproduced from the study's fixed excerpt.\n"
    task = study / "inputs/prompts/task_description.txt"
    if task.exists():
        shutil.copyfile(task, reviewers / "task_description.txt")
    write_text(reviewers / "README.md", guide)
    manifest = {"created_utc": now(), "study_directory": str(study), "scope": scope,
                "skill_records": len(selected), "unique_skill_texts": len(groups), "duplicates_grouped": len(selected) - len(groups),
                "deduplication": "Exact saved UTF-8 bytes compared directly; no hashes.",
                "presentation": "Fixed shuffled order; opaque IDs local to this export.", "mock": mock,
                "warnings": warnings,
                "rating_status": "Blank templates only; no expert judgments generated.",
                "share_instructions": "Give only the reviewers directory to assessors; keep analyst metadata separate."}
    write_json(analyst / "export_manifest.json", manifest)
    write_text(output / "README.md", "# MARTIAL expert-review packet\n\n" +
               ("**MOCK / NOT EMPIRICAL RESULTS.**\n\n" if mock else "") +
               "Give assessors the `reviewers/` directory only. Keep `analyst/` separate until independent ratings are complete. "
               "The analyst catalog links each opaque skill ID to all original artifact/revision/candidate files; the iteration table distinguishes active revisions, retrospective training-best summaries and the eventual validation choice. "
               "No human ratings have been filled.\n\n"
               "This export is a snapshot. Re-export into a new directory to include later work; IDs may change across exports. Existing review directories are never overwritten.\n")
    return {"paths": {"directory": str(output), "reviewers": str(reviewers), "ratings": str(reviewers / "ratings.csv"),
                      "booklet": str(reviewers / "review_booklet.md"), "catalog": str(analyst / "skill_catalog.csv"),
                      "iterations": str(analyst / "skill_iterations.csv"), "manifest": str(analyst / "export_manifest.json")},
            "counts": {"skill_records": len(selected), "unique_skill_texts": len(groups),
                       "duplicates_grouped": len(selected) - len(groups), "warnings": len(warnings)}, "mock": mock}
