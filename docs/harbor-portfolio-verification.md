# Harbor Credit · Portfolio verification

**December 22, 2026 · Phases 5 and 6 · Four-parent synthetic release**

The qualifying group contributed **$80 million of $200 million, or 40%**. Separate REST and MCP interactions returned the same financial results after both Docker services were recreated. The calculation used the corporate book in the new `hc_port1` snapshot at December 31, 2025. It makes no claim about concentration in the original 25,000-group bank.

## Which exposures counted?

| Ultimate parent | Registration | Principal activity | Current grade | Consolidated exposure | Decision |
|---|---|---|---|---:|---|
| Calder Works | GB | Machinery manufacture | BB | $80M | Eligible |
| Havel Technik | DE | Machinery manufacture | BBB | $45M | Investment grade |
| Granite Drives | US | Machinery manufacture | B | $50M | Outside Europe |
| Alpine Manufacturing Supply | CH | Wholesale trade | BB | $25M | Outside manufacturing |

Calder Works contributed $35M in commitments and a $5M guarantee. Its US distributor added $25M. The indirect Singapore services subsidiary added $15M. Jena returned both subsidiaries. Removing transitivity in an isolated graph removed only the $15M subsidiary. Restoring it recovered both. No modified membership was served.

The denominator included all four groups. The German subsidiary of Granite Drives remained in its US parent's group. The Swiss wholesaler's name and secondary manufacturing activity had no effect on its principal activity. No unresolved amount, duplicate contribution or quarantined party remained in the worked example.

## Native evidence

Each portfolio decision recorded 31 operations across 22 native tables and collections. The systems held 131 source records for this demonstration. The restricted record also includes SPARQL, authorization, the seven-party identity mapping, eligible and excluded decisions, financial inputs and contributions.

| Source | Confirmed contribution |
|---|---|
| KYC · MongoDB | Seven companies, five dated ownership assertions, parent disclosures and activity and registration evidence. A minority link and an expired control link did not add members. |
| Core · PostgreSQL | Eight account legs, including two CIFs attributed to the same legal entity, produced $109M drawn. |
| Lending · MySQL | Seven facilities totaling $185M left $76M undrawn. One guarantee active through close added $5M. One expired obligation was excluded. Six distinct pledged assets were tracked separately. |
| Trading · ClickHouse | The registered EUR 8M trade contributed $10M at the close rate. Its previous mark did not contribute. A canceled trade was excluded. The dated EUR rate also valued the EUR 36M German commitment at $45M. |
| Risk · PostgreSQL | Eight subjects and ten review events supported grade selection. The German parent had two accepted local subject IDs. Its current BBB review was 365 days old. |

The independent inventory reconciled nine counted instruments. Drawn, undrawn, derivatives and guarantees summed to **$109M + $76M + $10M + $5M = $200M**. The existing identity resolver matched 30 directory records to the seven companies. Each source used a distinct read-only portfolio principal.

## Verification boundaries

- **Live after recreation.** [The portfolio and Meridian checks](../tests/test_portfolio.py) both passed. Only the separate portfolio grant could obtain the corporate result. Denials had no native or graph business reads. Analyst and summary grants retained the separate [Meridian contract](../tests/test_harbor.py). That case still returned $322M against its $250M limit.
- **Offline classification checks.** Holding source observations fixed, the isolated BBB change moved only Havel Technik into the segment. The result moved from 40% to 62.5% ($125M of $200M) and back to 40%. Counting only the qualifying parent yielded $40M. Applying the criteria company by company yielded $50M.
- **Offline incomplete cases.** A 366-day-old German review left $45M unclassified, the $200M book intact and the definitive segment amount and share unavailable. A missing closing trade mark in the excluded US group preserved the $80M segment amount and withheld the denominator and share. The tests also covered unbounded subjects, withdrawals, conflicting joins, missing FX, alternate paths, cycles, conflicting parents and zero exposure. Variants stayed outside the live source population.
- **Regression suite.** The final application run recorded 188 passed and five opt-in skips. The two Harbor checks ran separately against Docker. Three other original integration checks were skipped. Starlette and RDFLib reported deprecation warnings. The network-isolated Jena publisher logged a nonfatal local hostname lookup error. The publication diagnostic, release checks and live reads succeeded.

## Independent review

The initial implementation review caught an incompatible KYC writer, missing-rate handling for separate collateral and a comparison test that supplied the wrong-method membership lists directly. The corrections use the new KYC collections explicitly, represent missing collateral FX independently and derive the comparison sets from source facts. Publication checks reconcile source fingerprints and reject invalid financial mappings before switching services.

The reviewer rechecked the active release and graph hashes, implementation files, 31 saved audit events and both mount reports. The review found no remaining blocker for this four-parent demonstration. The initial 184-test regression run was reviewed. Four further in-process tests verified REST and MCP responses for a missing mark, stale rating, conflicting servicing reference and zero denominator. These additional tests did not change the service or release.

## Release record

| Artifact | Identifier |
|---|---|
| Release | `224988a8dbde0f9ee205866eb93c9a18ca6d32432a35b77f336b040d6de4be8f` |
| Portfolio graph | `ffad10394e3120952b3f55447f56f765ececbf4ab62620020d9da240278e91f3` |
| Group graph | `9f057a22b2c5b9ff17789f22fdf4a91778e4103c683375114ba71173bab230e2` |
| Portfolio identity index | `5e873c61dd268a0f0b76708c41c212b11c13c956041326e773f6b4e6e2f8852d` |
| Branch | `feature/harbor-credit-v14` with local changes |

The six active Docker mounts are named volumes. They hold the two TDB2 stores, graph credential, service credentials, pinned release inputs and audit trail. Neither service uses a host bind mount. The staging volume is separate from the running services. The previous temporary staging area was retained for recovery. The [operating guide](harbor-portfolio.md) describes access and restarts.

Restricted evidence is preserved locally under `output/milestone-b/release-20261222T161350155009/`. The deployment and regression logs are `output/milestone-b/deployment.log` and `output/milestone-b/verified-tests.log`. No hosted model calls, scored experiment or full-scale bank generation were performed.
