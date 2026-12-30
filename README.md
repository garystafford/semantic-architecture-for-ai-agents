# Harbor Credit 2.0

Harbor Credit shows how an AI agent uses an ontology, a knowledge graph, and a semantic layer to answer questions across five banking systems. The [synthetic portfolio](docs/credit2-portfolio.md) covers **258 corporate groups**. Gross exposure was **$54.94 billion** at the December 31, 2025 close and **$55.22 billion** after the simulated January lending cycle.

Follow a company through its ownership chain, inspect a credit line, and trace a report back to its source records. The operational demo runs locally in Docker. Reports work without an API key.

[Read the companion article](https://blog.latentthoughts.com/when-ai-agents-need-an-ontology-and-a-semantic-layer) · [Watch the 4K walkthrough on YouTube](https://www.youtube.com/watch?v=a7uGW5RD3uo) (3:44)

![The January dashboard shows $55.22B in exposure, all five feeds current, the graph in sync, and 14 credit ratings due for review.](docs/images/harbor-credit-dashboard.jpg)

## Run Harbor

The operational demo runs **11 containers across four Docker Compose projects** by default. [Enable Phoenix](docs/phoenix.md) to run **12 containers** and inspect agent traces. One workspace serves the corporate credit portfolio. Changing the reporting date lets you revisit earlier closes without switching databases.

For a new bank, use Docker with Compose, a POSIX shell, and OpenSSL on macOS or Linux. From a clean checkout, run these commands once.

```sh
deployment/operational init
deployment/operational install
```

The launcher creates a private `.env`, loads the five databases, publishes the initial graph, and starts the services in the background. Docker runs the Python code, including source simulation and progress monitoring. You can close the terminal.

New banks start at the December close. The [January lending cycle](docs/operational.md#january-lending) adds 140 renewals and 35 new facilities through the Banking System Simulator. December remains available with its original balances.

For an **existing operational bank**, use `deployment/operational start`. Use `deployment/operational status` to list the four projects and `deployment/operational stop` to stop them while preserving the bank. The [operator guide](docs/operational.md) covers credentials, source changes, and reporting dates.

## Explore the workspace

Open the [analyst workspace](http://127.0.0.1:8998/). Sign in as `credit.analyst` using the password in `output/demo7/secrets/password-credit.analyst`. Try the [Bennett walkthrough](#check-bennett-motor-groups-credit-limit).

| Tab | What to try |
| --- | --- |
| Dashboard | Check portfolio totals and the largest exposures. Rating reviews and missing exposure data have separate notices. |
| Customers | Search for Bennett, select **Ownership**, and follow the chain of control. |
| Products | Browse credit lines, accounts, trades, and guarantees. Select **History** to inspect the underlying records. |
| AI Analyst | Ask a question about your selection or run a report. Choose **Explain** to see the supporting evidence. |
| Data Operations | Check each source, compare observed and processed changes, and inspect the report queue for your session. |

[Graph Explorer](http://127.0.0.1:11445/) shows the [ontology definitions](docs/graph-explorer.md). The workspace shows the actual company relationships and financial records for your reporting date.

## Architecture

[![Harbor Credit runs an analyst, four knowledge platform services, five databases, and one Banking System Simulator. The graph worker publishes dated relationships. The semantic layer checks source progress and reads the financial records.](docs/images/harbor-credit-architecture.png)](docs/images/harbor-credit-architecture.svg)

[Full-size SVG](docs/images/harbor-credit-architecture.svg) · [PNG](docs/images/harbor-credit-architecture.png) · [Follow a source change](docs/operational.md#follow-one-change)

| Docker Compose project                                      | Containers | Responsibility                                                                                                                               |
| ----------------------------------------------------------- | ---------: | -------------------------------------------------------------------------------------------------------------------------------------------- |
| [harbor7-application](compose.operational-application.yaml) |          1 | The [analyst](demo/analyst.py) serves the browser and calls the semantic layer through REST or the Model Context Protocol (MCP).             |
| [harbor7-platform](compose.operational-platform.yaml)       | 4 or 5 | Optional [Phoenix](compose.phoenix.yaml) receives traces over a separate network. The semantic API, graph sync worker, Apache Jena Fuseki, and Graph Explorer share a private network.                                         |
| [harbor7-data](compose.operational-data.yaml)               |          5 | KYC uses MongoDB, Core and Risk use separate PostgreSQL instances, Lending uses MySQL, and Trading uses ClickHouse.                          |
| [harbor7-simulation](compose.operational-simulation.yaml)   |          1 | The Banking System Simulator posts authorized changes and checks progress in each source. It connects only to the banking network and exposes no port. |

**What happens when a record changes?** The [simulator](scripts/source_event.py) writes the authorized event to the owning database and saves a receipt. The [worker](harbor/change_worker.py) reads change notices and publishes dated relationships and identity matches to Fuseki. Balances and valuations stay in their source systems. The [monitor](scripts/progress.py) checks each source against its receipts and records how far reporting can safely proceed.

**What happens when someone runs a report?** The [semantic layer](harbor/operational.py) checks access, source progress, and any required graph updates. It queries the graph for relationships, reads the [native records](harbor/native.py), and applies the [credit policies](docs/credit-policy.md). If a transfer is pending, a group report can wait while a payment inquiry still succeeds. Previously issued reports retain their original evidence.

The **AI Analyst** can use an [optional OpenAI connection](docs/operational.md#enable-the-ai-analyst) to translate a natural language question into a report request. Paid inference is off by default. Browsing, report buttons, and the semantic layer work without model calls.

## Check Bennett Motor Group’s credit limit

> Would cutting Bennett Motor Group’s unused credit commitments in half bring the group back within its $325 million limit?

**No.** At the December 31, 2025 close, the group’s 11 companies had $370.83 million in gross exposure, including $89.98 million in unused credit. Halving that portion still leaves Bennett **$840,392 over its limit**.

| Reduction in unused commitments | Gross exposure | Position against the $325M limit |
| ------------------------------- | -------------: | -------------------------------: |
| None                            |   $370,831,100 |                 $45,831,100 over |
| 50%                             |   $325,840,392 |                    $840,392 over |
| 55%                             |   $321,341,322 |                 $3,658,678 under |

Gross exposure includes full credit commitments, active guarantees at face value, and positive trading valuations. Each credit line already includes its drawn balance.

### Reproduce the result

1. In the [analyst workspace](http://127.0.0.1:8998/), set **Report** to **As known then** and **Reporting date** to **December 31, 2025**. Leave **Known through** blank.
2. Open **Customers**, search for **Bennett**, and choose **Analyze** on the row where **Customer** is **Bennett Motor Group Ltd**.
3. Enter **50** under **Reduce unused commitments by (%)** and choose **Check group exposure and limit**. Repeat with **55**.
4. Choose **Explain** to see the records behind the result. Both scenarios leave the source data unchanged.

## Verification and results

The [system checks](docs/operational-verification.md) cover source changes, historical reporting, and the REST and MCP interfaces. [CI](.github/workflows/unit-tests.yml) runs the offline Python and JavaScript tests. The studies below record earlier runs on separate test data.

| Evidence                                                                                                              | What it covers                                                                                                                                    |
| --------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------- |
| [Architecture comparison](docs/agent-comparison.md)                                                                   | Six questions in 18 Codex sessions. Financial accuracy, tool calls, and elapsed time for each answer.                                             |
| [Portfolio regression](docs/credit2-regression.md) · [231 case results](docs/regression-results.csv)                  | The policy revision passed 204 AI scenarios and 27 controls through both interfaces after retries. The earlier hosted run is reported separately. |
| [Policy verification](docs/credit-policy-results.md) · [40 implementation findings](docs/harbor-rule-verification.md) | Calculation rules, permissions, data quality, changes to published policy, and rollback.                                                          |

The recorded studies and regression runs are separate from PR checks. The repository contains the synthetic data generators and test code. Local credentials, database volumes, model sessions, and private regression receipts stay outside Git.

## License

[MIT License](LICENSE) © 2026 Gary A. Stafford.
