"""Plain-file helpers; no database, fingerprints or hidden state."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def read_json(path: str | Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_text(path: str | Path, text: str) -> None:
    """Replace one file atomically, including on Windows."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def write_json(path: str | Path, value: object) -> None:
    write_text(path, json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def append_jsonl(path: str | Path, value: object) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(value, ensure_ascii=False, allow_nan=False) + "\n")


def completion_metadata(result) -> dict:
    """The full response stays in the API journal; records keep useful pointers."""
    fields = ("call_id", "response_id", "model", "provider", "finish_reason", "usage",
              "cost_usd", "cost_source", "latency_seconds")
    return {key: getattr(result, key) for key in fields}


def json_object(text: str) -> dict:
    """Extract one complete, unambiguous JSON action; never repair its contents.

    Model adapters sometimes return prose or Markdown fences around the action.
    Decode complete outer objects rather than splitting on braces inside strings.
    Multiple objects, duplicate keys and incomplete action envelopes are errors.
    """
    def unique_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"Duplicate JSON key: {key}")
            result[key] = value
        return result

    def reject_constant(value):
        raise ValueError(f"Invalid JSON constant: {value}")

    decoder = json.JSONDecoder(object_pairs_hook=unique_keys, parse_constant=reject_constant)
    objects = []
    cursor = 0
    while (start := text.find("{", cursor)) >= 0:
        try:
            value, end = decoder.raw_decode(text, start)
        except json.JSONDecodeError as exc:
            # A broken outer action must not be recovered by executing a nested object.
            if text[start + 1:].lstrip().startswith(('"action"', '"args"')):
                raise ValueError("Incomplete or malformed JSON action") from exc
            cursor = start + 1
            continue
        if isinstance(value, dict):
            objects.append(value)
        cursor = end
    if len(objects) != 1:
        raise ValueError("Expected exactly one complete JSON object")
    action = objects[0]
    if set(action) != {"action", "args"} or not isinstance(action["action"], str) or not isinstance(action["args"], dict):
        raise ValueError('Expected {"action": "tool_name", "args": {...}}')
    return action
