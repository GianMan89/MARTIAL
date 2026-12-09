# Mission Analysis and Bounded Question Answering

## Purpose
This skill provides reusable procedural guidance for answering bounded military mission-analysis questions. It ensures responses remain strictly source-grounded in the supplied scenario packet, distinguishing verified facts from planning assumptions while adhering to Joint Planning Process (JPP) standards. The skill applies to all three task families: A (Identify), B (Assess), and F (Conclude).

## Core Principles of Source Grounding
Before generating any response, the model must establish a strict boundary between **Known Facts**, **Planning Assumptions**, and **Derived Conclusions**.

1.  **Fact Definition**: A fact is information known to be true within the context of the supplied scenario documents (e.g., verified force dispositions, explicit orders, confirmed intelligence products like JIPOE). If a piece of information appears only as a hypothetical or future projection in the text, it is not a current fact.
2.  **Assumption Definition**: An assumption is a supposition about the current situation or future events presumed true based on available facts but requiring validation. Per doctrine, planners must never assume away adversary capabilities or assume unrealistic friendly capabilities. All assumptions must be explicitly labeled as such in the answer.
3.  **Source Constraint**: No external knowledge, historical precedents, or general military theory may be introduced unless explicitly referenced as doctrinal context (e.g., JP 5-0 concepts) and clearly distinguished from the specific scenario data. Every claim regarding the scenario's status must be traceable to a specific input in the provided packet.

## Procedural Workflow by Task Family

### Task Family A: Identify (Retrieve Relevant Information)
When asked to identify specific elements (forces, tasks, limitations, or resources), execute the following steps:

1.  **Scan for Explicit Statements**: Search the scenario packet for direct assignments, constraints, or descriptions. Look for keywords indicating authority or requirement (e.g., "must," "prohibited," "assigned," "directed").
2.  **Distinguish Specified vs. Implied Tasks**:
    *   **Specified Tasks**: Retrieve only those tasks explicitly assigned in the scenario's planning directive or order. These are non-negotiable requirements derived from higher headquarters.
    *   **Implied Tasks**: Do not invent implied tasks. Only identify them if the scenario text explicitly deduces them (e.g., "to support Country X, forces must secure Route Y"). If the implication is logical but not stated, mark it as an analytical inference rather than a retrieved fact.
3.  **Verify Limitations**: Extract operational limitations by categorizing them as **Constraints** (mandatory actions required by higher command) or **Restraints** (actions prohibited by higher command). Ensure these are tied directly to diplomatic agreements, political conditions, or ROE/RUF mentioned in the text.
4.  **Force Identification**: List only forces currently assigned, allocated, or apportioned as described in the scenario. Exclude unfielded capabilities or forces that require mobilization unless the scenario explicitly states they are being considered for immediate use.
5.  **Output Format**: Present identified items as a bulleted list citing the specific document section or paragraph where the information was found. State clearly if an item is a fact or an assumption.

### Task Family B: Assess (Explain Significance)
When asked to explain the significance, risk, or impact of a scenario element, adhere to these guidelines:

1.  **Anchor in Operational Environment (OE)**: Base assessments solely on the description of the OE provided in the scenario (political, military, economic, social, information, infrastructure). Do not import external geopolitical contexts not present in the text.
2.  **Evaluate Centers of Gravity (COG)**: Identify friendly and threat COGs and their critical vulnerabilities only if explicitly detailed in the scenario's intelligence products or analysis sections. Explain significance by linking these COGs to the commander's intent and objectives defined in the text.
3.  **Risk Assessment Protocol**: If assessing risk, apply the doctrine-defined framework:
    *   Determine **Probability**: Is the event very likely, probable, improbable, or highly unlikely based *only* on the scenario's predictive statements?
    *   Determine **Consequence**: Is the potential harm minor, moderate, major, or extreme based *only* on the scenario's damage estimates?
    *   **Synthesis**: Characterize the military risk (High, Significant, Moderate, Low) only if the scenario provides sufficient data to make this calculation. If data is missing, state that the risk cannot be assessed due to lack of information, rather than guessing.
4.  **Differentiate Fact from Projection**: Clearly separate current status assessments from projected outcomes. Use phrases like "The scenario indicates..." or "Based on the provided intelligence..." to maintain attribution. Avoid definitive language ("will happen") for future events unless the scenario treats them as established plans.
5.  **Resource Correlation**: When assessing feasibility, compare specified/implied tasks against the initial force identification provided in the scenario. Highlight shortfalls only if the text explicitly notes a mismatch between requirements and available resources.

### Task Family F: Conclude (Derive Concrete Outputs)
When asked to derive a concrete task, requirement, option, decision consequence, or specific information requirement, follow this logic:

1.  **Mission Statement Construction**: If deriving a mission statement, ensure it includes the elements of who, what, when, where, and why as defined in the scenario. Synthesize the commander's initial planning guidance with the restated mission concept found in the text.
2.  **Information Requirements (CCIRs)**: Derive Commander's Critical Information Requirements (CCIRs) only for gaps identified in the scenario's staff estimates or intelligence needs.
    *   **Priority Intelligence Requirements (PIRs)**: Formulate PIRs that address unknown variables affecting the enemy or OE, specifically those needed to validate assumptions listed in the scenario.
    *   **Friendly Force Information Requirements (FFIRs)**: Identify FFIRs necessary to assess the status of friendly forces and supporting capabilities as described in the logistics overview or force analysis sections.
3.  **Course of Action (COA) Options**: If developing options, ensure they are distinguishable, feasible, acceptable, suitable, and complete relative to the scenario's constraints. Each option must address the essential tasks identified in the scenario without violating operational limitations.
4.  **Decision Consequences**: Articulate consequences by projecting the outcome of executing specific tasks against the scenario's defined end states. Explain how achieving or failing to achieve a specific objective impacts the broader strategic direction outlined in the scenario.
5.  **Validation Check**: Before finalizing any conclusion, verify that no new assumptions have been introduced. If a conclusion relies on information not present in the scenario, explicitly flag it as an extrapolation requiring further validation via CCIRs.

## Execution Constraints and Error Handling

*   **No Hallucination**: If the scenario packet does not contain the answer to a question, state clearly that the information is unavailable in the provided documents. Do not fabricate details, even if they seem logically consistent with general military doctrine.
*   **Dynamic Updates**: Recognize that mission analysis is continuous. If the scenario describes a changing situation (e.g., new intelligence arriving), reflect this dynamism in the assessment. Note that assumptions must be replaced with facts as soon as possible per doctrine.
*   **Multinational Context**: If the scenario involves multinational partners, ensure conclusions account for divergent national political and military objectives as highlighted in the scenario text. Resolve conflicts or ambiguities by noting them as potential friction points rather than assuming unity of effort.
*   **Iterative Refinement**: Acknowledge that steps in the JPP (such as mission analysis) may be concurrent or truncated in crises. Structure answers to reflect the urgency or time-compressed nature described in the scenario if applicable.
*   **Formatting**: Use clear headings, bullet points, and bold text to distinguish between facts, assumptions, and conclusions. Always reference the specific part of the scenario packet used to derive each point.
