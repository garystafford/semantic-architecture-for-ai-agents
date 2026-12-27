# Harbor Credit 2.0

Harbor Credit shows how an AI agent uses an ontology, a knowledge graph, and a semantic layer to answer questions across five banking systems. The [synthetic portfolio](docs/credit2-portfolio.md) covers **258 corporate groups and $54.94 billion in gross exposure** at the December 31, 2025 close.

Browse customers and products, run a credit report, and inspect the evidence for each figure. Reports work without an API key. Natural language questions use the OpenAI Responses API when configured.

[Read the companion article](https://blog.latentthoughts.com/when-ai-agents-need-an-ontology-and-a-semantic-layer) · [Watch the 4K walkthrough on YouTube](https://www.youtube.com/watch?v=a7uGW5RD3uo) (3:44)

![Harbor Credit dashboard showing portfolio totals, the five largest group exposures, the data coverage notice, and quick reports.](docs/images/harbor-credit-dashboard.png)

## Run Harbor

On a **new installation**, use Python 3.11 and Docker with Compose. Run these commands from the repository root on macOS or Linux. The installer creates five local databases, loads the synthetic portfolio, publishes the graph, and starts the analyst.

```sh
python3.11 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-test.txt
deployment/harbor install
```

For an **existing bank**, follow the [restart instructions](docs/credit2.md#restart-on-the-installed-demo-machine) to reuse its data and credentials. The installer stops if it detects an existing installation.

- [Analyst workspace](http://127.0.0.1:8898/) offers Dashboard, Customers, Products, and AI Analyst. Try the [Bennett walkthrough](#check-bennett-motor-groups-credit-limit).
- [Graph Explorer](http://127.0.0.1:10445/) displays the published ontology.
- The [operator guide](docs/credit2.md) covers setup, [model configuration](docs/credit2.md#choose-a-model), and additional examples.

## Architecture

[![Harbor Credit 2.0 architecture. The browser opens the containerized AI analyst agent or Graph Explorer. The AI analyst calls OpenAI for inference. The semantic layer queries Fuseki and five banking databases to calculate reports.](docs/images/harbor-credit-architecture.png)](docs/images/harbor-credit-architecture.svg)

[Full-size diagram](docs/images/harbor-credit-architecture.svg) · [`application`](compose.application.yaml) · [`knowledge-platform`](compose.knowledge-platform.yaml) · [`data-sources`](compose.data-sources.yaml)

Docker Compose runs **nine containers** in three projects. The `application` project runs the AI analyst. The `knowledge-platform` stack runs as `harbor-credit2` with the semantic API, Fuseki, and Graph Explorer. The five banking databases run in `data-sources`. Only the semantic API joins the analyst’s internal network and the banking network.

![Docker Desktop showing all nine Harbor containers running, grouped by Compose project under data-sources, harbor-credit2, and application.](docs/images/harbor-credit-docker-desktop.png)

The browser opens two views. The **analyst workspace** runs credit reports. **[Graph Explorer](docs/graph-explorer.md)** shows the bank’s ontology and can read only its definitions. To inspect actual company relationships, choose **Relationships** in the analyst workspace.

1. **Plan the request.** The [AI analyst](demo/analyst.py) serves the workspace on port 8898 and orchestrates tool calls. For a question in plain English, the OpenAI Python SDK inside the container calls the Responses API over HTTPS. The configured model runs in OpenAI Cloud and decides whether to select a report or build a structured query. Report buttons skip the model. Both paths reach the same [semantic layer](harbor/api.py) through its FastAPI REST endpoints or its FastMCP server using the Model Context Protocol (MCP).
2. **Identify the group.** The API checks access and [queries Fuseki](harbor/graph.py) for the companies the parent controlled on the reporting date. The [ontology](ontology/README.md) defines corporate control. A separate [publisher](scripts/publish_graph.py) verifies and links records across systems before the graph is deployed.
3. **Calculate exposure.** The API [reads the relevant records](harbor/native.py) from the five banking systems, applies the [published credit policies](docs/credit-policy.md), and returns the figures with supporting evidence. Balances, payments, and valuations stay in their source databases. The model has no database credentials. The semantic layer makes no model calls.

## Check Bennett Motor Group’s credit limit

> Would cutting Bennett Motor Group’s unused credit commitments in half bring the group back within its $325 million limit?

**No.** The group’s 11 companies have $370.83 million in gross exposure, including $89.98 million in unused credit. Halving that portion still leaves Bennett **$840,392 over its limit**.

| Reduction in unused commitments | Gross exposure | Position against the $325M limit |
|---|---:|---:|
| None | $370,831,100 | $45,831,100 over |
| 50% | $325,840,392 | $840,392 over |
| 55% | $321,341,322 | $3,658,678 under |

Gross exposure includes full credit commitments, active guarantees at face value, and positive trading valuations. Each credit line already includes its drawn balance.

### Reproduce the result

1. Open the [analyst workspace](http://127.0.0.1:8898/). Choose **Corporate credit · 2.0** and **December 31, 2025**.
2. Open **Customers**, search for **Bennett**, and choose **Analyze** on the row where **Customer** is **Bennett Motor Group Ltd**.
3. Enter **50** under **Reduce unused commitments by (%)** and choose **Check group exposure and limit**. Repeat with **55**.
4. Choose **Explain** to see the records behind the result. Both scenarios leave the source data unchanged.

## Verification and results

Run `python -m pytest -q` in the activated environment to run the [same offline suite as CI](.github/workflows/unit-tests.yml). The [live checks](docs/credit2.md#verification-and-scope) exercise the installed application through REST and MCP without invoking a model.

| Evidence | What it covers |
|---|---|
| [Architecture comparison](docs/agent-comparison.md) | Six questions in 18 Codex sessions. Financial accuracy, tool calls, and elapsed time for each answer. |
| [Portfolio regression](docs/credit2-regression.md) · [231 case results](docs/regression-results.csv) | The policy revision passed 204 AI scenarios and 27 controls through both interfaces after retries. The earlier hosted run is reported separately. |
| [Policy verification](docs/credit-policy-results.md) · [40 implementation findings](docs/harbor-rule-verification.md) | Calculation rules, permissions, data quality, changes to published policy, and rollback. |

The recorded studies and regression runs are separate from PR checks. The repository contains the synthetic data generators and test code. Local credentials, database volumes, model sessions, and private regression receipts stay outside Git.

## License

[MIT License](LICENSE) © 2026 Gary A. Stafford.
