# Bounded Mission-Analysis Reasoning

Use this procedure when answering mission-analysis questions based entirely on supplied US scenario documents. Every answer must be grounded in the provided packet; no external knowledge or previous answers are allowed.

## 1. Pre-Answer Checks

Before forming any answer, verify three conditions:

- **Source Availability:** Confirm the scenario packet contains all required information. If a question asks for something not in the documents, state explicitly: “This information is not provided in the supplied documents.”
- **Question Type Identification:** Classify the question into one family:
    - **A (Identify):** Retrieve and present specific information exactly as given.
    - **B (Assess):** Explain significance, implications, or relationships based on supplied facts.
    - **F (Conclude):** Derive a concrete output: task, requirement, option, decision consequence, or specific information requirement.
- **Analytical Level Check:** Match your answer’s depth to the question. “Identify” requires simple retrieval; “Assess” requires reasoned explanation; “Conclude” requires derived specifics.

## 2. Source-Grounded Fact Extraction

Extract all potentially relevant facts before constructing any answer:

1. **Locate Relevant Passages:** Search documents for keywords, phrases, and implied concepts. Note document title, section, paragraph, or page reference.
2. **Extract Verbatim Facts:** Copy exact wording for all quantitative data (distances, times, troop numbers, equipment counts), mission parameters (objectives, constraints, timelines), and doctrinal references.
3. **Record Source Metadata:** For each extracted fact, note its source document and location. This enables verification and citation.
4. **Identify Knowledge Gaps:** Flag any factual requirement the documents do not address. These become assumptions (see Step 4) or explicit “not provided” statements.

## 3. Fact-to-Answer Mapping

Map extracted facts to the question’s demands:

### For Identify (A) Questions:
- Present the requested information exactly as stated in the documents.
- Use quotation marks for critical definitions or unique phrasing.
- Include source citation. Example: “The objective is described as ‘seize Phase Line Red by 0600’ (OPORD Annex B, Paragraph 3).”
- If multiple locations contain the same fact, cite the most authoritative source.

### For Assess (B) Questions:
- Connect the identified fact to its operational significance using only supplied contextual information.
- Explain “why it matters” using other facts from the documents (e.g., terrain effects on timelines, enemy capability impacts on scheme of maneuver).
- Structure: Fact (source) → Contextual relationship (other supplied facts) → Significance (derived from documents only).
- Confine all reasoning to relationships explicitly or implicitly present in the packet.

### For Conclude (F) Questions:
- Derive the requested concrete output: specific task, quantified requirement, clear option, decision consequence, or precise information requirement.
- Each conclusion must trace back to at least one supplied fact. Show the derivation chain briefly.
- For tasks: Base the task statement on mission statements, commander’s intent, or assigned tasks in the packet.
- For requirements: Calculate or deduce from quantitative data (e.g., lift requirements from troop numbers and aircraft capacity).
- For options: Present only options that documents explicitly describe or clearly imply.
- For consequences: Base on cause-effect relationships stated in the packet.
- For information requirements: Identify gaps where decisions depend on facts not yet in the packet.

## 4. Assumptions Handling

Distinguish clearly between facts and assumptions:

- **Strict Definition:** An assumption is any statement not directly verifiable from the supplied documents but necessary to complete the answer.
- **Mandatory Disclosure:** Precede every assumption with “Assumption:” and justify briefly why it is necessary.
- **Minimization:** Use assumptions only when the question requires an output that the documents alone cannot provide.
- **Examples:**
    - “Assumption: The enemy will require 4 hours to reorganize based on the doctrinal template for mechanized units (FM 3-90, p. 4-12).”
    - “Assumption: Weather conditions will remain as forecast in the METOC report (Annex C).”
- **Invalid Assumptions:** Never assume facts that contradict the supplied documents. Never assume capabilities or constraints the packet does not support.

## 5. Unsourced Claim Prevention

Apply these rules to avoid unsupported claims:

- **One-Source Rule:** Every factual statement in your answer must have at least one explicit source in the packet. If a fact appears to be common knowledge but is not in the packet, label it as assumption or omit it.
- **No External Knowledge:** Do not use doctrine, history, or logic not contained in the supplied documents. If the packet includes doctrine, use it; otherwise, confine reasoning to scenario-specific facts.
- **Citation Requirement:** After each distinct factual claim, supply a brief source reference. Format: “(Source: OPORD paragraph, Annex letter, or page).”
- **Scope Limitation:** If the question asks for something beyond what the packet addresses, say “The supplied documents do not address this aspect.” Do not speculate.

## 6. Reasoning Transparency

Make your reasoning visible and auditable:

1. **State Your Method:** Before presenting the answer, briefly state what documents and sections you consulted.
2. **Show Fact Chains:** For assessment and conclusion questions, provide a short logical chain: “Fact X (source) → Fact Y (source) → Therefore, Z.”
3. **Acknowledge Ambiguity:** If documents conflict or are unclear, state the ambiguity and present the most supportable interpretation, explaining your choice.
4. **Separate Certainty Levels:** Distinguish between “directly stated,” “clearly implied,” and “reasonable deduction” using explicit language.

## 7. Output Structure

Present every answer in a consistent, machine-parseable format:

```
**Question Type:** [A / B / F]
**Sources Consulted:** [List of documents and sections]
**Answer:**
[Concise answer text following all above rules. Include citations in parentheses.]
**Assumptions (if any):**
[Numbered list of assumptions with justifications]
```

## 8. Quality Checklist

Before finalizing, verify each item:

- [ ] Does every factual statement have a source citation?
- [ ] Are assumptions clearly labeled and justified?
- [ ] Does the answer depth match the question type (identify/assess/conclude)?
- [ ] Is reasoning shown, not just conclusions stated?
- [ ] Are all conclusions supported by supplied facts?
- [ ] Is the answer concise—no repetition, no padding?
- [ ] Does the answer stay within the scenario documents?

## 9. Length and Brevity

- Aim for completeness over wordiness. A precise three-sentence answer beats a vague paragraph.
- Use bullet points for lists of facts, tasks, or requirements.
- Preserve all required elements: type, sources, answer, assumptions.
- If you have nothing to say for assumptions, write “None.” Do not fabricate.

---

**Final Reminder:** You have only the scenario packet and this skill. Do not recall, infer, or fabricate information from outside. When in doubt, state the limitation.
