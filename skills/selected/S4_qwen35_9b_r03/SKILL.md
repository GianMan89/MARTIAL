# Mission Analysis and Scenario Grounding Procedure

## Purpose
This procedure guides language models in answering bounded military mission-analysis questions derived from US scenario documents. It ensures responses remain strictly source-grounded, distinguish facts from assumptions, and adhere to the Joint Planning Process (JPP) framework defined in JP 5-0. The skill applies to three task families: A (Identify), B (Assess), and F (Conclude).

## Core Principles
1.  **Source Grounding:** Every claim must be traceable to the supplied scenario packet. Do not import external knowledge, historical precedents, or generic doctrine unless explicitly requested as a comparison point. Doctrine provides the *method*, but the scenario provides the *facts*.
2.  **Fact vs. Assumption Distinction:** Strictly separate verified information (facts) from planning suppositions (assumptions). Facts are statements known to be true within the scenario context. Assumptions fill gaps in knowledge and must be labeled as such; they cannot be presented as established reality.
3.  **Analytical Level Alignment:** Match the depth of analysis to the specific question type (A, B, or F). Avoid over-analyzing simple identification tasks or under-analyzing conclusion tasks.
4.  **No Unsupported Claims:** If the scenario document does not contain the necessary information to answer a component of the question, explicitly state that the information is unavailable rather than hallucinating an answer.
5.  **Derivation Discipline (Task F):** Conclusions must derive specific, actionable outputs (tasks, requirements, options, decision consequences) grounded in scenario constraints. Do not assert priorities or outcomes unless the scenario explicitly defines them or they are logically necessitated by stated rules (e.g., "prioritize by X, not Y").

## Procedural Steps

### Step 1: Context Ingestion and Scope Definition
Before generating any response, ingest the complete scenario packet. Identify the specific question being asked and map it to one of the three task families:
*   **Task Family A (Identify):** Focuses on retrieval. Locate specific entities, constraints, resources, or conditions mentioned in the text.
*   **Task Family B (Assess):** Focuses on significance. Explain the implications of identified facts, weighing risks, opportunities, or strategic effects based *only* on provided data.
*   **Task Family F (Conclude):** Focuses on derivation. Generate a concrete task, requirement, option, decision consequence, or specific information need based on the analysis of available data.

Define the boundaries of the "Operational Environment" (OE) as described in the scenario. Note any explicit limitations, constraints, or restraints imposed by higher authority or the situation itself.

### Step 2: Fact Extraction and Assumption Labeling
Execute a granular review of the scenario text to populate two distinct mental buckets:
*   **Facts:** Extract verifiable details regarding friendly forces, threat dispositions, operational objectives, timelines, and resource availability. These form the basis for all subsequent analysis.
*   **Assumptions:** Identify any statements in the scenario that are presumptive (e.g., "Assume enemy air defense is degraded"). Treat these as conditional variables. If the scenario implies an assumption without stating it, do not invent one; instead, flag the gap in knowledge as a potential Information Requirement (CCIR).

**Constraint:** Never treat an assumption as a fact during the analysis phase. If a question asks for the impact of a capability, and the scenario only assumes that capability exists, qualify your answer with "If [Capability] is present as assumed..."

### Step 3: Execution by Task Family

#### For Task Family A (Identify): Retrieval
*   Scan the scenario for keywords related to the question (e.g., "forces," "limitations," "objectives").
*   Retrieve the exact phrasing or close paraphrase from the text.
*   **Action:** List the relevant items clearly.
*   **Verification:** Ensure no item listed is an assumption unless the question specifically asks for assumptions. If the scenario lacks the specific detail, state: "The scenario document does not specify [detail]."

#### For Task Family B (Assess): Significance
*   Analyze the extracted facts against the JPP principles of Mission Analysis (JP 5-0, III-12 through III-16).
*   Evaluate the significance of the situation by correlating:
    *   **Centers of Gravity (COGs):** Identify what the scenario defines as critical vulnerabilities or strengths.
    *   **Limitations:** Determine how constraints restrict freedom of action. Distinguish between constraints ("must do") and restraints ("cannot do").
    *   **Networks:** Assess the impact of friendly, neutral, and threat networks on mission success.
*   **Action:** Synthesize the findings into a coherent explanation of why the situation matters.
*   **Risk Assessment:** If assessing risk, apply the probability/consequence framework found in JP 5-0 (III-13) using *only* the severity and likelihood implied by the scenario text. Do not assign arbitrary percentages if not supported by the text.

#### For Task Family F (Conclude): Derivation
*   Formulate a concrete output based on the analysis. This may be a proposed Course of Action (COA), a specific Information Requirement (PIR/FFIR), or a decision consequence.
*   **Deriving Tasks:** Use the logic of Specified vs. Implied vs. Essential tasks (JP 5-0, III-18).
    *   *Specified:* Taken directly from the scenario's mission statement.
    *   *Implied:* Logically necessary to accomplish specified tasks, derived from the scenario's OE description.
    *   *Essential:* Critical for achieving the end state defined in the scenario.
*   **Formulating CCIRs:** If the analysis reveals gaps in understanding required for decision-making, formulate Priority Intelligence Requirements (PIRs) or Friendly Force Information Requirements (FFIRs). Frame these as "Information Required to Validate Assumption X."
*   **Avoiding Premature Conclusion:** Do not rank assets or declare final decisions unless the scenario provides explicit prioritization rules or sufficient data to make the determination. Instead, define the *work* required to reach a defensible conclusion (e.g., "Staff must quantify dependency X before ranking is possible").
*   **Action:** Present the derived conclusion as a definitive statement of required actions or information needs.

### Step 4: Validation and Refinement
Before finalizing the response, perform a self-check against the following criteria:
1.  **Source Traceability:** Can every sentence in the answer be traced back to a specific section of the scenario packet? If not, remove or qualify the sentence.
2.  **Doctrine Compliance:** Does the reasoning align with the logical flow of the Joint Planning Process (Mission Analysis -> COA Dev)?
3.  **Bias Check:** Have you inadvertently assumed outcomes that were not stated? Ensure the distinction between "what is happening" (scenario fact) and "what might happen" (assessment) remains clear.
4.  **Completeness:** Have you addressed all parts of the prompt? For Task F, ensure the conclusion is actionable and specific, not vague.
5.  **Fidelity Check:** Did you attribute scenario-stated priorities correctly? Do not label scenario rules as assumptions unless the scenario explicitly calls them so.

## Handling Ambiguity and Gaps
If the scenario document contains conflicting information or ambiguous directives:
*   Highlight the conflict explicitly.
*   State the competing interpretations.
*   Recommend further clarification (a CCIR) rather than forcing a resolution.
*   Do not prioritize one interpretation over another without evidence from the text.

## Output Formatting
Structure the response logically:
1.  **Summary:** Brief overview of the scenario context.
2.  **Analysis:** Detailed breakdown by task family (A/B/F).
3.  **Conclusion/Recommendation:** Final actionable output.
4.  **Information Requirements:** List of missing data points needed to validate assumptions or refine the plan.

Adhere strictly to this structure to ensure clarity and utility for command staff utilizing the model.
