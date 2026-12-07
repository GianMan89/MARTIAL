"""A resumable workflow plus explicit phase commands; reports remain offline."""
from __future__ import annotations

import argparse
from contextlib import redirect_stdout
import json
from pathlib import Path
import sys

import yaml

from . import __version__
from .data import PROJECT_ROOT
from .experiment import Study, demo, initialize, recover_pilot
from .providers import read_logs
from .progress import message
from .reporting import report


def parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(
        prog="martial", description="Doctrine-informed agentic skills on HEERBench C1–C10.")
    cli.add_argument("--version", action="version", version=f"MARTIAL {__version__}")
    sub = cli.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init", help="Copy inputs and configuration into a new study (offline)")
    init.add_argument("--study", required=True, type=Path)
    init.add_argument("--config", type=Path, default=PROJECT_ROOT / "configs/study.yaml")
    recover = sub.add_parser("recover-pilot", help="Copy a seed-only pilot and add bounded skill correction (offline)")
    recover.add_argument("--from-study", required=True, type=Path)
    recover.add_argument("--study", required=True, type=Path, help="New destination; the source pilot is kept")
    example = sub.add_parser("demo", help="Run the entire tiny MOCK workflow without API keys or network")
    example.add_argument("--out", type=Path, default=Path("runs/demo"))
    run = sub.add_parser("run", help="Initialize or resume construction, optimization, selection and reporting",
                         description="Run the saved study in order. Makes paid model calls unless --dry-run or mock.")
    run.add_argument("--study", required=True, type=Path)
    run.add_argument("--config", type=Path,
                     help="Configuration for a new study (default configs/study.yaml); existing settings must match")
    run.add_argument("--key-root", type=Path, help="Resolve configured credential files relative to this directory")
    run.add_argument("--concurrency", type=int, help="Override simultaneous question requests")
    run.add_argument("--retry-failed", action="store_true",
                     help="Retry failed work within the saved attempt limits; retain valid judgements")
    run.add_argument("--dry-run", action="store_true",
                     help="Initialize, check local inputs/credentials and show estimates; no model calls")

    descriptions = {
        "preflight": "Check local inputs, profiles and credential presence; no API calls",
        "estimate": "Show planned call counts and explicit illustrative cost assumptions",
        "seed": "Prepare baselines and construct unoptimized S1/S2 skills (paid API calls)",
        "optimize": "Run training-only agentic S3/S4 optimization (paid API calls)",
        "select": "Select frozen skills using validation, after optimization ends (paid API calls)",
        "evaluate": "Evaluate every frozen artifact on test scenarios (paid API calls)",
        "pilot-check": "Run validation-only integration checks (paid API calls)",
        "report": "Create all performance, trajectory, transfer, interaction and skill reports (offline)",
        "analyze": "Create the additional scientific analyses and skill evolution tables (offline)",
        "expert-review": "Export complete skill versions and blank expert assessment forms (offline)",
        "status": "Summarize saved progress and known costs (offline)",
        "costs": "Read provider usage/cost records, including unknown costs (offline)",
    }
    for name, description in descriptions.items():
        command = sub.add_parser(name, help=description, description=description)
        command.add_argument("--study", required=True, type=Path)
        if name in ("preflight", "seed", "optimize", "select", "evaluate", "pilot-check"):
            command.add_argument("--key-root", type=Path,
                                 help="Resolve relative credential files here; useful for a moved study")
        if name in ("optimize", "select", "evaluate", "pilot-check"):
            command.add_argument("--concurrency", type=int, help="Override simultaneous question requests, not the scientific protocol")
            command.add_argument("--retry-failed", action="store_true", help="Retry previously failed work; keep successful answers and valid unscorable judgements")
        if name in ("seed", "optimize"):
            command.add_argument("--optimizers", nargs="+", help="Subset of saved optimizer profile aliases")
            command.add_argument("--repetitions", nargs="+", type=int, help="Subset of saved repetition numbers (1-based)")
        if name == "optimize":
            command.add_argument("--conditions", nargs="+", choices=("S3", "S4"))
        if name in ("report", "analyze", "expert-review"):
            command.add_argument("--out", type=Path)
        if name in ("report", "analyze"):
            command.add_argument("--bootstrap", type=int, help="Scenario bootstrap repetitions; 0 disables intervals")
        if name == "expert-review":
            command.add_argument("--scope", choices=("all", "evaluated", "final"), default="all",
                                 help="Skill versions to include; default all preserves unevaluated revisions too")

    export = sub.add_parser("export-log", help="Decompress an API journal into readable plain JSONL (offline)")
    export.add_argument("--input", required=True, type=Path)
    export.add_argument("--output", required=True, type=Path)
    return cli


def run_study(study: Study, *, dry_run: bool = False) -> dict:
    """Use saved phase boundaries; repeated execution never starts a new study."""
    preflight = study.preflight()
    estimate = study.estimate()
    missing = [p["alias"] for p in preflight["profiles"] if not p["key_available"]]
    ready = study.mock or not missing
    if dry_run:
        return {"study": str(study.path), "mock": study.mock, "dry_run": True,
                "ready_for_inference": ready, "preflight": preflight, "estimate": estimate,
                "message": "Saved inputs checked. No model calls made. Rerun without --dry-run to execute."}
    if not ready:
        raise ValueError("Missing API keys for: " + ", ".join(missing) +
                         ". Set the configured key files or environment variables, then rerun. No model calls were made.")
    message(f"MARTIAL study: {study.path} | {'MOCK' if study.mock else 'paid API execution'}"
            f" | concurrency {study.concurrency}")
    message(f"Planned ceilings: {estimate['max_train_answers']} training, "
            f"{estimate['max_validation_answers']} validation, {estimate['max_pilot_answers']} pilot and {estimate['max_test_answers']} test answers"
            " (before early stopping or reuse).")
    if study._feedback_enabled():
        message(f"Construction: {estimate['initial_seed_calls']} initial calls and at most "
                f"{estimate['max_seed_repair_calls']} constraint-correction calls; "
                "optimizer corrections remain inside its action budget.")
    steps = []
    phases = [("seed", study.seed), ("optimize", study.optimize), ("select", study.select)]
    if study.config.get("test_enabled"):
        phases.append(("evaluate", study.evaluate))
    elif study.config.get("pilot_check_enabled"):
        phases.append(("pilot-check", study.pilot_check))
    with redirect_stdout(sys.stderr):
        for number, (name, operation) in enumerate(phases, 1):
            message(f"Phase {number}/{len(phases)}: {name}")
            operation()
            steps.append(name)
        if not study.config.get("test_enabled"):
            message("Final test evaluation is disabled in this study; proceeding to reports.")
        message("Generating offline performance and skill-history reports.")
        reports = report(study.path, bootstrap=study.config["bootstrap"])
        from .skills import export_expert_review
        destination = study.path / "expert_review"
        if destination.exists() and (not destination.is_dir() or any(destination.iterdir())):
            review = {"directory": str(destination), "status": "existing_packet_preserved",
                      "message": "Existing review snapshot and ratings kept. Use expert-review --out NEW_DIRECTORY for an updated packet."}
            message("Existing expert-review snapshot preserved; use a new --out directory for an updated packet.")
        else:
            message("Exporting complete skill texts and blank expert-review forms.")
            review = {"status": "created", **export_expert_review(study.path)}
    return {"study": str(study.path), "mock": study.mock, "dry_run": False,
            "completed_phases": steps, "test_enabled": bool(study.config.get("test_enabled")),
            "report": reports, "expert_review": review, "costs": study.costs()}


def main(argv=None) -> None:
    args = parser().parse_args(argv)
    study = None
    try:
        if args.command == "init":
            result = {"study": str(initialize(args.study, args.config)), "message": "Inputs copied. No API calls made."}
        elif args.command == "recover-pilot":
            result = {"study": str(recover_pilot(args.from_study, args.study)),
                      "message": "Seed-only pilot copied with bounded constraint feedback. Source preserved; no API calls made. "
                                 "Run the new study without --config to continue."}
        elif args.command == "demo":
            with redirect_stdout(sys.stderr):
                result = demo(args.out)
        elif args.command == "export-log":
            if not args.input.is_file():
                raise ValueError("Input log does not exist")
            if args.input.resolve() == args.output.resolve() or args.output.exists():
                raise ValueError("Choose a new output filename; existing files are not overwritten")
            args.output.parent.mkdir(parents=True, exist_ok=True)
            count = 0
            with args.output.open("w", encoding="utf-8", newline="\n") as output:
                for record in read_logs(args.input):
                    output.write(json.dumps(record, ensure_ascii=False) + "\n")
                    count += 1
            result = {"output": str(args.output), "records": count}
        else:
            if args.command == "run":
                if not args.study.exists() or (args.study.is_dir() and not any(args.study.iterdir())):
                    initialize(args.study, args.config or PROJECT_ROOT / "configs/study.yaml")
                    message(f"Initialized study: {args.study.resolve()}")
            study = Study(args.study, concurrency=getattr(args, "concurrency", None),
                          retry_failed=getattr(args, "retry_failed", False),
                          key_root=getattr(args, "key_root", None))
            if args.command == "run":
                if args.config is not None:
                    requested = yaml.safe_load(args.config.read_text(encoding="utf-8-sig"))
                    if requested != study.config:
                        raise ValueError("The supplied --config differs from this study's saved configuration. "
                                         "Resume without --config, or use a new --study directory for changed settings.")
                result = run_study(study, dry_run=args.dry_run)
            elif args.command in ("report", "analyze"):
                bootstrap = study.config["bootstrap"] if args.bootstrap is None else args.bootstrap
                if bootstrap < 0:
                    raise ValueError("Bootstrap repetitions must be nonnegative")
                if args.command == "report":
                    result = report(study.path, output_dir=args.out, bootstrap=bootstrap)
                else:
                    from .analysis import analyze
                    from .skills import analyze_skills
                    result = {"analysis": analyze(study.path, output_dir=args.out, bootstrap=bootstrap),
                              "skills": analyze_skills(study.path, output_dir=args.out)}
            elif args.command == "expert-review":
                from .skills import export_expert_review
                result = export_expert_review(study.path, output_dir=args.out, scope=args.scope)
            elif args.command == "seed":
                result = study.seed(args.optimizers, args.repetitions)
            elif args.command == "optimize":
                result = study.optimize(args.optimizers, args.repetitions, args.conditions)
            else:
                result = getattr(study, args.command.replace("-", "_"))()
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str, allow_nan=False))
    except KeyboardInterrupt:
        print("\nStopped. Completed questions and saved agent state remain on disk. Rerun the same command to resume.", file=sys.stderr)
        raise SystemExit(130)
    except (ValueError, RuntimeError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1)
    finally:
        if study is not None:
            study.close()


if __name__ == "__main__":
    main()

