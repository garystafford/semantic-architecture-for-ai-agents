# Financial ontology

[finance.ttl](../esi/finance.ttl) defines the local vocabulary. [fibo.ttl](../esi/fibo.ttl) adds four one-way subclass assertions against [FIBO master_2026Q3](https://github.com/edmcouncil/fibo/tree/2d73435a4419b66b7c9f44cb9763e35fe8ac7890). The graph builder follows these assertions to emit the corresponding types on instances. The vocabulary and shapes ship with the Python package. No ontology downloads occur at runtime.

| Local class        | FIBO class and pinned source                                                                                                                          | Scope of the mapping                                                                                                                                                                                      |
| ------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| LegalEntity        | [BusinessEntity](https://github.com/edmcouncil/fibo/blob/2d73435a4419b66b7c9f44cb9763e35fe8ac7890/BE/LegalEntities/LegalPersons.rdf)                  | Every registered party in this demo is a commercial business. GroupParent denotes the legal entity that heads the group. The group comprises the parent and its controlled entities at the snapshot date. |
| CreditFacility     | [CreditFacility](https://github.com/edmcouncil/fibo/blob/2d73435a4419b66b7c9f44cb9763e35fe8ac7890/FBC/DebtAndEquities/Debt.rdf)                       | Each facility permits repeated draws against a commitment.                                                                                                                                                |
| Collateral         | [Collateral](https://github.com/edmcouncil/fibo/blob/2d73435a4419b66b7c9f44cb9763e35fe8ac7890/FBC/DebtAndEquities/Debt.rdf)                           | Each asset secures one or more credit facilities.                                                                                                                                                         |
| DerivativePosition | [Position](https://github.com/edmcouncil/fibo/blob/2d73435a4419b66b7c9f44cb9763e35fe8ac7890/FBC/ProductsAndServices/FinancialProductsAndServices.rdf) | Trading provides the exposure from a contract.                                                                                                                                                            |

The alignment makes no equivalence claims and imports no upstream axioms. Control, minority ownership, guarantee obligations, and the gross commitment metric remain local. Full FIBO reasoning and a persistent graph store remain future work.

[shapes.ttl](../esi/shapes.ttl) validates one limit per group parent, one collateral link per facility in this example, nonnegative integer USD amounts, drawn balances within commitments, and source identifiers. Use `--validate` before exporting a graph. Database verification runs these checks on each sampled group.

To inspect the export, run the following SPARQL query against a freshly exported graph. Expect five entities including the parent in the enterprise example and three in the original fixture. Both exclude Meridian Ventures. Older exports use the previous parent class and must be regenerated for this query.

```sparql
PREFIX esi: <https://example.org/esi/finance#>
PREFIX le: <https://spec.edmcouncil.org/fibo/ontology/BE/LegalEntities/LegalPersons/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT DISTINCT ?name WHERE {
  ?parent a esi:GroupParent ; esi:controls* ?member .
  ?member a le:BusinessEntity ; rdfs:label ?name .
} ORDER BY ?name
```
