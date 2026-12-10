"""Local, auditable retrieval gate for the S6 follow-up condition.

Receipts certify retrieval and citation mechanics only. They do not decide
whether an edit correctly applies doctrine. Every submitted write consumes its
read window, including rejected, empty, unchanged and overlength submissions.
No provider call, semantic judgement or extra optimizer turn is made here.
"""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path

from .length_control import clean_skill
from .util import now, read_json, write_json, write_text


POLICY = "fresh_full_page_before_each_write_v1"
APPLICATION_MAX_WORDS = 120


class DoctrineGateError(ValueError):
    """A proposal lacks the retrieval receipt required for S6 acceptance."""


class DoctrineGate:
    """Per-action files are authoritative across checkpoint interruption gaps."""

    def __init__(self, directory: Path, doctrine: dict):
        self.directory = directory
        self.pages = {p["pdf_page"]: p for p in doctrine["pages"]}
        self.authorized = set(doctrine["source"]["available_pdf_pages"]) & self.pages.keys()

    def _records(self, kind: str) -> list[dict]:
        return [read_json(path) for path in sorted((self.directory / kind).glob("*.json"))]

    def _previous_write(self, turn: int) -> int:
        return max((r["turn"] for r in self._records("doctrine_writes") if r["turn"] < turn), default=0)

    def _save(self, record: dict) -> dict:
        path = self.directory / record["receipt_file"]
        if path.exists():
            existing = read_json(path)
            if {k: v for k, v in existing.items() if k != "created_utc"} != record:
                raise DoctrineGateError("A saved doctrine action cannot be replaced by a different action on the same turn")
            record = existing
        else:
            record = {**record, "created_utc": now()}
            write_json(path, record)
        # Rebuild atomically from the immutable receipts. This avoids duplicate
        # audit lines if a process stops between a receipt and state checkpoint.
        records = self._records("doctrine_reads") + self._records("doctrine_writes")
        records.sort(key=lambda item: (item["turn"], item["event_id"]))
        write_text(self.directory / "retrieval_audit.jsonl", "".join(
            json.dumps(item, ensure_ascii=False, allow_nan=False) + "\n" for item in records))
        return record

    def _valid_span(self, receipt: dict) -> bool:
        if type(receipt.get("pdf_page")) is not int:
            return False
        page = self.pages.get(receipt.get("pdf_page"))
        if not page or page["pdf_page"] not in self.authorized or not page["text"].strip():
            return False
        start, end = receipt.get("offset"), receipt.get("end_offset")
        return (receipt.get("successful") is True and type(start) is int and type(end) is int
                and 0 <= start < end <= len(page["text"])
                and receipt.get("total_characters") == len(page["text"])
                and bool(receipt.get("text", "").strip())
                and receipt["text"] == page["text"][start:end])

    def _window(self, after: int, before: int) -> tuple[list[dict], list[int]]:
        reads = [r for r in self._records("doctrine_reads")
                 if after < r["turn"] < before and self._valid_span(r)]
        complete = []
        for page_id in sorted(self.authorized):
            cursor = 0
            spans = sorted((r["offset"], r["end_offset"]) for r in reads if r["pdf_page"] == page_id)
            for start, end in spans:
                if start > cursor:
                    break
                cursor = max(cursor, end)
            if self.pages[page_id]["text"].strip() and cursor == len(self.pages[page_id]["text"]):
                complete.append(page_id)
        return reads, complete

    def restore(self, state: dict) -> None:
        writes = [r for r in self._records("doctrine_writes") if r["turn"] <= state["turn"]]
        latest = max(writes, key=lambda r: r["turn"], default=None)
        last = latest["turn"] if latest else 0
        reads, complete = self._window(last, state["turn"] + 1)
        state["doctrine_gate"] = {
            "policy": POLICY, "last_write_turn": last,
            "read_receipts": [r["receipt_file"] for r in reads],
            "complete_fresh_pages": complete,
            "last_submission": ({"turn": latest["turn"], "compliant": latest["compliant"],
                                 "receipt_file": latest["receipt_file"]} if latest else None),
        }

    def record_read(self, state: dict, args: dict, result: dict | None = None,
                    *, error: str | None = None) -> dict:
        if state["turn"] < 1:
            raise DoctrineGateError("Doctrine reads require a numbered agent turn")
        result = result or {}
        text = result.get("text", "")
        offset = result.get("offset", args.get("offset", 0))
        record = {
            "event_id": f"read:{state['turn']:03d}", "event": "read_doctrine",
            "receipt_file": f"doctrine_reads/r{state['turn']:03d}.json",
            "session_id": state["session_id"], "condition": "S6", "turn": state["turn"],
            "policy": POLICY, "args": deepcopy(args), "pdf_page": result.get("pdf_page", args.get("pdf_page")),
            "printed_page": result.get("printed_page"), "offset": offset,
            "end_offset": offset + len(text) if type(offset) is int else None,
            "total_characters": result.get("total_characters"), "text": text,
            "successful": error is None and bool(text.strip()), "error": error,
        }
        record["successful"] = self._valid_span(record)
        record["full_page"] = (record["successful"] and record["offset"] == 0
                               and record["end_offset"] == record["total_characters"])
        self._save(record)
        self.restore(state)
        return {"successful_nonempty_read": record["successful"],
                "complete_fresh_pages": state["doctrine_gate"]["complete_fresh_pages"],
                "fresh_after_write_turn": state["doctrine_gate"]["last_write_turn"],
                "receipt_file": record["receipt_file"]}

    def _submission(self, state: dict, args: dict, turn: int) -> dict:
        previous = self._previous_write(turn)
        reads, complete = self._window(previous, turn)
        pages, application = args.get("cited_doctrine_pages"), args.get("doctrine_application")
        violations = []
        if (not isinstance(pages, list) or not pages or any(type(p) is not int for p in pages)
                or len(pages) != len(set(pages))):
            violations.append("cited_doctrine_pages must be a nonempty list of distinct integer PDF page IDs")
        else:
            if any(p not in self.authorized for p in pages):
                violations.append("Every cited page must belong to the fixed authorized excerpt")
            if any(p not in complete for p in pages):
                violations.append("Every cited page must have been read completely since the preceding write_skill submission")
        if not complete:
            violations.append("At least one fresh, complete, nonempty authorized doctrine page must be read before each write_skill")
        if not isinstance(application, str) or not 0 < len(application.split()) <= APPLICATION_MAX_WORDS:
            violations.append(f"doctrine_application must contain a brief source-to-edit explanation of 1–{APPLICATION_MAX_WORDS} words")
        text = args.get("text")
        if not isinstance(text, str):
            violations.append("Skill text must be a string")
        return {
            "event_id": f"write:{turn:03d}", "event": "write_skill",
            "receipt_file": f"doctrine_writes/w{turn:03d}.json",
            "session_id": state["session_id"], "condition": "S6", "turn": turn,
            "policy": POLICY, "previous_write_turn": previous,
            "submission": deepcopy(args), "proposal_text": clean_skill(text) if isinstance(text, str) else None,
            "cited_doctrine_pages": deepcopy(pages), "doctrine_application": application,
            "read_receipts": [r["receipt_file"] for r in reads], "complete_fresh_pages": complete,
            "source_spans": [{key: r[key] for key in
                              ("turn", "pdf_page", "printed_page", "offset", "end_offset", "total_characters", "text")}
                             for r in reads],
            "compliant": not violations, "violations": violations,
            "scope": "retrieval_compliance_only_not_doctrinal_validity",
        }

    def submit(self, state: dict, args: dict) -> dict:
        if state["turn"] < 1:
            raise DoctrineGateError("Skill writes require a numbered agent turn")
        receipt = self._save(self._submission(state, args, state["turn"]))
        self.restore(state)
        return receipt

    def verify(self, state: dict, proposal: dict, text: str) -> None:
        """Check the original submission before any normalization or activation."""
        receipt = proposal.get("doctrine_gate")
        turn = proposal.get("turn")
        if not isinstance(receipt, dict) or type(turn) is not int or receipt.get("compliant") is not True:
            raise DoctrineGateError("S6 proposal has no successful doctrine retrieval receipt")
        path = self.directory / "doctrine_writes" / f"w{turn:03d}.json"
        if not path.is_file() or read_json(path) != receipt:
            raise DoctrineGateError("S6 proposal does not match its saved doctrine retrieval receipt")
        expected = self._submission(state, receipt.get("submission", {}), turn)
        if {k: v for k, v in receipt.items() if k != "created_utc"} != expected:
            raise DoctrineGateError("S6 proposal retrieval evidence is missing, stale or inconsistent with the authorized source")
        if receipt["proposal_text"] != clean_skill(text):
            raise DoctrineGateError("S6 proposal text differs from the submission authorized by its doctrine retrieval receipt")

    def summary(self) -> dict:
        reads = self._records("doctrine_reads")
        writes = self._records("doctrine_writes")
        return {"policy": POLICY, "read_actions": len(reads),
                "successful_nonempty_read_actions": sum(r["successful"] for r in reads),
                "submitted_writes": len(writes), "compliant_submissions": sum(r["compliant"] for r in writes),
                "rejected_submissions": sum(not r["compliant"] for r in writes),
                "scope": "retrieval_compliance_only_not_doctrinal_validity"}
