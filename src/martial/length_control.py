"""Local skill measurements and a deterministic last-resort word cap.

The scientific constraint is an exact whitespace-separated word count. Token
counts below are explicitly estimates (ceil(characters / 4)), not counts from a
provider's tokenizer and not a second limit. Actual request usage is recorded by
the existing provider journal.

These functions accept extracted Markdown skill text, never an optimizer JSON
envelope. They perform no generation, semantic editing, or benchmark evaluation.
"""
from __future__ import annotations

from bisect import bisect_right
from math import ceil
import re


TOKEN_COUNT_METHOD = "ceil_characters_div_4_estimate_not_model_tokenizer"


def clean_skill(text: str) -> str:
    """Trim outer whitespace and one unambiguous whole Markdown code fence.

Only plain, ``md`` or ``markdown`` fences are removed. Other language tags,
surrounding prose and internally closed fences are retained verbatim. Internal
whitespace and Markdown formatting are preserved; no final newline is added.
    """
    if not isinstance(text, str):
        raise ValueError("Skill text must be a string")
    text = text.strip()
    lines = text.splitlines(keepends=True)
    if len(lines) >= 2:
        opening = re.fullmatch(r"(?P<fence>`{3,}|~{3,})[ \t]*(?:markdown|md)?[ \t]*",
                               lines[0].strip(), flags=re.IGNORECASE)
        if opening:
            fence = opening.group("fence")
            if lines[-1].strip() == fence and not any(
                    line.strip() == fence for line in lines[1:-1]):
                text = "".join(lines[1:-1]).strip()
    return text


def _check_limit(max_words: int) -> None:
    if type(max_words) is not int or max_words < 1:
        raise ValueError("max_words must be a positive integer")


def measure_skill(text: str, max_words: int) -> dict:
    """Return exact word/character counts and a labelled token estimate."""
    _check_limit(max_words)
    text = clean_skill(text)
    words = len(text.split())
    return {
        "words": words,
        "characters": len(text),
        "estimated_tokens": ceil(len(text) / 4),
        "token_count_method": TOKEN_COUNT_METHOD,
        "max_words": max_words,
        "over_by": max(0, words - max_words),
        "nonempty": bool(text),
        "within_limit": 0 < words <= max_words,
    }


def truncate_skill(text: str, max_words: int) -> tuple[str, dict]:
    """Keep a bounded prefix and return an auditable transformation record.

For an overlong skill, first seek the last paragraph boundary or boundary before
the next Markdown list item that retains at least ceil(0.8 * max_words) words.
If none exists, seek the last sentence-punctuation boundary in that same window.
Otherwise cut after exactly max_words whitespace-separated words. The sentence
rule is a punctuation heuristic, not a guarantee of semantic completeness.

All returned text is an original prefix after ``clean_skill``; internal spacing
and line breaks are unchanged. A nonempty input cannot become empty. Empty text
is returned empty and must be handled separately by the caller. No newline is
added to the returned text.
    """
    _check_limit(max_words)
    original = clean_skill(text)
    words = list(re.finditer(r"\S+", original))
    n_original = len(words)
    effective = original
    rule = "unchanged"
    if n_original > max_words:
        cap = words[max_words - 1].end()
        minimum_words = ceil(0.8 * max_words)
        ends = [word.end() for word in words]

        def eligible(position: int) -> bool:
            return position <= cap and minimum_words <= bisect_right(ends, position) <= max_words

        blocks = []
        for match in re.finditer(r"\r?\n[ \t]*\r?\n", original):
            if eligible(match.start()):
                blocks.append((match.start(), "paragraph_boundary"))
        for match in re.finditer(r"\r?\n(?=[ \t]*(?:[-+*]|[0-9]+[.)])[ \t]+)", original):
            if eligible(match.start()):
                blocks.append((match.start(), "list_item_boundary"))
        if blocks:
            cap, rule = max(blocks, key=lambda item: item[0])
        else:
            sentences = [match.end() for match in re.finditer(
                r"[.!?](?:[\"'\u201d\u2019)\]]*)(?=\s|$)", original)
                if eligible(match.end())]
            if sentences:
                cap, rule = max(sentences), "sentence_punctuation_boundary"
            else:
                rule = "word_boundary"
        effective = original[:cap].rstrip()

    n_effective = len(effective.split())
    return effective, {
        "truncated": n_effective < n_original,
        "boundary_rule": rule,
        "max_words": max_words,
        "original_words": n_original,
        "effective_words": n_effective,
        "removed_words": n_original - n_effective,
        "removed_fraction": (n_original - n_effective) / n_original if n_original else 0.0,
        "original_characters": len(original),
        "effective_characters": len(effective),
        "original_estimated_tokens": ceil(len(original) / 4),
        "effective_estimated_tokens": ceil(len(effective) / 4),
        "token_count_method": TOKEN_COUNT_METHOD,
    }
