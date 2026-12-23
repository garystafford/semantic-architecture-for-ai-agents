# Harbor Credit

An AI agent for credit risk analysis across five banking systems. Ask whether a corporate group is over its limit, trace the ownership links that determine which companies count, and inspect the transactions and contracts behind the answer.

**Harbor Credit 2.0** covers **258 corporate groups** and **$54.94 billion** in gross exposure at the December 31, 2025 close. The bank and all its records are synthetic.

- **First visit?** Open [`demo/index.html`](demo/index.html) from a local checkout. The [original Meridian walkthrough](docs/meridian.md) runs offline with no setup.
- **Running 2.0?** Open the [analyst workspace](http://127.0.0.1:8898/) and [try a credit decision](#try-a-credit-decision), or explore the [ontology](http://127.0.0.1:10445/).

## System architecture

[![Harbor Credit 2.0 architecture. The analyst agent calls OpenAI GPT-6.2 Sol via the Responses API and queries the local semantic API. The API reads Fuseki and five independent databases. Graph Explorer reads only ontology definitions.](docs/images/harbor-credit-architecture.svg)](docs/images/harbor-credit-architecture.svg)

[Full-size diagram](docs/images/harbor-credit-architecture.svg) · [Application containers](compose.knowledge-platform.yaml) · [Database containers](compose.data-sources.yaml)

1. **The agent interprets the question.** The [Python analyst](demo/analyst.py) calls **[OpenAI GPT-6.2 Sol](https://developers.openai.com/api/docs/models/gpt-6.2-sol)** with medium reasoning through the Responses API to select a report or build a structured query. It submits the request over REST or Model Context Protocol (MCP).
2. **The graph connects the records.** The [semantic API](hc16/api.py) checks permissions and reporting dates. It queries Apache Jena Fuseki for relationships such as which subsidiaries a parent controls, directly or through another company.
3. **The service calculates the answer.** It reads the relevant [source databases](hc16/native.py), applies the [credit rules](hc16/credit_rules.py) in Python and returns supporting record IDs. The model has no database credentials.

The [ontology](esi/finance.ttl) defines what control means. The knowledge graph records who controls whom. For example, if a parent controls a subsidiary that controls a borrower, the borrower belongs in the parent’s group. A minority investment alone does not establish control.

The [publisher](scripts/h16_publish.py) builds a versioned graph with verified relationships and [credit policy](hc16/credit_policy.ttl). Balances, transactions and valuations stay in the source systems. [Graph Explorer](docs/graph-explorer.md) shows the published definitions. Use **Relationships** in the analyst workspace to inspect customer records your role permits.

## Try a credit decision

In the [2.0 analyst](http://127.0.0.1:8898/), choose **Corporate credit · 2.0** and **December 31, 2025**. Search for **RiverDelta Motors** and select **RiverDelta Motors 4483A2 Ltd**.

> At the reporting close, is this corporate group over its approved limit? How would the position change if unused commitments fell by 50%?

| RiverDelta Motors | Gross exposure | Position against the $325 million limit |
|---|---:|---:|
| At the reporting close | $370,831,100 | $45,831,100 over |
| Cut unused commitments by 50% | $325,840,392 | $840,392 over |
| Cut unused commitments by 55% | $321,341,322 | $3,658,678 under |

To reproduce the last row, enter **55** under **Reduce unused commitments by (%)** and choose **Check group exposure and limit**. Select **Explain** to inspect the supporting records. Both scenarios leave the bank’s records unchanged.

This report counts the full amount of each credit line, active guarantees at face value and positive trading valuations. A credit line already includes the drawn balance. Adding it again would double-count it. The separate **Group limits** report measures the bank’s share of commitments.

[Check the arithmetic on a small example](docs/credit2.md#small-worked-example) · [Try nine more questions](docs/credit2.md#explore-the-larger-bank) · [Portfolio methodology](docs/credit2-portfolio.md)

## Run Harbor Credit

**Original Meridian** works from the HTML file. Choose **Trace the $77M** to see how two indirect subsidiaries turn an apparent $5 million cushion into a $72 million breach. The [optional live agent](docs/meridian.md#live-ai-questions) requires the Meridian data and an OpenAI API key.

**Harbor Credit 2.0** requires the five database containers, three application containers and a published bank. The repository includes data generators. The populated databases, graph release and credentials live outside Git. The [2.0 deployment guide](docs/credit2.md#restart-on-the-installed-demo-machine) covers restarting an installed bank and publishing the portfolio on an existing database setup.

Set `OPENAI_API_KEY` in the analyst’s environment or point `ESI_OPENAI_ENV_FILE` to a private file containing it. Start the analyst from the repository root.

```sh
deployment/credit2
```

Open [127.0.0.1:8898](http://127.0.0.1:8898/). **Ask analyst** sends the question and relevant context to OpenAI and incurs API charges. Context can include selected IDs, permitted fields and rows from a previous answer. Without a key the nine reports and query editor still work. There is no fallback to a local model.

### Local validation only

With Ollama running and [Qwen3 4B](https://ollama.com/library/qwen3:4b) installed, run `deployment/credit2 --validate-local`. This opens a separate analyst at [127.0.0.1:8899](http://127.0.0.1:8899/) with OpenAI calls disabled. Both analysts use the same bank and credit rules.

## Verification

The **Qwen3 4B validation run** passed all **231 regression scenarios** on both REST and MCP. Of those, 204 exercised the model and 27 verified that invalid data or unauthorized requests stopped before AI use. All 151 corporate questions also ran against the full portfolio. Retail and exceptional cases used separate test records where needed. The GPT-6.2 Sol rerun is pending.

To run the [CI unit suite](.github/workflows/unit-tests.yml) from a fresh checkout, use Python 3.11.

```sh
python3.11 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-test.txt
python -m pytest -q @tests/unit.txt
```

[Reproduce the full regression](docs/credit2-regression.md) · [Earlier releases and research](docs/earlier-work.md)
