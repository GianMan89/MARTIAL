"""Scenario-balanced reports with explicit denominators and paired comparisons.

Only final-test records enter paired effects. A/B/F always remain separate.
Bootstrap intervals resample test scenarios after averaging the fixed repetition
set; they do not treat questions, target models, or optimizer runs as independent
scenario replications. Missing outputs are never converted to answer errors.
"""
from __future__ import annotations

import csv
import json
import math
import random
from collections import defaultdict
from pathlib import Path
from statistics import mean, stdev
from typing import Any

STAGES = ("A", "B", "F")
METRICS = {"criterion_score": "criterion_score",
           "fully_correct_rate": "fully_correct",
           "source_fidelity_rate": "source_fidelity_error", "error_rate": "has_error"}
SHARED_CONDITIONS = {"S0", "S5"}
CELL_KEYS = ("phase", "artifact_id", "condition", "optimizer", "target", "repetition", "candidate_id")
CONTRASTS = (("S1", "S0"), ("S2", "S0"), ("S3", "S0"), ("S4", "S0"),
             ("S2", "S1"), ("S3", "S1"), ("S4", "S2"), ("S4", "S3"),
             ("S5", "S0"), ("S1", "S5"), ("S2", "S5"), ("S3", "S5"), ("S4", "S5"))


def _read(path: Path) -> dict:
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def _value(row: dict, metric: str) -> float | None:
    value = row.get(METRICS[metric])
    if not row["scoreable"] or value is None:
        return None
    return 1.0 - float(value) if metric == "source_fidelity_rate" else float(value)


def _load(study: Path) -> tuple[list[dict], list[dict], list[str]]:
    artifacts = {p.parent.name: _read(p) for p in (study / "artifacts").glob("*/artifact.json")}
    rows, cells, warnings = [], [], []
    manifests = {p: _read(p) for p in (study / "evaluations").glob("*/*/*/cell.json")}
    plan_path = study / "test_plan.json"
    if plan_path.exists():
        plan = _read(plan_path)
        for cell in plan.get("cells", []):
            path = study / "evaluations/test" / cell["artifact_id"] / cell["target"] / "cell.json"
            manifests.setdefault(path, {**cell, "phase": "test", "mock": bool(plan.get("mock")),
                                        "questions": cell.get("questions", plan.get("questions", []))})
    for path, cell in sorted(manifests.items()):
        phase, artifact, target = path.parent.relative_to(study / "evaluations").parts
        metadata = {**artifacts.get(artifact, {}), "phase": phase,
                    "artifact_id": artifact, "target": target, **cell, "cell_started": path.exists()}
        cells.append(metadata)
        answers = {p.stem: (p, _read(p)) for p in (path.parent / "answers").glob("*.json")}
        planned = {}
        for item in cell.get("questions", []):
            question = item if isinstance(item, dict) else {"question_id": item}
            planned[question["question_id"]] = question
        if not planned:
            warnings.append(f"No planned questions in {path.relative_to(study)}")
        for qid in sorted(planned.keys() | answers.keys()):
            answer_path, record = answers.get(qid, (None, {}))
            row = {**{key: metadata.get(key) for key in CELL_KEYS},
                   **{key: record[key] for key in CELL_KEYS if key in record},
                   "question_id": qid, "case_id": record.get("case_id"),
                   "stage": record.get("stage"), **planned.get(qid, {}),
                   "planned": qid in planned, "answer_present": bool(answer_path),
                   "generation_status": record.get("generation_status", "missing"),
                   "judge_status": record.get("judge_status", "missing"),
                   "answer_file": str(answer_path.relative_to(study)) if answer_path else "",
                   "generation_call_id": (record.get("generation") or {}).get("call_id", ""),
                   "reused_from": record.get("reused_from", ""),
                   "mock": bool(metadata.get("mock") or record.get("mock"))}
            score = record.get("score") or {}
            value = score.get("criterion_score")
            row["scoreable"] = bool(score.get("scoreable") and
                                    row["generation_status"] == "succeeded" and
                                    row["judge_status"] == "succeeded" and
                                    isinstance(value, (int, float)) and
                                    math.isfinite(value) and 0 <= value <= 1)
            row["criterion_score"] = float(value) if row["scoreable"] else None
            for key in ("fully_correct", "has_error", "source_fidelity_error"):
                row[key] = score.get(key) if row["scoreable"] and type(score.get(key)) is bool else None
            if row["stage"] not in STAGES:
                warnings.append(f"Unknown stage for {artifact}/{target}/{qid}; retained in question_scores.csv")
            if not row["planned"]:
                warnings.append(f"Unplanned answer {row['answer_file']}; excluded from summaries")
            rows.append(row)
    return rows, cells, warnings


def _summary(rows: list[dict]) -> dict:
    out = {"n_planned": len(rows),
           "n_present": sum(x["answer_present"] for x in rows),
           "n_generated": sum(x["generation_status"] == "succeeded" for x in rows),
           "n_scored": sum(x["scoreable"] for x in rows)}
    out["score_coverage"] = out["n_scored"] / out["n_planned"] if rows else 0
    for metric in METRICS:
        values = [_value(x, metric) for x in rows]
        observed = [x for x in values if x is not None]
        out[metric] = mean(observed) if observed else None
        out[metric + "_n"] = len(observed)
    return out


def _aggregates(rows: list[dict]) -> tuple[list[dict], list[dict]]:
    groups = defaultdict(list)
    for row in rows:
        if row["planned"] and row["stage"] in STAGES:
            groups[tuple(row.get(k) for k in (*CELL_KEYS, "stage", "case_id"))].append(row)
    scenarios, stage_groups = [], defaultdict(list)
    for key, records in groups.items():
        result = {**dict(zip((*CELL_KEYS, "stage", "case_id"), key)), **_summary(records)}
        scenarios.append(result)
        stage_groups[key[:-1]].append(result)
    stages = []
    for key, cases in stage_groups.items():
        result = dict(zip((*CELL_KEYS, "stage"), key))
        for field in ("n_planned", "n_present", "n_generated", "n_scored"):
            result[field] = sum(c[field] for c in cases)
        result["score_coverage"] = result["n_scored"] / result["n_planned"]
        result["n_planned_cases"] = len(cases)
        result["n_scored_cases"] = sum(c["n_scored"] > 0 for c in cases)
        for metric in METRICS:
            values = [c[metric] for c in cases if c[metric] is not None]
            result[metric] = mean(values) if values else None
            result[metric + "_n"] = sum(c[metric + "_n"] for c in cases)
            result[metric + "_cases"] = len(values)
        stages.append(result)
    return scenarios, stages


def _interval(values: list[float], bootstrap: int) -> tuple[float | None, float | None]:
    if len(values) < 2 or bootstrap < 1:
        return None, None
    rng = random.Random(2027)
    estimates = sorted(mean(rng.choices(values, k=len(values))) for _ in range(bootstrap))
    def quantile(q: float) -> float:
        position = (len(estimates) - 1) * q
        lo = int(position)
        return estimates[lo] + (estimates[min(lo + 1, len(estimates) - 1)] - estimates[lo]) * (position - lo)
    return quantile(.025), quantile(.975)


def _comparison_groups(rows: list[dict]):
    """Yield matched arms, counting shared S0/S5 comparisons only once."""
    index, combinations = {}, set()
    shared_groups, available = set(), set()
    for row in rows:
        if row["phase"] != "test" or not row["planned"] or row["stage"] not in STAGES:
            continue
        key = (row["optimizer"], row["target"], row["repetition"], row["stage"])
        index.setdefault((*key, row["condition"]), {})[row["question_id"]] = row
        available.add(row["condition"])
        shared_groups.add((None, row["target"], row["repetition"], row["stage"]))
        if row["condition"] not in SHARED_CONDITIONS:
            combinations.add(key)
    for left, right in CONTRASTS:
        if "S5" in (left, right) and "S5" not in available:
            continue  # Preserve the plan of older five-condition studies.
        groups = shared_groups if left in SHARED_CONDITIONS and right in SHARED_CONDITIONS else combinations
        for optimizer, target, repetition, stage in sorted(groups, key=str):
            lhs = index.get((None if left in SHARED_CONDITIONS else optimizer, target, repetition, stage, left), {})
            rhs = index.get((None if right in SHARED_CONDITIONS else optimizer, target, repetition, stage, right), {})
            if lhs or rhs:
                yield optimizer, target, repetition, stage, left, right, lhs, rhs


def _paired(rows: list[dict], bootstrap: int) -> list[dict]:
    results, combined = [], defaultdict(list)
    for optimizer, target, repetition, stage, left, right, lhs, rhs in _comparison_groups(rows):
        qids = lhs.keys() | rhs.keys()
        planned_cases = {r["case_id"] for r in (*lhs.values(), *rhs.values())}
        for metric in METRICS:
            by_case = defaultdict(list)
            for qid in qids:
                a, b = lhs.get(qid), rhs.get(qid)
                if a and b and a["case_id"] == b["case_id"] and _value(a, metric) is not None and _value(b, metric) is not None:
                    by_case[a["case_id"]].append(_value(a, metric) - _value(b, metric))
            case_means = {case: mean(values) for case, values in by_case.items()}
            result = {"phase": "test", "optimizer": optimizer, "target": target,
                      "repetition": repetition, "stage": stage, "contrast": f"{left}-{right}",
                      "metric": metric, "n_planned_pairs": len(qids),
                      "n_pairs": sum(map(len, by_case.values())),
                      "n_planned_cases": len(planned_cases), "n_paired_cases": len(by_case),
                      "n_repetitions": 1, "mean_difference": mean(case_means.values()) if case_means else None,
                      "ci_low": None, "ci_high": None}
            result["pair_coverage"] = result["n_pairs"] / len(qids) if qids else 0
            results.append(result)
            combined[(optimizer, target, stage, f"{left}-{right}", metric)].append(
                (result, case_means, planned_cases))
    for key, repetitions in combined.items():
        by_case = defaultdict(list)
        for _, cases, _ in repetitions:
            for case, value in cases.items():
                by_case[case].append(value)
        values = [mean(x) for x in by_case.values()]
        low, high = _interval(values, bootstrap)
        result = {**dict(zip(("optimizer", "target", "stage", "contrast", "metric"), key)),
                  "phase": "test", "repetition": "all", "n_repetitions": len(repetitions),
                  "n_planned_pairs": sum(r[0]["n_planned_pairs"] for r in repetitions),
                  "n_pairs": sum(r[0]["n_pairs"] for r in repetitions),
                  "n_planned_cases": len(set().union(*(r[2] for r in repetitions))),
                  "n_paired_cases": len(by_case), "mean_difference": mean(values) if values else None,
                  "ci_low": low, "ci_high": high}
        result["pair_coverage"] = result["n_pairs"] / result["n_planned_pairs"] if result["n_planned_pairs"] else 0
        results.append(result)
    return results


def _csv(path: Path, rows: list[dict]) -> None:
    fields = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def _plots(stages: list[dict], output: Path, mock: bool) -> list[str]:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return []
    final = [r for r in stages if r["phase"] == "test" and r["criterion_score"] is not None]
    if not final:
        return []
    targets = sorted({r["target"] for r in final})
    optimizers = sorted({r["optimizer"] for r in final if r["optimizer"] is not None})
    fig, axes = plt.subplots(len(targets), 3, figsize=(12, 3.3 * len(targets)), squeeze=False, sharey=True)
    colors = plt.get_cmap("tab10").colors
    for i, target in enumerate(targets):
        for j, stage in enumerate(STAGES):
            ax = axes[i][j]
            conditions = [c for c in ("S0", "S1", "S2", "S3", "S4", "S5") if any(r["condition"] == c for r in stages)]
            for k, condition in enumerate(conditions):
                for n, optimizer in enumerate([None] if condition in SHARED_CONDITIONS else optimizers):
                    values = [r["criterion_score"] * 100 for r in final if
                              (r["target"], r["stage"], r["condition"], r["optimizer"]) ==
                              (target, stage, condition, optimizer)]
                    if not values:
                        continue
                    width = .75 / max(1, len(optimizers))
                    x = k if optimizer is None else k + (n - (len(optimizers) - 1) / 2) * width
                    ax.bar(x, mean(values), width=width, color="0.45" if optimizer is None else colors[n % 10],
                           yerr=stdev(values) if len(values) > 1 else 0, capsize=2,
                           label=("Shared baseline" if optimizer is None else optimizer) if i == j == 0 and k < 2 else None)
            ax.set_title(f"{target} · {stage}", fontsize=10)
            ax.set_xticks(range(len(conditions)), conditions)
            ax.set_ylim(0, 105)
            ax.grid(axis="y", alpha=.2)
            ax.set_axisbelow(True)
            if j == 0:
                ax.set_ylabel("Criterion fulfilment (%)")
    fig.suptitle("MOCK / NOT EMPIRICAL RESULTS" if mock else "Final test: A, B, and F separately", color="firebrick" if mock else "black")
    handles, labels = axes[0][0].get_legend_handles_labels()
    if handles:
        fig.legend(handles, labels, loc="lower center", ncol=min(4, len(handles)), fontsize=8)
    fig.tight_layout(rect=(0, .07, 1, .95))
    paths = []
    for extension in ("png", "pdf"):
        path = output / f"stage_performance.{extension}"
        fig.savefig(path, dpi=200)
        paths.append(str(path))
    plt.close(fig)
    return paths


def report(study_dir: str | Path, output_dir: str | Path | None = None, bootstrap: int = 2000) -> dict[str, Any]:
    """Write performance and added analyses; all operations are offline.

    Human-review exports are a separate explicit command, so rebuilding a
    numerical report can never overwrite an expert's rating sheet.
    """
    study = Path(study_dir)
    output = Path(output_dir) if output_dir else study / "reports"
    output.mkdir(parents=True, exist_ok=True)
    rows, cells, warnings = _load(study)
    mock = any(c.get("mock") for c in cells) or any(r["mock"] for r in rows)
    try:
        import yaml
        config = yaml.safe_load((study / "config.yaml").read_text(encoding="utf-8")) or {}
        mock = mock or bool(config.get("mock") or config.get("mode") == "mock")
    except (ImportError, FileNotFoundError):
        pass
    scenarios, stages = _aggregates(rows)
    paired = _paired(rows, bootstrap)
    paths = {}
    for name, records in (("question_scores", rows), ("scenario_scores", scenarios),
                          ("stage_scores", stages), ("paired_effects", paired)):
        path = output / f"{name}.csv"
        _csv(path, records)
        paths[name] = str(path)
    final = [r for r in rows if r["phase"] == "test" and r["planned"]]
    final_cells = [c for c in cells if c["phase"] == "test"]
    counts = {"logged_cells": sum(c["cell_started"] for c in cells), "test_cells": len(final_cells),
              "test_started_cells": sum(c["cell_started"] for c in final_cells),
              "test_unstarted_cells": sum(not c["cell_started"] for c in final_cells),
              "test_planned_answers": len(final), "test_scored_answers": sum(r["scoreable"] for r in final),
              "test_reused_answers": sum(bool(r["reused_from"]) for r in final),
              "test_unique_answer_records": len({r["generation_call_id"] or r["reused_from"] or r["answer_file"]
                                                  for r in final if r["answer_present"] and r["generation_status"] == "succeeded"}),
              "test_generation_failed": sum(r["generation_status"] == "failed" for r in final),
              "test_judge_failed": sum(r["judge_status"] == "failed" for r in final),
              "test_unscorable": sum(r["judge_status"] == "unscorable" for r in final),
              "warnings": len(warnings)}
    text = ["# MARTIAL experiment report", "",
            "**MOCK / NOT EMPIRICAL RESULTS. These records validate the pipeline only.**" if mock else
            "Results describe the logged experimental cells and their planned evaluation questions.", "",
            "## Coverage", "", "| Quantity | Count |", "|---|---:|",
            *[f"| {key.replace('_', ' ')} | {value} |" for key, value in counts.items()], "",
            "Missing generations, missing judgments, failed API calls, and unscorable judgments remain in the planned denominators. "
            "They are excluded from score means and are not assigned a zero score or counted as substantive answer errors. "
            "Each metric has its own observed count; incomplete comparisons are conditional on the observed paired subset. "
            "The saved test plan includes cells that have not started. Unique answer records deduplicate explicit reuse; "
            "this quantity is not an API-attempt count.", "",
            "## Scoring and comparisons", "",
            "A, B, and F are reported separately. Scenario scores average native question scores within each scenario and stage; "
            "stage scores give equal weight to the scenarios with an observed score. Planned and observed question and scenario "
            "counts accompany every stage estimate. Criterion fulfilment (criterion_score), complete-answer success "
            "(fully_correct_rate), and source fidelity (source_fidelity_rate) are the HEERBench outcomes. Source fidelity is "
            "the proportion of scorable answers with a recorded source-fidelity flag and no source-fidelity error. Its own "
            "observed count remains explicit for historical records lacking that flag. The additional error_rate covers "
            "all applicable negative criteria and is not the complement of source fidelity.", "",
            "Paired effects use the same optimizer, repetition, target model, question, and stage. S0 and S5 are shared "
            "baselines; S5-S0 is reported once per target/repetition/stage. Differences are computed on jointly scorable "
            "questions within a scenario, then averaged equally across scenarios. Positive differences favor the first "
            "condition for criterion fulfilment, complete-answer success and source fidelity; negative differences favor "
            "it for error rate. S5 provides the same fixed doctrine excerpt directly to the target without a skill.", "",
            "Rows with repetition=all first average the fixed repetitions within each scenario. Their 95% percentile intervals "
            f"use {bootstrap} bootstrap resamples of those scenarios. These descriptive intervals are conditional on the chosen "
            "split, models, optimizer runs, and observed pairs; four test scenarios provide limited evidence about other scenarios. "
            "Individual repetition rows are also provided. Questions and repeated runs are not treated as independent scenarios.", "",
            "## Files", "",
            *[f"- [{name}.csv]({name}.csv)" for name in paths], "",
            "The CSV files contain the complete numerical results. All score and effect values use a 0–1 scale; multiply differences "
            "by 100 for percentage points. Empty fields denote unavailable estimates, not zeros."]
    plots = _plots(stages, output, bool(mock))
    if plots:
        text.extend(["", "![A/B/F performance](stage_performance.png)", "",
                     "Bars show scenario-balanced final-test scores averaged across the available fixed repetitions. "
                     "Error bars show the standard deviation across repetitions, not confidence intervals. "
                     "Consult the CSV coverage columns before interpreting an incomplete cell."])
    if warnings:
        text.extend(["", "## Data availability notes", "", *[f"- {w}" for w in warnings]])
    # Imported here to share the table helpers without a module-import cycle.
    from .analysis import analyze
    from .skills import analyze_skills
    added_analysis = analyze(study, output_dir=output, bootstrap=bootstrap)
    skill_analysis = analyze_skills(study, output_dir=output)
    text.extend(["", "## Additional analyses", "",
                 "[Analysis methods and outputs](analysis.md) cover optimization trajectories, API resource use, "
                 "repairs, regressions, newly introduced errors, negative transfer and the doctrine–optimization interaction. "
                 "All stage-specific outcomes remain separate, and comparisons retain their observed denominators.", "",
                 "[Skill history and evolution](skill_analysis.md) links complete skill files, every saved revision, "
                 "the active skill after each agent action, descriptive training-best-so-far candidates, the final validation "
                 "choice, and exact text changes. Length and edit counts are not semantic-density or readability scores.", "",
                 "Use `python -m martial expert-review --study <study> --out <new-directory>` to produce complete "
                 "skill texts and blank anchored human-rating forms. This export is separate from report generation and "
                 "refuses to overwrite an existing review packet."])
    path = output / "report.md"
    path.write_text("\n".join(text) + "\n", encoding="utf-8")
    paths["report"] = str(path)
    return {"paths": paths, "plots": plots, "counts": counts, "mock": bool(mock),
            "analysis": added_analysis, "skills": skill_analysis}
