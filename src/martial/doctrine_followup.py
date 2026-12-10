"""Exploratory S6 experiment using frozen S2 seeds and the existing evaluator.

Run ``python -m martial.doctrine_followup --help``. Preparation, status, reports,
exports and the mock demo are offline. Only ``run`` without ``--dry-run`` makes
paid model calls. Original studies are read-only sources.
"""
from __future__ import annotations

import argparse
from contextlib import redirect_stdout
import csv
import hashlib
from itertools import product
import json
from pathlib import Path
import shutil
import sys
import tempfile

import yaml

from .data import Dataset, PROJECT_ROOT
from .experiment import Study, artifact_id, initialize
from .progress import message
from .util import now, read_json, write_json


OPTIMIZER = "deepseek_v4_flash"
OPTIMIZERS = (OPTIMIZER, "qwen35_9b", "gemma4_31b")
TARGETS = OPTIMIZERS
BASE_COMMIT = "8df10632963078657a3da2317cdbc7b7080b9776"
FOLLOWUP_VERSION = "1.1"
EXPECTED = {"max_skill_words": 1200, "skill_repair_attempts": 2,
            "max_train_evaluations": 10, "max_optimizer_turns": 60,
            "optimizer_max_output_tokens": 4096,
            "skill_repair_max_output_tokens": 8192, "judge_attempts": 3}
EXPECTED_SPLIT = {"train": {"C1", "C4", "C5", "C8"},
                  "validation": {"C3", "C6"}, "test": {"C2", "C7", "C9", "C10"}}


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _read_skill(path: Path) -> tuple[str, str]:
    # Git may check text files out with CRLF on Windows. The original runner
    # reads text with universal newlines and writes LF, which we preserve here.
    text = path.read_text(encoding="utf-8")
    if not text.strip():
        raise ValueError(f"Empty source skill: {path}")
    return text, hashlib.sha256(text.encode("utf-8")).hexdigest()


def _published_sources(root: Path, conditions: list[str], reps: int) -> list[dict]:
    manifest_path = root / "skills/manifest.csv"
    with manifest_path.open(encoding="utf-8-sig", newline="") as stream:
        rows = {row["artifact_id"]: row for row in csv.DictReader(stream)}
    result = []
    for condition, optimizer, repetition in product(conditions, OPTIMIZERS, range(1, reps + 1)):
        aid = artifact_id(condition, optimizer, repetition)
        if aid not in rows:
            raise ValueError(f"Published skill is missing from skills/manifest.csv: {aid}")
        row = rows[aid]
        path = (root / "skills" / row["file"]).resolve()
        if root / "skills" not in path.parents:
            raise ValueError("Published skill path is outside skills/")
        text, digest = _read_skill(path)
        if digest != row["sha256"]:
            raise ValueError(f"Published skill differs from its manifest: {aid}. Restore the original text.")
        result.append({"artifact_id": aid, "condition": condition,
                       "optimizer": optimizer, "repetition": repetition,
                       "text": text, "sha256": digest, "source_file": str(path),
                       "source_kind": "published_skill",
                       "source_candidate": row.get("selected_candidate") or None})
    return result


def _historical_sources(source: Path, reps: int) -> list[dict]:
    result = []
    for condition, optimizer, repetition in product(("S2", "S4"), OPTIMIZERS, range(1, reps + 1)):
        aid = artifact_id(condition, optimizer, repetition)
        directory = source / "artifacts" / aid
        meta = read_json(directory / "artifact.json")
        if (meta.get("condition"), meta.get("optimizer"), meta.get("repetition")) != (
                condition, optimizer, repetition):
            raise ValueError(f"Source artifact identity mismatch: {aid}")
        if meta.get("mock"):
            raise ValueError("Historical source artifacts must be real study artifacts")
        path = directory / "skill.md"
        text, digest = _read_skill(path)
        if condition == "S4":
            parent = artifact_id("S2", optimizer, repetition)
            session = source / "sessions" / aid
            state = read_json(session / "state.json")
            selection = read_json(source / "selections" / f"{aid}.json")
            chosen = selection.get("chosen_candidate_id")
            if (meta.get("parent_artifact_id") != parent or
                    state.get("seed_artifact_id") != parent or state.get("status") != "complete" or
                    not isinstance(chosen, str) or not chosen.startswith("c") or
                    not chosen[1:].isdigit() or meta.get("candidate_id") != chosen):
                raise ValueError(f"Historical S4 has inconsistent seed or selection provenance: {aid}")
            original_seed, _ = _read_skill(source / "artifacts" / parent / "skill.md")
            session_seed, _ = _read_skill(session / "revisions/r000.md")
            chosen_skill, _ = _read_skill(session / "candidates" / chosen / "skill.md")
            if original_seed != session_seed or chosen_skill != text:
                raise ValueError(f"Historical S4 does not match its original S2 seed or selected candidate: {aid}")
        # At least a recorded cell is required. Missing judgements remain
        # missing in the report rather than being silently resampled.
        for target in TARGETS:
            cell_path = source / "evaluations/test" / aid / target / "cell.json"
            if not cell_path.is_file():
                raise ValueError(f"Historical comparison cell missing: {cell_path}. "
                                 "Use the complete original study; this plan never re-tests S2 or S4.")
            cell = read_json(cell_path)
            if cell.get("mock") or any(cell.get(k) != v for k, v in {
                    "phase": "test", "artifact_id": aid, "target": target,
                    "condition": condition, "optimizer": optimizer,
                    "repetition": repetition}.items()):
                raise ValueError(f"Historical test cell identity mismatch: {cell_path}")
            if cell.get("candidate_id") != meta.get("candidate_id"):
                raise ValueError(f"Historical cell was evaluated with a different candidate: {cell_path}")
            if not any((cell_path.parent / "answers").glob("*.json")):
                raise ValueError(f"Historical cell has no saved answers: {cell_path}")
        result.append({"artifact_id": aid, "condition": condition,
                       "optimizer": optimizer, "repetition": repetition,
                       "text": text, "sha256": digest, "source_file": str(path),
                       "source_kind": "completed_study",
                       "source_candidate": meta.get("candidate_id")})
    return result


def prepare_followup(destination: str | Path, *, source_study: str | Path | None = None,
                     project_root: Path = PROJECT_ROOT, mock: bool = False) -> dict:
    """Create a new isolated study and import its exact original initial skills."""
    destination = Path(destination).resolve()
    source = Path(source_study).resolve() if source_study else None
    if destination.exists() and (not destination.is_dir() or any(destination.iterdir())):
        raise ValueError(f"Destination already contains a study. Resume it with run: {destination}")
    if source and (source == destination or source in destination.parents):
        raise ValueError("Create the follow-up outside the original study directory")
    if not mock and source is None:
        raise ValueError("Real S6 preparation requires --from-study with the completed original study. "
                         "Existing S2/S4 results are reused without new baseline evaluations.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{destination.name}.prepare-", dir=destination.parent))
    try:
        result = _prepare_followup_into(staging, source_study=source,
                                       project_root=project_root, mock=mock)
        if destination.exists():
            destination.rmdir()  # Fails safely if another process added files.
        staging.rename(destination)
        result["study"] = str(destination)
        return result
    finally:
        if staging.exists():
            shutil.rmtree(staging)


def _prepare_followup_into(destination: Path, *, source_study: Path | None,
                           project_root: Path, mock: bool) -> dict:
    destination, root = Path(destination).resolve(), Path(project_root).resolve()
    source = Path(source_study).resolve() if source_study else None
    if destination.exists() and any(destination.iterdir()):
        raise ValueError(f"Destination already contains a study. Resume it with run: {destination}")
    if source and (source == destination or source in destination.parents):
        raise ValueError("Create the follow-up outside the original study directory")
    if mock and source:
        raise ValueError("The mock demo uses published inputs, not a completed real study")
    config_path = source / "config.yaml" if source else root / "configs/study.yaml"
    config = yaml.safe_load(config_path.read_text(encoding="utf-8-sig"))
    if config.get("mock"):
        raise ValueError("Use a completed non-mock study as the historical source")
    if config.get("training_target") != OPTIMIZER or config.get("judge") != "gpt6_luna_judge":
        raise ValueError("This follow-up requires the original DeepSeek target and GPT-6 Luna judge")
    for name, value in EXPECTED.items():
        if config.get(name) != value:
            raise ValueError(f"Original setting {name} is {config.get(name)!r}, expected {value}. "
                             "Do not silently change the original experimental configuration.")
    if config.get("max_questions_per_case_stage") is not None:
        raise ValueError("The historical comparison requires the full main-study question partitions")
    if config.get("judge_attempt_scope") != "total":
        raise ValueError("The follow-up requires at most three saved judge attempts per answer")
    if (config.get("repetitions", 0) < 3 or
            not set(OPTIMIZERS).issubset(config.get("optimizers", [])) or
            not set(TARGETS).issubset(config.get("targets", []))):
        raise ValueError("The source must include all three original optimizer and target models and repetitions")

    reps = 1 if mock else 3
    refinements, tests = ["S6"], ["S6"]
    comparisons = {condition: "historical" if source else "unavailable" for condition in ("S2", "S4")}
    records = (_historical_sources(source, reps) if source else
               _published_sources(root, ["S2"], reps))
    if any(len(record["text"].split()) > config["max_skill_words"] for record in records):
        raise ValueError("An imported skill exceeds the original word limit")
    if source:
        source_manifest = read_json(source / "manifest.json")
        if source_manifest.get("mock"):
            raise ValueError("The historical comparison cannot use a mock run")
        inputs = source / "inputs"
        data_root, split_path = inputs / "data", source / "split.json"
        models_path, doctrine_path = source / "models.yaml", inputs / "doctrine/pages.json"
        prompt_root = inputs
    else:
        data_root = root / config["data_dir"]
        split_path, models_path = root / config["split_file"], root / config["models_file"]
        doctrine_path, prompt_root = root / config["doctrine_file"], root
    dataset, split = Dataset(data_root), read_json(split_path)
    if any(set(split.get(phase, [])) != cases for phase, cases in EXPECTED_SPLIT.items()):
        raise ValueError("The scenario assignment differs from the original MARTIAL main-study split")
    counts = {phase: len(dataset.select(split[phase])) for phase in ("train", "validation", "test")}
    if counts != {"train": 199, "validation": 99, "test": 190}:
        raise ValueError(f"Expected the original 199/99/190 partition, got {counts}")

    overrides = {"name": "ml4d_doctrine_required_followup", "optimizers": list(OPTIMIZERS),
                 "targets": list(TARGETS), "repetitions": reps,
                 "refinement_conditions": refinements, "test_conditions": tests,
                 "test_enabled": True, "pilot_check_enabled": False,
                 "data_dir": str(data_root.resolve()), "split_file": str(split_path.resolve()),
                 "models_file": str(models_path.resolve()), "doctrine_file": str(doctrine_path.resolve()),
                 "mock": mock}
    if mock:
        overrides.update(max_train_evaluations=2, max_optimizer_turns=16,
                         max_questions_per_case_stage=1, concurrency=2, bootstrap=0)
    initialize(destination, config_path, project_root=prompt_root, overrides=overrides)
    shutil.copyfile(root / "prompts/optimizer_doctrine_required.txt",
                    destination / "inputs/prompts/optimizer_doctrine_required.txt")
    manifest = read_json(destination / "manifest.json")
    manifest.update(key_root=str(root), followup_version=FOLLOWUP_VERSION,
                    base_repository_commit=BASE_COMMIT,
                    input_policy="Frozen input copies and hashes, with exact imported initial skill text.")
    write_json(destination / "manifest.json", manifest)

    study = Study(destination)
    try:
        for record in records:
            if record["condition"] != "S2":
                continue
            study._save_artifact(record["artifact_id"], record["condition"], record["optimizer"],
                                 record["repetition"], record["text"],
                                 source="imported_initial",
                                 doctrine=True, source_sha256=record["sha256"],
                                 source_file=record["source_file"],
                                 origin_condition=record["condition"],
                                 eligible_for_refinement=True,
                                 original_candidate_id=record["source_candidate"])
        cells = [{"artifact_id": artifact_id(c, optimizer, r), "condition": c,
                  "optimizer": optimizer, "repetition": r, "candidate_id": None,
                  "target": target, "phase": "test", "mock": mock}
                 for c in tests for optimizer in OPTIMIZERS
                 for r in range(1, reps + 1) for target in TARGETS]
        write_json(destination / "test_plan.json", {
            "cells": cells, "questions": [{"question_id": q["question_id"],
                "case_id": q["case_id"], "stage": q["abf_stage"]} for q in study.questions("test")],
            "mock": mock, "created_utc": now()})
    finally:
        study.close()

    tracked = [destination / name for name in ("config.yaml", "models.yaml", "split.json")]
    tracked += [p for p in (destination / "inputs").rglob("*") if p.is_file()]
    tracked += list((destination / "artifacts").glob("*/skill.md"))
    baseline_files = []
    if source:
        for condition, policy in comparisons.items():
            if policy != "historical":
                continue
            for optimizer, repetition in product(OPTIMIZERS, range(1, reps + 1)):
                aid = artifact_id(condition, optimizer, repetition)
                for target in TARGETS:
                    cell = source / "evaluations/test" / aid / target
                    baseline_files.append(cell / "cell.json")
                    baseline_files.extend(sorted((cell / "answers").glob("*.json")))
    followup = {"schema_version": 1, "followup_version": FOLLOWUP_VERSION,
        "created_utc": now(), "condition": "S6", "exploratory": True, "mock": mock,
        "optimizers": list(OPTIMIZERS), "repetitions": list(range(1, reps + 1)),
        "refinement_conditions": refinements, "test_conditions": tests,
        "comparison_policy": comparisons, "baseline_study": str(source) if source else None,
        "base_repository_commit": BASE_COMMIT,
        "sources": [{k: v for k, v in record.items() if k != "text"} for record in records],
        "input_hashes": {p.relative_to(destination).as_posix(): _hash(p) for p in tracked},
        "baseline_hashes": {p.relative_to(source).as_posix(): _hash(p) for p in baseline_files},
        "interpretation": "Mandatory retrieval and source-to-edit attribution do not measure doctrinal correctness. "
                          "This design was chosen after inspecting the existing test results."}
    write_json(destination / "followup.json", followup)
    return {"study": str(destination), "mock": mock, "offline": True,
            "comparison_policy": comparisons, "estimate": estimate_followup(destination),
            "message": "Original skills imported. No new skill construction or model calls occurred."}


def verify_followup(path: str | Path) -> dict:
    """Check the frozen inputs and initial skills before resuming paid execution."""
    path = Path(path).resolve()
    info = read_json(path / "followup.json")
    if info.get("schema_version") != 1 or info.get("condition") != "S6":
        raise ValueError("This is not a prepared S6 follow-up study")
    if info.get("followup_version") != FOLLOWUP_VERSION:
        raise ValueError(f"Prepared S6 follow-up version {info.get('followup_version')!r} cannot run "
                         f"the all-model v{FOLLOWUP_VERSION} plan. Prepare a new study with --from-study; "
                         "existing runs are not expanded or rewritten.")
    repetitions = [1] if info.get("mock") else [1, 2, 3]
    comparisons = {condition: "unavailable" if info.get("mock") else "historical"
                   for condition in ("S2", "S4")}
    if (info.get("optimizers") != list(OPTIMIZERS) or info.get("repetitions") != repetitions or
            info.get("refinement_conditions") != ["S6"] or info.get("test_conditions") != ["S6"] or
            info.get("comparison_policy") != comparisons or
            (not info.get("mock") and not info.get("baseline_study"))):
        raise ValueError(f"The prepared study does not match the all-model S6 v{FOLLOWUP_VERSION} plan. "
                         "Prepare a new study with --from-study; existing runs are not expanded or rewritten.")
    for relative, expected in info["input_hashes"].items():
        p = (path / relative.replace("\\", "/")).resolve()
        if path not in p.parents or not p.is_file() or _hash(p) != expected:
            raise ValueError(f"A frozen follow-up input changed or is unavailable: {relative}. "
                             "Restore it or prepare a new study, rather than resuming a changed protocol.")
    return info


def estimate_followup(path: str | Path) -> dict:
    study = Study(path)
    try:
        optimizers = len(study.config["optimizers"])
        sessions = optimizers * len(study.config["refinement_conditions"]) * study.config["repetitions"]
        candidates = sessions * study.config["max_train_evaluations"]
        counts = {phase: len(study.questions(phase)) for phase in ("train", "validation", "test")}
        cells = optimizers * len(study.config["test_conditions"]) * study.config["repetitions"] * len(study.config["targets"])
        train, validation, test = candidates * counts["train"], candidates * counts["validation"], cells * counts["test"]
        answers = train + validation + test
        return {"refinement_sessions": sessions, "max_candidates_including_initial_skills": candidates,
                "new_initial_construction_calls": 0, "max_training_answers": train,
                "max_validation_answers": validation, "test_configurations": cells,
                "planned_test_answer_records": test, "max_total_answer_records": answers,
                "s6_test_answer_records": optimizers * study.config["repetitions"] * len(study.config["targets"]) * counts["test"],
                "judge_calls_if_first_attempt_valid": answers,
                "max_judge_calls_including_saved_retries": answers * study.config["judge_attempts"],
                "max_optimizer_action_calls": sessions * study.config["max_optimizer_turns"],
                "questions_per_partition": counts, "mock": study.mock,
                "notes": ["Training and validation counts are ceilings. Early stopping and identical-skill reuse can reduce calls.",
                          "Every forced read and correction consumes an existing optimizer action.",
                          "HTTP retries are additional request attempts, not new task observations.",
                          "No cost estimate is inferred from historical study expenditure."]}
    finally:
        study.close()


def run_followup(path: str | Path, *, phase: str = "all", dry_run: bool = False,
                 concurrency: int | None = None, retry_failed: bool = False,
                 key_root: str | Path | None = None) -> dict:
    info = verify_followup(path)
    study = Study(path, concurrency=concurrency, retry_failed=retry_failed, key_root=key_root)
    try:
        preflight = study.preflight()
        estimate = estimate_followup(path)
        missing = [p["alias"] for p in preflight["profiles"] if not p["key_available"]]
        if dry_run:
            return {"dry_run": True, "mock": study.mock, "ready_for_inference": study.mock or not missing,
                    "preflight": preflight, "estimate": estimate,
                    "message": "No model calls made. Credential presence does not test provider access."}
        if missing and not study.mock:
            raise ValueError("Missing configured API credentials for " + ", ".join(missing))
        operations = {"optimize": study.optimize, "select": study.select, "evaluate": study.evaluate}
        phases = list(operations) if phase == "all" else [phase]
        completed = []
        for name in phases:
            message(f"S6 follow-up | {'MOCK' if study.mock else 'paid API execution'} | {name}")
            operations[name]()
            completed.append(name)
        from .followup_reporting import generate_followup_report
        report = generate_followup_report(study.path, baseline_study=info.get("baseline_study"),
                                          bootstrap=study.config["bootstrap"])
        return {"study": str(study.path), "completed_phases": completed,
                "mock": study.mock, "status": study.status(), "report": report}
    finally:
        study.close()


def parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(description="Exploratory S6 mandatory-doctrine follow-up for MARTIAL.")
    commands = cli.add_subparsers(dest="command", required=True)
    prepare = commands.add_parser("prepare", help="Freeze inputs and import original seeds, offline")
    prepare.add_argument("--study", required=True, type=Path)
    prepare.add_argument("--from-study", required=True, type=Path,
                         help="Completed original run. Reuses all nine S2 seeds and historical S2/S4 comparisons.")
    demo = commands.add_parser("demo", help="Small offline workflow test. No API calls or empirical results.")
    demo.add_argument("--study", type=Path, default=Path("runs/doctrine_followup_demo"))
    run = commands.add_parser("run", help="Run or resume paid refinement, deferred selection and test evaluation")
    run.add_argument("--study", required=True, type=Path)
    run.add_argument("--phase", choices=("all", "optimize", "select", "evaluate"), default="all")
    run.add_argument("--dry-run", action="store_true")
    run.add_argument("--key-root", type=Path)
    run.add_argument("--concurrency", type=int)
    run.add_argument("--retry-failed", action="store_true", help="Retry generation failures and failed judgements within saved allowances")
    for name in ("status", "estimate", "report", "export"):
        command = commands.add_parser(name, help="Offline follow-up " + name)
        command.add_argument("--study", required=True, type=Path)
        if name in ("report", "export"):
            command.add_argument("--baseline-study", type=Path, help="Relocated original run, with the same frozen S2/S4 artifacts")
        if name == "report":
            command.add_argument("--bootstrap", type=int, default=2000)
        if name == "export":
            command.add_argument("--out", required=True, type=Path, help="New ZIP filename to share for analysis")
    return cli


def main(argv=None) -> None:
    args = parser().parse_args(argv)
    try:
        if args.command == "prepare":
            result = prepare_followup(args.study, source_study=args.from_study)
        elif args.command == "demo":
            prepare_followup(args.study, mock=True)
            with redirect_stdout(sys.stderr):
                result = run_followup(args.study)
        elif args.command == "run":
            with redirect_stdout(sys.stderr):
                result = run_followup(args.study, phase=args.phase, dry_run=args.dry_run,
                    concurrency=args.concurrency, retry_failed=args.retry_failed, key_root=args.key_root)
        elif args.command == "estimate":
            result = estimate_followup(args.study)
        elif args.command == "status":
            verify_followup(args.study)
            study = Study(args.study)
            try:
                result = {"status": study.status(), "estimate": estimate_followup(args.study)}
            finally:
                study.close()
        elif args.command == "report":
            from .followup_reporting import generate_followup_report
            result = generate_followup_report(args.study, baseline_study=args.baseline_study,
                                               bootstrap=args.bootstrap)
        else:
            from .followup_reporting import export_followup
            result = export_followup(args.study, args.out, baseline_study=args.baseline_study)
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    except KeyboardInterrupt:
        print("Stopped. Saved questions, read receipts and optimizer state remain. Rerun the same run command.", file=sys.stderr)
        raise SystemExit(130)
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
