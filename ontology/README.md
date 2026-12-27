# Financial ontology

[finance.ttl](../esi/finance.ttl) defines the local vocabulary. [fibo.ttl](../esi/fibo.ttl) adds four one-way subclass assertions against [FIBO master_2026Q3](https://github.com/edmcouncil/fibo/tree/2d73435a4419b66b7c9f44cb9763e35fe8ac7890). The publication includes the local vocabulary and mappings. No ontology downloads occur at runtime.

| Local class        | FIBO class and pinned source                                                                                                                          | Scope of the mapping                                                                                                                                                                                      |
| ------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| LegalEntity        | [BusinessEntity](https://github.com/edmcouncil/fibo/blob/2d73435a4419b66b7c9f44cb9763e35fe8ac7890/BE/LegalEntities/LegalPersons.rdf)                  | Every registered party in this demo is a commercial business. GroupParent denotes the legal entity that heads the group. The group comprises the parent and its controlled entities at the snapshot date. |
| CreditFacility     | [CreditFacility](https://github.com/edmcouncil/fibo/blob/2d73435a4419b66b7c9f44cb9763e35fe8ac7890/FBC/DebtAndEquities/Debt.rdf)                       | Each facility permits repeated draws against a commitment.                                                                                                                                                |
| Collateral         | [Collateral](https://github.com/edmcouncil/fibo/blob/2d73435a4419b66b7c9f44cb9763e35fe8ac7890/FBC/DebtAndEquities/Debt.rdf)                           | Each asset secures one or more credit facilities.                                                                                                                                                         |
| DerivativePosition | [Position](https://github.com/edmcouncil/fibo/blob/2d73435a4419b66b7c9f44cb9763e35fe8ac7890/FBC/ProductsAndServices/FinancialProductsAndServices.rdf) | Trading provides the exposure from a contract.                                                                                                                                                            |

These are subclass mappings. The publisher does not import the full FIBO ontology.

## From vocabulary to a report

The [graph publisher](../scripts/publish_graph.py) loads the vocabulary, [analytics definitions](../harbor/analytics.ttl), [credit concepts](../harbor/knowledge/bank.ttl), and [versioned policy](../docs/credit-policy.md). [SHACL shapes](../scripts/credit-measures.ttl) validate the definitions before publication. [Apache Jena Fuseki](../deployment/Temporal.java) serves the published graph.

The [semantic service](../harbor/graph.py) queries the control relationships with SPARQL. It combines group membership with [source records](../harbor/native.py) and executes the published calculation rules. In [Graph Explorer](../docs/graph-explorer.md), the public endpoint exposes only the definitions graph. Use the analyst workspace to inspect customer relationships.
