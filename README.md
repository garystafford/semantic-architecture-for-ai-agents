# Enterprise Semantic Intelligence (ESI)

**Beyond Text-to-SQL: ontology-augmented AI agents for the enterprise.**

Version 0.3.0 | Financial services demonstrator | All data is synthetic.

A fictional multinational bank needs to understand whether a corporate group exceeds its internal credit limit. No single operational system has all the necessary information. ESI materializes a shared business vocabulary and relationships from five independent source systems and provides read-only domain tools for an AI agent. Python computes each total and returns the source IDs behind it.

## Run Harbor Credit

The separate [Harbor Credit 2.0 demo](docs/credit2.md) adds nine credit reports, a five-source worked example, and a viewer for the complete published ontology. The original installation stays on its existing ports.

[Harbor Credit](docs/harbor.md) supports customer selection, dated transaction and portfolio analysis, REST and MCP jobs, and [live graph exploration](docs/graph-explorer.md). See [validation results](docs/harbor-v16-validation.md) for the scope and limits of the evidence.

- **data-sources** uses [compose.data-sources.yaml](compose.data-sources.yaml) to run the five source databases.
- **knowledge-platform** uses [compose.knowledge-platform.yaml](compose.knowledge-platform.yaml) to run Apache Jena Fuseki, FastAPI with REST and MCP, and Zazuko Graph Explorer.

The eight containers use [seven persistent volumes](docs/harbor.md#storage). Five hold the databases, one holds Fuseki’s graph store and one holds FastAPI job history. The knowledge platform reads published files directly from a private host directory. [Graph Explorer](http://127.0.0.1:10444/) opens on the shared entity model. Choose **Browse named graphs** to inspect individual data partitions.

**First installation** — Allow a few minutes for a clean setup. [Set up the demo](docs/harbor.md#first-installation) with Python 3.11 and Docker Compose. The demo covers 125 corporate groups, retail customers and diagnostic cases across 14 month-end dates. It generates 163,872 synthetic rows. Manual plans and graph exploration work without an OpenAI key.

```sh
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements-test.txt
deployment/harbor install
deployment/harbor analyst --principal combined
```

Open the [analyst](http://127.0.0.1:8896/) to run the [example plan](docs/harbor.md#query-interface) over REST or MCP. [Graph Explorer](http://127.0.0.1:10444/) shows the live Fuseki graphs.

**Existing installation** — [Upgrade from the previous volume layout](docs/harbor.md#upgrade-an-existing-installation) or [start or recover the services](docs/harbor.md#run-and-recover). The analyst workspace runs on the host, outside both stacks. Use the explicit Compose file or the launcher in the commands below.

### Earlier releases and evidence

The [original service](docs/harbor-credit.md) and its [deployment files](https://github.com/garystafford/semantic-architecture-for-ai-agents/tree/73ad1f761e18810d30234c0a1738a0ee6b3aca87/) are preserved in Git history. The embedded demonstration below still runs independently.

[Harbor Credit portfolio analytics](docs/harbor-portfolio.md) adds a separate four-parent corporate book, a portfolio grant and durable Docker volumes. See the [verification results](docs/harbor-portfolio-verification.md) for the reconciled book and the limits of the demonstration.

[Full-book reconciliation](docs/harbor-full-portfolio.md) covers the separate 25,000-group synthetic release. It reconciles the corporate book against independent source registers and explains why unresolved exposure affects the concentration calculation.

[Phase 8 AI agent preflight](docs/harbor-preflight.md) traces six unscored GPT-6 Luna interactions over REST and MCP. Both paths reproduced Meridian's $322 million exposure and reconciled the full corporate book. The portfolio answers withheld the definitive concentration because $3.775 trillion remained unallocated. The [redacted evidence](docs/harbor-preflight-live.json) records tool calls, source reads, timings and usage.

## Start here — Meridian credit review

**[Open the interactive financial demo](demo/index.html)** in a browser. From a local Mac checkout, run `open demo/index.html`. It contains a validated snapshot from the five local databases. All tabs except the live AI Agent work offline. For the live AI Agent, use the local server below.

1. **Overview** introduces Harbor’s credit review and the five banking systems. Choose **Trace the $77M** for a three-step explanation of the two indirect subsidiaries.
2. **Exposure** compares the parent and direct subsidiaries ($245M) with the entire controlled group ($322M). The current $72M excess stays visible in both views. Select Components to inspect its internal grade and effective date.
3. **Scenarios** compares current and proposed positions. Try a $350M limit with a $50M additional commitment. Usage would be $22M above the proposal. A 30% haircut values the two distinct collateral assets at $70M without changing usage.
4. **Source references** links 98 company references to 95 distinct source records. Select a source ID to inspect its context or export a filtered CSV. References overlap and must not be summed.
5. **[Ontology](demo/index.html#ontology)** retains the Model view and adds an [interactive graph](demo/index.html#ontology/graph). Select a class or relationship to explore its connections and supporting records. Inspect the Meridian example or open **Definitions and validation** for OWL, local FIBO mappings, and SHACL.
6. **[Semantic Layer](demo/index.html#semantic)** walks through four financial questions. Select a relationship to open its ontology graph, or select a measure to inspect its definition, inputs, and source references. Change the proposed commitment or collateral haircut to recalculate an answer. **Agent tools** illustrates the read-only calls using saved data.
7. **[AI Agent](http://127.0.0.1:8876/#agent)** uses the CLI’s OpenAI Responses API loop. Ask a question, watch the model choose tools, and expand each **Full result** to see the JSON returned to the model. Each round shows the model and reasoning effort. The app checks recognizable enterprise record IDs in the answer against the report and flags unknown IDs. An ID match alone does not verify a financial claim.
8. **[Evaluations](demo/index.html#evaluations)** shows three saved questions and answers alongside their Promptfoo scores. Expand each model round to inspect token counts, tool arguments, and returned records. Select **Download trace** to save the question and event history as JSON. Viewing this tab requires no API key or running databases.

### Start the local AI Agent

Use the seeded enterprise dataset and identity index described in the [enterprise guide](docs/enterprise.md). Set `OPENAI_API_KEY` in the server environment or set `ESI_OPENAI_ENV_FILE` to the path of an existing dotenv file containing that key. The environment key takes precedence. Keep the key outside the repository. From the project root, run

```bash
.venv/bin/python -m pip install -e '.[ai,databases]'
docker compose -f compose.data-sources.yaml up -d --wait
export ESI_MODEL=gpt-6-luna
.venv/bin/python -m demo.server
```

Open [the local analyst](http://127.0.0.1:8876/#agent). The web default is `gpt-6-luna` with low reasoning effort. Use a model available to your OpenAI project. Each submission sends the question and tool results, including synthetic source IDs, to OpenAI and incurs API usage charges. The browser keeps the last eight questions and their traces in memory until cleared or reloaded. Each question starts a separate analysis.

Try “Which subsidiaries make Meridian exceed its credit limit?” The model calls `find_entities` to distinguish the UK parent from a similarly named Irish company. With the chosen ID, `analyze_exposure` reads the five systems and validates a graph. The graph follows control through intermediate companies. This adds $77M to the $245M direct scope. The semantic layer calculates $322M of usage against a $250M limit. Inspect the source IDs, amounts, and control paths alongside the answer.

For “What if we lend another $50M with a proposed $350M limit?”, the model can call `project_credit` after the report. The projected excess is $22M. Python validates arguments and calculates the scenario. The model receives each result before choosing its next action. The tools cannot issue SQL supplied by the model, approve loans, modify records, or query historical trends.

The [ontology](esi/finance.ttl) defines direct control, indirect control, and minority interests. The graph builder follows those relationships, and the credit calculation sums the instruments of the controlled entities. The interface is a snapshot of the synthetic Meridian case as of December 31, 2025. To refresh it from the existing bank, run `.venv/bin/python demo/refresh.py` with the five services running. The refresh validates the graph and checks the exposure total before updating the embedded snapshot.

## Enterprise snapshot

The enterprise profile uses independent party directories, point-in-time ownership, multiple accounts and currencies, and an explicit identity review queue. The existing `fixture` and `database` profiles remain available as simple baselines. Use `--source enterprise` for the new data.

With the local bank snapshot loaded, run these from the repository root.

```bash
docker compose -f compose.data-sources.yaml up -d --wait
.venv/bin/python -m esi.enterprise inspect
.venv/bin/python -m esi --source enterprise --haircut 30 --validate
.venv/bin/python -m esi.enterprise inspect --entity "Mariner Distribution Ltd"
.venv/bin/python -m esi.enterprise review --limit 5
```

See the [enterprise data guide](docs/enterprise.md) for setup, raw tables, matching rules, and verification. For the new Meridian case, five companies contribute to the original $322M total. The separate Irish company with a similar name illustrates why a registration number alone is insufficient.

## Architecture

Harbor Credit runs one agent with three read-only tools. [How an agentic application can evolve](docs/agent-evolution.md) explores when to add finer tools, delegate work to specialists, or introduce independent verification.

```mermaid
flowchart LR
    KYC[MongoDB: Customer / KYC] --> M[Source mappings and identity resolution]
    CORE[PostgreSQL: Core banking] --> M
    LEND[MySQL: Lending and collateral] --> M
    TR[ClickHouse: Trading and treasury] --> M
    RISK[PostgreSQL: Risk and compliance] --> M
    M --> KG[RDF knowledge graph]
    OWL[OWL domain ontology] --> KG
    KG --> S[Semantic tools and exposure rules]
    M --> S
    S --> AI[Responses API agent]
    AI --> USER[Risk analyst]
```

| Source               | Technology                     | Source records                                                  |
| -------------------- | ------------------------------ | --------------------------------------------------------------- |
| Customer / KYC       | MongoDB                        | legal entities, direct control, minority interests              |
| Core banking         | PostgreSQL                     | drawn balances, facility references, signed transaction history |
| Lending / collateral | MySQL                          | commitments, guarantees, collateral assets                      |
| Trading / treasury   | ClickHouse                     | counterparty positions and exposure                             |
| Risk / compliance    | PostgreSQL (separate instance) | consolidated risk limits                                        |

ESI materializes RDF in memory and can export it to Turtle. The [ontology guide](ontology/README.md) covers the four FIBO subclass mappings, SHACL constraints, and a SPARQL query for checking the group perimeter.

## Run the small fixture

Use Python 3.11 from the project root. The fixture needs no containers or API key.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-test.txt
python -m pip check
python -m pytest -q
python -m esi --groups 1 --haircut 30 --validate --graph output/fixture.ttl
```

The [test requirements](requirements-test.txt) install the service, database drivers, offline SDK and historical study dependencies together. A fresh checkout skips tests that need private data, native services or archived traces. For just the small fixture, install with `python -m pip install -e .` and run the final command.

On a provisioned machine, run `ESI_TEST_DATABASES=1 ESI_TEST_ENTERPRISE=1 ESI_TEST_STUDY41=1 python -m pytest -q` to include the original bank and Study 4.1 checks. These require the existing snapshot, service credentials and attestation. Keep them outside Git. See [Harbor operations](docs/harbor.md#run-and-recover) to start the current services without reseeding.

## Local database access

MongoDB now requires authentication. Preserve the private local files in `~/.config/enterprise-semantic-intelligence/` along with the existing volumes. The app uses its own KYC login. [Native qualification and setup](evals/native/native-review.md) describes the separate read-only study accounts. Never reseed a populated bank to fix a login problem.

## Query the original database baseline

From a configured project with seeded volumes, run the following commands. The database query builds a graph for the named company, its control hierarchy, and direct minority holdings of those companies. Only controlled companies and the root contribute to exposure. The graph excludes transaction history.

```bash
docker compose -f compose.data-sources.yaml up -d --wait
.venv/bin/python -m esi --source database --haircut 30 --validate --graph output/meridian.ttl
.venv/bin/python -m esi --source database --entity 'Meridian Logistics'
ESI_TEST_DATABASES=1 .venv/bin/python -m pytest -q
```

## Create the separate historical baseline

**Seeding replaces the demo collections and tables across all five services.** Use dedicated local volumes. Skip this step if you want to keep the existing data. Seeding commits each system separately. If interrupted, repeat it and verify before querying.

```bash
source .venv/bin/activate
python -m pip install -r requirements-test.txt
docker compose -f compose.data-sources.yaml up -d --wait
python -m scripts.provision_native bootstrap-kyc
python -m esi --seed-db --groups 100 --history 10 --seed 42
python -m esi --verify-db --groups 100 --history 10 --seed 42
```

This separate baseline creates 100 groups with 10 entries per account. The Harbor installer above already provisions the live demo. Skip this baseline when following the Harbor setup.

The services bind only to localhost on ports 27018, 5433, 3307, 8124, and 5434. Credentials are for this local demo only. Use `docker compose -f compose.data-sources.yaml stop` to release runtime resources and retain the data.

## Replay the agent offline

Run `python3 evals/meridian/replay.py` to check three saved traces without an API key or Docker. The [offline evaluation guide](evals/meridian/README.md) includes the Promptfoo command and the limits of these checks.

## Run the agent from the CLI

The CLI shares [the Responses loop](esi/agent.py) with the web app. Set `OPENAI_API_KEY` in your shell and choose a model with `--model` or `ESI_MODEL`. The CLI uses the SDK’s environment configuration. The file pointer above is specific to the web server.

```bash
python -m pip install -e '.[ai,databases]'
python -m esi --source enterprise --model gpt-6-luna --ask 'What is our consolidated exposure to Meridian Global Holdings in the UK and what happens if collateral falls by 30%?'
```

Omit `--source enterprise` for the in-memory fixture or use `--source database` for the original five-service baseline. The loop allows up to eight model responses per question and requests `store=False`. For the API protocol see [OpenAI function calling](https://developers.openai.com/api/docs/guides/function-calling).

## Original baseline scenario for Meridian Global Holdings

Meridian controls Meridian Logistics, which controls Meridian Components. Meridian Ventures is a minority holding and must not be included merely because Meridian owns a minority interest. The group names are fictional. The entity mapping uses common synthetic registration references and contract IDs, not an LLM matching names.

| Metric                           |    Expected USD |
| -------------------------------- | --------------: |
| Drawn balances                   |     184,200,000 |
| Undrawn commitments              |      72,600,000 |
| Derivative counterparty exposure |      38,400,000 |
| Separate guarantee obligations   |      26,800,000 |
| Gross commitment exposure        | **322,000,000** |
| Group limit                      |     250,000,000 |
| Limit breach                     |      72,000,000 |
| Unique collateral value          |     100,000,000 |
| Collateral after 30% haircut     |      70,000,000 |

Internal group limit usage includes drawn balances, all undrawn commitments, reported positive derivative exposures, and guarantees assumed to be separate bank-issued obligations at face value. The enterprise snapshot converts source amounts to USD using dated rates. The example excludes credit conversion factors, netting, collateral deductions, and regulatory exposure or loss calculations. Collateral is shown separately and counted once per asset. Real-world risk reporting needs validated policies, financial data controls, temporal snapshots and reconciliation.

## Baseline verification and scope

- The original Meridian example remains fixed. Other groups vary in control structure, balances, and limits. Their seeded values changed in 0.2.0.
- Database verification compares every snapshot row with its seeded projection, checks transaction counts and closing balances for every account, and validates up to four group reports against a separate ledger calculation. See [evaluation](docs/evaluation.md) for limits.
- Three [recorded agent runs](evals/meridian/README.md) support offline regression checks. The controlled comparison of data access variants and the proposed agent architecture changes remain untested.
- The [roadmap](docs/architecture.md) covers graph persistence, richer data, and the planned article with four additional industry examples.

## Entity resolution experiment

The [ER0–ER5 comparison](docs/er-results.md) measures manual review and incorrect links across 25,000 groups. The [protocol](docs/er-protocol.md) separates the existing five sources from a scenario with simulated registry and onboarding evidence. The experiment reads the saved baseline and writes a separate directory. The enterprise commands above still use ER0.

Run the 2,000-group replication locally with a new output path.

```bash
.venv/bin/python -m esi.linkage output/er-study/replication --snapshots fresh
.venv/bin/python scripts/er_residuals.py output/er-study/replication/fresh
```

### Extending ER5 through ER8

The [continuation results](docs/er-results-v2.md) and [protocol](docs/er-protocol-v2.md) cover conflict adjudication, identity history, and source reliability. The command below replays the saved ER0–ER5 decisions, verifies their file hashes, and writes new decisions to a separate folder. The expanded scenario adds simulated filings and archival records. It never rewrites the operational data or the original results.

With the v1 artifacts in place, run a new synthetic replication without the database services.

```bash
.venv/bin/python -m esi.linkage.continuation output/er-study/v2-replication --snapshots replication
```

For a new checkout, first run the ER0–ER5 replication above and append `--prior output/er-study/replication` to the continuation command. See the results for the full four-cohort command.

### Optional ER9 study

The [offline comparison and API estimate](docs/er9-offline.md) cover supporting record linkage. The demo runs independently of this study.
