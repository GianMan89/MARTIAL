from __future__ import annotations

from collections import Counter, defaultdict
from functools import cached_property
import json
from pathlib import Path

from .util import digest, read_jsonl


class Dataset:
    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        self.questions = read_jsonl(self.root / "reference/questions.jsonl")
        self.chains = read_jsonl(self.root / "reference/chains.jsonl")
        self.dependencies = read_jsonl(self.root / "reference/dependencies.jsonl")
        self.sources = read_jsonl(self.root / "reference/sources.jsonl")
        self.errors = read_jsonl(self.root / "reference/error_checks.jsonl")
        self.local_errors = read_jsonl(self.root / "reference/local_error_conditions.jsonl")
        self.by_id = {q["question_id"]: q for q in self.questions}
        self.by_chain = {c["chain_id"]: c for c in self.chains}
        self.parents = {}
        for d in self.dependencies:
            child, parents = d["child_id"], tuple(sorted(d["parent_ids"]))
            if child in self.parents:
                raise ValueError(f"Each child requires exactly one dependency set: {child}")
            if d.get("logic") != "ALL" or not parents or len(parents) != len(set(parents)):
                raise ValueError(f"A dependency requires distinct jointly necessary parents: {child}")
            self.parents[child] = parents
        self.packet_paths = {c: self.root / "model_input/packets" / (c + ".md")
                             for c in {q["case_id"] for q in self.questions}}
        self.packets = {c: p.read_text(encoding="utf-8") for c, p in self.packet_paths.items()}
        self.acceptance = json.loads((self.root / "acceptance.json").read_text(encoding="utf-8"))
        self.documents = read_jsonl(self.root / "provenance/documents.jsonl")

    @cached_property
    def fingerprint(self) -> str:
        """Identify the loaded experimental corpus, independent of packaging."""
        return digest({
            "questions": self.questions,
            "chains": self.chains,
            "dependencies": self.dependencies,
            "sources": self.sources,
            "inherited_errors": self.errors,
            "local_errors": self.local_errors,
            "documents": self.documents,
            "packets": self.packets,
        })

    def for_question(self, records, question_id):
        return [r for r in records if r["question_id"] == question_id]

    def judge_sources(self, question_id):
        """Reference excerpts plus the complete model-visible scenario.

        Full documents are needed to assess extra factual assertions fairly. They
        contain neither reference outcomes nor scoring rubrics. Evaluator-only
        authoritative solution passages retain their separate source scope and
        are never represented as documents available to the generating model.
        """
        question = self.by_id[question_id]
        sources = self.for_question(self.sources, question_id)
        if not question.get("source_fidelity_error_id"):
            return sources
        complete = []
        for doc in sorted((d for d in self.documents if d["case_id"] == question["case_id"]
                           and d.get("model_visible", True)),
                          key=lambda d: d["doc_order"]):
            if doc["text"] not in self.packets[question["case_id"]]:
                raise ValueError("A judge document is not in the model-visible scenario packet")
            complete.append({
                "question_id": question_id,
                "source_link_id": f"{question_id}-DOC{doc['doc_order']:02}",
                "doc_id": f"{doc['case_id']}:D{doc['doc_order']:02}",
                "document_title": doc["title"], "line_start": 1,
                "line_end": len(doc["text"].splitlines()), "source_excerpt": doc["text"],
                "scope": "complete_scenario_document",
            })
        if not complete:
            raise ValueError("Source-fidelity judging requires complete scenario documents")
        return sources + complete

    def chain_nodes(self, chain_id: str) -> set[str]:
        c = self.by_chain[chain_id]
        return set(c["a_ids"] + c["b_ids"] + c["f_ids"])

    def validate(self) -> dict:
        if len(self.by_id) != len(self.questions) or len(self.by_chain) != len(self.chains):
            raise ValueError("Duplicate dataset identifiers")
        ranks = {"A": 0, "B": 1, "F": 2}
        if not self.questions or not self.chains:
            raise ValueError("An experimental corpus requires questions and complete chains")
        for q in self.questions:
            if q.get("abf_stage") not in ranks:
                raise ValueError("Invalid ABF stage")
            if any(not isinstance(q.get(k), str) or not q[k].strip()
                   for k in ("question_id", "case_id", "question", "expected_answer")):
                raise ValueError("Question identifiers, prompt and reference must be nonempty text")
            if q.get("reference_policy", "criterion_based_exemplar") not in {
                    "criterion_based_exemplar", "authoritative_solution"}:
                raise ValueError("Unknown reference policy")
        for case in self.packets:
            if len({q.get("source_corpus", "unspecified") for q in self.questions
                    if q["case_id"] == case}) != 1:
                raise ValueError("A scenario cannot have inconsistent source-corpus assignments")
        for child, parents in self.parents.items():
            if child not in self.by_id or any(p not in self.by_id for p in parents):
                raise ValueError("A dependency refers to an unknown question")
            if self.by_id[child]["abf_stage"] == "A":
                raise ValueError("Identify questions cannot have analytical parents")

        documents = {}
        for doc in self.documents:
            if (doc.get("case_id") not in self.packets or type(doc.get("doc_order")) is not int
                    or doc["doc_order"] < 1 or not isinstance(doc.get("text"), str)
                    or not doc["text"].strip() or type(doc.get("model_visible", True)) is not bool):
                raise ValueError("Invalid source document")
            doc_id = f"{doc['case_id']}:D{doc['doc_order']:02}"
            if doc_id in documents:
                raise ValueError("Duplicate scenario document identifier")
            if doc.get("doc_id", doc_id) != doc_id:
                raise ValueError("Source document identifier disagrees with its scenario/order")
            documents[doc_id] = doc
            if doc.get("model_visible", True) and doc["text"] not in self.packets[doc["case_id"]]:
                raise ValueError("A model-visible document is missing from its scenario packet")
            if not doc.get("model_visible", True) and doc["text"] in self.packets[doc["case_id"]]:
                raise ValueError("An evaluator-only document appears in the model-visible packet")

        source_ids = set()
        source_keys = set()
        authority_questions = set()
        for source in self.sources:
            qid, doc_id = source["question_id"], source["doc_id"]
            if qid not in self.by_id or doc_id not in documents:
                raise ValueError("A source link refers to an unknown question or document")
            doc = documents[doc_id]
            if self.by_id[qid]["case_id"] != doc["case_id"]:
                raise ValueError("Source link crosses a scenario")
            sid = source.get("source_link_id")
            if not isinstance(sid, str) or not sid or sid in source_ids:
                raise ValueError("Duplicate or invalid source link identifier")
            source_ids.add(sid)
            start, end = source["line_start"], source["line_end"]
            lines = doc["text"].splitlines()
            if type(start) is not int or type(end) is not int or not 1 <= start <= end <= len(lines):
                raise ValueError("Source locator is outside its document")
            if "\n".join(lines[start - 1:end]) != source["source_excerpt"]:
                raise ValueError("Source excerpt does not match its recorded document lines")
            scope = source.get("scope", "reference_excerpt")
            if scope not in {"reference_excerpt", "authoritative_reference"}:
                raise ValueError("Invalid reference-source scope")
            if not doc.get("model_visible", True) and scope != "authoritative_reference":
                raise ValueError("Evaluator-only sources must be labelled authoritative_reference")
            if scope == "authoritative_reference":
                authority_questions.add(qid)
            source_keys.add((qid, doc_id, start, end))

        criterion_ids, error_ids = set(), set()
        local_ids = defaultdict(set)
        for error in self.local_errors:
            qid, eid = error["question_id"], error["local_error_id"]
            if qid not in self.by_id or eid in error_ids or not error.get("text"):
                raise ValueError("Invalid local error check")
            error_ids.add(eid)
            local_ids[qid].add(eid)
        for error in self.errors:
            qid, eid = error["question_id"], error["error_link_id"]
            if qid not in self.by_id or eid in error_ids or not error.get("trigger"):
                raise ValueError("Invalid inherited error check")
            if self.by_id[qid].get("source_corpus") not in {None, "ma_bench"}:
                raise ValueError("MA-Bench inherited checks cannot be assigned to another source corpus")
            error_ids.add(eid)
        membership = defaultdict(set)
        for chain in self.chains:
            nodes = self.chain_nodes(chain["chain_id"])
            if len(nodes) != sum(len(chain[k]) for k in ("a_ids", "b_ids", "f_ids")):
                raise ValueError("Duplicate question in a chain")
            for stage, key in (("A", "a_ids"), ("B", "b_ids"), ("F", "f_ids")):
                if not chain[key]:
                    raise ValueError("Incomplete chain " + chain["chain_id"])
                for qid in chain[key]:
                    if qid not in self.by_id:
                        raise ValueError("A chain refers to an unknown question")
                    q = self.by_id[qid]
                    if q["case_id"] != chain["case_id"] or q["abf_stage"] != stage:
                        raise ValueError("Chain stage/scenario mismatch")
                    membership[qid].add(chain["chain_id"])
                    if not set(self.parents.get(qid, ())).issubset(nodes):
                        raise ValueError("A chain omits a jointly required parent")
            relevant = set(chain["f_ids"])
            pending = list(chain["f_ids"])
            while pending:
                for parent in self.parents.get(pending.pop(), ()):
                    if parent not in relevant:
                        relevant.add(parent)
                        pending.append(parent)
            if relevant != nodes:
                raise ValueError("Every chain member must contribute to its conclude task(s)")
            for edge in chain.get("dependencies", []):
                if (edge["child_id"] not in nodes or edge.get("logic") != "ALL"
                        or set(edge["parent_ids"]) != set(self.parents.get(edge["child_id"], ()))):
                    raise ValueError("Chain dependency disagrees with the canonical graph")
        for q in self.questions:
            qid = q["question_id"]
            if qid not in membership or not q["criteria"] or not q["source_refs"]:
                raise ValueError("Question has no complete chain, criteria or sources: " + qid)
            if q.get("reference_policy") == "authoritative_solution" and qid not in authority_questions:
                raise ValueError("An authoritative solution requires an authoritative source reference")
            if q["abf_stage"] != "A" and qid not in self.parents:
                raise ValueError("Missing parent set: " + qid)
            if set(q.get("chain_ids", [])) != membership[qid]:
                raise ValueError("Question membership disagrees with chain records")
            if q.get("source_fidelity_error_id") not in local_ids[qid]:
                raise ValueError("Question lacks its source-fidelity error check")
            if not any(c.get("required", True) for c in q["criteria"]):
                raise ValueError("A question requires a positive assessment criterion")
            for criterion in q["criteria"]:
                cid = criterion.get("criterion_id")
                if (not isinstance(cid, str) or not cid or cid in criterion_ids
                        or not criterion.get("text") or type(criterion.get("required", True)) is not bool):
                    raise ValueError("Duplicate or invalid positive criterion")
                criterion_ids.add(cid)
            for source in q["source_refs"]:
                if (qid, source["doc_id"], source["line_start"], source["line_end"]) not in source_keys:
                    raise ValueError("Question reference has no matching validated source excerpt")
            if q["abf_stage"] == "F" and not any(
                    self.by_id[p]["abf_stage"] == "B" for p in self.parents[qid]):
                raise ValueError("A conclude task requires an assess parent")
            for parent in self.parents.get(qid, ()):
                p = self.by_id[parent]
                if p["case_id"] != q["case_id"] or ranks[p["abf_stage"]] >= ranks[q["abf_stage"]]:
                    raise ValueError("Dependency is cyclic or crosses a scenario")
        return {"valid": True, "questions": len(self.questions), "chains": len(self.chains),
                "dependency_sets": len(self.parents),
                "stages": dict(Counter(q["abf_stage"] for q in self.questions)),
                "source_corpora": dict(Counter(q.get("source_corpus", "unspecified") for q in self.questions)),
                "scenarios": len(self.packets), "fingerprint": self.fingerprint,
                "acceptance": self.acceptance}

    def select_chains(self, mode: str, per_scenario: int = 2, seed: int = 20261127,
                      explicit: list[str] | None = None) -> list[str]:
        if explicit is not None:
            if not explicit or len(explicit) != len(set(explicit)):
                raise ValueError("Explicit chain IDs must be nonempty and unique")
            if set(explicit) - set(self.by_chain):
                raise ValueError("Unknown explicit chain ID")
            return sorted(explicit)
        if mode == "full":
            return sorted(self.by_chain)
        if mode not in {"pilot", "demo"} or per_scenario < 1:
            raise ValueError("Invalid chain selection")
        by_case = defaultdict(list)
        for c in self.chains:
            by_case[c["case_id"]].append(c["chain_id"])
        selected = []
        for case, candidates in sorted(by_case.items()):
            # Seeded hash sampling is reproducible across Python versions.
            selected += sorted(candidates, key=lambda x: digest([seed, case, x]))[:per_scenario]
        return sorted(selected)

