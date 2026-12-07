"""Offline analyses of optimization, transfer and reliability.

These functions read saved observations only. They never call a model, rewrite a
skill, or influence checkpoint selection. Question-level pair/quadruplet records
make the denominators inspectable. Repetitions are averaged within scenarios
before descriptive scenario bootstrap intervals are computed.
"""
from __future__ import annotations

from collections import defaultdict
import csv
import json
import math
from pathlib import Path
from statistics import mean
from typing import Iterable

from .providers import read_logs
from .reporting import (METRICS, STAGES, _aggregates, _comparison_groups, _interval,
                        _load, _paired, _read, _value)


# Empty/partial studies still produce parseable, consistently named CSV columns.
USAGE_COLUMNS = ["http_attempts", "reported_cost_usd", "estimated_cost_usd", "unknown_cost_attempts",
                 "requests_without_outcome", "known_cost_usd"] + [
                     field + suffix for field in ("input_tokens", "output_tokens_including_reasoning", "request_latency_seconds")
                     for suffix in ("_known_sum", "_unknown_attempts")]
CSV_COLUMNS = {
    "api_usage": ["call_id", "attempt", "outcome", "purpose", "model_id", "artifact_id", "session_id", "candidate_id",
                  "phase", "turn", "question_id", "time_utc", "cost_usd", "cost_source", "input_tokens",
                  "output_tokens_including_reasoning", "cached_input_tokens", "reasoning_tokens_subset", "request_latency_seconds", "mock"],
    "optimization_trajectories": ["session_id", "condition", "optimizer", "repetition", "target", "candidate_id",
                                  "candidate_number_including_seed", "revision", "evaluate_turn", "phase", "training_candidate_status",
                                  "phase_started", "skill_words", "skill_file", "training_best_candidate_so_far", "training_best_skill_file",
                                  "final_selected_candidate_id", "is_final_selected", "selection_utility_all_stages",
                                  "optimizer_cost_attribution_complete", "cumulative_optimizer_cost_attribution_complete", "mock"] +
                                 [prefix + field for prefix in ("candidate_", "cumulative_") for field in USAGE_COLUMNS] +
                                 ["stage", "criterion_score", "fully_correct_rate", "source_fidelity_rate", "error_rate", "n_planned", "n_scored", "score_coverage",
                                  "n_planned_cases", "n_scored_cases", "stage_selection_utility"],
    "repair_regression_questions": ["optimizer", "target", "repetition", "stage", "contrast", "question_id", "case_id", "correctness_pair",
                                    "baseline_fully_correct", "skill_fully_correct", "correctness_transition", "error_pair", "baseline_has_error",
                                    "skill_has_error", "error_transition", "baseline_answer_file", "skill_answer_file", "baseline_reused_from",
                                    "skill_reused_from", "mock"],
    "negative_transfer": ["phase", "optimizer", "target", "repetition", "stage", "contrast", "metric", "n_planned_pairs", "n_pairs",
                          "n_planned_cases", "n_paired_cases", "n_repetitions", "mean_difference", "ci_low", "ci_high", "pair_coverage",
                          "benefit_oriented_difference", "negative_transfer", "fully_observed_comparison", "flag_interpretation", "mock"],
    "doctrine_optimization_interaction": ["optimizer", "target", "repetition", "stage", "metric", "contrast", "n_planned_quadruplets",
                                         "n_quadruplets", "n_planned_cases", "n_paired_cases", "n_repetitions", "mean_interaction", "ci_low",
                                         "ci_high", "quadruplet_coverage", "mock"],
    "interaction_questions": ["optimizer", "target", "repetition", "stage", "question_id", "case_id", "metric", "S1", "S2", "S3", "S4",
                              "complete_quadruplet", "interaction", "mock"],
}


def _finite(value) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0:
        return float(value)
    return None


def _boolean(row: dict | None, field: str) -> bool | None:
    if row and row.get("scoreable") and type(row.get(field)) is bool:
        return row[field]
    return None


def _final_index(rows: list[dict]):
    index, combinations = {}, set()
    for row in rows:
        if row["phase"] != "test" or not row["planned"] or row["stage"] not in STAGES:
            continue
        key = (row["optimizer"], row["target"], row["repetition"], row["stage"])
        index.setdefault((*key, row["condition"]), {})[row["question_id"]] = row
        if row["condition"] in {"S1", "S2", "S3", "S4"}:
            combinations.add(key)
    return index, sorted(combinations, key=str)


def _repair_questions(rows: list[dict]) -> list[dict]:
    output = []
    for optimizer, target, repetition, stage, left, right, lhs, rhs in _comparison_groups(rows):
        for qid in sorted(lhs.keys() | rhs.keys()):
            a, b = lhs.get(qid), rhs.get(qid)
            same_case = bool(a and b and a["case_id"] == b["case_id"])
            new, old = _boolean(a, "fully_correct"), _boolean(b, "fully_correct")
            correctness = same_case and new is not None and old is not None
            new_error, old_error = _boolean(a, "has_error"), _boolean(b, "has_error")
            errors = same_case and new_error is not None and old_error is not None
            transition = ("preserved_correct" if old and new else "regression" if old else
                          "repair" if new else "persistent_incorrect") if correctness else None
            error_transition = ("persistent_error" if old_error and new_error else "removed_error" if old_error else
                                "new_error" if new_error else "preserved_error_free") if errors else None
            output.append({
                "optimizer": optimizer, "target": target, "repetition": repetition,
                "stage": stage, "contrast": f"{left}-{right}", "question_id": qid,
                "case_id": (a or b)["case_id"], "correctness_pair": bool(correctness),
                "baseline_fully_correct": old, "skill_fully_correct": new,
                "correctness_transition": transition, "error_pair": bool(errors),
                "baseline_has_error": old_error, "skill_has_error": new_error,
                "error_transition": error_transition,
                "baseline_answer_file": (b or {}).get("answer_file", ""),
                "skill_answer_file": (a or {}).get("answer_file", ""),
                "baseline_reused_from": (b or {}).get("reused_from", ""),
                "skill_reused_from": (a or {}).get("reused_from", ""),
                "mock": bool((a or {}).get("mock") or (b or {}).get("mock")),
            })
    return output


RATE_DEFINITIONS = {
    "repair_fraction": ("n_repairs", "n_pairs"),
    "regression_fraction": ("n_regressions", "n_pairs"),
    "conditional_repair_rate": ("n_repairs", "n_baseline_incorrect"),
    "conditional_regression_rate": ("n_regressions", "n_baseline_correct"),
    "new_error_fraction": ("n_new_errors", "n_error_pairs"),
    "removed_error_fraction": ("n_removed_errors", "n_error_pairs"),
    "conditional_new_error_rate": ("n_new_errors", "n_baseline_error_free"),
    "conditional_error_removal_rate": ("n_removed_errors", "n_baseline_errors"),
}

CSV_COLUMNS["repair_regression_rates"] = ["optimizer", "target", "stage", "contrast", "repetition", "n_planned_pairs", "n_pairs",
                                         "n_error_pairs", "n_baseline_correct", "n_baseline_incorrect", "n_repairs", "n_regressions",
                                         "n_preserved_correct", "n_persistent_incorrect", "n_baseline_errors", "n_baseline_error_free",
                                         "n_new_errors", "n_removed_errors", "pair_coverage", "error_pair_coverage", "n_repetitions",
                                         "n_planned_cases", "n_paired_cases", "n_error_paired_cases", "mock"] + [
                                             metric + suffix for metric in RATE_DEFINITIONS
                                             for suffix in ("_pooled", "_scenario_balanced", "_eligible_cases")]


def _transition_counts(records: list[dict]) -> dict:
    valid = [r for r in records if r["correctness_pair"]]
    errors = [r for r in records if r["error_pair"]]
    result = {
        "n_planned_pairs": len(records), "n_pairs": len(valid), "n_error_pairs": len(errors),
        "n_baseline_correct": sum(r["baseline_fully_correct"] for r in valid),
        "n_baseline_incorrect": sum(not r["baseline_fully_correct"] for r in valid),
        "n_repairs": sum(r["correctness_transition"] == "repair" for r in valid),
        "n_regressions": sum(r["correctness_transition"] == "regression" for r in valid),
        "n_preserved_correct": sum(r["correctness_transition"] == "preserved_correct" for r in valid),
        "n_persistent_incorrect": sum(r["correctness_transition"] == "persistent_incorrect" for r in valid),
        "n_baseline_errors": sum(r["baseline_has_error"] for r in errors),
        "n_baseline_error_free": sum(not r["baseline_has_error"] for r in errors),
        "n_new_errors": sum(r["error_transition"] == "new_error" for r in errors),
        "n_removed_errors": sum(r["error_transition"] == "removed_error" for r in errors),
    }
    result["pair_coverage"] = len(valid) / len(records) if records else 0
    result["error_pair_coverage"] = len(errors) / len(records) if records else 0
    return result


def _transition_rates(questions: list[dict]) -> list[dict]:
    grouped = defaultdict(list)
    for row in questions:
        grouped[(row["optimizer"], row["target"], row["stage"], row["contrast"])].append(row)
    output = []
    for key, records in sorted(grouped.items(), key=lambda item: str(item[0])):
        metadata = dict(zip(("optimizer", "target", "stage", "contrast"), key))
        by_rep = defaultdict(list)
        for row in records:
            by_rep[row["repetition"]].append(row)
        for repetition, selected in [*sorted(by_rep.items(), key=lambda item: str(item[0])), ("all", records)]:
            counts = _transition_counts(selected)
            per_case_rep = defaultdict(list)
            for row in selected:
                per_case_rep[(row["case_id"], row["repetition"])].append(row)
            result = {**metadata, "repetition": repetition, **counts,
                      "n_repetitions": len({r["repetition"] for r in selected}),
                      "n_planned_cases": len({r["case_id"] for r in selected}),
                      "n_paired_cases": len({r["case_id"] for r in selected if r["correctness_pair"]}),
                      "n_error_paired_cases": len({r["case_id"] for r in selected if r["error_pair"]}),
                      "mock": any(r["mock"] for r in selected)}
            case_counts = {k: _transition_counts(v) for k, v in per_case_rep.items()}
            for metric, (numerator, denominator) in RATE_DEFINITIONS.items():
                result[metric + "_pooled"] = counts[numerator] / counts[denominator] if counts[denominator] else None
                by_case = defaultdict(list)
                for (case, _), c in case_counts.items():
                    if c[denominator]:
                        by_case[case].append(c[numerator] / c[denominator])
                result[metric + "_scenario_balanced"] = mean(mean(v) for v in by_case.values()) if by_case else None
                result[metric + "_eligible_cases"] = len(by_case)
            output.append(result)
    return output


def _negative_transfer(rows: list[dict], bootstrap: int) -> list[dict]:
    comparisons = {"S1-S0", "S2-S0", "S3-S0", "S4-S0", "S3-S1", "S4-S2",
                   "S5-S0", "S1-S5", "S2-S5", "S3-S5", "S4-S5"}
    output = []
    for row in _paired(rows, bootstrap):
        if row["contrast"] not in comparisons:
            continue
        value = row["mean_difference"]
        direction = -1 if row["metric"] == "error_rate" else 1
        benefit = direction * value if value is not None else None
        output.append({**row, "benefit_oriented_difference": benefit,
                       "negative_transfer": benefit < 0 if benefit is not None else None,
                       "fully_observed_comparison": row["n_pairs"] == row["n_planned_pairs"] and row["n_pairs"] > 0,
                       "flag_interpretation": "Descriptive deterioration on observed pairs; not a significance test."})
    return output


def _interaction(rows: list[dict], bootstrap: int) -> tuple[list[dict], list[dict]]:
    index, combinations = _final_index(rows)
    output, question_rows, combined = [], [], defaultdict(list)
    for optimizer, target, repetition, stage in combinations:
        arms = {condition: index.get((optimizer, target, repetition, stage, condition), {})
                for condition in ("S1", "S2", "S3", "S4")}
        qids = set().union(*(arm.keys() for arm in arms.values()))
        cases = {r["case_id"] for arm in arms.values() for r in arm.values()}
        for metric in METRICS:
            by_case = defaultdict(list)
            for qid in sorted(qids):
                observed = {c: arm.get(qid) for c, arm in arms.items()}
                values = {c: _value(row, metric) if row else None for c, row in observed.items()}
                valid = all(v is not None for v in values.values()) and \
                    len({r["case_id"] for r in observed.values() if r}) == 1
                case = next(r["case_id"] for r in observed.values() if r)
                difference = ((values["S4"] - values["S2"]) - (values["S3"] - values["S1"])) if valid else None
                if valid:
                    by_case[case].append(difference)
                question_rows.append({"optimizer": optimizer, "target": target, "repetition": repetition,
                                      "stage": stage, "question_id": qid, "case_id": case, "metric": metric,
                                      **values, "complete_quadruplet": bool(valid), "interaction": difference,
                                      "mock": any(r.get("mock") for r in observed.values() if r)})
            case_means = {c: mean(v) for c, v in by_case.items()}
            result = {"optimizer": optimizer, "target": target, "repetition": repetition,
                      "stage": stage, "metric": metric, "contrast": "(S4-S2)-(S3-S1)",
                      "n_planned_quadruplets": len(qids), "n_quadruplets": sum(len(v) for v in by_case.values()),
                      "n_planned_cases": len(cases), "n_paired_cases": len(by_case), "n_repetitions": 1,
                      "mean_interaction": mean(case_means.values()) if case_means else None,
                      "ci_low": None, "ci_high": None}
            result["quadruplet_coverage"] = result["n_quadruplets"] / len(qids) if qids else 0
            output.append(result)
            combined[(optimizer, target, stage, metric)].append((result, case_means, cases))
    for key, entries in sorted(combined.items(), key=lambda item: str(item[0])):
        by_case = defaultdict(list)
        for _, case_means, _ in entries:
            for case, value in case_means.items():
                by_case[case].append(value)
        values = [mean(v) for v in by_case.values()]
        low, high = _interval(values, bootstrap)
        result = {**dict(zip(("optimizer", "target", "stage", "metric"), key)),
                  "repetition": "all", "contrast": "(S4-S2)-(S3-S1)", "n_repetitions": len(entries),
                  "n_planned_quadruplets": sum(r[0]["n_planned_quadruplets"] for r in entries),
                  "n_quadruplets": sum(r[0]["n_quadruplets"] for r in entries),
                  "n_planned_cases": len(set().union(*(r[2] for r in entries))),
                  "n_paired_cases": len(by_case), "mean_interaction": mean(values) if values else None,
                  "ci_low": low, "ci_high": high}
        result["quadruplet_coverage"] = result["n_quadruplets"] / result["n_planned_quadruplets"] if result["n_planned_quadruplets"] else 0
        output.append(result)
    return output, question_rows


def _sessions(study: Path) -> list[dict]:
    return [_read(path) for path in sorted((study / "sessions").glob("*/state.json"))]


def _api_usage(study: Path, sessions: list[dict]) -> tuple[list[dict], int]:
    """Summarize unique HTTP attempts, retaining unanswered request records."""
    session_ids = {s["session_id"] for s in sessions}
    candidate_ids = {f"{s['session_id']}_{c['candidate_id']}": (s["session_id"], c["candidate_id"])
                     for s in sessions for c in s.get("candidates", [])}
    seed_sessions = {s["seed_artifact_id"]: s["session_id"] for s in sessions}
    attempts, duplicate_outcomes = {}, 0
    for event in read_logs(study / "logs/api.jsonl.gz"):
        if event.get("event") not in {"request", "response", "error"}:
            continue
        key = (event.get("call_id"), event.get("attempt"))
        if None in key:
            continue  # Non-attempt administrative records cannot enter accounting.
        previous = attempts.get(key, {})
        metadata = {**previous.get("metadata", {}), **(event.get("metadata") or {})}
        if event["event"] != "request" and previous.get("outcome") in {"response", "error"}:
            duplicate_outcomes += 1
        if event["event"] == "request" and previous.get("outcome") in {"response", "error"}:
            continue
        usage = event.get("usage") or {}
        input_details = usage.get("input_tokens_details", usage.get("prompt_tokens_details", {})) or {}
        output_details = usage.get("output_tokens_details", usage.get("completion_tokens_details", {})) or {}
        aid = metadata.get("artifact_id")
        session, candidate = candidate_ids.get(aid, (aid if aid in session_ids else seed_sessions.get(aid), metadata.get("candidate_id")))
        purpose = event.get("purpose", previous.get("purpose"))
        phase = metadata.get("phase") or {"seed": "construction", "seed_repair": "construction",
                                           "optimizer": "optimization"}.get(purpose)
        cost = _finite(event.get("cost_usd"))
        source = event.get("cost_source") if cost is not None else "unavailable"
        if source not in {"reported", "estimated"}:
            cost, source = None, "unavailable"
        attempts[key] = {
            "call_id": key[0], "attempt": key[1], "outcome": event["event"] if event["event"] != "request" else "no_logged_outcome",
            "purpose": purpose, "model_id": event.get("model_id", previous.get("model_id")),
            "artifact_id": aid, "session_id": session, "candidate_id": candidate,
            "phase": phase, "turn": metadata.get("turn"), "question_id": metadata.get("question_id"),
            "time_utc": event.get("time_utc"), "cost_usd": cost, "cost_source": source,
            "input_tokens": _finite(usage.get("input_tokens", usage.get("prompt_tokens"))),
            "output_tokens_including_reasoning": _finite(usage.get("output_tokens", usage.get("completion_tokens"))),
            "cached_input_tokens": _finite(input_details.get("cached_tokens")),
            "reasoning_tokens_subset": _finite(output_details.get("reasoning_tokens")),
            "request_latency_seconds": _finite(event.get("latency_seconds")),
            "metadata": metadata,
        }
    return [{k: v for k, v in record.items() if k != "metadata"} for record in attempts.values()], duplicate_outcomes


def _usage_totals(events: Iterable[dict]) -> dict:
    events = list(events)
    result = {"http_attempts": len(events),
              "reported_cost_usd": sum(e["cost_usd"] for e in events if e["cost_source"] == "reported"),
              "estimated_cost_usd": sum(e["cost_usd"] for e in events if e["cost_source"] == "estimated"),
              "unknown_cost_attempts": sum(e["cost_usd"] is None for e in events),
              "requests_without_outcome": sum(e["outcome"] == "no_logged_outcome" for e in events)}
    result["known_cost_usd"] = result["reported_cost_usd"] + result["estimated_cost_usd"]
    for field in ("input_tokens", "output_tokens_including_reasoning", "request_latency_seconds"):
        values = [e[field] for e in events if e[field] is not None]
        result[field + "_known_sum"] = sum(values)
        result[field + "_unknown_attempts"] = len(events) - len(values)
    return result


def _utility(rows: list[dict]) -> tuple[float | None, dict]:
    if not rows:
        return None, {}
    by_stage_case = defaultdict(list)
    for row in rows:
        if row["planned"] and row["stage"] in STAGES:
            value = _value(row, "criterion_score")
            by_stage_case[(row["stage"], row["case_id"])].append(0 if value is None else value)
    stages = {s: [mean(v) for (stage, _), v in by_stage_case.items() if stage == s] for s in STAGES}
    utilities = {s: mean(v) if v else 0 for s, v in stages.items()}
    return mean(utilities.values()), utilities


def _trajectories(study: Path, rows: list[dict], sessions: list[dict], usage: list[dict]) -> list[dict]:
    _, aggregates = _aggregates(rows)
    score_index = {(r["phase"], r["artifact_id"], r["target"], r["stage"]): r for r in aggregates}
    grouped = defaultdict(list)
    for row in rows:
        grouped[(row["phase"], row["artifact_id"], row["target"])].append(row)
    output = []
    for state in sessions:
        sid = state["session_id"]
        directory = study / "sessions" / sid
        transcript_path = directory / "transcript.jsonl"
        transcript = [json.loads(line) for line in transcript_path.read_text(encoding="utf-8").splitlines() if line.strip()] if transcript_path.exists() else []
        turns = {}
        for event in transcript:
            if (event.get("action") or {}).get("action") == "evaluate" and isinstance(event.get("result"), dict) \
                    and event["result"].get("candidate_id"):
                # Re-reading the same revision's cached result is not a new
                # evaluation and must not move its original cost/time boundary.
                turns.setdefault(event["result"]["candidate_id"], event["turn"])
        if state.get("pending") and state.get("candidates"):
            try:
                action = json.loads(state["pending"]["response"])
                if action.get("action") == "evaluate":
                    turns.setdefault(state["candidates"][-1]["candidate_id"], state["turn"])
            except (KeyError, ValueError, TypeError):
                pass
        selection_path = study / "selections" / f"{sid}.json"
        selection = _read(selection_path) if selection_path.exists() else {}
        winner = selection.get("chosen_candidate_id")
        target = selection.get("target")
        if target is None:
            target = next((r["target"] for r in rows if r["artifact_id"].startswith(sid + "_") and r["phase"] == "train"), None)
        seed_events = [e for e in usage if e["artifact_id"] == state.get("seed_artifact_id") and e["phase"] == "construction"]
        optimizer_events = [e for e in usage if e["artifact_id"] == sid and e["phase"] == "optimization"]
        best, previous_turn = None, 0
        seen_candidates = set()
        for ordinal, entry in enumerate(state.get("candidates", []), 1):
            cid = entry["candidate_id"]
            seen_candidates.add(cid)
            aid = f"{sid}_{cid}"
            skill_path = directory / "candidates" / cid / "skill.md"
            skill = skill_path.read_text(encoding="utf-8") if skill_path.exists() else ""
            turn = 0 if ordinal == 1 else entry.get("evaluate_turn", turns.get(cid))
            train_rows = grouped.get(("train", aid, target), [])
            train_utility, _ = _utility(train_rows)
            if entry.get("status") == "complete" and train_utility is not None:
                candidate_key = (-train_utility, len(skill.split()), cid)
                if best is None or candidate_key < best[0]:
                    best = (candidate_key, cid)
            for phase in ("train", "validation"):
                phase_rows = grouped.get((phase, aid, target), [])
                utility, utilities = _utility(phase_rows)
                phase_events = [e for e in usage if e["artifact_id"] == aid and e["phase"] == phase]
                cumulative = [e for e in usage if e["session_id"] == sid and e["phase"] == phase and e["candidate_id"] in seen_candidates]
                if phase == "train":
                    phase_events += seed_events if ordinal == 1 else []
                    cumulative += seed_events
                    if turn is not None:
                        if previous_turn is not None:
                            phase_events += [e for e in optimizer_events if isinstance(e["turn"], int) and previous_turn < e["turn"] <= turn]
                        cumulative += [e for e in optimizer_events if isinstance(e["turn"], int) and e["turn"] <= turn]
                metadata = {
                    "session_id": sid, "condition": state["condition"], "optimizer": state["optimizer"],
                    "repetition": state["repetition"], "target": target, "candidate_id": cid,
                    "candidate_number_including_seed": ordinal, "revision": entry.get("revision"),
                    "evaluate_turn": turn, "phase": phase, "training_candidate_status": entry.get("status"),
                    "phase_started": bool(phase_rows), "skill_words": len(skill.split()) if skill_path.exists() else None,
                    "skill_file": str(skill_path.relative_to(study)) if skill_path.exists() else None,
                    "training_best_candidate_so_far": best[1] if best else None,
                    "training_best_skill_file": str((directory / "candidates" / best[1] / "skill.md").relative_to(study)) if best else None,
                    "final_selected_candidate_id": winner, "is_final_selected": cid == winner,
                    "selection_utility_all_stages": utility,
                    "optimizer_cost_attribution_complete": not optimizer_events or
                        (turn is not None and previous_turn is not None and all(isinstance(e["turn"], int) for e in optimizer_events)),
                    "cumulative_optimizer_cost_attribution_complete": not optimizer_events or
                        (turn is not None and all(isinstance(e["turn"], int) for e in optimizer_events)),
                    "mock": bool(state.get("mock")),
                    **{"candidate_" + k: v for k, v in _usage_totals(phase_events).items()},
                    **{"cumulative_" + k: v for k, v in _usage_totals(cumulative).items()},
                }
                for stage in STAGES:
                    scores = score_index.get((phase, aid, target, stage), {})
                    output.append({**metadata, "stage": stage,
                                   **{k: scores.get(k) for k in ("criterion_score", "fully_correct_rate", "source_fidelity_rate", "error_rate",
                                                               "n_planned", "n_scored", "score_coverage", "n_planned_cases", "n_scored_cases")},
                                   "stage_selection_utility": utilities.get(stage)})
            previous_turn = turn
    return output


def _trajectory_plots(rows: list[dict], output: Path, mock: bool) -> list[str]:
    usable = [r for r in rows if r["criterion_score"] is not None]
    if not usable:
        return []
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.lines import Line2D
    except ImportError:
        return []
    optimizers = sorted({r["optimizer"] for r in usable})
    fig, axes = plt.subplots(len(optimizers), 3, figsize=(12, 3.2 * len(optimizers)), squeeze=False, sharey=True)
    colors = {"S3": "#2474ab", "S4": "#d55832"}
    for i, optimizer in enumerate(optimizers):
        for j, stage in enumerate(STAGES):
            axis = axes[i][j]
            groups = defaultdict(list)
            for row in usable:
                if row["optimizer"] == optimizer and row["stage"] == stage:
                    groups[(row["session_id"], row["phase"])].append(row)
            for (_, phase), series in groups.items():
                series.sort(key=lambda r: r["candidate_number_including_seed"])
                axis.plot([r["candidate_number_including_seed"] for r in series],
                          [r["criterion_score"] * 100 for r in series],
                          color=colors.get(series[0]["condition"], "0.4"),
                          linestyle="-" if phase == "train" else "--", marker="o", markersize=3, alpha=.65)
                chosen = [r for r in series if r["is_final_selected"] and phase == "validation"]
                axis.scatter([r["candidate_number_including_seed"] for r in chosen],
                             [r["criterion_score"] * 100 for r in chosen], marker="D", s=35,
                             facecolors="none", edgecolors=colors.get(series[0]["condition"], "0.4"))
            axis.set_title(f"{optimizer} · {stage}", fontsize=10)
            axis.set_ylim(0, 105)
            axis.set_xlabel("Evaluated candidate (1 = initial skill)")
            if j == 0:
                axis.set_ylabel("Criterion fulfilment (%)")
            axis.grid(alpha=.2)
    handles = [Line2D([0], [0], color=colors[c], linestyle="-" if p == "train" else "--", label=f"{c}: {p}")
               for c in ("S3", "S4") for p in ("train", "validation")]
    fig.legend(handles=handles, loc="lower center", ncol=4, fontsize=9)
    title = "MOCK / NOT EMPIRICAL RESULTS" if mock else "Optimization trajectories: A, B and F separately"
    fig.suptitle(title + "\nValidation was evaluated after optimization; diamonds identify final selection.",
                 fontsize=11, color="firebrick" if mock else "black")
    fig.tight_layout(rect=(0, .07, 1, .92))
    paths = []
    for extension in ("png", "pdf"):
        path = output / f"optimization_trajectories.{extension}"
        fig.savefig(path, dpi=200)
        paths.append(str(path))
    plt.close(fig)
    return paths


def analyze(study_dir: str | Path, output_dir: str | Path | None = None, bootstrap: int = 2000) -> dict:
    """Export the added analyses without model calls or experimental mutations."""
    if bootstrap < 0:
        raise ValueError("bootstrap must be nonnegative")
    study = Path(study_dir)
    output = Path(output_dir) if output_dir else study / "reports"
    output.mkdir(parents=True, exist_ok=True)
    rows, cells, warnings = _load(study)
    sessions = _sessions(study)
    usage, duplicate_outcomes = _api_usage(study, sessions)
    trajectories = _trajectories(study, rows, sessions, usage)
    repairs = _repair_questions(rows)
    repair_rates = _transition_rates(repairs)
    negative = _negative_transfer(rows, bootstrap)
    interaction, interaction_questions = _interaction(rows, bootstrap)
    mock = any(r.get("mock") for r in rows) or any(s.get("mock") for s in sessions)
    if (study / "config.yaml").exists():
        import yaml
        mock = mock or bool((yaml.safe_load((study / "config.yaml").read_text(encoding="utf-8")) or {}).get("mock"))
    paths = {}
    tables = {"optimization_trajectories": trajectories, "api_usage": usage,
              "repair_regression_questions": repairs, "repair_regression_rates": repair_rates,
              "negative_transfer": negative, "doctrine_optimization_interaction": interaction,
              "interaction_questions": interaction_questions}
    for name, records in tables.items():
        path = output / f"{name}.csv"
        for record in records:
            record["mock"] = bool(mock or record.get("mock"))
        columns = list(dict.fromkeys([*CSV_COLUMNS[name], *(key for row in records for key in row)]))
        with path.open("w", newline="", encoding="utf-8-sig") as stream:
            writer = csv.DictWriter(stream, fieldnames=columns)
            writer.writeheader()
            writer.writerows(records)
        paths[name] = str(path)
    plots = _trajectory_plots(trajectories, output, mock)
    accounting = _usage_totals(usage)
    journal_available = (study / "logs/api.jsonl.gz").is_file()
    journal_calls = {event["call_id"] for event in usage}
    missing_generations = {row["generation_call_id"] for row in rows
                           if row.get("generation_call_id") and row["generation_call_id"] not in journal_calls}
    accounting.update(api_journal_available=journal_available,
                      generation_calls_missing_from_journal=len(missing_generations),
                      accounting_complete_for_logged_attempts=bool(journal_available and
                          not accounting["unknown_cost_attempts"] and not accounting["requests_without_outcome"] and not missing_generations))
    text = ["# MARTIAL additional analyses", "",
            "**MOCK / NOT EMPIRICAL RESULTS. These records exercise software paths only.**" if mock else
            "These offline analyses use saved observations. They do not modify skills, select new checkpoints, or issue API requests.", "",
            "## Optimization trajectories and resource use", "",
            "Every evaluated or pending candidate appears separately for training and validation and for A, B and F. "
            "The initial skill is candidate 1. Training-best-so-far is a retrospective diagnostic using the declared utility "
            "and tie-break rule; it is not an extra online acceptance gate. Final selection is determined only by the original "
            "post-optimization validation phase. Validation values plotted in candidate order were not feedback during optimization.", "",
            "Trajectory score columns are observed scenario-balanced scores with coverage. The separate selection-utility columns "
            "retain the original missing-as-zero convention only for optimization/selection; they are not accuracy estimates. "
            "An unstarted phase has no observed score. Skill files and both diagnostic/final candidate identities are linked.", "",
            "API usage is deduplicated by call ID and HTTP attempt. Request records without an outcome remain unknown. "
            "Provider-reported and rate-estimated costs are separate; known cost sums are not complete invoices when unknown "
            "attempts exist. Output tokens already include reasoning; a reported reasoning subset is never added a second time. "
            "Request-latency sums measure accumulated HTTP service time, not elapsed wall-clock duration under concurrency.", "",
            "An absent API journal is explicitly flagged: a zero sum then means no cost records were available, not that real "
            "inference was free. The completeness flag concerns logged attempts and available generation references; it is "
            "not provider-invoice reconciliation or proof that an externally edited journal contains every call.", "",
            "Training cumulative usage includes the matching construction and any validity-repair calls, prior/current training candidate calls, "
            "and optimizer actions through that candidate's evaluation turn. Validation usage is reported separately. "
            "Missing action-turn metadata is flagged instead of guessed. Shared seed construction is attributed to its matched "
            "session, while api_usage.csv contains the actual unique billed attempts. Usage fields repeat across the three "
            "stage rows of each candidate: do not sum them across A/B/F. Calls after the last candidate remain in api_usage.csv.", "",
            "| Recorded accounting quantity | Value |", "|---|---:|",
            *[f"| {k} | {v} |" for k, v in accounting.items()], "",
            f"Duplicate outcome records ignored for billing totals: {duplicate_outcomes}.", "",
            "## Repairs, regressions and material errors", "",
            "A repair changes a jointly scorable answer from incomplete or erroneous to complete-answer success; a regression is the reverse. "
            "Conditional repair rate divides repairs by paired baseline-incorrect answers. Conditional regression rate divides "
            "regressions by paired baseline-correct answers. Unconditional fractions divide by all valid correctness pairs. "
            "Zero eligible denominators produce an empty rate, not zero. The question table retains every planned pair, including "
            "missing comparisons and reused source records.", "",
            "Material-error transitions are evaluated independently using has_error: new errors change error-free to error-present; "
            "removed errors change error-present to error-free. Their conditional denominators are baseline error-free and "
            "baseline error-present answers respectively. These are judge-assessed benchmark errors, not measured operational harm.", "",
            "Pooled counts and pooled rates are explicitly named. Scenario-balanced rates first compute rates within each "
            "scenario/repetition, average available repetitions within each scenario, then equally weight eligible scenarios. "
            "Conditional rates can have different eligible scenarios; their counts are included. Repeated question positions "
            "do not become independent scenario observations.", "",
            "## Negative transfer", "",
            "Negative transfer flags an observed matched decline relative to S0, S5 or the paired starting skill. A lower criterion "
            "fulfilment, complete-answer success or source-fidelity score is worse; a higher material-error rate is worse. Flags are descriptive, not significance "
            "tests. Missing comparisons remain unavailable. All repetition-specific and fixed-repetition aggregate comparisons "
            "retain their denominators and scenario-bootstrap intervals.", "",
            "## Doctrine–optimization interaction", "",
            "The interaction is (S4 − S2) − (S3 − S1). It is computed first on complete S1/S2/S3/S4 question quadruplets, "
            "then within scenarios and equally across scenarios. It is not obtained by subtracting means with different missing "
            "observations. Positive interaction favors doctrine for criterion fulfilment, complete-answer success and source fidelity; negative "
            "interaction favors doctrine for error rate. interaction_questions.csv retains the four inputs and each difference.", "",
            f"Aggregate intervals use {bootstrap} scenario bootstrap resamples after averaging the fixed repetitions within "
            "each scenario. They are descriptive and conditional on the chosen split, models, repetitions and observed quadruplets. "
            "Four test scenarios limit external inference. There is no multiplicity-adjusted significance claim.", "",
            "## Files", "", *[f"- [{name}.csv]({name}.csv)" for name in paths], "",
            "All score differences use a 0–1 scale (interaction range can be −2 to +2); multiply by 100 for percentage points. "
            "Blank numerical values denote unavailable evidence."]
    if plots:
        text += ["", "![Optimization trajectories](optimization_trajectories.png)"]
    if warnings:
        text += ["", "## Input notes", "", *[f"- {w}" for w in warnings]]
    path = output / "analysis.md"
    path.write_text("\n".join(text) + "\n", encoding="utf-8")
    paths["analysis"] = str(path)
    return {"paths": paths, "plots": plots, "mock": bool(mock),
            "counts": {"sessions": len(sessions), "trajectory_rows": len(trajectories),
                       "repair_question_rows": len(repairs), "interaction_question_rows": len(interaction_questions),
                       "unique_http_attempts": len(usage), "duplicate_outcomes": duplicate_outcomes,
                       "warnings": len(warnings)}, "accounting": accounting}
