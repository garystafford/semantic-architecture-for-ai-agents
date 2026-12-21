# Architecture and implementation plan

## Research objective

To what extent does explicit semantic knowledge improve the correctness, completeness, consistency, explainability and efficiency of AI agents operating across heterogeneous enterprise data sources?

The primary demonstration is financial services: consolidated credit and counterparty risk at a fictional commercial and investment bank. Healthcare, life sciences, insurance and industrial manufacturing are follow-up article extensions, not separate builds.

## Design decisions

1. Keep the five source systems independent; simulate different local IDs and schemas. The KYC system supplies synthetic registry IDs and direct control assertions. Core banking supplies drawn balances. Lending supplies contractual commitments and collateral. Trading supplies positive counterparty exposures. Risk supplies group limits. Use explicit mappings rather than prompt-based arithmetic.
2. Separate ontology (OWL TBox), materialized facts (RDF ABox), source identity resolution, and business calculations. Python materializes subclass and control transitivity/subproperty entailments. See the [mapping register](../ontology/README.md) for FIBO alignment and SHACL coverage. General OWL reasoning remains open.
3. Use deterministic synthetic generation with a reproducible seed. Project the canonical ledger into five source schemas. Compute expected reports from ledger amounts and scope flags independently of RDF traversal. Do not expose ground truth to the agent.
4. Keep gross commitment exposure separate from regulatory measures and collateral-adjusted metrics. No write-capable tools. Record source IDs, snapshot versions, query time, transformation version, and eventual inference paths. Enterprise reports use eight currencies and a fixed closing date. Arbitrary historical dates remain future work.
5. Build a single service interface and allow alternate backends for controlled experiments. Run the agent via bounded Responses API tools; later add MCP if useful for portability. Add a graph explorer and side-by-side evaluation UI only after the calculations are trustworthy.

## Agent architecture

The current application uses one agent. The [four-stage recommendation](agent-evolution.md) uses recorded Meridian questions to explain when finer tools, specialist agents, or independent verification might help. These are optional changes to test separately from the data access variants in M4.

## Roadmap

| Milestone                 | Deliverable                                                                                                                              | Acceptance                                                                     |
| ------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------ |
| M0: vertical slice        | 5 source adapters, ontology, generator, read-only calculations, CLI                                                                      | Meridian golden case passes, five-database integration covered by opt-in tests |
| M1: enterprise foundation | four pinned FIBO mappings and SHACL in place, named enterprise snapshots in place, persistent RDF store pending                          | documented mappings; validation and integration tests pass                     |
| M2: realistic data        | [enterprise profile](enterprise.md) with eight currencies, signed postings, dated relationships, stale records, and ambiguous identities | reproducible scale tiers; independent reconciliation                           |
| M3: AI demo               | Responses API tools, graph visualization, interactive risk scenario                                                                      | agent answers scenario with traceable evidence, correct caveats                |
| M4: controlled study      | four variants, 100 held-out questions, five repetitions                                                                                  | 2,000 completed or explicitly failed executions, raw traces and metrics        |
| M5: article               | financial implementation, four industry architecture extensions                                                                          | clearly separate measured findings from proposals                              |

## Reproducible scale tiers

- Smoke: 1 group, 26 records.
- Development: 100–1,000 groups, 2,600–26,000 records.
- Original baseline run with 25,000 groups and 50 entries per account generates 100,000 companies, 100,000 accounts, 100,000 facilities, 100,000 positions, 50,000 collateral assets, and 5 million signed transactions. Amounts use USD throughout. All companies have one account and one facility. The fixed closing date is December 31, 2025.

- Enterprise profile with 25,000 groups and seed 42 produced 115,916 KYC companies, 266,978 accounts, and 8,817,939 signed postings. See the [enterprise guide](enterprise.md) for snapshot semantics.

## Follow-up article: industry extensions

| Industry           | Five source systems                                                        | Flagship question                                                                       |
| ------------------ | -------------------------------------------------------------------------- | --------------------------------------------------------------------------------------- |
| Financial services | KYC, core banking, lending, trading, risk                                  | What consolidated exposure does this distressed group create?                           |
| Healthcare         | EHR, laboratory, pharmacy, revenue cycle, clinical operations              | Which patients have documented care gaps and operational barriers for clinician review? |
| Life sciences      | discovery, trial management, EDC, pharmacovigilance, manufacturing quality | Which trial safety signals correlate with batches or exposures?                         |
| Insurance          | policy, claims, underwriting, customer/distribution, reinsurance           | What is modeled exposure and recoverable reinsurance in a catastrophe scenario?         |
| Manufacturing      | ERP, PLM, MES, WMS, CRM                                                    | How will a supplier delay propagate to orders and revenue?                              |

Other industry implementations are explicitly out of scope for the first project.
