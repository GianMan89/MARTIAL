"""Resumable, bounded-concurrency target generation and blinded judging."""
from __future__ import annotations

from concurrent.futures import CancelledError, FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
from statistics import mean
from threading import Event
from typing import Any, Iterable
from uuid import uuid4

from .data import Dataset, STAGES, build_generation_messages
from .providers import Completion, LLMClient, ProviderError
from .progress import Progress, message, terminal
from .scoring import (JudgeValidationError, PROMPT_VERSION, build_judge_messages,
                      judge_output_cap, mock_judgement, score_judgement, validate_judgement)


class EvaluationError(RuntimeError):
    """An incomplete cell; successfully persisted answers remain resumable."""
    def __init__(self, message: str, summary: dict):
        super().__init__(message)
        self.summary = summary


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _write(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        with temporary.open("w", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _question(question: dict) -> dict:
    return {"question_id": question["question_id"], "case_id": question["case_id"],
            "stage": question.get("abf_stage", question.get("stage"))}


def _completion(value: Completion) -> dict:
    return {key: getattr(value, key) for key in
            ("call_id", "usage", "cost_usd", "cost_source", "response_id", "model",
             "provider", "finish_reason", "latency_seconds")}


def _error(exc: Exception) -> dict:
    # Provider HTTP details are already redacted and journalled by LLMClient.
    return {"type": type(exc).__name__, "message": str(exc),
            "kind": getattr(exc, "kind", None), "status_code": getattr(exc, "status_code", None),
            "call_id": getattr(exc, "call_id", None), "time_utc": _now()}


def _observed(record: dict | None) -> float | None:
    if not record or record.get("generation_status") != "succeeded" or record.get("judge_status") != "succeeded":
        return None
    score = record.get("score") or {}
    value = score.get("criterion_score")
    if not score.get("scoreable") or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value) if 0 <= value <= 1 else None


def summarize(records: Iterable[dict], questions: list[dict]) -> dict:
    """Separate observed performance from availability-adjusted selection utility.

    Selection alone assigns unavailable planned answers zero: first average
    within each (scenario, stage), then scenarios, then equally over A/B/F.
    Public performance averages observed answers and exposes every denominator.
    """
    index = {r["question_id"]: r for r in records}
    planned = [_question(q) for q in questions]
    result: dict[str, Any] = {"n_planned": len(planned), "n_generated": 0, "n_scored": 0,
                              "n_generation_failed": 0, "n_judge_failed": 0, "n_unscorable": 0,
                              "stage_scores": {}}
    for q in planned:
        record = index.get(q["question_id"], {})
        result["n_generated"] += record.get("generation_status") == "succeeded"
        result["n_scored"] += _observed(record) is not None
        result["n_generation_failed"] += record.get("generation_status") == "failed"
        result["n_judge_failed"] += record.get("judge_status") == "failed"
        result["n_unscorable"] += record.get("judge_status") == "unscorable"
    result["coverage"] = result["n_scored"] / len(planned) if planned else 0
    for stage in STAGES:
        selected = [q for q in planned if q["stage"] == stage]
        observed_cases, utilities, count = [], [], 0
        cases = sorted({q["case_id"] for q in selected})
        for case in cases:
            values = [_observed(index.get(q["question_id"])) for q in selected if q["case_id"] == case]
            observed = [v for v in values if v is not None]
            count += len(observed)
            if observed:
                observed_cases.append(mean(observed))
            utilities.append(mean(0 if v is None else v for v in values))
        result["stage_scores"][stage] = {
            "criterion_score": mean(observed_cases) if observed_cases else None,
            "coverage": count / len(selected) if selected else 0,
            "selection_utility": mean(utilities) if utilities else 0,
            "n_planned": len(selected), "n_scored": count,
            "n_planned_cases": len(cases), "n_scored_cases": len(observed_cases)}
    result["selection_utility"] = mean(result["stage_scores"][s]["selection_utility"] for s in STAGES)
    return result


def evaluate_cell(study_dir: Path, dataset: Dataset, client: LLMClient, *,
                  artifact: dict, skill_text: str, target: str, phase: str,
                  questions: list[dict], generator_system: str, judge_system: str,
                  mock: bool = False, concurrency: int = 10, retry_failed: bool = False,
                  judge_attempts: int = 3, judge: str = "gpt6_luna_judge",
                  judge_attempt_scope: str = "invocation", doctrine_text: str = "") -> dict:
    """Evaluate a fixed cell, keeping completed generations across judge failures.

    New studies use ``judge_attempt_scope='total'`` to bound persisted completion
    attempts across resumes. ``'invocation'`` preserves legacy-study behavior.
    Exhausted total-scope judge failures remain missing observations. They do not
    block a mixed cell, but a cell without any valid judgement is not optimized.
    Valid unscorable judgments are terminal. The client owns bounded HTTP retries.
    A provider failure stops new dispatch and drains already-running requests.
    An EvaluationError exposes ``.summary`` and instructions for retrying failures.
    """
    if phase not in {"train", "validation", "test", "pilot"}:
        raise ValueError("phase must be train, validation, test, or pilot")
    if concurrency < 1 or not 1 <= judge_attempts <= 3:
        raise ValueError("concurrency must be positive and judge_attempts must be 1–3")
    if judge_attempt_scope not in {"total", "invocation"}:
        raise ValueError("judge_attempt_scope must be total or invocation")
    directory = Path(study_dir) / "evaluations" / phase / artifact["artifact_id"] / target
    metadata = {key: artifact.get(key) for key in
                ("artifact_id", "condition", "optimizer", "repetition", "candidate_id")}
    metadata.update(phase=phase, target=target, judge=judge, mock=bool(mock))
    cell_path = directory / "cell.json"
    existing_cell = _read(cell_path) if cell_path.exists() else {}
    _write(cell_path, {**metadata, "created_at": existing_cell.get("created_at", _now()),
                       "updated_at": _now(), "questions": [_question(q) for q in questions],
                       "judge_prompt_version": PROMPT_VERSION,
                       "judge_attempt_limit": judge_attempts,
                       "judge_attempt_scope": judge_attempt_scope,
                       **({"judge_attempts_per_invocation": judge_attempts}
                          if judge_attempt_scope == "invocation" else {})})
    stop = Event()
    existing_records = [_read(path) for q in questions
                        if (path := directory / "answers" / f"{q['question_id']}.json").exists()]
    progress = Progress(f"{phase} {artifact['artifact_id']} / {target}", len(questions), existing_records)
    progress.emit(force=True)

    def persist(path: Path, record: dict) -> None:
        record["updated_at"] = _now()
        _write(path, record)

    def exhausted(record: dict) -> bool:
        return (judge_attempt_scope == "total"
                and record.get("generation_status") == "succeeded"
                and record.get("judge_status") == "failed"
                and len(record.get("judge_attempts", [])) >= judge_attempts)

    def worker(question: dict) -> None:
        qmeta = _question(question)
        path = directory / "answers" / f"{qmeta['question_id']}.json"
        record = _read(path) if path.exists() else {
            **metadata, **qmeta, "created_at": _now(), "generation_status": "pending",
            "judge_status": "pending", "judge_attempts": [], "score": None}
        if bool(record.get("mock")) != bool(mock):
            raise ValueError("Mock and real records require separate study directories")
        generated = record.get("generation_status") == "succeeded"
        if terminal(record) or exhausted(record):
            return
        if not retry_failed and "failed" in (record.get("generation_status"), record.get("judge_status")):
            return
        if stop.is_set():
            return
        current_step = "generation" if not generated else "judge"
        try:
            if not generated:
                if mock:
                    record["answer"] = f"MOCK ONLY — no target model was called for {qmeta['question_id']}."
                    record["generation"] = {"mock": True, "call_id": None, "usage": {},
                                            "cost_usd": None, "cost_source": "not_applicable"}
                else:
                    messages = build_generation_messages(dataset, qmeta["question_id"], skill_text,
                                                         system_prompt=generator_system,
                                                         doctrine_text=doctrine_text)
                    completion = client.complete(target, messages, purpose="generation",
                                                 max_tokens=client.models[target].get("max_output_tokens", 4096),
                                                 metadata={**metadata, **qmeta})
                    record["answer"] = completion.text
                    record["generation"] = _completion(completion)
                record.update(generation_status="succeeded", judge_status="pending", score=None)
                persist(path, record)  # A judge failure must never erase the paid generation.
            if stop.is_set():
                return
            current_step = "judge"
            messages, contract = build_judge_messages(dataset, qmeta["question_id"], record["answer"],
                                                      system_prompt=judge_system)
            record["judge_prompt_version"] = contract.prompt_version
            if mock:
                judgement = validate_judgement(mock_judgement(contract), contract)
                record["judge_attempts"].append({"mock": True, "time_utc": _now(),
                                                  "raw_text": json.dumps(judgement, ensure_ascii=False),
                                                  "validation_error": None})
                record["judgement"] = judgement
                record["score"] = score_judgement(judgement, contract)
                record["judge_status"] = record["score"]["judge_status"]
                persist(path, record)
                return
            remaining_attempts = (max(0, judge_attempts - len(record["judge_attempts"]))
                                  if judge_attempt_scope == "total" else judge_attempts)
            if remaining_attempts == 0:
                if record.get("judge_status") != "failed":
                    record["judge_status"] = "failed"
                    persist(path, record)
                return
            for invocation_attempt in range(1, remaining_attempts + 1):
                if stop.is_set():
                    return
                attempt = {"attempt": len(record["judge_attempts"]) + 1,
                           "invocation_attempt": invocation_attempt, "time_utc": _now()}
                try:
                    completion = client.complete(judge, messages, purpose="judge",
                                                 max_tokens=judge_output_cap(contract, client.models[judge]),
                                                 metadata={**metadata, **qmeta, "judge_attempt": attempt["attempt"]})
                except ProviderError as exc:
                    record["judge_attempts"].append({**attempt, "provider_error": _error(exc),
                                                      "raw_text": None, "validation_error": None})
                    raise
                attempt.update(_completion(completion))
                attempt["raw_text"] = completion.text
                try:
                    judgement = validate_judgement(completion.text, contract)
                    score = score_judgement(judgement, contract)
                except JudgeValidationError as exc:
                    attempt["validation_error"] = str(exc)
                    record["judge_attempts"].append(attempt)
                    record["judge_status"] = "failed" if invocation_attempt == remaining_attempts else "pending"
                    persist(path, record)
                    continue
                attempt["validation_error"] = None
                record["judge_attempts"].append(attempt)
                record.update(judgement=judgement, score=score, judge_status=score["judge_status"])
                persist(path, record)
                return
        except Exception as exc:
            record[f"{current_step}_status"] = "failed"
            record.setdefault("failures", []).append({"step": current_step, **_error(exc)})
            persist(path, record)
            stop.set()
            raise

    iterator = iter(questions)
    errors: list[Exception] = []
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        pending = {}
        def dispatch() -> None:
            while not stop.is_set() and len(pending) < concurrency:
                question = next(iterator, None)
                if question is None:
                    break
                pending[pool.submit(worker, question)] = question["question_id"]
        dispatch()
        while pending:
            finished, _ = wait(pending, timeout=progress.interval, return_when=FIRST_COMPLETED)
            if not finished:
                progress.emit(active=len(pending), waiting=True)
            for future in finished:
                question_id = pending.pop(future)
                try:
                    future.result()
                except CancelledError:
                    pass
                except Exception as exc:
                    errors.append(exc)
                    stop.set()
                path = directory / "answers" / f"{question_id}.json"
                if path.exists():
                    progress.update(_read(path))
            progress.emit(active=len(pending))
            if stop.is_set():
                for future in pending:
                    future.cancel()
            else:
                dispatch()
    progress.emit(force=True)
    records = [_read(path) for q in questions
               if (path := directory / "answers" / f"{q['question_id']}.json").exists()]
    summary = {**metadata, **summarize(records, questions), "updated_at": _now(),
               "cell_path": str(cell_path), "aborted": bool(errors),
               "n_judge_exhausted": sum(exhausted(record) for record in records)}
    _write(directory / "summary.json", summary)
    no_valid_judgements = (bool(questions) and summary["n_judge_failed"] == len(questions)
                           and not any(terminal(record) for record in records))
    retryable_judge_failures = summary["n_judge_failed"] - summary["n_judge_exhausted"]
    if errors or summary["n_generation_failed"] or retryable_judge_failures or no_valid_judgements:
        cause = f" First error: {errors[0]}" if errors else ""
        retry_note = ("Fix the cause and rerun with --retry-failed; the total judge-attempt limit remains in force. "
                      if judge_attempt_scope == "total" else "Fix the cause and rerun with --retry-failed. ")
        if judge_attempt_scope == "total" and no_valid_judgements:
            diagnostic = ("No valid judgement was obtained: every planned answer has failed judging. "
                          "The cell cannot supply optimization or selection feedback. Inspect the saved judge "
                          "responses and request configuration; exhausted attempts remain missing and are not reset. ")
        else:
            diagnostic = "Evaluation contains failed generation/judging records; completed answers are saved. "
        error = EvaluationError(diagnostic + retry_note + cause, summary)
        if errors:
            raise error from errors[0]
        raise error
    if summary["n_judge_exhausted"]:
        message(f"[{phase} {artifact['artifact_id']} / {target}] "
                f"{summary['n_judge_exhausted']} judgement(s) exhausted the saved attempt limit; "
                "retained as missing observations with coverage reported.")
    return summary
