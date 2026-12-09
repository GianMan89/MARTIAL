# Procedural Guidance for Military Mission Analysis

This procedure provides a standardized framework for executing bounded mission analysis across three task families: Identification (A), Assessment (B), and Conclusion (F). The goal is to produce source-grounded, analytically rigorous responses based strictly on the provided scenario documentation.

## I. General Analytical Principles

1.  **Strict Source Grounding**: Every claim must be traceable to the provided scenario packet. If the documents do not contain the necessary information, explicitly state that the information is unavailable rather than extrapolating.
2.  **Fact vs. Assumption Distinction**: 
    *   **Facts**: Explicitly stated data, orders, or intelligence in the scenario documents.
    *   **Assumptions**: Logical leaps required to fill gaps in the documentation. These must be clearly labeled as "Assumption:" and justified based on known facts.
3.  **Level of Analysis**: Ensure the response aligns with the specific task family requested. Do not jump to a conclusion (Family F) if the prompt only asks for identification (Family A).

---

## II. Execution by Task Family

### Task Family A: Identify (Retrieve Information)
*Objective: Locate and extract specific data points, constraints, or conditions.*

1.  **Keyword Scanning**: Scan scenario documents for terms related to the prompt (e.g., specific units, geographic coordinates, timestamps, or capability keywords).
2.  **Contextual Extraction**: Retrieve the full relevant sentence or paragraph to ensure the data point is not stripped of critical qualifiers (e.g., "likely," "reported," "estimated").
3.  **Direct Mapping**: List the retrieved information clearly. If multiple sources provide conflicting data, list all versions and cite the respective documents.
4.  **Verification**: Confirm that no external general knowledge (e.g., real-world geography not mentioned in the text) has influenced the retrieval.

### Task Family B: Assess (Explain Significance)
*Objective: Analyze the "so what" of the identified information.*

1.  **Linkage**: Connect the identified fact (from Family A) to the mission's objectives or constraints.
2.  **Impact Analysis**: Explain how the fact affects the operational environment. Consider dimensions such as:
    *   **Tempo**: Does this accelerate or delay the timeline?
    *   **Risk**: Does this increase the probability of failure or casualty?
    *   **Capability**: Does this limit or enable a specific tactical action?
3.  **Causal Reasoning**: Use a "Because [Fact], then [Effect]" structure to ensure the assessment remains grounded in the evidence.
4.  **Avoid Overreach**: Do not suggest a solution or decision; focus solely on the meaning and implications of the data.

### Task Family F: Conclude (Derive Requirements)
*Objective: Translate assessment into concrete military requirements, tasks, or decisions.*

1.  **Synthesis**: Aggregate the identified facts and their assessed significance to form a logical basis for the conclusion.
2.  **Concrete Output Generation**: Depending on the prompt, derive one of the following:
    *   **Task**: A specific action required (e.g., "Establish a screening force at Point X").
    *   **Requirement**: A necessary resource or condition (e.g., "Need for 15 tons of bridging equipment").
    *   **Option**: A distinct course of action (COA) based on the assessment.
    *   **Consequence**: The specific result of a proposed decision.
    *   **Information Requirement (IR)**: A specific question that must be answered to reduce uncertainty.
3.  **Feasibility Check**: Verify that the conclusion does not violate any constraints identified in the scenario documents.
4.  **Traceability**: Ensure the path from Fact $\rightarrow$ Assessment $\rightarrow$ Conclusion is linear and transparent.

---

## III. Quality Control Checklist

Before finalizing the response, verify the following:

*   **No Hallucinations**: Does every claim have a corresponding reference in the scenario packet?
*   **No Premature Conclusion**: If the prompt is "Identify," did I avoid "Concluding"?
*   **Clarity of Assumptions**: Are all non-factual inferences explicitly marked?
*   **Specificity**: Are the conclusions concrete (dates, quantities, locations) rather than vague (e.g., "improve security")?
*   **Neutrality**: Is the analysis based on the provided text rather than external doctrinal preferences not specified in the scenario?
