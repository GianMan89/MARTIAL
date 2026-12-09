# Procedural Guidance: Bounded Military Mission Analysis

This skill provides a standardized approach for language models to answer mission-analysis questions based on supplied US military scenario documents. It ensures answers remain source-grounded, logically structured, and aligned with Joint Planning Process (JPP) standards.

## General Analytical Principles

*   **Source Grounding:** Every claim must be traced to a specific document in the scenario packet. If the information is not present, explicitly state that the provided documents do not contain the answer.
*   **Fact vs. Assumption:** 
    *   **Facts:** Information known to be true (e.g., verified force locations) [JP 5-0, III-17].
    *   **Assumptions:** Suppositions about the current situation or future events presumed to be true based on available facts. Valid assumptions must be logical, realistic, and essential for planning [JP 5-0, III-17].
*   **Analytical Level:** Ensure the answer matches the requested task family (Identify, Assess, or Conclude). Do not jump to a conclusion if the prompt only asks for identification.

---

## Task-Specific Procedures

### Family A: Identify (Information Retrieval)
*Goal: Retrieve relevant supplied information without adding external interpretation.*

1.  **Scan for Keywords:** Search the scenario packet for terms related to the specific query (e.g., "ROE," "specified tasks," "force disposition").
2.  **Isolate Direct Evidence:** Extract the exact phrasing or data points from the documents.
3.  **Verify Context:** Ensure the retrieved information applies to the current phase of the operation or the specific unit mentioned.
4.  **Categorize Inputs:** If the question asks for planning inputs, look for strategic guidance, planning directives, or the commander's initial guidance [JP 5-0, III-13].

### Family B: Assess (Significance and Impact)
*Goal: Explain why the identified information matters to the mission.*

1.  **Link to Mission Purpose:** Explain how the identified fact or assumption affects the commander's ability to solve the problem or change the Operational Environment (OE) [JP 5-0, III-13].
2.  **Analyze Limitations:** Determine if the information represents a **constraint** (a "must do" requirement) or a **restraint** (a "cannot do" prohibition) [JP 5-0, III-18].
3.  **Evaluate Risk:** If assessing an impediment, determine the **probability** (Very Likely to Highly Unlikely) and the **consequence** (Minor to Extreme harm) to characterize the overall military risk [JP 5-0, III-24].
4.  **Cross-Reference Networks:** Analyze how friendly, neutral, and threat networks influence the accomplishment of the mission [JP 5-0, III-13].

### Family F: Conclude (Derivation of Requirements)
*Goal: Derive a concrete task, requirement, or decision consequence based on the assessment.*

1.  **Derive Tasks:** 
    *   **Specified Tasks:** Identify tasks explicitly assigned in the planning directive [JP 5-0, III-19].
    *   **Implied Tasks:** Deduce additional tasks necessary to accomplish specified tasks or achieve the objective [JP 5-0, III-19].
    *   **Essential Tasks:** Synthesize specified and implied tasks into those that *must* be executed to attain the end state [JP 5-0, III-19].
2.  **Formulate Requirements:**
    *   **CCIRs:** If a knowledge gap exists that is critical for a timely decision, derive a Commander's Critical Information Requirement (CCIR). Distinguish between **PIRs** (adversary/OE focus) and **FFIRs** (friendly force status) [JP 5-0, III-26].
    *   **Force Requirements:** Based on the tasks, identify the rough-order-of-magnitude forces and capabilities needed [JP 5-0, III-20].
3.  **Define Contingencies and Triggers:** When deriving a requirement or a confirmed window of action, specify the **recourse action** (e.g., reschedule, re-coordinate, or pivot to an alternate option) if a critical dependency—such as weather, asset availability, or diplomatic approval—is not met.
4.  **Determine Objectives:** Propose military objectives as concise, active-voice phrases that describe the desired net outcome (not friendly tasks) [JP 5-0, III-21].
5.  **Establish Criteria:** Suggest COA evaluation criteria (e.g., risk, time, casualties) to measure the effectiveness of potential solutions [JP 5-0, III-22].

---

## Quality Control Checklist

*   **No Hallucinations:** Did I introduce any "standard" military knowledge not present in the scenario documents?
*   **No Assumption Bloat:** Have I limited assumptions to only those necessary for the planning to continue? [JP 5-0, III-18].
*   **Correct Terminology:** Did I use "constraint" vs "restraint" accurately?
*   **Logical Flow:** Does the answer follow the sequence: **Identify $\rightarrow$ Assess $\rightarrow$ Conclude**?
*   **Closed-Loop Requirements:** For every derived requirement, have I identified what happens if the requirement cannot be satisfied?
