"""MARTIAL's thin adapter to the published HEERBench pointwise judge.

Request construction, evidence validation and score computation are imported
from the bundled upstream implementation. MARTIAL supplies the frozen study
prompt and its own API transport; it does not redefine the scoring rules.
"""
from __future__ import annotations

from typing import Any, Mapping

from ._vendor.heerbench.judge import (
    JudgeRequest, JudgeValidationError, MAX_JUDGE_ATTEMPTS, PROMPT_VERSION,
    SYSTEM_PROMPT, build_judge_api_request, build_judge_request, judge_output_cap,
    mock_judgement, score_judgement, validate_judgement,
)


def build_judge_prompt(contract: JudgeRequest) -> dict[str, str]:
    """Use HEERBench's exact provider-facing system/scenario/task assembly."""
    request = build_judge_api_request(contract, request_id="judgement", model="judge",
                                      max_output_tokens=16384)
    return {"system": request.system, "prefix": request.prefix, "task": request.task}


def build_judge_messages(dataset, question_id: str, answer: str,
                         system_prompt: str | None = None) -> tuple[list[dict[str, str]], JudgeRequest]:
    """Assemble the blinded request with every positive and negative criterion."""
    contract = build_judge_request(
        dataset.by_id[question_id], answer, dataset.judge_sources(question_id),
        dataset.for_question(dataset.errors, question_id),
        dataset.for_question(dataset.local_errors, question_id),
        system_prompt=system_prompt,
    )
    prompt = build_judge_prompt(contract)
    messages = [{"role": "system", "content": prompt["system"]}]
    if prompt["prefix"]:
        messages.append({"role": "user", "content": prompt["prefix"]})
    messages.append({"role": "user", "content": prompt["task"]})
    return messages, contract


def score(raw: str | Mapping[str, Any], request: JudgeRequest) -> dict[str, Any]:
    """Validate an original response, then apply HEERBench's score computation."""
    return score_judgement(validate_judgement(raw, request), request)
