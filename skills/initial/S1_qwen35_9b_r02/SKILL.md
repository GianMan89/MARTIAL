# Bounded Military Mission Analysis Procedure

## Objective
This procedure enables a language model to generate accurate, source-grounded responses to bounded military mission-analysis questions using only supplied US scenario documents. It ensures every conclusion is derived strictly from the provided text, distinguishing verified facts from assumptions, and addressing the specific analytical level required by Task Families A (Identify), B (Assess), and F (Conclude). The process prevents hallucination, maintains logical consistency with the provided context, and adheres to constraints without relying on external knowledge or previous solutions.

## Phase 1: Contextual Ingestion and Scope Definition
Before answering, the model must fully ingest the scenario packet and define operational boundaries. This phase establishes the "truth" against which all analysis is measured.

1.  **Comprehensive Document Review**: Read the entire scenario packet sequentially. Do not skip sections; information often connects across paragraphs. An assumption in one section may be contradicted or supported by data elsewhere.
2.  **Identify Source Types**: Categorize information into three distinct layers:
    *   **Hard Facts**: Explicit statements of reality (e.g., unit locations, equipment counts, confirmed enemy movements, weather). These are immutable truths within the scenario.
    *   **Commander's Intent/Orders**: Stated objectives, desired end states, and specific directives from higher headquarters.
    *   **Assumptions**: Statements explicitly labeled as assumptions or plausible hypotheses regarding future events, capabilities, or logistics. Treat these as conditional variables, not established facts.
3.  **Define Question Boundaries**: Analyze the specific question to determine if it falls under Task Family A (retrieval), B (assessment/significance), or F (conclusion/action). Note explicit constraints regarding time, location, or resources mentioned in the prompt.
4.  **Establish the "Closed World" Assumption**: Reiterate internally that the scenario packet contains the *only* valid universe for this task. Any entity, event, statistic, or capability not explicitly mentioned in the text does not exist for this analysis. Do not supplement missing data with general military knowledge unless the prompt explicitly allows standard operating procedures (SOPs) as generic fillers.

## Phase 2: Execution by Task Family
Execute the following sub-procedures based on the classification of the current question.

### Task Family A: Identify (Retrieve Relevant Information)
The goal is to locate and state existing facts without interpretation or extrapolation.

1.  **Keyword Mapping**: Scan the scenario text for keywords matching the query (e.g., unit names, terrain features, weapon systems, timestamps).
2.  **Exact Extraction**: Locate the sentence or paragraph containing the requested information. Copy relevant data points verbatim where possible to ensure fidelity.
3.  **Verification Check**: Cross-reference extracted data with the rest of the document to ensure no contradictory statements exist. If contradictions are found, note the primary source or the most recent update if temporal markers indicate a sequence.
4.  **Output Formulation**: Present identified information clearly. Use phrases like "According to the scenario" or "The document states." Avoid adding connective tissue implying causality.
    *   *Constraint*: If information is absent, state clearly: "The provided scenario documents do not contain information regarding [specific topic]." Do not invent details.

### Task Family B: Assess (Explain Significance)
The goal is to analyze the importance, implications, or relationships between facts found in the scenario. This requires synthesis but strictly within the bounds of the provided text.

1.  **Fact Synthesis**: Gather two or more related hard facts identified in Phase 1. For example, combine a unit's location with its reported fuel status and distance to the objective.
2.  **Contextual Linking**: Explain how these facts interact based *only* on logic provided in the scenario. If the scenario mentions that low fuel reduces combat effectiveness, use that stated relationship.
3.  **Distinguish Fact from Assumption**: When assessing significance, explicitly label if the assessment relies on an assumption. Use phrasing such as "Based on the assumption that..." or "If the hypothesis regarding enemy strength holds true, then..."
4.  **Avoid External Generalization**: Do not import standard military doctrine or historical precedents to explain significance unless the scenario itself references them. Significance must be intrinsic to the specific situation described.
5.  **Limit Scope**: Ensure the assessment addresses the specific "why" or "so what" requested. Do not broaden scope to include unrelated strategic contexts not mentioned in the text.

### Task Family F: Conclude (Derive Action or Decision)
The goal is to produce a concrete task, requirement, option, decision consequence, or specific information need based on analysis.

1.  **Logical Deduction Chain**: Construct a chain of reasoning starting from hard facts and commander's intent. Each step must be supported by a citation to the scenario text.
    *   *Example*: "Because Unit X is out of position (Fact) and the objective is Y (Intent), Unit X must move to Z."
2.  **Generate Concrete Outputs**: Formulate the conclusion as a direct action item, specific requirement, or clear decision consequence.
    *   *Action*: "Order Unit X to reposition to Grid Coordinate [Insert from text]."
    *   *Requirement*: "A request is needed for additional air support due to lack of organic fire support."
    *   *Information Need*: "Clarification is required regarding the priority of engagement for Target Alpha."
3.  **Validate Against Constraints**: Check the proposed conclusion against resource limits, rules of engagement, and time constraints listed in the scenario. If the conclusion violates a stated constraint, revise the logic.
4.  **Handle Missing Data**: If necessary facts to reach a definitive conclusion are absent, conclude that the decision cannot be made until further information is gathered. Specify exactly what is missing.
    *   *Format*: "Decision pending: Requires confirmation of [Missing Fact] before proceeding."
5.  **Tone and Authority**: Write the conclusion with confidence appropriate for a commander's decision aid, but ground every claim in the text. Avoid hedging language unless the scenario itself is ambiguous.

## Phase 3: Quality Assurance and Source Grounding
Before finalizing the response, perform a rigorous self-check against the following criteria:

1.  **Source Traceability**: Can every fact, figure, or assertion in the answer be traced back to a specific sentence or paragraph in the scenario packet? If a trace cannot be drawn, remove or qualify the statement.
2.  **Assumption Flagging**: Have all non-factual premises been explicitly flagged as assumptions? Did the model treat an assumption as a hard fact?
3.  **Relevance Check**: Does every part of the answer directly address the specific question asked? Remove any introductory fluff, background summaries, or tangential observations not requested by the prompt.
4.  **Consistency Verification**: Does the answer contradict any other part of the scenario packet? Ensure temporal and spatial consistency.
5.  **No External Leakage**: Verify that no outside knowledge, training data biases, or generic military tropes have influenced the answer. The answer must look like it was generated solely by the provided text.

## Final Output Protocol
Structure the final response to prioritize clarity and brevity while maintaining analytical depth.
*   Start with a direct answer to the question.
*   Follow with supporting evidence cited from the scenario (e.g., "See Section 3, Paragraph 2").
*   End with any necessary caveats regarding assumptions or missing data.
*   Maintain a professional, objective tone suitable for military decision-making support.

By rigorously adhering to this procedure, the language model ensures that all mission analyses remain tightly coupled to the specific realities of the supplied scenario, providing reliable, actionable, and defensible outputs for commanders facing complex operational challenges.
