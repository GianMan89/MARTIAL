# Bounded Military Mission Analysis Procedure

## Objective
This procedure enables a language model to generate accurate, source-grounded responses to bounded military mission-analysis questions using only supplied US scenario documents. It ensures every conclusion is derived strictly from the provided text, distinguishing verified facts from assumptions, and addressing the specific analytical level required by Task Families A (Identify), B (Assess), and F (Conclude). The process prevents hallucination, maintains logical consistency with the provided context, and adheres to constraints without relying on external knowledge.

## Phase 1: Contextual Ingestion and Scope Definition
Before answering, fully ingest the scenario packet and define operational boundaries.

1.  **Comprehensive Review**: Read the entire packet sequentially. Information often connects across paragraphs; an assumption in one section may be contradicted elsewhere.
2.  **Categorize Source Types**:
    *   **Hard Facts**: Explicit statements of reality (unit locations, equipment counts, confirmed movements, weather). These are immutable truths within the scenario.
    *   **Commander's Intent/Orders**: Stated objectives, desired end states, and specific directives.
    *   **Assumptions**: Statements explicitly labeled as hypotheses regarding future events or capabilities. Treat these as conditional variables, not established facts.
3.  **Define Question Boundaries**: Determine if the question falls under Task Family A (retrieval), B (assessment/significance), or F (conclusion/action). Note explicit constraints regarding time, location, or resources.
4.  **Establish "Closed World" Assumption**: Reiterate that the scenario packet contains the *only* valid universe. Any entity, event, statistic, or capability not explicitly mentioned does not exist for this analysis. Do not supplement missing data with general military knowledge unless the prompt allows SOPs.
5.  **Distinguish Apportionment from Allocation**: Carefully differentiate between what is *apportioned* (authorized ceiling) versus what is *allocated* (actually assigned). Do not treat apportionment ceilings as available capacity unless the text explicitly confirms allocation.

## Phase 2: Execution by Task Family
Execute the following sub-procedures based on the question classification.

### Task Family A: Identify (Retrieve Relevant Information)
The goal is to locate and state existing facts without interpretation or extrapolation.

1.  **Keyword Mapping**: Scan the text for keywords matching the query (unit names, terrain features, timestamps).
2.  **Exact Extraction**: Locate the sentence containing the requested information. Copy data points verbatim where possible.
3.  **Verification Check**: Cross-reference extracted data to ensure no contradictions exist. If found, note the primary source or most recent update.
4.  **Output Formulation**: Present information clearly using phrases like "According to the scenario." Avoid adding connective tissue implying causality.
    *   *Constraint*: If information is absent, state: "The provided scenario documents do not contain information regarding [specific topic]."
    *   *Accuracy Check*: Ensure descriptions of conditions (e.g., ice edges, weather windows) match the text precisely. Do not add attributes (e.g., "moving") not explicitly stated.

### Task Family B: Assess (Explain Significance)
The goal is to analyze importance, implications, or relationships between facts found in the scenario.

1.  **Fact Synthesis**: Gather two or more related hard facts. For example, combine a unit's location with its reported fuel status.
2.  **Contextual Linking**: Explain interactions based *only* on logic provided in the scenario. Use stated relationships exclusively.
3.  **Distinguish Fact from Assumption**: Explicitly label if the assessment relies on an assumption. Use phrasing such as "Based on the assumption that..."
4.  **Avoid External Generalization**: Do not import doctrine or historical precedents unless referenced in the scenario.
5.  **Limit Scope**: Address the specific "why" or "so what" requested. Do not broaden scope to unrelated contexts.
6.  **Resource Availability Logic**: When assessing executability, confirm all necessary elements (operator, escort, support) are concurrently available. Do not assume availability based on apportionment ceilings; verify actual allocation and scheduling constraints.

### Task Family F: Conclude (Derive Action or Decision)
The goal is to produce a concrete task, requirement, option, decision consequence, or specific information need.

1.  **Logical Deduction Chain**: Construct reasoning starting from hard facts and intent. Each step must cite the scenario text.
2.  **Generate Concrete Outputs**: Formulate conclusions as direct action items or clear decision consequences.
    *   *Action*: "Order Unit X to reposition to Grid Coordinate [Insert from text]."
    *   *Information Need*: "Clarification is required regarding [Specific Topic]."
3.  **Validate Against Constraints**: Check proposed conclusions against resource limits, ROE, and time constraints. Revise logic if violations occur.
4.  **Handle Missing Data**: If necessary facts are absent, conclude the decision cannot be made until further information is gathered. Specify exactly what is missing.
    *   *Format*: "Decision pending: Requires confirmation of [Missing Fact] before proceeding."
5.  **Completeness of Requirements**: Ensure conclusions address all critical dependencies, including reception requirements, integration needs, updated assessments of endurance or munition status, and operator readiness. Do not omit follow-up actions for rescheduling or coordination if dependencies are unavailable.
6.  **Specificity of Requests**: When requesting information, specify exact data points needed (e.g., arrival times, readiness levels, specific munition stocks, METOC forecasts) rather than general categories. Do not request status of assets not mentioned in the scenario.
7.  **Tone and Authority**: Write with confidence appropriate for a commander's decision aid, but ground every claim in the text.

## Phase 3: Quality Assurance and Source Grounding
Perform a rigorous self-check before finalizing:

1.  **Source Traceability**: Can every fact be traced back to a specific sentence? If not, remove or qualify it.
2.  **Assumption Flagging**: Have all non-factual premises been explicitly flagged?
3.  **Relevance Check**: Does every part directly address the question? Remove fluff or tangential observations.
4.  **Consistency Verification**: Does the answer contradict any other part of the scenario?
5.  **No External Leakage**: Verify no outside knowledge influenced the answer.
6.  **Fidelity to Text**: Verify descriptions match the text exactly. Do not add attributes or modify values. Do not assert the presence of systems (e.g., missile batteries) not established in the force list.
7.  **Dependency Completeness**: For Task F, ensure all prerequisites (escort availability, forensic support, reception capacity, operator readiness) are accounted for and requested if unconfirmed.

## Final Output Protocol
Structure the response for clarity and brevity while maintaining depth.
*   Start with a direct answer.
*   Follow with supporting evidence cited from the scenario.
*   End with caveats regarding assumptions or missing data.
*   Maintain a professional, objective tone suitable for military decision-making support.

By rigorously adhering to this procedure, the language model ensures that all mission analyses remain tightly coupled to the specific realities of the supplied scenario.
