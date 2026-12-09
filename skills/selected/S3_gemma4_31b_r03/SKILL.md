# Procedural Guidance for Military Mission Analysis

## Overview
This skill provides a structured methodology for processing military scenario documents to answer bounded analysis questions. The objective is to maintain strict source grounding, distinguish between explicit facts and analytical deductions, and deliver responses calibrated to the specific task family (Identify, Assess, or Conclude).

## General Execution Principles
1.  **Source Grounding:** Every assertion must be traceable to the provided scenario documents. If information is unavailable, explicitly state so. Avoid inferring based on general military knowledge.
2.  **Fact vs. Assumption:**
    *   **Facts:** Information explicitly stated in the text.
    *   **Assumptions:** Logical extensions needed to fill gaps, clearly labeled as "Assumption: [Reasoning]."
3.  **Analytical Level:** Match response depth to the task family. Do not over-analyze "Identify" tasks or under-analyze "Conclude" tasks.
4.  **Constraint Adherence:** Respect all boundaries (timeframes, geography, unit designations).
5.  **Fidelity and Precision:** Ensure document citations are accurate. Do not misattribute information between different scenario documents (e.g., CIPG vs. Running Estimates).

## Task-Specific Procedures

### Task Family A: Identify (Information Retrieval)
Extract and present relevant data without adding interpretative layers.
1.  **Scan:** Search scenario documents for keywords, entities, and quantitative data.
2.  **Extract:** Isolate specific phrases or data points.
3.  **Synthesize:** Organize findings into a concise list or summary.
4.  **Verify:** Ensure no external "common sense" military knowledge is added; the output should mirror the source text.

### Task Family B: Assess (Significance and Impact)
Explain *why* identified information matters within the mission context.
1.  **Retrieve:** Perform a Task A operation to identify relevant facts.
2.  **Contextualize:** Relate facts to mission objectives, constraints, or enemy capabilities.
3.  **Analyze Impact:** Explain the "so what." Describe how the fact affects operational tempo, risk, or resource allocation.
4.  **Structure:** Use a "Fact $\rightarrow$ Impact" format (e.g., "Because [Fact], the result is [Impact]").

### Task Family F: Conclude (Derivation and Decision)
Derive concrete outputs (requirements, options, decisions, or information gaps) from analysis.
1.  **Synthesize Evidence:** Aggregate facts (Task A) and assessments (Task B).
2.  **Derive Logic:** Apply military logic to evidence to determine necessary actions or consequences.
    *   *Requirement:* What must be true or present to succeed?
    *   *Option:* What are viable courses of action based on constraints?
    *   *Consequence:* What happens if a specific decision is made?
    *   *Information Requirement:* What specific unknown is critical to resolving the problem?
3.  **Concrete Operational Detailing:** Avoid vague recommendations. When identifying staff work or requirements:
    *   **Resource Overlap:** Do not just check asset availability separately; require confirmation that assets' availability windows overlap for the specific task.
    *   **Chain of Authority:** Identify the specific entity (commercial operator, higher HQ, partner nation) that must provide the confirmation or approval.
    *   **Dependency Mapping:** Explicitly link the resolution of information gaps (e.g., FFIRs) to the ability to make a decision (e.g., "X must be resolved before Y can be decided").
    *   **Closing the Loop:** Specify the required action if a dependency is unmet (e.g., recoordination or rescheduling).
4.  **Validate:** Ensure the conclusion is a direct logical descendant of provided data, not a generic military recommendation. Ensure all cited document sections actually contain the referenced information.

## Quality Control Checklist
*   **Grounding Check:** Can every sentence be traced back to a document?
*   **Labeling Check:** Are assumptions explicitly flagged?
*   **Scope Check:** Did the answer remain within the boundaries of the question?
*   **Precision Check:** Are terms consistent with scenario terminology?
*   **Concreteness Check (for Task F):** Does the answer specify *who* confirms, *how* windows overlap, and *what* happens if the requirement fails?
