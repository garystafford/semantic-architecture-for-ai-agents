# Six questions across three agent architectures

In the December 25 comparison, 18 independent Codex sessions used GPT-6.2 Sol with medium reasoning and the same 258-group portfolio. Each combination of question and architecture ran once. The results describe this small set of questions. They do not establish a general accuracy rate for a model or architecture.

| Architecture | Agent access                                                           | Financially correct | Tool calls | Total session time |
| ------------ | ---------------------------------------------------------------------- | ------------------: | ---------: | -----------------: |
| A            | Native SQL and MongoDB queries across the five sources                 |                 2/6 |        396 |           1606.9 s |
| B            | The same drivers plus the ontology and published relationships         |                 5/6 |        551 |           1504.2 s |
| C            | Harbor’s semantic API, with source and graph access inside the service |                 6/6 |        167 |            775.4 s |

## Financial accuracy and effort

Each cell gives the financial result, number of agent tool calls, and elapsed seconds. Tool calls include pagination, status checks, and unsuccessful requests. A single semantic API call may execute multiple database queries. The elapsed times include waiting and overlap with other sessions and regression work.

| Question                                        |      A · Databases | B · Add ontology and relationships |   C · Semantic API |
| ----------------------------------------------- | -----------------: | ---------------------------------: | -----------------: |
| Q1. Borrower utilization across systems         | Yes · 35 · 115.5 s |                 Yes · 46 · 146.6 s |  Yes · 18 · 41.2 s |
| Q2. Spanish borrowers with a negative outlook   | Yes · 38 · 267.5 s |                 Yes · 44 · 260.8 s | Yes · 41 · 307.5 s |
| Q3. Primary and joint borrowing                 |  No · 67 · 239.4 s |                 Yes · 58 · 233.4 s | Yes · 33 · 136.1 s |
| Q4. Control groups and named limits             | No · 141 · 450.2 s |                 No · 219 · 316.3 s | Yes · 56 · 156.3 s |
| Q5. Limit breaches caused by membership changes |  No · 75 · 329.0 s |                 Yes · 86 · 317.8 s |   Yes · 5 · 52.3 s |
| Q6. Reporting coverage for derivatives          |  No · 40 · 205.4 s |                 Yes · 98 · 229.2 s |  Yes · 14 · 82.0 s |

The score required one financially correct answer under the published rules. Listing the right amount among unresolved alternatives earned no credit. The requests for official assessments in Q5 and Q6 did not affect this score.

In Q3, the graph-assisted session correctly distinguished primary borrowing from joint liability. The database-only session used the lender’s retained share. In Q4, the database-only session identified 84 companies and the graph-assisted session identified 19. Only four qualified. The semantic API applied the two limit definitions consistently. All six B sessions queried both the ontology and the published relationships. All six C sessions used the semantic API. The requested report determined which sources the service read.

## Questions as asked

**Q1.** Who is the borrower with registration number `R1a7bfbca6b33cf45`? For that legal entity alone, give its KYC jurisdiction, current internal rating and outlook. Show its committed, drawn and undrawn amounts and utilization by credit facility and overall. Which facility is most heavily used by percentage? Report the borrower’s positive derivatives value separately.

**Q2.** Review BayDelta Technology F2527A Ltd, LakeStone Logistics 7F4498 Ltd, CoastCoral Labs 476DA0 Ltd and BrightLarch Motors 01C32B Ltd as individual borrowers. Which have Spain as their KYC jurisdiction and a negative credit outlook? For each match, show the rating, drawn and undrawn credit, face value of outstanding guarantees and positive derivatives value. What is the combined undrawn commitment for the qualifying borrowers?

**Q3.** As of December 31, 2025, what is Bennett Motor Group Ltd’s consolidated drawn credit exposure? How does that differ from the total drawn credit for which its group members are legally liable? Reconcile the difference by facility, identifying the companies involved and explaining why the amounts differ.

**Q4.** Across the bank’s December 31, 2025 credit portfolio, identify every company for which Harbor can determine compliance with its corporate-control group commitment limit but cannot determine compliance with its named-group commitment limit, or vice versa. For each company, identify which limit can be assessed, its exposure, approved limit and remaining headroom. Identify which other assessment requires review and explain why the two group definitions can produce different outcomes.

**Q5.** Across the bank, which groups would move from within their approved control-based commitment limit to over it because of December membership changes alone? Give the commitment amounts before and after the membership change, its impact, the limit, the excess and the required escalation. Cite Harbor’s official limit determination.

**Q6.** Across the derivatives portfolio, how many netting sets have a potential future exposure figure that Harbor accepts for reporting? Give the total population, the covered count and percentage, and a breakdown of all exceptions by reason. Cite Harbor’s official assessment.
