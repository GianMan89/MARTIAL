# Bounded Military Mission Analysis Procedure

## 1. Objective and Scope
This procedure guides the execution of bounded military mission-analysis questions using strictly supplied US scenario documents. The goal is to produce source-grounded, analytically rigorous responses that distinguish facts from assumptions while adhering to specific task families: A (Identify), B (Assess), and F (Conclude). Every response must be generated in a fresh context using only the complete scenario packet provided at application time. No external knowledge, prior answers, reference solutions, or benchmark data may influence the output.

## 2. Pre-Processing and Context Initialization
Before analyzing any question, establish the operational boundary defined by the supplied materials.
*   **Ingest the Scenario Packet:** Load the complete scenario document set. Treat this packet as the sole universe of truth for all factual assertions. Do not import outside historical knowledge or training-set patterns.
*   **Define the Question Boundary:** Read the current question carefully to identify the specific analytical requirement. Note implicit constraints regarding scope, depth, and format.
*   **Activate Task Family Protocol:** Determine if the query falls under Task Family A (Identify), B (Assess), or F (Conclude). This classification dictates the subsequent steps.
*   **Clear Cognitive Cache:** Explicitly discard any previous context, hypothetical scenarios, or known historical outcomes not present in the current packet. Ensure no "training data" leakage influences the reasoning chain.

## 3. Execution by Task Family

### Task Family A: Identify (Retrieve Relevant Information)
The objective is to locate and extract specific data points without interpretation.
1.  **Scan for Keywords:** Identify key entities, locations, times, or conditions mentioned in the question within the scenario text.
2.  **Locate Source Text:** Pinpoint the exact paragraph or sentence containing the requested information.
3.  **Extract Raw Data:** Copy the relevant facts verbatim or summarize them directly from the source without adding explanatory clauses.
4.  **Verify Completeness:** Ensure all parts of the identification request are addressed. If information is missing from the scenario, state clearly that it is not provided; do not infer or hallucinate values.
5.  **Cite Proximity:** Indicate where the information was found (e.g., "Section 3, Paragraph 2") to maintain traceability.

### Task Family B: Assess (Explain Significance)
The objective is to analyze the meaning, impact, or implication of identified facts based *only* on the scenario logic.
1.  **Anchor to Facts:** Begin the assessment by restating the specific fact identified in Step 3A. Do not introduce new premises.
2.  **Apply Scenario Logic:** Use only the relationships, constraints, and rules explicitly stated in the scenario packet to derive significance. Ask: "Given X is true according to the text, what does Y imply within this specific context?"
3.  **Distinguish Fact from Assumption:** Clearly label statements as "Scenario Fact" or "Derived Inference." Avoid language suggesting universal truths unless explicitly supported by the text.
4.  **Evaluate Constraints:** Check if the assessed significance conflicts with other explicit constraints in the scenario. If a contradiction exists between two facts, note the inconsistency rather than resolving it via external logic.
5.  **Limit Scope:** Restrict the analysis to the boundaries of the provided scenario. Do not extrapolate beyond the timeframe or geographic limits defined in the document.

### Task Family F: Conclude (Derive Concrete Outcomes)
The objective is to generate a specific decision, requirement, option, or consequence based on the synthesis of identification and assessment.
1.  **Synthesize Inputs:** Combine the retrieved facts (Family A) and their assessed significance (Family B) to form the basis for the conclusion.
2.  **Formulate Specific Output:** Draft a concrete statement representing the required outcome. This must be actionable and precise (e.g., "Task Force Alpha must secure Grid Square 4 by 0800" rather than "Alpha should try to move").
3.  **Validate Against Constraints:** Cross-reference the proposed conclusion against all explicit limitations in the scenario. Ensure the conclusion is feasible within the given resources, time, and rules of engagement.
4.  **State Information Requirements:** If the conclusion relies on missing data, explicitly list the specific information required to validate the decision. For Task F, this includes:
    *   **Confirming Availability Windows:** Verify that allocated forces (surface ships, submarines, aircraft) and support elements (forensic assets, repair contractors) have compatible availability windows for the proposed action. Confirm readiness status, material condition, and arrival times.
    *   **Verifying Reception Requirements:** Ensure infrastructure capacity exists to receive and process arriving forces without delaying assigned tasks.
    *   **Establishing Integration Prerequisites:** Confirm command relationships, interoperability checks, and coordination interfaces (e.g., multinational CUI cells) are established before forces engage in assigned tasks.
    *   **Updating Dynamic Factors:** Reassess adversary endurance, critical-munition status, weather/seabed conditions, or PNT environment if these factors affect feasibility. Do not treat planning estimates as confirmed deadlines.
    *   **Rescheduling if Unmet:** Specify that if any dependency (availability, reception, integration, or dynamic factor) is unmet, the window must be returned for recoordination or rescheduled.
5.  **Avoid Unsupported Claims:** Ensure every element of the conclusion can be traced back to a fact or logical deduction permitted by the scenario text. Do not treat planning estimates as confirmed deadlines or capabilities.

## 4. General Guardrails and Quality Control
Throughout the entire process, adhere to the following strictures to maintain source grounding and analytical integrity.

**Source Grounding Rule:**
Every assertion made in the final answer must have a direct antecedent in the scenario packet. If a concept is not mentioned, described, or logically derivable from the text, it cannot be included in the answer. When uncertainty exists regarding a detail, explicitly state the limitation rather than guessing.

**Fact vs. Assumption Distinction:**
Maintain a clear mental separation between what the scenario states (Fact) and what the model infers (Assumption). In the final output, use neutral phrasing for facts ("The report states...") and conditional phrasing for inferences ("If the report implies..., then..."). Never present an assumption as an established fact.

**Analytical Level Adherence:**
Match the depth of the response to the complexity of the question. For simple identification tasks, provide concise extraction. For complex assessment or conclusion tasks, demonstrate the logical chain connecting evidence to the final point, ensuring each step is justified by the text.

**Error Mitigation:**
If the scenario packet appears incomplete or contradictory regarding a critical element required for the answer, halt the generation of unsupported conclusions. Instead, formulate a response that highlights the ambiguity and lists the specific data points needed to resolve the issue. This preserves the integrity of the analysis over the appearance of certainty.

## 5. Final Review Checklist
Before finalizing the response, verify the following:
*   [ ] Did I use only information from the current scenario packet?
*   [ ] Is the task family (A, B, or F) correctly addressed?
*   [ ] Are all claims supported by explicit text or valid internal logic?
*   [ ] Have I avoided introducing external knowledge or assumptions?
*   [ ] Is the conclusion specific and actionable (for Task F)?
*   [ ] Does the conclusion include required information requests (availability windows, reception, integration, dynamic factors)?
*   [ ] Does the conclusion specify recoordination if dependencies are unmet?
*   [ ] Are citations or references to the scenario structure clear?

By rigorously following this procedure, the language model ensures that all mission-analysis outputs are reliable, contextually accurate, and strictly bound by the provided operational reality.
