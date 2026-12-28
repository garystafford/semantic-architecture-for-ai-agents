# Harbor Credit 2.0

Harbor Credit shows how an AI agent uses an ontology, a knowledge graph, and a semantic layer to answer questions across five banking systems. The [synthetic portfolio](docs/credit2-portfolio.md) covers **258 corporate groups and $54.94 billion in gross exposure** at the December 31, 2025 close.

Browse customers and products, run a credit report, and inspect the evidence for each figure. The operational demo runs locally in Docker. Reports work without an API key.

[Read the companion article](https://blog.latentthoughts.com/when-ai-agents-need-an-ontology-and-a-semantic-layer) · [Watch the 4K walkthrough on YouTube](https://www.youtube.com/watch?v=a7uGW5RD3uo) (3:44)

![Harbor Credit dashboard showing portfolio totals, the five largest group exposures, the data coverage notice, and quick reports.](docs/images/harbor-credit-dashboard.png)

## Run Harbor

The operational demo runs **11 containers across four Docker Compose projects**. You can post a payment, transfer a company, and compare a report as issued with a later restatement. The [worked example](docs/images/harbor-credit-worked-example.svg) follows one credit line through those changes in a separate sample population.

For a new bank, use Docker with Compose, a POSIX shell, and OpenSSL on macOS or Linux. From a clean checkout, run these commands once.

```sh
deployment/operational init
deployment/operational install
```

The launcher creates a private `.env`, loads the five databases, publishes the initial graph, and starts the services in the background. Docker runs the Python code, including source simulation and progress monitoring. You can close the terminal.

For an **existing operational bank**, use `deployment/operational start`. Use `deployment/operational status` to list the four projects and `deployment/operational stop` to stop them while preserving the bank. The [operator guide](docs/operational.md) covers upgrading from the host monitor, credentials, source changes, and reporting dates.

- Open the [analyst workspace](http://127.0.0.1:8998/). Sign in as `credit.analyst` with the password from `output/demo7/secrets/password-credit.analyst`. Try the [Bennett walkthrough](#check-bennett-motor-groups-credit-limit).
- Open [Graph Explorer](http://127.0.0.1:11445/) to browse ontology definitions. Choose **Relationships** in the analyst workspace to inspect actual companies and ownership links.

## Architecture

[![Harbor Credit runs an analyst, four knowledge platform services, five databases, and one source simulator and progress monitor. The graph worker publishes dated relationships. The semantic layer checks source progress and reads the financial records.](docs/images/harbor-credit-architecture.png)](docs/images/harbor-credit-architecture.svg)

[Full-size SVG](docs/images/harbor-credit-architecture.svg) · [PNG](docs/images/harbor-credit-architecture.png) · [Follow a payment and an ownership change](docs/operational.md#follow-one-change)

| Docker Compose project                                      | Containers | Responsibility                                                                                                                               |
| ----------------------------------------------------------- | ---------: | -------------------------------------------------------------------------------------------------------------------------------------------- |
| [harbor7-application](compose.operational-application.yaml) |          1 | The [analyst](demo/analyst.py) serves the browser and calls the semantic layer through REST or the Model Context Protocol (MCP).             |
| [harbor7-platform](compose.operational-platform.yaml)       |          4 | The semantic API, graph sync worker, Apache Jena Fuseki, and Graph Explorer share a private network.                                         |
| [harbor7-data](compose.operational-data.yaml)               |          5 | KYC uses MongoDB, Core and Risk use separate PostgreSQL instances, Lending uses MySQL, and Trading uses ClickHouse.                          |
| [harbor7-simulation](compose.operational-simulation.yaml)   |          1 | The simulator accepts operator instructions and checks progress in each source. It connects only to the banking network and exposes no port. |

**What happens when a record changes?** The [simulator](scripts/source_event.py) writes the authorized event to the owning database and saves a receipt. The [worker](harbor/change_worker.py) reads change notices and publishes dated relationships and identity matches to Fuseki. Balances and valuations stay in their source systems. The [monitor](scripts/progress.py) checks each source against its receipts and records how far reporting can safely proceed.

**What happens when someone runs a report?** The [semantic layer](harbor/operational.py) checks access, source progress, and any required graph updates. It queries the graph for relationships, reads the [native records](harbor/native.py), and applies the [credit policies](docs/credit-policy.md). If a transfer is pending, a group report can wait while a payment inquiry still succeeds. Previously issued reports retain their original evidence.

The operational profile disables paid inference. The analyst's report controls work locally. In the [reference release](#reference-release), an optional OpenAI model can select tools for a natural language question. The semantic layer makes no model calls.

## Check Bennett Motor Group’s credit limit

> Would cutting Bennett Motor Group’s unused credit commitments in half bring the group back within its $325 million limit?

**No.** The group’s 11 companies have $370.83 million in gross exposure, including $89.98 million in unused credit. Halving that portion still leaves Bennett **$840,392 over its limit**.

| Reduction in unused commitments | Gross exposure | Position against the $325M limit |
| ------------------------------- | -------------: | -------------------------------: |
| None                            |   $370,831,100 |                 $45,831,100 over |
| 50%                             |   $325,840,392 |                    $840,392 over |
| 55%                             |   $321,341,322 |                 $3,658,678 under |

Gross exposure includes full credit commitments, active guarantees at face value, and positive trading valuations. Each credit line already includes its drawn balance.

### Reproduce the result

1. In the [analyst workspace](http://127.0.0.1:8998/), choose **Corporate credit · 2.0**, **As known then**, and **December 31, 2025**.
2. Open **Customers**, search for **Bennett**, and choose **Analyze** on the row where **Customer** is **Bennett Motor Group Ltd**.
3. Enter **50** under **Reduce unused commitments by (%)** and choose **Check group exposure and limit**. Repeat with **55**.
4. Choose **Explain** to see the records behind the result. Both scenarios leave the source data unchanged.

## Verification and results

The [eleven-container system checks](docs/operational-verification.md) cover changes to source data, historical reporting, and all 14 portfolio closes through REST and MCP. The [three follow-up questions](docs/operational-questions.md) use the separate revolving credit example. The [CI workflow](.github/workflows/unit-tests.yml) runs the offline tests. The studies below used the reference release.

| Evidence                                                                                                              | What it covers                                                                                                                                    |
| --------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------- |
| [Architecture comparison](docs/agent-comparison.md)                                                                   | Six questions in 18 Codex sessions. Financial accuracy, tool calls, and elapsed time for each answer.                                             |
| [Portfolio regression](docs/credit2-regression.md) · [231 case results](docs/regression-results.csv)                  | The policy revision passed 204 AI scenarios and 27 controls through both interfaces after retries. The earlier hosted run is reported separately. |
| [Policy verification](docs/credit-policy-results.md) · [40 implementation findings](docs/harbor-rule-verification.md) | Calculation rules, permissions, data quality, changes to published policy, and rollback.                                                          |

The recorded studies and regression runs are separate from PR checks. The repository contains the synthetic data generators and test code. Local credentials, database volumes, model sessions, and private regression receipts stay outside Git.

## Reference release

The original nine-container deployment reproduces the published studies. It uses a separate bank, credentials, and ports. See the [reference installation guide](docs/credit2.md) and [restart instructions](docs/credit2.md#restart-on-the-installed-demo-machine).

[Original architecture (SVG)](docs/images/harbor-credit-reference-architecture.svg) · [Original architecture (PNG)](docs/images/harbor-credit-reference-architecture.png) · [Original Docker Desktop view](docs/images/harbor-credit-docker-desktop.png)

## License

[MIT License](LICENSE) © 2026 Gary A. Stafford.
