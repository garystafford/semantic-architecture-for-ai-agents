# Meridian credit review

Meridian Global Holdings has asked Harbor for more credit. A review limited to the parent and its direct subsidiaries shows $245 million against a $250 million credit limit. Two more companies sit one level down the ownership chain. Their $77 million in obligations brings the total to **$322 million**, putting Meridian **$72 million over**.

## Offline walkthrough

Open [`demo/index.html`](../demo/index.html) in a browser from a local copy of the repository. On macOS you can run `open demo/index.html` from the project root. The page contains a saved synthetic bank snapshot dated December 31, 2025.

1. Choose **Trace the $77M** on **Overview**. Follow the two ownership paths and compare the scopes on **Exposure**.
2. In **Scenarios**, try a $350 million limit and an additional $50 million commitment. The new exposure would still exceed the proposed limit by $22 million.
3. Open **Source references** and inspect a source ID. One record can support several companies. Summing references would count some amounts more than once.
4. Use **Ontology** to explore the classes and links. **Semantic Layer** shows which relationships and measures each question uses.
5. **AI Agent** includes a saved walkthrough. **Evaluations** shows the recorded cases. [Replay the traces](../evals/meridian/README.md) without a model or a database connection.

## Reconcile the exposure

| Contribution | USD |
|---|---:|
| Drawn balances | $184,200,000 |
| Undrawn commitments | $72,600,000 |
| Positive derivative exposure | $38,400,000 |
| Separate bank-issued guarantees | $26,800,000 |
| **Gross commitment exposure** | **$322,000,000** |

Meridian’s two distinct collateral assets have a combined value of $100 million. A 30% haircut reduces that value to $70 million. The demo shows collateral separately, so the haircut leaves gross exposure unchanged.

## Live AI questions

A fresh answer requires the [seeded Meridian bank and identity index](enterprise.md), the five source services, Python 3.11 and an OpenAI API key. Hosted requests can incur charges. The 2.0 analyst has its own [local model configuration](credit2.md).

From the repository root, set `OPENAI_API_KEY` in your environment or set `ESI_OPENAI_ENV_FILE` to the path of a private file containing it. Set `ESI_MODEL` to a model available to your project. Keep credentials outside the repository.

```sh
python3.11 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[ai,databases]'
docker compose -f compose.data-sources.yaml up -d --wait
python -m demo.server
```

Open the [Meridian agent](http://127.0.0.1:8876/#agent) and ask “Which subsidiaries make Meridian exceed its credit limit?” Expand **Full result** to inspect the records returned to the model. The [web adapter](../demo/agent.py) and [command-line agent](../esi/agent.py) share a tool loop. The live analysis resolves the UK parent, reads the five systems and builds a graph for the selected group.

To ask from the command line, set `OPENAI_API_KEY` and `ESI_MODEL` in the shell.

```sh
python -m esi --source enterprise --ask 'What is our consolidated exposure to Meridian Global Holdings in the UK and what happens if collateral falls by 30%?'
```

Running `python demo/refresh.py` with the enterprise bank available rebuilds the embedded snapshot and updates the tracked HTML file. You can use the snapshot as shipped without refreshing it.
