# Harbor Credit 2.0 with changing source data

The [operational deployment](../README.md#architecture) serves one corporate portfolio across all five tabs. The analyst uses the portfolio configured in `HARBOR_PORTFOLIOS`. The browser, natural language queries, issued documents, comparisons, and source status all use that same portfolio.

## Start the local demo

Use Docker with Compose, OpenSSL, and a POSIX shell. Run the following commands once from a fresh checkout. The launcher sources a trusted, private, shell-compatible `.env` file.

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

**Credentials.** The init command refuses to overwrite an existing `.env`. It generates separate credentials for SQL loaders and the MySQL administrator. The installation creates MongoDB and source writer credentials in the operator directory. Service-specific keys, browser logins, and permissions live under `HC16_HOME`. Git ignores these files. The simulator receives the specific source credentials it uses. It has no MongoDB administrator secret, Docker socket, or access to the analyst network. The analyst has no source writer credentials. Paid inference is off by default.

Sign in as `credit.analyst` or `risk.officer` using the corresponding `password-<login>` file in `output/demo7/secrets`. Browser sessions expire in 30 minutes. The app signs short-lived credentials bound to the interaction. The service rechecks grants on each request.

### Trace a report

[Phoenix tracing](phoenix.md) adds a local dashboard and a twelfth container to the existing four projects. It is off by default. You can inspect manual reports without enabling paid inference.

### Enable the AI Analyst

The [model configuration](../deployment/credit2-models.json) defines the default model and reasoning effort. To override them, set `HC16_OPENAI_MODEL` and, if supported, `HC16_REASONING_EFFORT` in the private `.env`. To enable natural language questions, put only `OPENAI_API_KEY=...` in a private file outside the repository. Set `ESI_OPENAI_ENV_FILE` to its absolute path and `HC16_PAID_ENABLED=1` in the operational `.env`. Run `deployment/operational analyst` and reload the browser. Only the analyst receives the key as a Docker secret. Submitting a question can incur API charges. To disable inference, restore `HC16_PAID_ENABLED=0` and rerun the command.

### Operate an existing bank

| Command                             | Effect                                                                                 |
| ----------------------------------- | -------------------------------------------------------------------------------------- |
| `deployment/operational start`      | Start the existing bank, simulator, knowledge platform, and analyst in the background. |
| `deployment/operational status`     | Show all four projects, including the simulator's health status.                       |
| `deployment/operational stop`       | Stop the four projects and retain the volumes, receipts, and issued documents.         |
| `deployment/operational simulation` | Start just the simulator when the existing operational databases are running.          |

**Reading progress.** The [monitor](../scripts/progress.py) checks all five sources, then sleeps for five seconds. The simulator's Docker health check tracks whether the loop completes. A connected source can still be late. The semantic layer reads the progress files and receipts through read-only mounts and withholds dependent results when required evidence is missing or stale. The default freshness window is 15 seconds (`HARBOR_MAX_DELAY`). Keep the bank volumes, operator files, initial registers, receipts, and historical documents together for recovery.

The launcher passes source instructions to the running simulator over standard input. Posting an event or explicitly advancing the business clock changes the simulated bank. Leaving the monitor running does not generate transactions or move the business date.

## January lending

The [Banking System Simulator](../scripts/lending_cycle.py) books January lending through coordinated deliveries to Lending and Core Banking. To advance a fresh bank from December to January, run the following two commands once. They change the simulated bank and leave services running.

```sh
deployment/operational event advance 2026-01-31T23:59:59Z
deployment/operational lending-cycle
```

If the bank is already at the January close, skip the clock advance. Repeating the same lending cycle reuses its recorded source positions. The command refuses unrelated changes to the two corporate journals.

The simulation assigns renewal probabilities of 91% for revolvers, 83% for working capital, and 66% for trade finance. Continuing facilities also give existing borrowers a 2.5% chance of requesting an additional working capital line. These are demonstration assumptions. Terms and draws vary by contract. Renewals start the day after maturity and link back to the previous facility in the lending instruction. All bookings arrive together at month-end, so earlier information cutoffs retain their original reports. The graph worker publishes the corresponding relationships. Wait for **Data Operations** to show both deliveries in sync before reading the new totals.

The dashboard checks every group for missing exposure, balance, and rating fields separately. Expired credit ratings prompt a review. Their verified exposures remain included.

## Follow one change

Open **Data Operations** after the January cycle. Look for **January lending** under both Core banking and Lending. Each source reports its own progress. A matching processed and observed count means the graph worker has caught up to that source. The simulator stays idle between instructions apart from monitoring.

Return to **Dashboard**. Choose **As known then** and December 31, 2025. Leave **Known through** blank for the original close. Switch back to **Current** to include the new lending. Use **Compare reports** to hold the reporting date fixed while changing the information cutoff. The comparison only offers issued documents for your role and portfolio.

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

For a Risk change, first use `deployment/operational propose <population> <proposal.json>`, then `deployment/operational event <population> <approval.json>` with a different actor and otherwise identical terms. PostgreSQL enforces separate submission and approval roles. See [the amendment example](../scripts/operational_lifecycle.py).

A source operator can limit the confirmed reporting horizon with `deployment/operational coverage <population> <source> <UTC-time>`. A source can stay connected while its data is late. The clock alone cannot extend the approved source calendar or supply a missing price. The shipped calendar ends on January 31, 2026.

The supported update path uses explicit source instructions. Arbitrary changes to initial tables without an independent record fail reconciliation.
