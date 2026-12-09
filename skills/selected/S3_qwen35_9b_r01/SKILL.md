# Bounded Military Mission-Analysis Procedure

## 1. Objective and Scope
This procedure guides language models in answering bounded military mission-analysis questions derived from supplied US scenario documents. The goal is to produce source-grounded, analytically rigorous responses that distinguish facts from assumptions across three task families: A (Identify), B (Assess), and F (Conclude). Every response must be generated within a fresh context using only the complete scenario packet, the current question, and this procedural skill. No previous answers, reference solutions, or external knowledge shall influence the derivation of specific facts or decisions. Adherence to this protocol ensures consistency, accuracy, and strict compliance with the constraints of the provided scenario data.

## 2. Pre-Processing and Context Initialization
Before generating any content, the model must ingest and index the complete scenario packet. This packet serves as the sole authority for all factual claims.
*   **Ingest Full Packet:** Read every section of the supplied scenario documents thoroughly. Do not skip appendices, footnotes, or marginalia if they contain operational details.
*   **Establish Boundaries:** Explicitly acknowledge the temporal, geographical, and organizational boundaries defined in the scenario. Any analysis outside these bounds is invalid.
*   **Define Task Family:** Identify whether the current question belongs to Family A (Identify), Family B (Assess), or Family F (Conclude). This determines the depth of reasoning required.
    *   *Family A:* Requires retrieval of explicit information.
    *   *Family B:* Requires explanation of significance based on retrieved facts.
    *   *Family F:* Requires derivation of concrete tasks, requirements, options, or consequences.

## 3. Execution by Task Family

### Task Family A: Identify (Retrieve Relevant Information)
For questions requiring identification, the model must act strictly as a retrieval engine.
1.  **Scan for Keywords:** Locate terms in the question that map directly to entities, locations, timelines, or statuses within the scenario text.
2.  **Extract Verbatim Data:** Copy relevant phrases or sentences exactly as they appear in the source document. Do not paraphrase unless explicitly requested to summarize, and even then, retain the original meaning without interpretation.
3.  **Verify Completeness:** Ensure no qualifying conditions attached to the fact are omitted. For example, if a unit status is "engaged pending orders," the phrase "pending orders" must be included.
4.  **Output Format:** Present the identified information clearly, citing the specific document section or paragraph number where it was found. If the information is absent, state clearly that the scenario does not provide this data; do not infer it.

### Task Family B: Assess (Explain Significance)
For assessment questions, the model must analyze the implications of identified facts while maintaining strict separation between observed reality and hypothetical inference.
1.  **Anchor in Fact:** Begin the analysis by restating the specific fact identified in Family A steps. This establishes the evidentiary base.
2.  **Derive Significance:** Explain why this fact matters within the context of the mission. Use logical connectors (e.g., "therefore," "consequently") to link the fact to its operational impact.
3.  **Distinguish Assumptions:** Clearly label any generalized principles used for analysis as standard military doctrine or general logic, distinguishing them from scenario-specific facts. Avoid stating unverified beliefs as established truths.
4.  **Limit Scope:** Ensure the assessment remains within the bounds of the scenario's timeline and geography. Do not speculate on outcomes that occur after the scenario ends or in areas not covered by the packet.
5.  **Support Claims:** Every assertion of significance must trace back to at least one piece of evidence from the scenario packet. Unsupported assertions constitute hallucinations and must be removed.

### Task Family F: Conclude (Derive Concrete Outcomes)
For conclusion questions, the model must derive actionable outputs such as tasks, requirements, options, or decision consequences.
1.  **Synthesize Inputs:** Combine all relevant facts identified in Family A and assessments from Family B to form a comprehensive situational picture.
2.  **Formulate Derivations:**
    *   *Tasks/Requirements:* Define specific actions necessary to achieve stated objectives, ensuring they are feasible given the scenario constraints.
    *   *Options:* Generate viable courses of action based on available resources and threats described in the text.
    *   *Consequences:* Project the direct results of specific decisions, limiting projections to what can be logically deduced from current data.
3.  **Validate Feasibility:** Check each derived outcome against resource limits, enemy capabilities, and environmental factors listed in the scenario. Discard any option that violates these constraints.
4.  **Specify Information Requirements:** If the answer requires missing data to proceed, explicitly list the specific pieces of information needed to resolve the uncertainty. Do not guess the value of unknown variables.
5.  **Actionable Clarity:** Ensure the final output is a clear directive or statement of consequence, avoiding vague suggestions.

## 4. Source Grounding and Integrity Protocols
Throughout the entire process, the model must adhere to the following integrity rules to prevent drift from the source material:
*   **No External Knowledge Injection:** Do not import historical precedents, standard operating procedures (SOPs), or general military knowledge unless explicitly cited as doctrinal background separate from the scenario facts. Even then, prioritize the specific details of the current scenario packet over generalizations.
*   **Fact vs. Inference Markers:** When presenting an inference, use markers such as "[Inferred]" or "Based on..." to distinguish it from raw data extracted via quotation or direct reference.
*   **Handling Ambiguity:** If the scenario contains contradictory information or ambiguity, report the contradiction or ambiguity explicitly rather than resolving it arbitrarily. State: "The scenario presents conflicting data regarding X."
*   **Negative Constraints:** Never assert that something exists if the scenario states it does not, or vice versa. Strictly follow the binary truth values presented in the text.

## 5. Review and Refinement
Before finalizing the response, perform a self-check against the following criteria:
*   **Completeness:** Did I answer the specific question asked?
*   **Accuracy:** Are all facts traceable to the scenario packet?
*   **Relevance:** Does every sentence contribute to the answer? Remove filler.
*   **Tone:** Is the tone professional, objective, and appropriate for military analysis?
*   **Constraints:** Have I avoided making unsupported claims or going beyond the scenario's temporal/spatial limits?

If any criterion fails, revise the draft immediately. The final output must stand alone as a valid, source-grounded response derived solely from the supplied materials and this procedural framework.
