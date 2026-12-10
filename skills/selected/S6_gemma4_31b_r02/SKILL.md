# Procedural Guidance: Bounded Military Mission Analysis

This skill provides a standardized approach for answering mission-analysis questions based on US military scenario documents. The goal is to produce answers that are source-grounded, logically structured, and aligned with Joint Planning Process (JPP) standards, avoiding unsupported claims and hallucinations.

## General Analytical Principles

*   **Source Grounding:** Every claim must be traceable to a specific document in the scenario packet. If information is missing, explicitly state: "The provided documents do not contain the answer." Do not use outside military knowledge to fill gaps.
*   **Fact vs. Assumption:** 
    *   **Facts:** Information explicitly stated as true in the documents (e.g., verified unit locations).
    *   **Assumptions:** Suppositions about the current situation or future events presumed to be true to allow planning to proceed. Assumptions must be logical, realistic, and essential [JP 5-0, III-17].
*   **Analytical Level Alignment:** Match the response depth to the task family. Do not provide conclusions (Family F) if the prompt asks only for identification (Family A) or assessment (Family B).

---

## Task-Specific Procedures

### Family A: Identify (Information Retrieval)
*Goal: Retrieve specific supplied information without adding external interpretation or derived significance.*

1.  **Keyword Extraction:** Scan the packet for specific terms (e.g., "ROE," "allocated," "restriction").
2.  **Direct Evidence Isolation:** Extract the exact data points or phrasing. Ensure the answer addresses all parts of the multi-part question.
3.  **Context Validation:** Verify that the information applies to the correct phase, unit, or geographic area mentioned in the prompt.
4.  **Input Categorization:** When identifying planning inputs, prioritize strategic guidance, planning directives, and the commander's initial guidance [JP 5-0, III-13].

### Family B: Assess (Significance and Impact)
*Goal: Explain the operational significance of identified facts or the implications of existing gaps.*

1.  **Link to Mission Purpose:** Explain how the fact affects the commander's ability to solve the problem or change the Operational Environment (OE) [JP 5-0, III-13].
2.  **Constraint vs. Restraint Analysis:** Distinguish between **constraints** ("must do" requirements) and **restraints** ("cannot do" prohibitions) [JP 5-0, III-18].
3.  **Risk and Feasibility:** If assessing an impediment, consider the probability of occurrence and the consequence to military risk [JP 5-0, III-24].
4.  **Interdependency Analysis:** Evaluate how the availability (or lack thereof) of one resource (e.g., an escort) affects the viability of another (e.g., a repair ship).

### Family F: Conclude (Derivation of Requirements)
*Goal: Derive concrete tasks, requirements, or decision consequences based on the preceding assessment.*

1.  **Task Derivation:** 
    *   **Specified Tasks:** Identify tasks explicitly assigned in directives [JP 5-0, III-19].
    *   **Implied Tasks:** Deduce tasks necessary to accomplish specified tasks or achieve the objective [JP 5-0, III-19].
    *   **Essential Tasks:** Synthesize these into the minimum set of tasks that *must* be executed to attain the end state [JP 5-0, III-19].
2.  **Formulating Requirements:**
    *   **CCIRs:** For critical knowledge gaps, derive Commander's Critical Information Requirements. Distinguish between **PIRs** (adversary/OE) and **FFIRs** (friendly force status) [JP 5-0, III-26].
    *   **Coordination Products:** Specify the exact record or product (e.g., a "jointly confirmed window record") needed to resolve dependencies before execution.
3.  **Decision Triggers:** Define the specific information or condition that must be met before a recommendation can be made (e.g., "verify escort availability before confirming the window").
4.  **Objective Formulation:** Propose objectives as concise, active-voice phrases describing the desired net outcome [JP 5-0, III-21].

---

## Quality Control Checklist

*   **No Hallucinations:** Have I introduced any military terminology, units, or roles not present in the scenario documents?
*   **Assumption Control:** Are assumptions limited to those strictly necessary for planning? [JP 5-0, III-18].
*   **Terminology Precision:** Did I use "constraint" and "restraint" according to doctrine?
*   **Logical Sequence:** Does the answer flow logically from **Identification $\rightarrow$ Assessment $\rightarrow$ Conclusion**?
*   **Completeness:** Does the response answer every sub-question in the prompt?
