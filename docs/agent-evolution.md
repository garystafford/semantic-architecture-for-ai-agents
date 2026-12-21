# How an agentic application can evolve

**Recommendation — keep Harbor Credit on one agent today.** Give it finer control over a task when traces show a specific gap. Introduce specialist agents only when they solve a problem that the simpler design leaves open.

## What agentic coding changes

A coding agent can help a developer build a working feature, instrument it, turn a failure into a test, and try a different design in the same development cycle. That makes it practical to postpone an architectural choice until there is an example to test it against.

The distinction matters. A **coding agent** changes the application during development. A **runtime agent** makes decisions each time an analyst asks a question. Adding a runtime agent introduces recurring costs, latency, and another place where context can be lost. A coding agent can just as easily help remove that complexity.

Harbor Credit illustrates a pattern worth testing in other applications. A useful feature comes first. Its traces reveal which parts of the work need judgment and which belong in ordinary code. The team can then move one responsibility at a time and measure the result. This is a design hypothesis from one application. We have no evidence yet about how common the pattern is.

## One question through four stages

> If Harbor adds a $50 million commitment to Meridian and proposes a $350 million group limit, how far over the limit would the group be?

The [recorded run](../evals/meridian/fixtures/proposal.json) used one agent, three tool calls, and four model requests. The agent found the UK parent, obtained $322 million in current usage, and projected $372 million. That is **$22 million over the proposed limit** and **$122 million over the existing $250 million limit**.

| Stage                                               | Who does the work?                                                                                                                                                                               | What would justify the change?                                                                                                                                   |
| --------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **1. Single agent with domain tools** · implemented | One [Responses loop](../esi/agent.py) chooses among `find_entities`, `analyze_exposure`, and `project_credit`. Python resolves the group, follows control relationships, and calculates amounts. | Keep this as the baseline while it meets the analyst’s needs.                                                                                                    |
| **2. Single agent with finer tools** · proposed     | Let the same agent inspect a control path, retrieve a metric definition, or look up the evidence for one instrument. Keep the existing high-level tools available.                               | Analysts ask follow-ups that the aggregate report cannot substantiate. Test whether narrower tools improve evidence quality without increasing financial errors. |
| **3. Orchestrator with specialists** · proposed     | An orchestrator delegates entity resolution, exposure analysis, and risk assessment. Each specialist has a defined task and limited tools. The orchestrator reconciles their findings.           | Complex cases repeatedly lose context or require distinct permissions. Compare delegation with the best single-agent version. Count every handoff and retry.     |
| **4. Independent verification** · proposed          | A separate verifier checks material claims against source records and independently computed expectations before release. It can flag unsupported conclusions for review.                        | Material errors survive deterministic checks. Measure how many the verifier catches and how often it rejects a correct answer.                                   |

Verification can be tested directly on the single agent. It does not require a team of specialists. A second model reading the same summary can repeat the same mistake. For Meridian, have the verifier retrieve the approved limit record and independently distinguish it from the analyst’s proposed limit.

## What the traces suggest trying next

The [control trace](../evals/meridian/fixtures/control.json) shows an empty search for `Meridian Global Holdings, UK (GB)`. The agent retried with the legal name alone and selected the UK parent from two candidates. A small first experiment would give `find_entities` a separate jurisdiction field. Test whether it eliminates the extra lookup while preserving correct selection and requests for clarification on ambiguous names.

For Stage 2, ask **“Which ownership records justify including the $77 million from Components and Freight Services?”** First check the existing report. It already returns control links and source IDs. Add a dedicated lookup only if the existing evidence falls short. A successful experiment might leave the number of agents unchanged.

## How to decide whether to keep a change

1. **Preserve the previous version.** Turn observed failures into regression cases. Use [offline Promptfoo replay](../evals/meridian/README.md) to check recorded behavior. Fresh runs are needed to observe a changed agent.
2. **Change one variable.** Hold the ontology, snapshot, model, reasoning effort, questions, and total budget constant across stages. The [V0–V3 study](evaluation.md) varies data access and semantic knowledge separately. Keep agent architecture fixed in that study.
3. **Score the whole workflow.** Compare entity scope, financial amounts, evidence supporting each claim, and appropriate abstentions. Record model requests, tool calls, handoffs, tokens, end-to-end latency, and cost per correct answer across all agents.
4. **Keep the simplest design that meets the target.** Define acceptable error rates, latency, and cost before testing on held-out questions. Retain negative results. Three saved examples illustrate behavior and cannot establish which architecture wins.

Across all stages, keep the shared ontology, governed calculations, read-only tools, and source provenance. Credit approval remains outside the agent’s authority.
