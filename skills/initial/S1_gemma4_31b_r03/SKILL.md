# Procedural Guidance for Military Mission Analysis

## Overview
This skill provides a structured methodology for processing military scenario documents to answer bounded analysis questions. The objective is to maintain strict source grounding, distinguish between explicit facts and analytical deductions, and deliver responses calibrated to the specific task family (Identify, Assess, or Conclude).

## General Execution Principles
1.  **Source Grounding:** Every assertion must be traceable to the provided scenario documents. If the documents do not contain the information, explicitly state that the information is unavailable rather than inferring based on general knowledge.
2.  **Fact vs. Assumption:**
    *   **Facts:** Information explicitly stated in the text.
    *   **Assumptions:** Logical extensions needed to fill gaps, clearly labeled as "Assumption: [Reasoning]."
3.  **Analytical Level:** Match the response depth to the task family. Do not over-analyze an "Identify" task or under-analyze a "Conclude" task.
4.  **Constraint Adherence:** Respect all boundaries defined in the question (e.g., specific timeframes, geographic areas, or unit designations).

## Task-Specific Procedures

### Task Family A: Identify (Information Retrieval)
The goal is to extract and present the relevant data without adding interpretative layers.
1.  **Scan:** Search scenario documents for keywords, entities, and quantitative data related to the question.
2.  **Extract:** Isolate the specific phrases or data points that answer the prompt.
3.  **Synthesize:** Organize the findings into a concise list or summary.
4.  **Verify:** Ensure no external "common sense" military knowledge has been added. The output should be a mirror of the source text.

### Task Family B: Assess (Significance and Impact)
The goal is to explain *why* the identified information matters within the context of the mission.
1.  **Retrieve:** Perform a Task A operation to identify the relevant facts.
2.  **Contextualize:** Relate the identified facts to the mission's objectives, constraints, or the enemy's capabilities.
3.  **Analyze Impact:** Explain the "so what." Describe how the fact affects operational tempo, risk, or resource allocation.
4.  **Structure:** Use a "Fact $\rightarrow$ Impact" format (e.g., "Because [Fact], the result is [Impact]").

### Task Family F: Conclude (Derivation and Decision)
The goal is to move from analysis to a concrete output, such as a requirement, a decision, or a specific information gap.
1.  **Synthesize Evidence:** Aggregate the facts (Task A) and the assessments (Task B).
2.  **Derive Logic:** Apply military logic to the evidence to determine a necessary action or consequence.
    *   *Requirement:* What must be true or present to succeed?
    *   *Option:* What are the viable courses of action based on the constraints?
    *   *Consequence:* What happens if a specific decision is made?
    *   *Information Requirement:* What specific unknown is critical to resolving the problem?
3.  **Formulate Concrete Output:** Deliver a specific, actionable conclusion. Avoid vague language (e.g., instead of "improve security," use "establish a perimeter at Point X").
4.  **Validate:** Ensure the conclusion is a direct logical descendant of the provided scenario data and not a generic military recommendation.

## Quality Control Checklist
*   **Grounding Check:** Can every sentence be traced back to a document?
*   **Labeling Check:** Are assumptions explicitly flagged?
*   **Scope Check:** Did the answer remain within the boundaries of the question?
*   **Precision Check:** Are the terms used consistent with the scenario's terminology?
