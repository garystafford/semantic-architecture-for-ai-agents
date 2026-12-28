# Operational demo verification

The December 28 retest used a fresh eleven-container installation with the simulator and progress monitor inside Docker. The comparison with the original portfolio covered all 14 monthly closes on REST and MCP. The [231 reference cases](credit2-regression.md) use a different deployment and separate test populations.

[Operator guide](operational.md) · [Worked example](images/harbor-credit-worked-example.svg) · [Reference release results](credit2-regression.md)

The operational tests exercise an isolated Harbor deployment. The application reads the five native systems and Fuseki. The corporate comparison uses an independent calculation over the original source generator. The smaller revolver and five-source examples have their own records and never enter the corporate totals. These are software and API regression checks. The previously recorded 231 scenarios and AI comparison retain their original scope.

## Current workspace

The browser check covered all five tabs. The Dashboard separated rating reviews from exposure coverage. Customers showed the Bennett ownership chain, Products showed renewed facilities and their history, and Data Operations showed five current sources and two processed lending deliveries. The live AI Analyst returned $368,913,792 in January gross exposure and a $325 million limit for Bennett Motor Group. The amounts matched the January portfolio report.

Run `node deployment/verify-analyst.mjs` with Node.js 20 or later to check login, the December Bennett scenario, and five-source evidence over REST and MCP without calling a model.

Standard installations load only the corporate portfolio. For lifecycle testing on a separate Docker host, initialize a fresh checkout and use `deployment/operational install --with-test-fixtures`. Run `deployment/operational verify-lifecycle` once on that installation. It changes test records, interrupts services, advances the clock, and books January lending. The standard installation refuses this command. After the [January lending cycle](operational.md#january-lending) has settled, `deployment/operational verify` checks source deliveries and portfolio results.

## January lending update

The operational app returned $54,938,327,539 for December 31 and $55,221,164,960 for January 31 after the [January lending cycle](operational.md#january-lending). The December dashboard rows matched for all 258 groups. Both closes matched the independently aggregated source amounts for each group over REST. The MCP facility report matched every new commitment and draw against the 140 renewals and 35 additional facilities. All 258 groups had verified gross exposure at both closes. Six ratings were stale in December and fourteen in January.

The earlier test runs below predate the January bookings. Their January results describe the original simulation.

## Eleven-container retest

The system checks ran on an isolated installation with its own databases and volumes. All 407 offline tests passed without skips, including nine new regression checks.

- The worked example exercised the ownership transfer, duplicate delivery, payment reversal, corrected close, access revocation, and delayed source. Sending the same payment through the simulator again confirmed its original position.
- The two interfaces agreed with the independent portfolio calculations at every close. The selected-company and expanded credit checks also passed. All 21 damaged deliveries were detected.
- Chromium exercised the dashboard, customer and product searches, the analyst's report and scenario controls, issued reports, and sign-out. Graph Explorer returned ontology definitions through its read-only interface.
- The checks container now mounts the analyst's model configuration read-only. The damaged-delivery reader accepts aligned Markdown tables and checks for 21 distinct scenarios.

The table below also includes earlier fault-injection and recovery checks. The [follow-up questions](operational-questions.md) have no AI comparison scores yet.

## Behavior checked

| Change or fault                               | Observed behavior                                                                                                                                                                                                                                                      | Evidence or test                                                                                     |
| --------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------- |
| Worker stopped during an ownership transfer   | A dependent line report waited. A Core payment was readable. A second delivery of that payment had one effect. In a separate offline rename, both groups waited.                                                                                                       | [Transfer](../scripts/verify_operational.py), [offline controls](../scripts/operational_controls.py) |
| Worker catches up and a payment is reversed   | Bennett held a single $3 million commitment. Principal moved from $2 million to $1.9 million and back. The 10:30 follow-up retained $1.9 million.                                                                                                                      | [Historical cutoffs](../scripts/verify_operational.py)                                               |
| Acquisition date corrected after issuance     | The issued December report still showed Alba. The restatement attributed the line to Bennett. An amendment made in January did not create a second December line.                                                                                                      | [Revision selection](../harbor/operational.py)                                                       |
| Eligibility and identity changed              | Registered a new company. Historical and current names resolved to the same party. A withdrawn match returned unknown, then resolved. An ownership interval expired without another transfer.                                                                          | [Lifecycle](../scripts/operational_lifecycle.py)                                                     |
| Lending arrived before Risk                   | The 10:30 report waited for the missing participant. At 11:30 it returned the two members.                                                                                                                                                                             | [Cross-source checks](../scripts/verify_operational.py)                                              |
| Source progress expired or Trading was behind | A current report waited. The missing January 2 valuation left gross exposure unknown. Removing a Trading receipt or the independent price register withheld the affected report. Core stayed available during the Trading tests.                                       | [Outage and recovery](../scripts/operational_outage.py)                                              |
| Incomplete or conflicting deliveries          | All 21 faults were detected in modified copies of native records using independent registers. These were in-process reconciliation tests.                                                                                                                              | [Delivery checks](../scripts/operation_rejections.py)                                                |
| Five-source scenario                          | The browser, REST, and MCP showed $1,200 against a $1,175 limit. Reducing unused credit by 10% gave $1,150 with $25 remaining.                                                                                                                                         | [Five-source calculations](../scripts/credit_checks.py)                                              |
| Publication interrupted                       | Offline tests injected failures around staging and activation, rejected an incompatible version, and exercised replay. The live demo stopped and restarted the worker and restarted the platform services.                                                             | [Publication fault tests](../tests/test_operational.py)                                              |
| Access changed                                | Verified 1,137 distinct references. The service denied a later page after revocation and stopped a running job. Restoring permission did not make the interrupted result available. The worker's notice reader was denied private journal payloads in all five stores. | [Access tests](../scripts/operational_controls.py)                                                   |
| Risk approval                                 | PostgreSQL rejected a submitter trying to approve, an approver trying to submit, and self-approval. An otherwise matching approval succeeded inside a transaction that was rolled back.                                                                                | [Risk roles and trigger](../scripts/risk_proposal.py)                                                |

### Missing ratings

Every group had a gross exposure. Three reporting dates were marked partial because ratings were missing for 37 groups in November 2025, six in December 2025, and 14 in January 2026. Both interfaces returned the same missing ratings. The independent financial calculation does not check grades.

## Issues found during retesting

- A late amendment produced duplicate versions of a facility in a restatement. The service now selects the active version by business date and knowledge cutoff before totaling.
- Follow-ups initially took a new view. They now inherit the parent cutoff, check overlapping source positions, and require a refresh if the view has changed.
- A host-side file replacement briefly interrupted unrelated readers in Docker. Individual suspensions now use separate entries. Missing or unreadable permissions fail closed. The failed runs were retained separately from the retest.
- The outage harness now confirms that each mount change is visible inside the semantic container before checking the response.

## Coverage of the six design findings

| Finding                    | Implementation                                                                                                                                                    | Boundary of verification                                                                                                |
| -------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------- |
| Stale answers              | [Progress signals](../scripts/progress.py) and [read checks](../harbor/operational.py) compare source receipts, the approved horizon, and the published position. | The local simulation uses operator-declared delivery times and a host progress loop.                                    |
| Superseded facts           | Revision chains and dated intervals preserve the original, correction, and scheduled expiry.                                                                      | Live checks covered a name, a transfer, an amendment, and a withdrawn match. Complex overlapping paths need more cases. |
| Partial publication        | [Publisher](../harbor/change_worker.py) and [directory](../harbor/directory.py) use immutable contexts, staged indexes, and activation checks.                    | Live restart and offline fault injection cover different failure modes. A full storage restore remains untested.        |
| Historical reporting       | [Service](../harbor/service.py) retains issued documents. The runtime reconstructs or restates at a selected cutoff.                                              | Verified a correction and four intraday observations. An issued document is required for retrieval.                     |
| Measure rules              | [Credit views](../harbor/credit.py) select declared inputs. Snapshot matching uses the exact source revision IDs and timestamps.                                  | Different membership rules were exercised. A live successor policy rollout was outside the run.                         |
| Frozen source fingerprints | [Reconciliation](../harbor/reconcile.py) compares complete native rows with retained instructions. New events have their own receipts.                            | Source data checks changed only in the operational profile. Authentication and artifact integrity checks remain.        |

## Coverage of the eight additional changes

| Area                 | Implemented                                                                                       | Remaining limit                                                                                                        |
| -------------------- | ------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------- |
| Identity             | Stable party IDs, dated registration checks, name changes, disputes, and explicit match decisions | Multiple registry schemes, ambiguous automatic rematching, and all cross-packet reuse cases have not been established. |
| Evidence             | Individual pages of up to 100 references and a checked continuation                               | Large results may retain all references in memory.                                                                     |
| Restricted summaries | Audience-level disclosure records, explicit refresh windows, and overlap checks                   | Offline tests cover approval and denial. A restored disclosure history still needs a live recovery test.               |
| Measures             | Permitted sums and averages at defined grains, plus governed derived fields                       | Only declared units and aggregations are available.                                                                    |
| Configuration        | Separate ports, project names, population configuration, and discovered reporting dates           | Fixture generators, some schema conventions, and the example launcher remain deployment-specific.                      |
| Memory               | Server cursors, per-packet reads, disk-backed row comparisons, and an indexed temporary ledger    | Some relationships, history queries, and outputs still grow with the selected population.                              |
| Individual access    | Signed interaction credentials, local logins, and separate per-user suspensions                   | This deployment assumes a trusted operator machine.                                                                    |
| Source writes        | Five journal writers, independent notices, and separate Risk proposal and approval roles          | Upstream systems must use the approved event path.                                                                     |

## What the demo establishes

The interactive service uses live native reads, a persistent graph, and a separate synchronization worker. Credited relationships require supported source events and publication. Core postings do not require a graph update. The portal uses individual local accounts and short-lived signed requests. The source processes and test operator still share a local workstation.

The profile supports a finite synthetic calendar and a trusted operator event format. It does not capture arbitrary SQL edits. The main report path can conservatively hold a broader group view when dependency scope is uncertain. Declared credit views use their own source lists. The service uses bounded database fetches and temporary per-account ledger indexes. Other joins, history queries, and some result collections can still materialize full packets.

The checks do not establish the 25,000-group scale target, remote disaster recovery, simultaneous recovery of every store, commercial identity management, or policy rollover beyond the supplied calendar. Cached local Docker images and mounted source were used in the running copy. A fresh rebuild of every image was not part of this verification. No inference or paid model evaluation was used.

## Earlier ten-container retest

All 398 automated tests passed with one warning. In that concurrent run, reports using the combined role continued while a separate analyst lost access to a running report and a later evidence page. The interrupted report stayed unavailable after access was restored.

The [portfolio checks](../scripts/credit_portfolio_checks.py) compared 3,642 group records per interface with an independent rollup. Group IDs, member counts, gross exposure, drawn and undrawn balances, limits, and headroom matched on both REST and MCP for all 14 closes. The dates below correspond to distinct reports and should not be summed.

| Close      | Groups |  Gross exposure | Over limit | REST  | MCP   |
| ---------- | -----: | --------------: | ---------: | ----- | ----- |
| 2024-12-31 |    258 | $56,482,367,920 |          0 | Match | Match |
| 2025-01-31 |    258 | $56,115,859,268 |          0 | Match | Match |
| 2025-02-28 |    258 | $56,280,905,111 |          0 | Match | Match |
| 2025-03-31 |    258 | $56,114,150,816 |          0 | Match | Match |
| 2025-04-30 |    258 | $56,421,490,240 |          0 | Match | Match |
| 2025-05-31 |    258 | $56,513,470,515 |          0 | Match | Match |
| 2025-06-30 |    258 | $56,718,732,448 |          0 | Match | Match |
| 2025-07-31 |    262 | $56,335,219,436 |          0 | Match | Match |
| 2025-08-31 |    262 | $55,996,352,973 |          0 | Match | Match |
| 2025-09-30 |    262 | $55,532,332,249 |          0 | Match | Match |
| 2025-10-31 |    262 | $55,312,486,454 |          0 | Match | Match |
| 2025-11-30 |    272 | $54,902,727,635 |          0 | Match | Match |
| 2025-12-31 |    258 | $54,938,327,539 |          1 | Match | Match |
| 2026-01-31 |    258 | $49,523,516,744 |          3 | Match | Match |

Both interfaces also passed the [expanded credit checks](../scripts/credit_checks.py), including 836 protection records, 767 group decisions, 1,656 obligations, 1,447 facility capacity results, 627 counterparty risk results, 843 asset claims, 190 business dependencies, and 1,842 guarantee network records. The checks distinguish a legitimate review or unavailable value from an incorrect calculation.
