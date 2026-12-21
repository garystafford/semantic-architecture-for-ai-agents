# Future experiment · Does a virtual graph interface help the agent?

**Deferred research note · Outside [Study 4, Draft 3](native-query-study-design.md)**

Retain the C and D labels from the [five-configuration proposal](five-way-production-design.md). No implementation, middleware selection, preflight, spending, or execution is approved. This note reserves the question for a separate design review.

| Proposed comparison | What stays fixed                                  | What changes                                      |
| ------------------- | ------------------------------------------------- | ------------------------------------------------- |
| C versus B          | Ontology, mappings, and agent-calculated measures | SPARQL over a virtual graph versus native queries |
| D versus E          | Ontology, mappings, and governed measures         | SPARQL over a virtual graph versus native queries |
| D versus C          | Virtual graph access and ontology                 | Availability of governed measures                 |

The graph interface may change planning, inference, join execution, network traffic, and latency. Interpret the result as a comparison of end-to-end query paths. Separate translation failures from errors in the agent's reasoning.

Before designing any run, establish how a proposed translator could reach both PostgreSQL instances, MySQL, ClickHouse, and MongoDB at request time. Document supported operations, source permissions, and how a graph result would trace to native reads. A preloaded financial graph or merged database would change the hypothesis and require explicit approval.

A future brief must specify its own controls, held-out questions, source versions, workload, cost estimates, and approval record. Plan for contemporaneous native controls unless comparability with earlier evidence can be established. No future costs are included in Study 4.
