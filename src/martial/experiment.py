"""Study orchestration and a bounded, training-only JSON-action agent.

The orchestrator owns validation/test data. The optimizer receives only explicit
tool results from ``act``; it has no Python, filesystem, network or shell tool.
State is ordinary JSON/Markdown. Saving after each question and action permits
resumption without a database or data fingerprints. Run one CLI process per study.
"""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
from importlib.metadata import PackageNotFoundError, version
import json
import os
from pathlib import Path
import platform
import random
import re
import shutil
from statistics import mean

import yaml

from . import __version__
from .data import Dataset, PROJECT_ROOT, STAGES
from .doctrine_gate import DoctrineGate, DoctrineGateError
from .evaluation import evaluate_cell
from .length_control import clean_skill, measure_skill, truncate_skill
from .providers import Completion, LLMClient, read_logs
from .progress import activity, message
from .util import (append_jsonl, completion_metadata, json_object, now, read_json,
                   write_json, write_text)

CONDITIONS = ("S0", "S1", "S2", "S3", "S4", "S5", "S6")
REFINEMENT_CONDITIONS = ("S3", "S4", "S6")
LENGTH_POLICY = {"skill_length_policy": "feedback_v1", "skill_repair_attempts": 2,
                 "skill_repair_max_output_tokens": 8192}
LENGTH_FINISHES = {"length", "max_tokens", "max_output_tokens"}
UNUSABLE_FINISHES = {"refusal", "content_filter", "error", "failed", "cancelled", "tool_calls"}


def artifact_id(condition: str, optimizer: str | None, repetition: int) -> str:
    return f"{condition}_{optimizer + '_' if optimizer else ''}r{repetition:02d}"


def _read_yaml(path: Path) -> dict:
    value = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected a YAML mapping: {path}")
    return value


def _conditions(config: dict, key: str, default, allowed) -> tuple[str, ...]:
    values = config.get(key, list(default))
    if (not isinstance(values, list) or not values or any(not isinstance(c, str) for c in values)
            or len(values) != len(set(values)) or not set(values) <= set(allowed)):
        raise ValueError(f"{key} must be a nonempty list of distinct conditions from {', '.join(allowed)}")
    return tuple(values)


def _check_config(config: dict, models: dict, split: dict, dataset: Dataset) -> None:
    """Check actual protocol constraints, not byte identity of inputs."""
    for key in ("optimizers", "targets"):
        values = config.get(key, [])
        if not isinstance(values, list) or not values or len(values) != len(set(values)):
            raise ValueError(f"{key} must be a nonempty list without duplicates")
    used = {*config["optimizers"], *config["targets"], config["training_target"], config["judge"]}
    if not used <= models.keys():
        raise ValueError(f"Missing model profiles: {sorted(used - models.keys())}")
    if any(not re.fullmatch(r"[A-Za-z0-9_]+", x) for x in used):
        raise ValueError("Profile aliases may contain only letters, digits and underscores")
    if config["judge"] in set(config["optimizers"]) | set(config["targets"]):
        raise ValueError("This design requires a separate judge profile")
    for key in ("repetitions", "max_train_evaluations", "max_optimizer_turns",
                "max_skill_words", "optimizer_max_output_tokens", "judge_attempts",
                "concurrency", "max_tool_text_chars", "max_optimizer_history_chars"):
        if type(config.get(key)) is not int or config[key] < 1:
            raise ValueError(f"{key} must be a positive integer")
    if config["judge_attempts"] > 3:
        raise ValueError("The HEERBench judge protocol allows at most three attempts")
    if config.get("judge_attempt_scope", "invocation") not in {"total", "invocation"}:
        raise ValueError("judge_attempt_scope must be total or invocation")
    if type(config.get("direct_doctrine_baseline", False)) is not bool:
        raise ValueError("direct_doctrine_baseline must be boolean")
    if type(config.get("pilot_check_enabled", False)) is not bool:
        raise ValueError("pilot_check_enabled must be boolean")
    if config.get("optimizer_protocol", "legacy") not in {"legacy", "v2"}:
        raise ValueError("Unknown optimizer_protocol")
    refinements = _conditions(config, "refinement_conditions", ("S3", "S4"), REFINEMENT_CONDITIONS)
    if "test_conditions" in config:
        _conditions(config, "test_conditions", (), CONDITIONS)
    if "S6" in refinements and (config.get("optimizer_protocol") != "v2"
                               or config.get("skill_length_policy") != "feedback_v1"):
        raise ValueError("S6 requires optimizer_protocol=v2 and skill_length_policy=feedback_v1")
    if config.get("skill_length_policy", "strict") not in {"strict", "feedback_v1"}:
        raise ValueError("Unknown skill_length_policy")
    if config.get("skill_length_policy") == "feedback_v1":
        if type(config.get("skill_repair_attempts")) is not int or not 0 <= config["skill_repair_attempts"] <= 2:
            raise ValueError("skill_repair_attempts must be between zero and two")
        if type(config.get("skill_repair_max_output_tokens")) is not int or config["skill_repair_max_output_tokens"] < 1:
            raise ValueError("skill_repair_max_output_tokens must be a positive integer")
    if type(config.get("bootstrap")) is not int or config["bootstrap"] < 0:
        raise ValueError("bootstrap must be a nonnegative integer")
    limit = config.get("max_questions_per_case_stage")
    if limit is not None and (type(limit) is not int or limit < 1):
        raise ValueError("max_questions_per_case_stage must be null or a positive integer")
    groups = [split.get(p, []) for p in ("train", "validation", "test")]
    flat = [case for group in groups for case in group]
    if any(not group for group in groups) or len(flat) != len(set(flat)):
        raise ValueError("Train, validation and test must contain disjoint, nonempty scenario lists")
    if set(flat) != set(dataset.case_ids):
        raise ValueError("The split must partition all ten bundled scenarios")
    for group in groups:
        if {q["abf_stage"] for q in dataset.select(group)} != set(STAGES):
            raise ValueError("Each partition must contain A, B and F tasks")
    for model in models.values():
        if "api_key" in model:
            raise ValueError("Never place a literal API key in a model configuration")


def initialize(study_dir: str | Path, config_path: str | Path,
               *, project_root: Path = PROJECT_ROOT, overrides: dict | None = None) -> Path:
    """Copy the inputs once. Scientific changes require a new study directory."""
    study_dir, project_root = Path(study_dir).resolve(), Path(project_root).resolve()
    config_path = Path(config_path).resolve()
    if study_dir.exists() and any(study_dir.iterdir()):
        raise ValueError(f"Study already exists: {study_dir}. Resume it, or choose a new --study directory.")
    config = {**_read_yaml(config_path), **(overrides or {})}
    def source(key):
        path = Path(config[key])
        return path if path.is_absolute() else project_root / path
    catalog = _read_yaml(source("models_file"))
    split = read_json(source("split_file"))
    dataset = Dataset(source("data_dir"))
    doctrine = read_json(source("doctrine_file"))
    _check_config(config, catalog["models"], split, dataset)
    pages = [p["pdf_page"] for p in doctrine["pages"]]
    if len(pages) != len(set(pages)) or not pages:
        raise ValueError("Doctrine pages must be nonempty and uniquely numbered")
    if sorted(pages) != sorted(doctrine["source"]["available_pdf_pages"]) or \
            sorted(pages) != sorted(doctrine["source"]["seed_pdf_pages"]):
        raise ValueError("S2 and S4 must have exactly the same available doctrine excerpt")
    study_dir.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source("data_dir"), study_dir / "inputs/data")
    shutil.copytree(project_root / "prompts", study_dir / "inputs/prompts")
    write_json(study_dir / "inputs/doctrine/pages.json", doctrine)
    shutil.copy2(source("models_file"), study_dir / "models.yaml")
    write_json(study_dir / "split.json", split)
    write_text(study_dir / "config.yaml", yaml.safe_dump(config, sort_keys=False))
    dependencies = {}
    for package in ("httpx", "PyYAML", "matplotlib", "pypdf"):
        try:
            dependencies[package] = version(package)
        except PackageNotFoundError:
            pass
    write_json(study_dir / "manifest.json", {
        "created_utc": now(), "software": "MARTIAL", "version": __version__,
        "python": platform.python_version(), "platform": platform.platform(),
        "dependencies": dependencies, "config_source": str(config_path),
        "key_root": str(project_root), "mock": bool(config.get("mock")),
        "input_policy": "Plain input copies; no content hashes or automatic identity checking.",
        "repetition_policy": "Independent API calls; repetition is not a deterministic provider seed.",
    })
    return study_dir


def recover_pilot(source: str | Path, destination: str | Path, *,
                  project_root: Path = PROJECT_ROOT) -> Path:
    """Copy a seed-only pilot and explicitly adopt bounded constraint repair.

    No inference, data regeneration, or change to the original study. Existing
    accepted seeds and original construction requests remain byte-identical.
    This is an integration-pilot migration, not a main-study protocol change.
    """
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if source == destination or destination.is_relative_to(source):
        raise ValueError("Choose a new recovery directory outside the source study")
    config = _read_yaml(source / "config.yaml")
    if config.get("test_enabled") or not config.get("pilot_check_enabled"):
        raise ValueError("Recovery requires a test-disabled integration pilot")
    if config.get("skill_length_policy") == "feedback_v1":
        raise ValueError("This pilot already uses constraint feedback; resume it with run --study instead")
    if any(p.is_file() for name in ("sessions", "evaluations", "selections")
           for p in (source / name).rglob("*")) or (source / "test_plan.json").exists():
        raise ValueError("Recovery is restricted to seed-only pilots: sessions/evaluations/selections have already started")
    for path in (source / "artifacts").glob("*/artifact.json"):
        if read_json(path).get("condition") not in {"S0", "S1", "S2", "S5"}:
            raise ValueError("Recovery is restricted to seed-only pilots")
    for path in (source / "inputs/prompts", source / "inputs/data", source / "models.yaml",
                 source / "split.json", source / "manifest.json"):
        if not path.exists():
            raise ValueError(f"Source pilot is missing {path.relative_to(source)}")
    for name in ("optimizer_system.txt", "seed_repair_system.txt"):
        if not (project_root / "prompts" / name).is_file():
            raise ValueError(f"Install the complete update: prompts/{name} is missing")
    if destination.exists() and (not destination.is_dir() or any(destination.iterdir())):
        raise ValueError("Recovery destination must be new or empty; use run --study to resume an existing recovery")
    shutil.copytree(source, destination, dirs_exist_ok=True)
    shutil.copytree(destination / "inputs/prompts", destination / "inputs/legacy_prompts")
    (destination / "recovery").mkdir(exist_ok=True)
    shutil.copy2(destination / "config.yaml", destination / "recovery/original_config.yaml")
    shutil.copy2(destination / "manifest.json", destination / "recovery/original_manifest.json")
    config.update(LENGTH_POLICY)
    config["optimizer_protocol"] = "v2"
    write_text(destination / "config.yaml", yaml.safe_dump(config, sort_keys=False))
    for name in ("optimizer_system.txt", "seed_repair_system.txt"):
        shutil.copy2(project_root / "prompts" / name, destination / "inputs/prompts" / name)
    # Add measurements for preserved successful seeds without touching their
    # existing skill, artifact metadata or original completion bytes.
    for path in (destination / "artifacts").glob("*/artifact.json"):
        artifact = read_json(path)
        original = path.parent / "construction.json"
        if artifact.get("condition") not in {"S1", "S2"} or not original.exists():
            continue
        record = read_json(original)
        text = clean_skill(record["output"])
        check = measure_skill(text, config["max_skill_words"])
        finish = record.get("completion", {}).get("finish_reason")
        write_text(path.parent / "construction_drafts/d000.md", text + "\n")
        effective = (path.parent / "skill.md").read_text(encoding="utf-8")
        write_json(path.parent / "construction_status.json", {
            "artifact_id": artifact["artifact_id"], "condition": artifact["condition"],
            "optimizer": artifact["optimizer"], "repetition": artifact["repetition"],
            "policy": "feedback_v1", "status": "complete", "preserved_from_source": True,
            "attempts": [{"attempt": 0, "check": check, "finish_reason": finish, "issue": None,
                          "output_file": "construction_drafts/d000.md", "completion_file": "construction.json"}],
            "first_pass_valid": bool(check["within_limit"] and finish not in LENGTH_FINISHES | UNUSABLE_FINISHES),
            "repair_calls": 0, "accepted_attempt": 0, "normalization": None,
            "effective_words": len(effective.split()), "effective_skill_file": "skill.md"})
    provenance = {"source_study": str(source), "recovered_utc": now(), "software_version": __version__,
                  "policy": LENGTH_POLICY, "preserved": "Original seeds, requests, seed prompt, data, models and logs",
                  "changed": "Constraint feedback policy, optimizer instructions and seed repair instructions",
                  "scope": "Integration pilot only; initial requests retain the historical prompt"}
    write_json(destination / "recovery/provenance.json", provenance)
    manifest = read_json(destination / "manifest.json")
    write_json(destination / "manifest.json", {**manifest, "version": __version__,
                                               "key_root": str(Path(project_root).resolve()),
                                               "recovery": provenance})
    return destination


class Study:
    """One frozen protocol, one scenario split, and resumable plain-file outputs."""

    def __init__(self, path: str | Path, *, client: LLMClient | None = None,
                 concurrency: int | None = None, retry_failed: bool = False,
                 key_root: str | Path | None = None):
        self.path = Path(path).resolve()
        self.config = _read_yaml(self.path / "config.yaml")
        self.models = _read_yaml(self.path / "models.yaml")["models"]
        self.split = read_json(self.path / "split.json")
        self.manifest = read_json(self.path / "manifest.json")
        self.dataset = Dataset(self.path / "inputs/data")
        self.doctrine = read_json(self.path / "inputs/doctrine/pages.json")
        self.mock = bool(self.config.get("mock"))
        self.concurrency = self.config["concurrency"] if concurrency is None else concurrency
        if self.concurrency < 1:
            raise ValueError("Concurrency must be positive")
        self.retry_failed = retry_failed
        self.key_root = Path(key_root).resolve() if key_root is not None else Path(self.manifest["key_root"])
        self.client = client or LLMClient(
            self.models, self.path / "logs/api.jsonl.gz", key_root=self.key_root,
            max_retries=self.config.get("http_retries", 2),
            timeout=self.config.get("request_timeout_seconds", 180))
        self._owns_client = client is None

    def close(self):
        if self._owns_client:
            self.client.close()

    def prompt(self, filename: str) -> str:
        return (self.path / "inputs/prompts" / filename).read_text(encoding="utf-8")

    def doctrine_text(self) -> str:
        """The same fixed, page-labelled excerpt for S2 construction and S5 input."""
        return "\n\n".join(f"[JP 5-0, {p['printed_page']}; PDF {p['pdf_page']}]\n{p['text']}"
                          for p in self.doctrine["pages"])

    def shared_conditions(self) -> tuple[str, ...]:
        # A missing flag preserves the five-condition plan of historical studies.
        return ("S0", "S5") if self.config.get("direct_doctrine_baseline", False) else ("S0",)

    def refinement_conditions(self) -> tuple[str, ...]:
        return _conditions(self.config, "refinement_conditions", ("S3", "S4"), REFINEMENT_CONDITIONS)

    def test_conditions(self) -> tuple[str, ...]:
        return _conditions(self.config, "test_conditions", self.shared_conditions() + ("S1", "S2", "S3", "S4"), CONDITIONS)

    def questions(self, phase: str) -> list[dict]:
        if phase not in ("train", "validation", "test"):
            raise ValueError("Unknown partition")
        questions = self.dataset.select(self.split[phase])
        limit = self.config.get("max_questions_per_case_stage")
        if limit is None:
            return questions
        counts = Counter()
        selected = []
        for q in questions:
            group = (q["case_id"], q["abf_stage"])
            if counts[group] < limit:
                selected.append(q)
                counts[group] += 1
        return selected

    def _combinations(self, optimizers=None, repetitions=None):
        optimizers = optimizers or self.config["optimizers"]
        repetitions = repetitions or list(range(1, self.config["repetitions"] + 1))
        if not set(optimizers) <= set(self.config["optimizers"]):
            raise ValueError("Requested optimizer is not in the saved study configuration")
        if not set(repetitions) <= set(range(1, self.config["repetitions"] + 1)):
            raise ValueError("Requested repetition is outside the saved study configuration")
        return [(o, r) for o in optimizers for r in repetitions]

    def _artifact_path(self, aid: str) -> Path:
        return self.path / "artifacts" / aid

    def artifact(self, aid: str) -> tuple[dict, str]:
        directory = self._artifact_path(aid)
        meta = read_json(directory / "artifact.json")
        return meta, (directory / "skill.md").read_text(encoding="utf-8")

    def _save_artifact(self, aid: str, condition: str, optimizer: str | None,
                       repetition: int, skill: str, **extra) -> dict:
        meta = {"artifact_id": aid, "condition": condition, "optimizer": optimizer,
                "repetition": repetition, "skill_file": "skill.md",
                "skill_words": len(skill.split()), "created_utc": now(),
                "candidate_id": None, "mock": self.mock, **extra}
        directory = self._artifact_path(aid)
        write_text(directory / "skill.md", skill)
        write_json(directory / "artifact.json", meta)
        return meta

    def _skill(self, text: str) -> str:
        if not isinstance(text, str):
            raise ValueError("Skill text must be a string")
        text = text.strip()
        if text.startswith("```markdown\n") and text.endswith("```"):
            text = "\n".join(text.splitlines()[1:-1]).strip()
        if not text or len(text.split()) > self.config["max_skill_words"]:
            raise ValueError(f"Skill must contain 1–{self.config['max_skill_words']} whitespace-separated words")
        return text + "\n"

    def _feedback_enabled(self) -> bool:
        return self.config.get("skill_length_policy") == "feedback_v1"

    def _complete(self, model: str, messages: list[dict], purpose: str,
                  metadata: dict, mock_text: str, *, max_tokens: int | None = None) -> Completion:
        if not self.mock:
            label = f"{purpose}: {metadata.get('artifact_id', model)}"
            if metadata.get("turn"):
                label += f" | action {metadata['turn']}"
            with activity(label):
                return self.client.complete(model, messages, purpose=purpose,
                                            max_tokens=max_tokens or self.config["optimizer_max_output_tokens"],
                                            metadata=metadata)
        result = Completion(text=mock_text, usage={}, cost_usd=0.0,
                            response_id=None, model="MOCK", provider="offline",
                            finish_reason="mock", raw={"mock": True, "text": mock_text},
                            cost_source="mock", call_id=f"mock-{purpose}-{metadata.get('artifact_id', '')}-{metadata.get('turn', 0)}")
        append_jsonl(self.path / "logs/mock.jsonl", {
            "time_utc": now(), "mock": True, "purpose": purpose, "metadata": metadata,
            "messages": messages, "response": mock_text})
        return result

    def _seed_with_feedback(self, aid: str, optimizer: str, condition: str,
                            construction: dict) -> tuple[str, dict]:
        """Accept the first valid output; repairs receive no benchmark feedback."""
        directory = self._artifact_path(aid)
        attempts = []
        usable = []
        records = [construction]
        limit = self.config["max_skill_words"]
        repair_limit = self.config["skill_repair_attempts"]
        for number in range(repair_limit + 1):
            if number:
                repair_path = directory / "construction_repairs" / f"attempt_{number:02d}.json"
                if repair_path.exists():
                    current = read_json(repair_path)
                else:
                    previous = attempts[-1]
                    # The original task contains only the task description and
                    # optional authorized doctrine, never benchmark questions.
                    task = "\n\n".join(m["content"] for m in construction.get("messages", [])
                                        if m.get("role") == "user")
                    instruction = (f"Constraint correction {number}/{repair_limit}. "
                        f"Maximum skill length: {limit} whitespace-separated words.\n"
                        f"Automatic check: {json.dumps(previous, ensure_ascii=False)}\n"
                        "Return a complete corrected Markdown skill. Do not discuss these checks.\n"
                        "Original construction task and authorized sources:\n" + task +
                        "\n\nPrevious returned skill (possibly empty or incomplete):\n<draft>\n" +
                        str(records[-1].get("output", "")) + "\n</draft>")
                    messages = [{"role": "system", "content": self.prompt("seed_repair_system.txt")},
                                {"role": "user", "content": instruction}]
                    message(f"Correcting {aid}: attempt {number}/{repair_limit}; "
                            f"{previous['issue']}, {previous['check']['words']} words")
                    result = self._complete(optimizer, messages, "seed_repair",
                        {"artifact_id": aid, "repair_attempt": number},
                        "# MOCK corrected skill\nUse the supplied evidence and answer only the requested analytical stage.\n",
                        max_tokens=self.config["skill_repair_max_output_tokens"])
                    current = {"messages": messages, "output": result.text,
                               "completion": completion_metadata(result), "mock": self.mock,
                               "created_utc": now(), "repair_attempt": number}
                    write_json(repair_path, current)
                records.append(current)
            current = records[-1]
            text = clean_skill(current.get("output", ""))
            finish = current.get("completion", {}).get("finish_reason")
            check = measure_skill(text, limit)
            issue = ("unusable_finish" if finish in UNUSABLE_FINISHES else
                     "empty_output" if not check["nonempty"] else
                     "output_token_limit" if finish in LENGTH_FINISHES else
                     "overlength" if not check["within_limit"] else None)
            draft_file = f"construction_drafts/d{number:03d}.md"
            write_text(directory / draft_file, text + ("\n" if text else ""))
            attempts.append({"attempt": number, "check": check, "finish_reason": finish,
                             "issue": issue, "output_file": draft_file,
                             "completion_file": "construction.json" if number == 0 else
                                                f"construction_repairs/attempt_{number:02d}.json"})
            status = {"artifact_id": aid, "condition": condition, "optimizer": optimizer,
                      "policy": "feedback_v1", "attempts": attempts, "repair_calls": number,
                      "first_pass_valid": attempts[0]["issue"] is None,
                      "status": "checking", "accepted_attempt": None, "normalization": None}
            write_json(directory / "construction_status.json", status)
            if check["nonempty"] and finish not in UNUSABLE_FINISHES:
                usable.append((number, text, finish))
            if issue is None:
                status.update(status="complete", accepted_attempt=number, effective_words=check["words"],
                              effective_skill_file="skill.md")
                write_json(directory / "construction_status.json", status)
                return text + "\n", status
        # Latest usable draft is fixed by chronology, never by a quality score.
        if usable:
            number, text, finish = usable[-1]
            effective, normalization = truncate_skill(text, limit)
            normalization["provider_truncated"] = finish in LENGTH_FINISHES
            status.update(status="complete", accepted_attempt=number, normalization=normalization,
                          effective_words=len(effective.split()), effective_skill_file="skill.md")
            write_json(directory / "construction_status.json", status)
            message(f"{aid}: logged final normalization, {len(text.split())} -> {len(effective.split())} words")
            return effective + "\n", status
        status.update(status="failed", reason="No nonempty usable skill after the saved correction allowance")
        write_json(directory / "construction_status.json", status)
        raise ValueError(status["reason"])

    def seed(self, optimizers=None, repetitions=None) -> dict:
        """Shared baselines plus bounded unoptimized S1/S2 construction."""
        if "S6" in self.refinement_conditions():
            raise ValueError("S6 follow-ups require imported, frozen S2 seeds; use the follow-up preparation command")
        combinations = self._combinations(optimizers, repetitions)
        for repetition in sorted({r for _, r in combinations}):
            for condition in self.shared_conditions():
                aid = artifact_id(condition, None, repetition)
                if not (self._artifact_path(aid) / "artifact.json").exists():
                    extra = {}
                    if condition == "S5":
                        context = self.doctrine_text()
                        write_text(self._artifact_path(aid) / "context.md", context)
                        extra = {"context_file": "context.md", "context_words": len(context.split()),
                                 "doctrine": True}
                    self._save_artifact(aid, condition, None, repetition, "",
                                        source="direct_doctrine" if condition == "S5" else "baseline", **extra)
        schedule = [(o, r, c) for o, r in combinations for c in ("S1", "S2")]
        random.Random(self.config["order_seed"]).shuffle(schedule)
        created, failures = [], []
        for optimizer, repetition, condition in schedule:
            aid = artifact_id(condition, optimizer, repetition)
            directory = self._artifact_path(aid)
            if (directory / "artifact.json").exists():
                continue
            status_path = directory / "construction_status.json"
            if self._feedback_enabled() and status_path.exists() and read_json(status_path).get("status") == "failed":
                failures.append(aid)
                continue
            task = self.prompt("task_description.txt") + f"\nMaximum skill length: {self.config['max_skill_words']} words.\n"
            if condition == "S2":
                excerpt = self.doctrine_text()
                task += "\nUse this fixed doctrine excerpt to construct the skill:\n<doctrine>\n" + excerpt + "\n</doctrine>"
            messages = [{"role": "system", "content": self.prompt("seed_system.txt")},
                        {"role": "user", "content": task}]
            raw_path = directory / "construction.json"
            # A stored response is reused even if invalid: never quietly turn a
            # nominal one-shot condition into best-of-N generation.
            if raw_path.exists():
                construction = read_json(raw_path)
            else:
                message(f"Constructing {aid}")
                result = self._complete(optimizer, messages, "seed", {"artifact_id": aid},
                    "# MOCK skill — demonstration only\nRead the scenario, identify relevant evidence, "
                    "distinguish assessment from conclusion, and state a bounded answer.\n" +
                    ("Use the provided JP 5-0 procedures where relevant.\n" if condition == "S2" else ""))
                construction = {"messages": messages, "output": result.text,
                                "completion": completion_metadata(result), "mock": self.mock,
                                "created_utc": now()}
                write_json(raw_path, construction)
            try:
                if self._feedback_enabled():
                    skill, check = self._seed_with_feedback(aid, optimizer, condition, construction)
                else:
                    skill = self._skill(construction["output"])
                    finish = construction["completion"]["finish_reason"]
                    if finish in LENGTH_FINISHES:
                        raise ValueError("One-shot skill was truncated")
            except ValueError as exc:
                if self._feedback_enabled():
                    failures.append(aid)
                    message(f"{aid}: construction unavailable; saved diagnostic: {exc}")
                    continue
                raise RuntimeError(f"{aid}: {exc}. Response preserved in construction.json. "
                                   "Do not silently regenerate a one-shot condition; revise the protocol in a new study.") from exc
            extra = ({"construction_status_file": "construction_status.json",
                      "repair_calls": check["repair_calls"], "normalization": check["normalization"]}
                     if self._feedback_enabled() else {})
            self._save_artifact(aid, condition, optimizer, repetition, skill,
                                source="unoptimized" if self._feedback_enabled() else "oneshot",
                                doctrine=condition == "S2", construction_file="construction.json", **extra)
            created.append(aid)
        if failures:
            raise RuntimeError("No usable seed for " + ", ".join(failures) +
                ". All construction attempts and successful seeds are saved. See construction_status.json; "
                "the bounded allowance is exhausted and is not reset by resuming. No empty skill was substituted.")
        return {"created": created, "mock": self.mock}

    def _evaluate(self, artifact: dict, skill: str, phase: str, target: str) -> dict:
        doctrine = ""
        if artifact["condition"] == "S5":
            doctrine = (self._artifact_path(artifact["artifact_id"]) / artifact["context_file"]).read_text(encoding="utf-8")
        return evaluate_cell(
            self.path, self.dataset, self.client, artifact=artifact, skill_text=skill,
            target=target, judge=self.config["judge"], phase=phase,
            questions=self.questions("validation" if phase == "pilot" else phase), generator_system=self.prompt("generator_system.txt"),
            judge_system=self.prompt("judge_system.txt"), mock=self.mock,
            concurrency=self.concurrency, retry_failed=self.retry_failed,
            judge_attempts=self.config["judge_attempts"],
            judge_attempt_scope=self.config.get("judge_attempt_scope", "invocation"),
            doctrine_text=doctrine)

    def _session_path(self, sid: str) -> Path:
        return self.path / "sessions" / sid

    def _save_state(self, state: dict) -> None:
        state["updated_utc"] = now()
        write_json(self._session_path(state["session_id"]) / "state.json", state)

    def _new_session(self, optimizer: str, repetition: int, condition: str) -> dict:
        if condition not in self.refinement_conditions():
            raise ValueError("Requested condition is not a declared refinement condition")
        if condition == "S6" and not self._feedback_enabled():
            raise ValueError("S6 requires the bounded feedback_v1 skill-length policy")
        sid = artifact_id(condition, optimizer, repetition)
        parent = artifact_id("S1" if condition == "S3" else "S2", optimizer, repetition)
        _, skill = self.artifact(parent)
        directory = self._session_path(sid)
        write_text(directory / "revisions/r000.md", skill)
        task = self.prompt("task_description.txt")
        task += (f"\nSession: {sid}. Doctrine access: {'enabled' if condition in {'S4', 'S6'} else 'disabled'}. "
                 f"Maximum skill words: {self.config['max_skill_words']}. "
                 f"Full training evaluations allowed including the seed: {self.config['max_train_evaluations']}. "
                 f"Action turns allowed: {self.config['max_optimizer_turns']}. "
                 f"Fixed training target: {self.config['training_target']}.\n")
        task += "\nStarting skill:\n" + skill
        system = self.prompt("optimizer_system.txt")
        if condition == "S6":
            system += "\n\n" + self.prompt("optimizer_doctrine_required.txt")
        state = {"session_id": sid, "condition": condition, "optimizer": optimizer,
                 "repetition": repetition, "seed_artifact_id": parent,
                 "status": "running", "turn": 0, "revision": 0, "candidates": [],
                 "messages": [{"role": "system", "content": system},
                              {"role": "user", "content": task}],
                 "pending": None, "initial_feedback_added": False,
                 "created_utc": now(), "mock": self.mock}
        if condition == "S6":
            self._doctrine_gate(state).restore(state)
        self._save_state(state)
        return state

    def _doctrine_gate(self, state: dict) -> DoctrineGate:
        return DoctrineGate(self._session_path(state["session_id"]), self.doctrine)

    def _accept_proposal(self, state: dict, proposal: dict, text: str, *,
                         normalize: bool = False, trigger: str = "agent") -> dict:
        directory = self._session_path(state["session_id"])
        if state["condition"] == "S6":
            self._doctrine_gate(state).verify(state, proposal, text)
        normalization = None
        if normalize:
            text, normalization = truncate_skill(text, self.config["max_skill_words"])
        skill = self._skill(text)
        current = (directory / f"revisions/r{state['revision']:03d}.md").read_text(encoding="utf-8")
        changed = skill != current
        if changed:
            state["revision"] = proposal["turn"]
            write_text(directory / f"revisions/r{state['revision']:03d}.md", skill)
        proposal.update(accepted=True, status="normalized" if normalize else "accepted",
                        normalization=normalization, effective_revision=state["revision"],
                        effective_words=len(skill.split()), trigger=trigger)
        write_json(directory / "proposals" / f"p{proposal['turn']:03d}.json", proposal)
        state["pending_skill"] = None
        state["length_rejections"] = 0
        result = {"revision": state["revision"], "skill_words": len(skill.split()),
                  "changed": changed, "note": proposal.get("note", ""),
                  "check": proposal["check"], "normalized": normalize}
        if normalize:
            result.update(normalization=normalization, effective_skill=skill,
                          instruction="The displayed normalized skill is the active skill. Evaluate it within the remaining budget.")
        return result

    def _write_with_feedback(self, state: dict, text: str, note: str = "", *,
                             doctrine_receipt: dict | None = None) -> dict:
        """Invalid drafts never displace a valid incumbent before correction."""
        if state["turn"] < 1:
            raise ValueError("Skill writes require a numbered agent turn")
        text = clean_skill(text)
        directory = self._session_path(state["session_id"])
        check = measure_skill(text, self.config["max_skill_words"])
        proposal = {"turn": state["turn"], "purpose": "optimizer_write",
                    "session_id": state["session_id"], "condition": state["condition"],
                    "optimizer": state["optimizer"], "check": check, "accepted": False,
                    "normalization": None, "note": str(note), "status": "checking"}
        if state["condition"] == "S6":
            proposal["doctrine_gate"] = deepcopy(doctrine_receipt)
            self._doctrine_gate(state).verify(state, proposal, text)
        write_text(directory / "proposals" / f"p{state['turn']:03d}.md", text + ("\n" if text else ""))
        if not check["nonempty"]:
            proposal["status"] = "empty"
            write_json(directory / "proposals" / f"p{state['turn']:03d}.json", proposal)
            return {"tool_error": "The submitted skill is empty; the incumbent is unchanged.", "check": check}
        if check["within_limit"]:
            return self._accept_proposal(state, proposal, text)
        state["length_rejections"] = (state.get("length_rejections") or 0) + 1
        state["pending_skill"] = {"turn": state["turn"]}
        if state["length_rejections"] > self.config["skill_repair_attempts"]:
            return self._accept_proposal(state, proposal, text, normalize=True)
        proposal["status"] = "needs_revision"
        write_json(directory / "proposals" / f"p{state['turn']:03d}.json", proposal)
        result = {"tool_error": "Skill is overlength; the valid incumbent is unchanged.",
                "check": check, "revision": state["revision"],
                "length_corrections_remaining": self.config["skill_repair_attempts"] - state["length_rejections"] + 1,
                "instruction": "Shorten this draft and submit a complete write_skill within your remaining action budget. "
                               "No benchmark feedback is supplied for a rejected draft. The final nonempty proposal "
                               "may be normalized at termination if an evaluation slot remains."}
        if state["condition"] == "S6":
            result["instruction"] += " Before the correction write, read a complete authorized doctrine page again and supply fresh citations and doctrine_application."
        return result

    def _finish_pending_skill(self, state: dict) -> None:
        pending = state.get("pending_skill")
        if not pending:
            return
        directory = self._session_path(state["session_id"])
        path = directory / "proposals" / f"p{pending['turn']:03d}"
        proposal = read_json(path.with_suffix(".json"))
        if len(state["candidates"]) < self.config["max_train_evaluations"]:
            try:
                result = self._accept_proposal(state, proposal, path.with_suffix(".md").read_text(encoding="utf-8"),
                                               normalize=True, trigger="terminal")
            except DoctrineGateError as exc:
                proposal.update(accepted=False, status="not_applied_doctrine_gate", trigger="terminal", doctrine_gate_error=str(exc))
                write_json(path.with_suffix(".json"), proposal)
                state["pending_skill"] = None
                state["terminal_constraint_correction"] = {"tool_error": str(exc), "applied": False}
                self._save_state(state)
                return
            state["terminal_constraint_correction"] = result
            message(f"{state['session_id']}: normalized final proposal to {result['skill_words']} words within the existing evaluation budget")
        else:
            proposal.update(status="not_applied_budget_exhausted", trigger="terminal")
            write_json(path.with_suffix(".json"), proposal)
            state["pending_skill"] = None
        self._save_state(state)

    def _candidate(self, state: dict, *, trigger: str = "agent") -> dict:
        """Evaluate each saved revision once; interrupted evaluation resumes it."""
        entry = next((c for c in state["candidates"] if c["revision"] == state["revision"]), None)
        if entry is None:
            if len(state["candidates"]) >= self.config["max_train_evaluations"]:
                raise ValueError("Training evaluation budget exhausted; use finish")
            cid = f"c{len(state['candidates']):03d}"
            entry = {"candidate_id": cid, "revision": state["revision"], "status": "pending",
                     "evaluate_turn": state["turn"], "evaluation_trigger": trigger}
            state["candidates"].append(entry)
            self._save_state(state)  # Save identity before issuing any paid calls.
        if entry["status"] == "complete":
            return {"candidate_id": entry["candidate_id"], "evaluations_used": len(state["candidates"]),
                    "evaluations_allowed": self.config["max_train_evaluations"], **entry["summary"]}
        directory = self._session_path(state["session_id"])
        skill = (directory / f"revisions/r{entry['revision']:03d}.md").read_text(encoding="utf-8")
        cid = entry["candidate_id"]
        candidate_dir = directory / "candidates" / cid
        meta = {"artifact_id": f"{state['session_id']}_{cid}", "candidate_id": cid,
                "condition": state["condition"], "optimizer": state["optimizer"],
                "repetition": state["repetition"], "revision": entry["revision"],
                "parent_artifact_id": state["seed_artifact_id"], "skill_file": "skill.md",
                "skill_words": len(skill.split()), "mock": self.mock}
        if not (candidate_dir / "artifact.json").exists():
            write_text(candidate_dir / "skill.md", skill)
            write_json(candidate_dir / "artifact.json", meta)
        summary = self._evaluate(meta, skill, "train", self.config["training_target"])
        entry.update(status="complete", summary=summary)
        self._save_state(state)
        return {"candidate_id": cid, "evaluations_used": len(state["candidates"]),
                "evaluations_allowed": self.config["max_train_evaluations"], **summary}

    def _training_question(self, qid: str) -> dict:
        allowed = {q["question_id"]: q for q in self.questions("train")}
        if qid not in allowed:
            raise ValueError("Question is not in the allowed training partition")
        return allowed[qid]

    def act(self, state: dict, action: dict) -> dict:
        """The complete optimizer tool boundary. No path or Python execution tool."""
        if set(action) != {"action", "args"} or not isinstance(action["args"], dict):
            raise ValueError('Return exactly {"action": "tool_name", "args": {...}}')
        name, args = action["action"], action["args"]
        directory = self._session_path(state["session_id"])
        max_chars = self.config["max_tool_text_chars"]

        def slice_text(text: str) -> dict:
            offset, length = args.get("offset", 0), args.get("length", max_chars)
            if type(offset) is not int or type(length) is not int or offset < 0 or length < 1:
                raise ValueError("offset must be nonnegative and length positive integers")
            end = min(len(text), offset + min(length, max_chars))
            return {"text": text[offset:end], "offset": offset, "next_offset": end if end < len(text) else None,
                    "total_characters": len(text)}

        if name == "list_training":
            return {"questions": [{"question_id": q["question_id"], "case_id": q["case_id"],
                                    "stage": q["abf_stage"], "question": q["question"]}
                                   for q in self.questions("train")]}
        if name == "inspect_train":
            q = self._training_question(args["question_id"])
            return {"question": q, "sources": self.dataset.for_question(self.dataset.sources, q["question_id"]),
                    "inherited_error_checks": self.dataset.for_question(self.dataset.errors, q["question_id"]),
                    "local_error_checks": self.dataset.for_question(self.dataset.local_errors, q["question_id"])}
        if name == "read_scenario":
            case = args["case_id"]
            if case not in self.split["train"]:
                raise ValueError("Scenario is not in the allowed training partition")
            return {"case_id": case, **slice_text(self.dataset.packets[case])}
        if name == "read_skill":
            return {"revision": state["revision"], "text": (directory / f"revisions/r{state['revision']:03d}.md").read_text(encoding="utf-8")}
        if name == "measure_skill" and self._feedback_enabled():
            return measure_skill(args["text"], self.config["max_skill_words"])
        if name == "write_skill":
            receipt = None
            if state["condition"] == "S6":
                if not self._feedback_enabled():
                    raise DoctrineGateError("S6 requires the bounded feedback_v1 skill-length policy")
                receipt = self._doctrine_gate(state).submit(state, args)
                if not receipt["compliant"]:
                    return {"tool_error": "S6 doctrine gate rejected this write; the incumbent is unchanged.",
                            "doctrine_gate": {"compliant": False, "violations": receipt["violations"],
                                              "receipt_file": receipt["receipt_file"]},
                            "instruction": "Read a complete authorized doctrine page again, then resubmit write_skill with cited_doctrine_pages and a brief doctrine_application. Every submission consumes the read window."}
            if self._feedback_enabled():
                result = self._write_with_feedback(state, args["text"], args.get("note", ""), doctrine_receipt=receipt)
                if receipt is not None:
                    result["doctrine_gate"] = {"compliant": True, "cited_doctrine_pages": receipt["cited_doctrine_pages"],
                                               "receipt_file": receipt["receipt_file"]}
                return result
            skill = self._skill(args["text"])
            current = (directory / f"revisions/r{state['revision']:03d}.md").read_text(encoding="utf-8")
            if skill == current:
                return {"revision": state["revision"], "changed": False}
            # The action turn is stable across a resumed pending action.
            revision = state["turn"]
            if revision < 1:
                raise ValueError("Skill writes require a numbered agent turn")
            write_text(directory / f"revisions/r{revision:03d}.md", skill)
            state["revision"] = revision
            return {"revision": revision, "skill_words": len(skill.split()), "changed": True,
                    "note": str(args.get("note", ""))}
        if name == "evaluate":
            return self._candidate(state)
        if name == "read_feedback":
            q = self._training_question(args["question_id"])
            cid = args["candidate_id"]
            if cid not in {c["candidate_id"] for c in state["candidates"]}:
                raise ValueError("Unknown training candidate")
            record_path = self.path / "evaluations/train" / f"{state['session_id']}_{cid}" / \
                self.config["training_target"] / "answers" / f"{q['question_id']}.json"
            if not record_path.exists():
                raise ValueError("This training answer is not available yet")
            record = read_json(record_path)
            return {key: record.get(key) for key in ("question_id", "answer", "judgement", "score", "judge_status")}
        if name in ("search_doctrine", "read_doctrine"):
            if state["condition"] not in {"S4", "S6"}:
                raise ValueError("Doctrine access is disabled in this condition")
            if name == "search_doctrine":
                terms = set(re.findall(r"\w+", str(args["query"]).lower()))
                if not terms:
                    raise ValueError("Supply a nonempty doctrine query")
                matches = []
                for page in self.doctrine["pages"]:
                    text = page["text"].lower()
                    hits = sum(text.count(term) for term in terms)
                    if hits:
                        start = max(0, min(text.find(term) for term in terms if term in text) - 150)
                        matches.append((hits, {"pdf_page": page["pdf_page"], "printed_page": page["printed_page"],
                                               "snippet": page["text"][start:start + 1400]}))
                matches.sort(key=lambda item: (-item[0], item[1]["pdf_page"]))
                return {"matches": [p for _, p in matches[:8]], "available_pages": self.doctrine["source"]["available_pdf_pages"]}
            try:
                if state["condition"] == "S6" and type(args.get("pdf_page")) is not int:
                    raise ValueError("pdf_page must be an integer authorized PDF page ID")
                page = next((p for p in self.doctrine["pages"] if p["pdf_page"] == args["pdf_page"]), None)
                if page is None or (state["condition"] == "S6" and page["pdf_page"] not in self.doctrine["source"]["available_pdf_pages"]):
                    raise ValueError("Page is outside the fixed authorized doctrine excerpt")
                result = {"pdf_page": page["pdf_page"], "printed_page": page["printed_page"], **slice_text(page["text"])}
            except (ValueError, KeyError, TypeError) as exc:
                if state["condition"] == "S6":
                    self._doctrine_gate(state).record_read(state, args, error=str(exc))
                raise
            if state["condition"] == "S6":
                result["doctrine_gate"] = self._doctrine_gate(state).record_read(state, args, result)
            return result
        if name == "finish":
            return {"finished": True, "summary": str(args.get("summary", ""))}
        raise ValueError(f"Unknown action: {name}")

    def _trim_history(self, messages: list[dict]) -> list[dict]:
        """Keep the instruction and task, then the newest whole action/result pairs."""
        messages = deepcopy(messages)
        cap = self.config["max_optimizer_history_chars"]
        while len(messages) > 4 and sum(len(m["content"]) for m in messages) > cap:
            # The initial feedback may be a standalone third user message.
            if messages[2]["role"] == "assistant" and len(messages) > 3:
                del messages[2:4]
            else:
                del messages[2]
        return messages

    def _mock_action(self, state: dict) -> dict:
        q = self.questions("train")[0]
        skill = (self._session_path(state["session_id"]) / "revisions/r000.md").read_text(encoding="utf-8")
        steps = [{"action": "list_training", "args": {}},
                 {"action": "inspect_train", "args": {"question_id": q["question_id"]}},
                 {"action": "read_scenario", "args": {"case_id": q["case_id"], "length": 500}}]
        if state["condition"] == "S4":
            steps += [{"action": "search_doctrine", "args": {"query": "mission analysis"}},
                      {"action": "read_doctrine", "args": {"pdf_page": self.doctrine["pages"][0]["pdf_page"], "length": 500}}]
        write_args = {"text": skill + "\nMOCK revision: check that the response matches the current task.\n", "note": "Offline workflow exercise"}
        if state["condition"] == "S6":
            page = self.doctrine["pages"][0]
            width = self.config["max_tool_text_chars"]
            steps += [{"action": "search_doctrine", "args": {"query": "mission analysis"}}]
            steps += [{"action": "read_doctrine", "args": {"pdf_page": page["pdf_page"], "offset": start, "length": width}}
                      for start in range(0, len(page["text"]), width)]
            write_args.update(cited_doctrine_pages=[page["pdf_page"]],
                              doctrine_application="The retrieved planning procedure supports checking the analytical task before constructing the response; this mock revision makes that check explicit.")
        steps += [{"action": "write_skill", "args": write_args},
                  {"action": "evaluate", "args": {}}, {"action": "finish", "args": {"summary": "MOCK demonstration completed"}}]
        return steps[min(state["turn"], len(steps) - 1)]

    def optimize(self, optimizers=None, repetitions=None, conditions=None) -> dict:
        declared = self.refinement_conditions()
        conditions = list(declared) if conditions is None else conditions
        if (not isinstance(conditions, (list, tuple)) or not conditions
                or any(not isinstance(c, str) for c in conditions)
                or len(conditions) != len(set(conditions)) or not set(conditions) <= set(declared)):
            raise ValueError("Requested optimization conditions must be distinct declared refinement conditions")
        schedule = [(o, r, c) for o, r in self._combinations(optimizers, repetitions) for c in conditions]
        random.Random(self.config["order_seed"] + 1).shuffle(schedule)
        completed = []
        for optimizer, repetition, condition in schedule:
            sid = artifact_id(condition, optimizer, repetition)
            state_path = self._session_path(sid) / "state.json"
            if self.config.get("optimizer_protocol") != "v2" and (not state_path.exists() or read_json(state_path)["status"] != "complete"):
                raise ValueError("This unfinished study uses an earlier optimizer protocol; use its original release or a new study.")
            state = read_json(state_path) if state_path.exists() else self._new_session(optimizer, repetition, condition)
            if state["status"] == "complete":
                completed.append(sid)
                continue
            message(f"Optimizing {sid}: action {state['turn']}/{self.config['max_optimizer_turns']}, "
                    f"{len(state['candidates'])}/{self.config['max_train_evaluations']} candidate evaluations")
            transcript = self._session_path(sid) / "transcript.jsonl"
            logged_turns = {event["turn"]: event for line in transcript.read_text(encoding="utf-8").splitlines() if line.strip() for event in [json.loads(line)]} if transcript.exists() else {}
            if not state.get("initial_feedback_added"):
                if state["candidates"] and state["candidates"][0]["status"] == "complete":
                    candidate = state["candidates"][0]
                    baseline = {"candidate_id": candidate["candidate_id"], "evaluations_used": 1,
                                "evaluations_allowed": self.config["max_train_evaluations"], **candidate["summary"]}
                else:
                    baseline = self._candidate(state, trigger="seed")
                already_present = any(m["role"] == "user" and m["content"].startswith('{"initial_training_result":') for m in state["messages"])
                if not already_present:
                    state["messages"].append({"role": "user", "content": json.dumps({"initial_training_result": baseline, "budget": self._budget(state)})})
                state["initial_feedback_added"] = True
                self._save_state(state)
            while state["status"] == "running":
                if state.get("pending") is None:
                    if not state.get("stop_reason"):
                        if state["turn"] >= self.config["max_optimizer_turns"]:
                            state["stop_reason"] = "action_budget"
                        elif len(state["candidates"]) >= self.config["max_train_evaluations"]:
                            state["stop_reason"] = "evaluation_budget"
                    if state.get("stop_reason"):
                        self._finish_session(state)
                        break
                    messages = self._trim_history(state["messages"])
                    output_cap = (self.config["skill_repair_max_output_tokens"]
                                  if self._feedback_enabled() and state.get("retry_output_limit") else
                                  self.config["optimizer_max_output_tokens"])
                    response = self._complete(optimizer, messages, "optimizer",
                                              {"artifact_id": sid, "turn": state["turn"] + 1},
                                              json.dumps(self._mock_action(state)), max_tokens=output_cap)
                    state["turn"] += 1
                    state["messages"].append({"role": "assistant", "content": response.text})
                    state["pending"] = {"response": response.text, "completion": completion_metadata(response),
                                        "revision_before": state["revision"]}
                    self._save_state(state)
                pending = state["pending"]
                # If interruption occurred after a transcript append, its result
                # is authoritative; avoid replaying an already logged action.
                prior = logged_turns.get(state["turn"])
                if prior is not None:
                    action, result = prior["action"], prior["result"]
                    state["revision"] = prior["revision_after"]
                    for key, value in prior.get("constraint_state", {}).items():
                        state[key] = value
                else:
                    try:
                        state["retry_output_limit"] = False
                        if pending["completion"].get("finish_reason") in LENGTH_FINISHES:
                            state["retry_output_limit"] = self._feedback_enabled()
                            raise ValueError("Truncated optimizer response")
                        action = json_object(pending["response"])
                        result = self.act(state, action)
                    except (ValueError, KeyError, TypeError, AttributeError) as exc:
                        action = None
                        result = {"tool_error": str(exc), "instruction": "Choose a valid action and arguments."}
                    if self._feedback_enabled():
                        # A broken action envelope gets at most two correction
                        # turns, all charged to the original action cap. A
                        # parsed write with count feedback follows its separate
                        # proposal policy and can still be normalized safely.
                        state["invalid_action_streak"] = (state.get("invalid_action_streak") or 0) + 1 if action is None else 0
                        if state["invalid_action_streak"] > self.config["skill_repair_attempts"]:
                            state["stop_reason"] = "invalid_action_allowance"
                    result["budget"] = self._budget(state)
                    event = {
                        "time_utc": now(), "turn": state["turn"], "action": action,
                        "raw_response": pending["response"], "completion": pending["completion"],
                        "result": result, "mock": self.mock,
                        "revision_before": pending.get("revision_before"),
                        "revision_after": state["revision"],
                        "active_skill_file": f"sessions/{sid}/revisions/r{state['revision']:03d}.md",
                        "evaluated_candidate_ids": [c["candidate_id"] for c in state["candidates"]
                                                    if c["status"] == "complete"],
                        "constraint_state": {key: deepcopy(state.get(key)) for key in
                            (("pending_skill", "length_rejections", "retry_output_limit", "invalid_action_streak", "stop_reason") +
                             (("doctrine_gate",) if state["condition"] == "S6" else ()))}}
                    append_jsonl(transcript, event)
                    logged_turns[state["turn"]] = event
                message(f"{sid} | action {state['turn']}: {(action or {}).get('action', 'invalid action')} | "
                        f"revision r{state['revision']:03d} | {len(state['candidates'])} evaluated/planned candidates")
                state["messages"].append({"role": "user", "content": json.dumps(result, ensure_ascii=False)})
                state["pending"] = None
                if result.get("finished"):
                    state["stop_reason"] = "agent_finish"
                self._save_state(state)
            completed.append(sid)
        return {"completed_sessions": completed, "mock": self.mock}

    def _budget(self, state: dict) -> dict:
        current = next((c for c in state["candidates"] if c["revision"] == state["revision"]), None)
        return {"actions_remaining": max(0, self.config["max_optimizer_turns"] - state["turn"]),
                "training_evaluations_remaining": max(0, self.config["max_train_evaluations"] - len(state["candidates"])),
                "active_revision_evaluated": bool(current and current["status"] == "complete")}

    def _finish_session(self, state: dict) -> None:
        """Evaluate an outstanding last revision within the original evaluation cap.

        No extra optimizer call; no validation feedback. The same candidate is
        resumed if the coordinator is interrupted during this evaluation.
        """
        if self._feedback_enabled():
            self._finish_pending_skill(state)
        current = next((c for c in state["candidates"] if c["revision"] == state["revision"]), None)
        if (current and current["status"] == "pending") or (
                current is None and len(state["candidates"]) < self.config["max_train_evaluations"]):
            message(f"{state['session_id']} | evaluating final outstanding revision within budget")
            state["terminal_evaluation"] = self._candidate(state, trigger="terminal_revision")
        current = next((c for c in state["candidates"] if c["revision"] == state["revision"]), None)
        if current and current.get("evaluation_trigger") == "terminal_revision" and current["status"] == "complete":
            state["terminal_evaluation"] = {"candidate_id": current["candidate_id"], **current["summary"]}
        seed_text = (self._session_path(state["session_id"]) / "revisions/r000.md").read_text(encoding="utf-8")
        revised = [c for c in state["candidates"] if c["status"] == "complete" and c["revision"] != 0 and
                   (self._session_path(state["session_id"]) / f"revisions/r{c['revision']:03d}.md").read_text(encoding="utf-8") != seed_text]
        state["distinct_revised_evaluations"] = len(revised)
        state["optimization_outcome"] = "revised_candidate_evaluated" if revised else "seed_only"
        if state["condition"] == "S6":
            state["doctrine_compliance"] = self._doctrine_gate(state).summary()
        state["status"] = "complete"
        self._save_state(state)
        message(f"{state['session_id']} | {state['stop_reason']} | {state['optimization_outcome']}")

    def _required_sessions(self) -> list[str]:
        return self.expected_sessions()

    def expected_sessions(self) -> list[str]:
        return [artifact_id(c, o, r) for o, r in self._combinations() for c in self.refinement_conditions()]

    def select(self) -> dict:
        """Only the coordinator sees validation; the agent has already stopped."""
        for sid in self._required_sessions():
            path = self._session_path(sid) / "state.json"
            if not path.exists() or read_json(path)["status"] != "complete":
                raise ValueError("Finish every planned optimization session before validation selection")
        selected = []
        for sid in self._required_sessions():
            final_path = self._artifact_path(sid) / "artifact.json"
            if final_path.exists():
                selected.append(sid)
                continue
            state = read_json(self._session_path(sid) / "state.json")
            candidates = []
            for entry in state["candidates"]:
                if entry["status"] != "complete":
                    continue
                directory = self._session_path(sid) / "candidates" / entry["candidate_id"]
                meta = read_json(directory / "artifact.json")
                skill = (directory / "skill.md").read_text(encoding="utf-8")
                message(f"Validating {meta['artifact_id']}")
                summary = self._evaluate(meta, skill, "validation", self.config["training_target"])
                if not self.mock and summary["n_scored"] == 0:
                    raise RuntimeError("Validation produced no scorable answers; selection is unavailable. Inspect judge outputs.")
                candidates.append({"candidate_id": entry["candidate_id"], "artifact_id": meta["artifact_id"],
                                   "revision": entry["revision"], "skill_words": len(skill.split()),
                                   "summary": summary})
            if not candidates:
                raise RuntimeError(f"No completed candidates for {sid}")
            winner = min(candidates, key=lambda c: (-c["summary"]["selection_utility"], c["skill_words"], c["candidate_id"]))
            chosen = self._session_path(sid) / "candidates" / winner["candidate_id"] / "skill.md"
            skill = chosen.read_text(encoding="utf-8")
            _, seed_skill = self.artifact(state["seed_artifact_id"])
            selection = {"session_id": sid, "target": self.config["training_target"],
                         "chosen_candidate_id": winner["candidate_id"], "candidates": candidates,
                         "rule": "Highest availability-adjusted scenario/stage-balanced criterion utility; then fewer words; then earlier candidate.",
                         "created_utc": now(), "mock": self.mock}
            write_json(self.path / "selections" / f"{sid}.json", selection)
            self._save_artifact(sid, state["condition"], state["optimizer"], state["repetition"], skill,
                                source="optimized", parent_artifact_id=state["seed_artifact_id"],
                                candidate_id=winner["candidate_id"], selection_file=f"selections/{sid}.json",
                                reuse_seed=state["seed_artifact_id"] if skill == seed_skill else None)
            selected.append(sid)
        return {"selected_artifacts": selected, "mock": self.mock}

    def final_artifacts(self) -> list[str]:
        return self.expected_artifacts()

    def expected_artifacts(self) -> list[str]:
        conditions = self.test_conditions()
        return [artifact_id(c, None, r) for r in range(1, self.config["repetitions"] + 1)
                for c in conditions if c in {"S0", "S5"}] + \
            [artifact_id(c, o, r) for o, r in self._combinations() for c in conditions if c not in {"S0", "S5"}]

    def _reuse(self, artifact: dict, target: str, seed_id: str) -> None:
        """Identical selected seed shares the exact already-sampled test outcomes."""
        source = self.path / "evaluations/test" / seed_id / target
        destination = self.path / "evaluations/test" / artifact["artifact_id"] / target
        original = read_json(source / "cell.json")
        metadata = {key: artifact.get(key) for key in ("artifact_id", "condition", "optimizer", "repetition", "candidate_id")}
        write_json(destination / "cell.json", {**original, **metadata, "reused_from": str(source.relative_to(self.path))})
        for path in (source / "answers").glob("*.json"):
            record = read_json(path)
            write_json(destination / "answers" / path.name,
                       {**record, **metadata, "reused_from": str(path.relative_to(self.path))})
        if (source / "summary.json").exists():
            write_json(destination / "summary.json", {
                **read_json(source / "summary.json"), **metadata,
                "cell_path": str(destination / "cell.json"),
                "reused_from": str(source.relative_to(self.path))})

    def evaluate(self) -> dict:
        if not self.config.get("test_enabled"):
            raise ValueError("Test evaluation is disabled in this pilot configuration")
        artifacts = self.final_artifacts()
        if any(not (self._artifact_path(a) / "artifact.json").exists() for a in artifacts):
            raise ValueError("Construct, optimize and select all planned skills before opening the test partition")
        schedule = [(aid, target) for aid in artifacts for target in self.config["targets"]]
        random.Random(self.config["order_seed"] + 2).shuffle(schedule)
        planned = []
        for aid, target in schedule:
            meta, _ = self.artifact(aid)
            planned.append({**{key: meta.get(key) for key in
                                ("artifact_id", "condition", "optimizer", "repetition", "candidate_id")},
                            "target": target, "phase": "test", "mock": self.mock})
        plan_path = self.path / "test_plan.json"
        if not plan_path.exists():
            write_json(plan_path, {"cells": planned,
                                  "questions": [{"question_id": q["question_id"], "case_id": q["case_id"],
                                                 "stage": q["abf_stage"]} for q in self.questions("test")],
                                  "mock": self.mock, "created_utc": now()})
        completed = set()
        for aid, target in schedule:
            if (aid, target) in completed:
                continue
            artifact, skill = self.artifact(aid)
            message(f"Testing {aid} on {target} | cell {len(completed) + 1}/{len(schedule)}")
            if artifact.get("reuse_seed") and artifact["reuse_seed"] in artifacts:
                seed = artifact["reuse_seed"]
                if (seed, target) not in completed:
                    meta, seed_skill = self.artifact(seed)
                    self._evaluate(meta, seed_skill, "test", target)
                    completed.add((seed, target))
                self._reuse(artifact, target, seed)
            else:
                self._evaluate(artifact, skill, "test", target)
            completed.add((aid, target))
        return {"test_cells": len(completed), "mock": self.mock}

    def _pilot_schedule(self) -> list[tuple[str, str]]:
        if self.config.get("test_enabled") or not self.config.get("pilot_check_enabled"):
            return []
        return [(artifact_id(condition, optimizer, repetition), target)
                for repetition in range(1, self.config["repetitions"] + 1)
                for target in self.config["targets"]
                for condition, optimizer in ([(c, None) for c in self.shared_conditions()] +
                    ([(c, target) for c in self.refinement_conditions()] if target in self.config["optimizers"] else []))]

    def pilot_check(self) -> dict:
        """Paid integration check on validation tasks only, never test questions."""
        schedule = self._pilot_schedule()
        if not schedule:
            raise ValueError("Pilot checks require pilot_check_enabled and test_enabled=false")
        if any(not (self._artifact_path(aid) / "artifact.json").exists() for aid in self.final_artifacts()):
            raise ValueError("Select all planned skills before running the pilot checks")
        cells = []
        for index, (aid, target) in enumerate(schedule, 1):
            artifact, skill = self.artifact(aid)
            message(f"Pilot validation-only check {index}/{len(schedule)}: {aid} on {target}")
            summary = self._evaluate(artifact, skill, "pilot", target)
            cells.append(summary)
        sessions = []
        for sid in self._required_sessions():
            state = read_json(self._session_path(sid) / "state.json")
            events = [json.loads(line) for line in (self._session_path(sid) / "transcript.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
            selection = read_json(self.path / "selections" / f"{sid}.json")
            sessions.append({"session_id": sid, "stop_reason": state.get("stop_reason"),
                             "actions": state["turn"], "invalid_actions": sum(bool(e["result"].get("tool_error")) for e in events),
                             "evaluated_candidates": len([c for c in state["candidates"] if c["status"] == "complete"]),
                             "distinct_revised_evaluations": state.get("distinct_revised_evaluations", 0),
                             "selected_candidate": selection["chosen_candidate_id"],
                             "validation_candidates": len(selection["candidates"]),
                             "training_coverage": [c.get("summary", {}).get("coverage") for c in state["candidates"]],
                             "validation_coverage": [c.get("summary", {}).get("coverage") for c in selection["candidates"]]})
        # A seed retained by validation is legitimate; not evaluating any changed
        # candidate is instead a failed integration check for this pilot.
        checks = {"all_sessions_evaluated_revision": all(s["distinct_revised_evaluations"] > 0 for s in sessions),
                  "all_pilot_cells_scored": all(c["n_scored"] == c["n_planned"] for c in cells),
                  "all_training_and_validation_scored": all(v == 1 for s in sessions for v in s["training_coverage"] + s["validation_coverage"]),
                  "no_test_calls": not (self.path / "evaluations/test").exists()}
        result = {"mock": self.mock, "purpose": "integration only; not test evidence", "sessions": sessions,
                  "cells": cells, "checks": checks, "ready_for_full_study": not self.mock and all(checks.values())}
        write_json(self.path / "pilot_summary.json", result)
        message(f"Pilot checks: {'PASS' if result['ready_for_full_study'] else 'REVIEW REQUIRED'} (see pilot_summary.json)")
        return result

    def preflight(self) -> dict:
        """Offline checks only; no account access or endpoint availability claim."""
        _check_config(self.config, self.models, self.split, self.dataset)
        profiles = []
        used = {*self.config["optimizers"], *self.config["targets"], self.config["training_target"], self.config["judge"]}
        for alias in sorted(used):
            spec = self.models[alias]
            # Exercise request serialization without submitting or reading keys.
            LLMClient._request(spec, [{"role": "system", "content": "preflight"},
                                     {"role": "user", "content": "preflight"}], None)
            key_path = Path(spec.get("api_key_file", ""))
            if not key_path.is_absolute():
                key_path = self.key_root / key_path
            available = (key_path.is_file() and key_path.stat().st_size > 0) or bool(os.environ.get(spec.get("api_key_env", "")))
            profiles.append({"alias": alias, "model": spec["model"], "base_url": spec["base_url"],
                             "key_available": available, "route": spec.get("parameters", {}).get("provider", {})})
        return {"offline": True, "mock": self.mock, "profiles": profiles,
                "questions": {p: len(self.questions(p)) for p in ("train", "validation", "test")},
                "doctrine_pages": len(self.doctrine["pages"]),
                "message": "Input/configuration checks only. Run the small paid pilot to test actual account/model access."}

    def status(self) -> dict:
        states = [read_json(p) for p in (self.path / "sessions").glob("*/state.json")]
        records = Counter()
        for path in (self.path / "evaluations").glob("*/*/*/answers/*.json"):
            record = read_json(path)
            records[f"{record['phase']}:{record.get('judge_status', 'pending')}"] += 1
        return {"study": str(self.path), "mock": self.mock,
                "artifacts_present": len(list((self.path / "artifacts").glob("*/artifact.json"))),
                "artifacts_planned": len(self.final_artifacts()),
                "sessions_complete": sum(s["status"] == "complete" for s in states),
                "sessions_planned": len(self._required_sessions()),
                "candidate_evaluations": sum(len(s["candidates"]) for s in states),
                "answers_by_phase_and_status": dict(records), "costs": self.costs()}

    def costs(self) -> dict:
        totals = {"provider_reported_usd": 0.0, "rate_estimated_usd": 0.0,
                  "attempts_with_unknown_cost": 0, "http_attempts": 0}
        pending = set()
        by_purpose = {}
        for event in read_logs(self.path / "logs/api.jsonl.gz"):
            key = (event["call_id"], event["attempt"])
            if event["event"] == "request":
                pending.add(key)
                continue
            if event["event"] not in ("response", "error"):
                continue
            pending.discard(key)
            totals["http_attempts"] += 1
            cost = event.get("cost_usd")
            if cost is None:
                totals["attempts_with_unknown_cost"] += 1
            else:
                bucket = "provider_reported_usd" if event.get("cost_source") == "reported" else "rate_estimated_usd"
                totals[bucket] += cost
                by_purpose[event["purpose"]] = by_purpose.get(event["purpose"], 0.0) + cost
        return {**totals, "known_cost_usd": totals["provider_reported_usd"] + totals["rate_estimated_usd"],
                "requests_without_logged_outcome": len(pending), "known_cost_by_purpose": by_purpose,
                "mock": self.mock,
                "note": "Estimates are not invoices. Missing usage and interrupted submissions are not zero-cost calls."}

    def estimate(self) -> dict:
        """Transparent work counts, with an explicitly assumed token-cost scenario."""
        cfg = self.config
        n_opt, n_target, reps = len(cfg["optimizers"]), len(cfg["targets"]), cfg["repetitions"]
        train, validation, test = (len(self.questions(p)) for p in ("train", "validation", "test"))
        refinements = self.refinement_conditions()
        sessions = len(refinements) * n_opt * reps
        seed_calls_per_optimizer = (0 if "S6" in refinements else
                                    2 * reps * (1 + (cfg["skill_repair_attempts"] if self._feedback_enabled() else 0)))
        optimizer_calls_per_optimizer = len(refinements) * reps * cfg["max_optimizer_turns"] + seed_calls_per_optimizer
        train_answers = sessions * cfg["max_train_evaluations"] * train
        validation_answers = sessions * cfg["max_train_evaluations"] * validation
        cells = len(self.expected_artifacts()) * n_target if cfg.get("test_enabled") else 0
        direct_answers = reps * n_target * test if cfg.get("test_enabled") and "S5" in self.test_conditions() else 0
        test_answers = cells * test
        pilot_schedule = self._pilot_schedule()
        pilot_answers = len(pilot_schedule) * validation
        pilot_direct_answers = sum(aid.startswith("S5_") for aid, _ in pilot_schedule) * validation
        total = train_answers + validation_answers + test_answers + pilot_answers
        # A reproducible sensitivity scenario, not a prediction from tokenization.
        # Long scenario packets dominate judge/target context. Printed assumptions
        # can be replaced with measured pilot usage before committing the budget.
        typical_input = mean(len(self.dataset.packets[q["case_id"]]) / 4 for q in self.dataset.questions)
        doctrine_input = len(self.doctrine_text()) / 4
        def rates(alias):
            price = self.models[alias].get("pricing", {}).get("standard", {})
            return price["tiers"][0] if "tiers" in price else price
        train_rate = rates(cfg["training_target"])
        target_rate = {k: rates(k) for k in cfg["targets"]}
        judge_rate = rates(cfg["judge"])
        scenarios = []
        for label, target_output, judge_output, optimizer_output in (("short_output_assumption", 800, 1200, 1200),
                                                                     ("longer_output_assumption", 2000, 4000, 2500)):
            input_tokens = typical_input + 3000
            development_cost = (train_answers + validation_answers) * (input_tokens * float(train_rate["input"]) + target_output * float(train_rate["output"])) / 1e6
            test_cost = sum((test_answers / n_target) * (input_tokens * float(p["input"]) + target_output * float(p["output"])) / 1e6 for p in target_rate.values())
            # S5 supplies the unabridged fixed excerpt on every test question.
            test_cost += sum((direct_answers / n_target) * doctrine_input * float(p["input"]) / 1e6
                             for p in target_rate.values())
            test_cost += sum(validation * ((input_tokens + (doctrine_input if aid.startswith("S5_") else 0)) * float(target_rate[target]["input"]) + target_output * float(target_rate[target]["output"])) / 1e6
                             for aid, target in pilot_schedule)
            judge_cost = total * ((input_tokens + target_output + 4000) * float(judge_rate["input"]) + judge_output * float(judge_rate["output"])) / 1e6
            optimizer_cost = sum(optimizer_calls_per_optimizer *
                                 (30000 * float(rates(o)["input"]) + optimizer_output * float(rates(o)["output"])) / 1e6
                                 for o in cfg["optimizers"])
            scenarios.append({"label": label, "target_output_tokens_assumed": target_output,
                              "judge_output_tokens_including_reasoning_assumed": judge_output,
                              "optimizer_input_tokens_assumed": 30000,
                              "optimizer_output_tokens_assumed": optimizer_output,
                              "target_input_tokens_assumed": round(input_tokens),
                              "direct_doctrine_additional_input_tokens_assumed": round(doctrine_input),
                              "uncached_no_retry_usd": round(development_cost + test_cost + judge_cost + optimizer_cost, 2)})
        initial_seed_calls = 0 if "S6" in refinements else 2 * n_opt * reps
        max_seed_repair_calls = initial_seed_calls * (cfg["skill_repair_attempts"] if self._feedback_enabled() else 0)
        result = {"sessions": sessions, "initial_seed_calls": initial_seed_calls,
                "max_seed_repair_calls": max_seed_repair_calls,
                "max_seed_calls_including_repairs": initial_seed_calls + max_seed_repair_calls,
                "max_optimizer_calls": sessions * cfg["max_optimizer_turns"],
                "max_train_answers": train_answers, "max_validation_answers": validation_answers,
                "nominal_test_cells": cells, "max_test_answers": test_answers,
                "direct_doctrine_test_answers": direct_answers,
                "pilot_cells": len(pilot_schedule), "max_pilot_answers": pilot_answers,
                "direct_doctrine_pilot_answers": pilot_direct_answers,
                "max_target_answers": total, "judgements_at_one_attempt_each": total,
                "judge_completion_attempts_at_configured_limit": total * cfg["judge_attempts"],
                "illustrative_cost_scenarios": scenarios,
                "assumptions": ["Scenario characters / 4 is only a token-length approximation, not provider tokenization.",
                                "Historical configured prices; all input uncached; one judge attempt; no transport retries.",
                                "Every session reaches its evaluation/action cap; identical selected seeds can reduce test calls.",
                                "Output/reasoning lengths are assumptions, not measurements or budget guarantees.",
                                "Construction corrections are included at their maximum call count; optimizer corrections use the existing action cap.",
                                "No batch discount is assumed. Use pilot logs and costs before choosing a spending limit."]}
        if not self._feedback_enabled():
            result["one_shot_calls"] = initial_seed_calls
        return result


def demo(output: str | Path) -> dict:
    """Exercise construction, tools, selection, test and reports without a network."""
    from .reporting import report
    output = Path(output).resolve()
    if not (output / "config.yaml").exists():
        initialize(output, PROJECT_ROOT / "configs/pilot.yaml", overrides={
            "name": "MOCK_offline_demo", "mock": True, "test_enabled": True, "pilot_check_enabled": False,
            "optimizers": ["deepseek_v4_flash"],
            "targets": ["deepseek_v4_flash", "qwen35_9b", "gemma4_31b"]})
    study = Study(output)
    if not study.mock:
        raise ValueError("demo refuses to run in a real study directory")
    try:
        study.seed()
        study.optimize()
        study.select()
        study.evaluate()
        result = report(output, bootstrap=100)
        return {"mock": True, "message": "Workflow demonstration only; no scientific model results or paid calls.",
                "study": str(output), "report": result}
    finally:
        study.close()
