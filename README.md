# Harbor Credit 2.0

Harbor Credit answers credit risk questions across five banking systems. An analyst can check a corporate group’s exposure, test a change to its credit lines and trace the result to the underlying records.

The [synthetic portfolio](docs/credit2-portfolio.md) covers **258 corporate groups** with **$54.94 billion in gross exposure** as of December 31, 2025.

- **With the bank installed**, [check Bennett Motor Group’s credit limit](#check-bennett-motor-groups-credit-limit).
- **From a fresh checkout**, open [`demo/index.html`](demo/index.html) in a browser. The [original Meridian walkthrough](docs/meridian.md) runs offline from a saved snapshot.

## Architecture

[![Harbor Credit 2.0 architecture. The browser opens the containerized AI analyst agent or Graph Explorer. The AI analyst calls OpenAI for inference. The semantic layer queries Fuseki and five banking databases to calculate reports.](docs/images/harbor-credit-architecture.png)](docs/images/harbor-credit-architecture.svg)

[Full-size diagram](docs/images/harbor-credit-architecture.svg) · [`application`](compose.application.yaml) · [`knowledge-platform`](compose.knowledge-platform.yaml) · [`data-sources`](compose.data-sources.yaml)

Docker Compose runs **nine containers** in three projects. The `application` project runs the AI analyst. The `knowledge-platform` stack runs as `harbor-credit2` with the semantic API, Fuseki, and Graph Explorer. The five banking databases run in `data-sources`. Only the semantic API joins the analyst’s internal network and the banking network.

The browser opens two views. The **analyst workspace** runs credit reports. **[Graph Explorer](docs/graph-explorer.md)** shows the bank’s ontology and can read only its definitions. To inspect actual company relationships, choose **Relationships** in the analyst workspace.

1. **Plan the request.** The [AI analyst](demo/analyst.py) serves the workspace on port 8898 and orchestrates tool calls. For a question in plain English, the OpenAI Python SDK inside the container calls the Responses API over HTTPS. The configured model runs in OpenAI Cloud and decides whether to select a report or build a structured query. Report buttons skip the model. Both paths reach the same [semantic layer](hc16/api.py) through its FastAPI REST endpoints or its FastMCP server using the Model Context Protocol (MCP).
2. **Identify the group.** The API checks access and [queries Fuseki](hc16/graph.py) for the companies the parent controlled on the reporting date. The [ontology](esi/finance.ttl) defines corporate control. A separate [publisher](scripts/h16_publish.py) verifies and links records across systems before the graph is deployed.
3. **Calculate exposure.** The API [reads the relevant records](hc16/native.py) from the five banking systems, applies the [published credit policies](docs/credit-policy.md) and returns the figures with supporting evidence. Balances, payments and valuations stay in their source databases. The model has no database credentials. The semantic layer makes no model calls.

## Check Bennett Motor Group’s credit limit

> Would cutting Bennett Motor Group’s unused credit commitments in half bring the group back within its $325 million limit?

**No.** The group’s 11 companies have $370.83 million in gross exposure, including $89.98 million in unused credit. Halving that portion still leaves Bennett **$840,392 over its limit**.

| Reduction in unused commitments | Gross exposure | Position against the $325M limit |
|---|---:|---:|
| None | $370,831,100 | $45,831,100 over |
| 50% | $325,840,392 | $840,392 over |
| 55% | $321,341,322 | $3,658,678 under |

Gross exposure includes full credit commitments, active guarantees at face value and positive trading valuations. Each credit line already includes its drawn balance.

### Reproduce the result

Build and start the analyst container with `deployment/credit2` from the repository root. This requires the [installed 2.0 services and published bank](docs/credit2.md#restart-on-the-installed-demo-machine). The populated databases, graph release and credentials live outside Git.

1. Open the [analyst workspace](http://127.0.0.1:8898/). Choose **Corporate credit · 2.0** and **December 31, 2025**.
2. Open **Customers**, search for **Bennett**, and choose **Analyze** beside **Bennett Motor Group Ltd**.
3. Enter **50** under **Reduce unused commitments by (%)** and choose **Check group exposure and limit**. Repeat with **55**.
4. Choose **Explain** to see the records behind the result. Both scenarios leave the source data unchanged.

The report above works without a key. To [ask questions in your own words](docs/credit2.md#explore-the-larger-bank), set `OPENAI_API_KEY` or point `ESI_OPENAI_ENV_FILE` to a private file containing it before starting the analyst. For persistent setup, use the [private analyst secret](docs/credit2.md#restart-on-the-installed-demo-machine). **Ask analyst** sends the question and relevant context to OpenAI and incurs API charges.

Choose a different OpenAI model at launch with `HC16_OPENAI_MODEL`. The [model settings](docs/credit2.md#choose-a-model) explain the defaults and how to set reasoning effort.

## Verification

**GPT-6.2 Sol passed all 204 AI scenarios** on REST and MCP after two fixes. The [regression report](docs/credit2-regression.md) covers the initial failures, the retests and all 151 corporate questions repeated on the full portfolio. Another 27 scenarios verified that the application blocked invalid data or unauthorized requests before calling a model.

<details>
<summary>Run the unit tests or validate locally</summary>

From a fresh checkout with Python 3.11, run the same [unit suite as CI](.github/workflows/unit-tests.yml).

```sh
python3.11 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-test.txt
python -m pytest -q @tests/unit.txt
```

For local validation against the installed bank, start Ollama with the [configured local model](docs/credit2.md#choose-a-model) available and run `deployment/credit2 --validate-local`. The [validation workspace](http://127.0.0.1:8899/) disables OpenAI calls. The default analyst never falls back to Ollama.

</details>

## License

[MIT License](LICENSE) © 2026 Gary A. Stafford.
