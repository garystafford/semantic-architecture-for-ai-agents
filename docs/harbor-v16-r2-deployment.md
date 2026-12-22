# Harbor Credit v1.6 R2 deployment verification

On December 22, 2026, the [primary local deployment](harbor-v16.md#run-and-recover) moved to the main checkout with the permanent R2 data. The application tree at `48a567b` includes merge `fcee0a3` and the pytest discovery fix. This record documents that deployment retrospectively.

| Check | Observed result |
| --- | --- |
| Fresh Python 3.11 checkout | Dependency check and small fixture passed. 577 tests passed, 96 required local prerequisites and skipped. |
| Provisioned checkout | 669 tests passed, four historical integration checks skipped. Those require separate full-book or portfolio releases, a historical Harbor service setup or a closed TDB2 copy. |
| R2 data | All three population manifests and indexes matched the release. The corporate book contains 25,000 groups. The latest reporting close is January 31, 2026. |
| Service migration | The API and Explorer matched the R2 publication and graph. The new containers retained the original volume bindings and 51 existing job IDs. |
| REST and MCP | Both returned the same selected corporate party, exposure and grade before and after stopping v1.4. Each query reported KYC, core banking, lending, risk, trading and Fuseki. |
| Graph Explorer | Verified 1,205 named graphs, 85 ontology triples, a corporate control graph and read-only request controls. |
| Retirement | Removed 48 stopped validation containers and five legacy v1.4 containers after archival. All 92 pre-existing Docker volumes remained. |

The checks used a typed plan with model calls disabled. They covered the deployment and one end-to-end query on each interface. See the separate [R4 full validation](harbor-v16-r4-results.md) and [R5 targeted rerun](harbor-v16-r5-results.md) for model behavior. The historical study archives, private logs, release files and recovery copies remain outside Git.
