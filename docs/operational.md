# Harbor Credit 2.0 with changing source data

The [operational deployment](../README.md#architecture) adds a graph sync worker and a separate container for simulation and progress monitoring to the [reference release](../README.md#reference-release). It uses the same five banking technologies, semantic API, and persistent Apache Jena Fuseki graph in an isolated bank. The December 2025 corporate portfolio and the two small examples have separate population IDs. A change to the example cannot change the corporate portfolio.

[![A revolving credit line changes groups. A payment affects the balance. A later correction changes the restated December report.](images/harbor-credit-worked-example.png)](images/harbor-credit-worked-example.svg)

[Vector diagram](images/harbor-credit-worked-example.svg) · [Regression results](operational-verification.md)

## Start the local demo

Use Docker with Compose, OpenSSL, and a POSIX shell. Run the following commands once from a fresh checkout. The launcher sources a trusted, private, shell-compatible `.env` file. Keep it separate from any reference installation.

```sh
deployment/operational init
deployment/operational install
```

The installer builds the images and uses [temporary Docker jobs](../compose.operational-tools.yaml) to generate the bank, provision accounts, and publish the initial graph. Four Compose projects stay up in the background. No host Python installation, foreground monitor, or second terminal is required.

| Project             | Containers                                                                                                  | Access                                                                                        |
| ------------------- | ----------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------- |
| harbor7-application | Analyst                                                                                                     | [Browser](http://127.0.0.1:8998/)                                                             |
| harbor7-platform    | Semantic API, graph worker, Fuseki, Graph Explorer                                                          | [API readiness](http://127.0.0.1:8198/ready), [ontology definitions](http://127.0.0.1:11445/) |
| harbor7-data        | Core and Risk on separate PostgreSQL instances, Lending on MySQL, Trading on ClickHouse, and KYC on MongoDB | Operator ports in [.env.example](../.env.example)                                             |
| harbor7-simulation  | Source simulator and progress monitor                                                                       | Banking network only. Use the launcher for operator commands.                                 |

**Credentials.** The init command refuses to overwrite an existing `.env`. It generates separate credentials for SQL loaders and the MySQL administrator. The installation creates MongoDB and source writer credentials in the operator directory. Service-specific keys, browser logins, and permissions live under `HC16_HOME`. Git ignores these files. The simulator receives the specific source credentials it uses. It has no MongoDB administrator secret, Docker socket, or access to the analyst network. The analyst has no source writer credentials and makes no paid model calls.

Sign in as `credit.analyst` or `risk.officer` using the corresponding `password-<login>` file in `output/demo7/secrets`. Use the officer login to inspect the shared issued example. Browser sessions expire in 30 minutes. The app signs short-lived credentials bound to the interaction. The service rechecks grants on each request.

### Operate an existing bank

| Command                             | Effect                                                                                 |
| ----------------------------------- | -------------------------------------------------------------------------------------- |
| `deployment/operational start`      | Start the existing bank, simulator, knowledge platform, and analyst in the background. |
| `deployment/operational status`     | Show all four projects, including the simulator's health status.                       |
| `deployment/operational stop`       | Stop the four projects and retain the volumes, receipts, and issued documents.         |
| `deployment/operational simulation` | Start just the simulator when the existing operational databases are running.          |

**Moving from the ten-container installation.** Stop the old foreground `scripts.progress session` with Ctrl+C in its terminal. Run `deployment/operational simulation` in the existing checkout. This keeps the same bank, graph, simulation clock, receipts, and historical documents. Do not run `init` or `install` again. The older `session` command now starts the same detached service.

**Reading progress.** The [monitor](../scripts/progress.py) checks all five sources, then sleeps for five seconds. The simulator's Docker health check tracks whether the loop completes. A connected source can still be late. The semantic layer reads the progress files and receipts through read-only mounts and withholds dependent results when required evidence is missing or stale. The default freshness window is 15 seconds (`HARBOR_MAX_DELAY`). Keep the bank volumes, operator files, initial registers, receipts, and historical documents together for recovery.

The launcher passes source instructions to the running simulator over standard input. Posting an event or explicitly advancing the business clock changes the simulated bank. Leaving the monitor running does not generate transactions or move the business date.

## Follow one change

On a freshly initialized bank, `deployment/operational example` advances the simulation from December 31, 2025 to January 31, 2026. It issues the original close, temporarily stops the worker, submits events, restarts services, checks history, and exercises access and outage controls. Run it once. Use `deployment/operational verify` afterwards for the five-source example, damaged-delivery checks, and all 14 portfolio closes. The final close requires the clock to have reached January 31.

In the browser, choose **Revolving credit · Alba and Bennett**. Compare the issued December 31 lines report with the same date restated using knowledge from January 3. Facility FC is the example. The other line in this small population belongs to a separate customer. For an intraday comparison, query the lines view through REST or MCP with an explicit UTC cutoff, such as `2026-01-02T10:30:00Z`.

| Selection     | What the answer represents                                                                                           |
| ------------- | -------------------------------------------------------------------------------------------------------------------- |
| Current       | The selected business time, after checking source progress and applicable graph publications.                        |
| As issued     | A stored, authorized document, including its original evidence.                                                      |
| As known then | A reconstruction using the business date and a specific knowledge cutoff.                                            |
| Restated      | The same business date with later information. A correction can change ownership while leaving the amount unchanged. |

A follow-up uses the parent result’s cutoff. Start a new request to refresh. A later approval, correction, or reversal does not replace a previously issued document. Choosing a different membership date changes which group receives an activity, while the original posting date stays fixed.

## Who changes what

| Source  | Examples                                                                                           | What reaches the graph worker                              |
| ------- | -------------------------------------------------------------------------------------------------- | ---------------------------------------------------------- |
| KYC     | Register or rename a company, dispute or transfer ownership, withdraw or approve an identity match | Dated identities and relationship notices                  |
| Core    | Post and reverse principal                                                                         | Event position and affected key. The amount stays in Core. |
| Lending | Amend a facility or deliver obligation records                                                     | Affected keys and modeled links                            |
| Trading | Close an FX or valuation batch                                                                     | Batch completion and modeled relationship links            |
| Risk    | Propose and approve a limit revision                                                               | Decision reference and modeled links                       |

The [source command](../scripts/source_event.py) appends to an ordered journal in the owning database. It keeps an independent receipt and compares the full instruction on retry. A pending or missing component prevents a multi-source change from silently appearing complete. The [worker](../harbor/change_worker.py) publishes dated links in private graph contexts and stages the corresponding directory before switching the active version. The [semantic layer](../harbor/operational.py) verifies the required positions directly. Simple account queries can run while a transfer or Trading update is pending.

To reproduce the payment separately on a fresh copy, prepare the following instruction as `payment.json`. Use either the manual path or the scripted example on that copy. The simulation clock moves forward.

```json
{
  "source": "core",
  "change": "post",
  "target": "ANorth",
  "actor": "core-operator",
  "reason": "Principal repayment",
  "event": "manual-repayment-1",
  "recorded": "2026-01-02T10:00:00Z",
  "effective": "2026-01-02",
  "values": { "delta": -10000000 }
}
```

```sh
deployment/operational event h16revolver payment.json
```

The amount is in cents. Repeating the same instruction has one effect. Reusing the event ID with a different amount is rejected. Reverse an entry by referring to the original event ID. For a Risk change, first use `deployment/operational propose <population> <proposal.json>`, then `deployment/operational event <population> <approval.json>` with a different actor and otherwise identical terms. PostgreSQL enforces separate submission and approval roles. See [the amendment example](../scripts/operational_lifecycle.py).

A source operator can limit the confirmed reporting horizon with `deployment/operational coverage <population> <source> <UTC-time>`. A source can stay connected while its data is late. The clock alone cannot extend the approved source calendar or supply a missing price. The shipped calendar ends on January 31, 2026.

The supported update path uses explicit source instructions. Arbitrary changes to initial tables without an independent record fail reconciliation. The original release continues to use its existing inventory checks for reproducibility. The warehouse comparison runs separately.
