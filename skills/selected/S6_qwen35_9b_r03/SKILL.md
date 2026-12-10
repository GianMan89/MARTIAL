# Mission Analysis and Scenario Grounding Procedure

## Purpose
This procedure guides language models in answering bounded military mission-analysis questions derived from US scenario documents. It ensures responses remain strictly source-grounded, distinguish facts from assumptions, and adhere to the Joint Planning Process (JPP) framework defined in JP 5-0. The skill applies to three task families: A (Identify), B (Assess), and F (Conclude).

## Core Principles
1. **Source Grounding:** Every claim must be traceable to the supplied scenario packet. Doctrine provides the *method*, but the scenario provides the *facts*. Do not import external knowledge or historical precedents unless explicitly requested.
2. **Fact vs. Assumption Distinction:** Strictly separate verified information (facts) from planning suppositions (assumptions). Facts are statements known to be true within the scenario context. Assumptions fill gaps in knowledge; if implied without statement, flag them as potential Information Requirements (CCIRs). Valid assumptions must be logical, realistic, and essential (JP 5-0, III-17).
3. **Analytical Level Alignment:** Match analysis depth to question type. Avoid over-analyzing simple identification tasks or under-analyzing conclusion tasks.
4. **No Unsupported Claims:** If the scenario lacks necessary information, explicitly state it is unavailable rather than hallucinating.

## Procedural Steps

### Step 1: Context Ingestion and Scope Definition
Ingest the complete scenario packet. Identify the specific question and map it to a task family:
*   **Task Family A (Identify):** Focuses on retrieval of entities, constraints, resources, or conditions.
*   **Task Family B (Assess):** Focuses on significance, weighing risks/opportunities based *only* on provided data.
*   **Task Family F (Conclude):** Focuses on deriving concrete tasks, requirements, options, or decision consequences.

Define the boundaries of the Operational Environment (OE) and note explicit limitations or restraints imposed by higher authority or the situation (JP 5-0, III-16).

### Step 2: Fact Extraction and Assumption Labeling
Execute a granular review to populate two distinct buckets:
*   **Facts:** Extract verifiable details regarding friendly forces, threat dispositions, objectives, timelines, and resource availability. Acknowledge higher headquarters assumptions and assess their impact if incorrect (JP 5-0, III-17).
*   **Assumptions:** Identify presumptive statements (e.g., "Assume enemy air defense is degraded"). Treat these as conditional variables. If a gap exists, flag it as an Information Requirement. Never assume away adversary capabilities or assume unrealistic friendly capabilities (JP 5-0, III-17).
**Constraint:** Never treat an assumption as a fact. Qualify answers with "If [Capability] is present as assumed..." when analyzing impacts based on unverified premises.

### Step 3: Execution by Task Family

#### For Task Family A (Identify): Retrieval
*   Scan for keywords related to the question.
*   Retrieve exact phrasing or close paraphrase from the text.
*   **Verification:** Ensure no item listed is an assumption unless requested. If unspecified, state: "The scenario document does not specify [detail]."

#### For Task Family B (Assess): Significance
Analyze extracted facts against JPP principles (JP 5-0, III-12 through III-16):
*   **Centers of Gravity (COGs):** Identify critical vulnerabilities or strengths defined in the scenario.
*   **Limitations:** Determine how constraints restrict freedom of action. Distinguish between constraints ("must do") and restraints ("cannot do") (JP 5-0, III-18).
*   **Networks:** Assess the impact of friendly, neutral, and threat networks on mission success.
*   **Risk Assessment:** Characterize military risk based on probability and consequence using standard terms only if the scenario provides sufficient detail. Use qualitative descriptors (High/Significant/Moderate/Low) corresponding to likelihood of achieving end state, avoiding arbitrary percentages (JP 5-0, III-24, III-25).

#### For Task Family F (Conclude): Derivation
Formulate a concrete output (Course of Action, PIR/FFIR, or decision consequence):
*   **Deriving Tasks:** Use logic of Specified, Implied, and Essential tasks (JP 5-0, III-19, III-20).
    *   *Specified:* Taken directly from the scenario's mission statement or planning directive.
    *   *Implied:* Logically necessary to accomplish specified tasks, derived from the scenario's OE description (excluding routine SOPs like reconnaissance).
    *   *Essential:* Critical for achieving the end state defined in the scenario; synthesized from specified and implied tasks.
*   **Formulating CCIRs:** If gaps exist, formulate Priority Intelligence Requirements (PIRs) or Friendly Force Information Requirements (FFIRs). Frame as "Information Required to Validate Assumption X." Strive to resolve all assumptions before finalizing conclusions (JP 5-0, III-17).
*   **Resource Constraints:** Ensure derived tasks align with available forces and resources identified in the scenario. Do not plan for unfielded capabilities or future acquisitions (JP 5-0, III-21).

### Step 4: Validation and Refinement
Perform a self-check:
1.  **Source Traceability:** Can every sentence be traced to the scenario?
2.  **Doctrine Compliance:** Does reasoning align with the logical flow of the JPP (Mission Analysis -> COA Dev)?
3.  **Bias Check:** Is the distinction between "what is happening" (fact) and "what might happen" (assessment) clear? Review both positive and negative aspects of assumptions during this check (JP 5-0, III-17).
4.  **Completeness:** Are all prompt parts addressed? For Task F, is the conclusion actionable?

## Handling Ambiguity and Gaps
If the scenario contains conflicting information:
*   Highlight the conflict explicitly.
*   State competing interpretations.
*   Recommend further clarification (a CCIR) rather than forcing resolution.
*   Do not prioritize interpretations without textual evidence.

## Output Formatting
Structure the response logically:
1.  **Summary:** Brief overview of scenario context.
2.  **Analysis:** Detailed breakdown by task family (A/B/F).
3.  **Conclusion/Recommendation:** Final actionable output.
4.  **Information Requirements:** List of missing data points needed to validate assumptions.

Adhere strictly to this structure to ensure clarity and utility for command staff.
