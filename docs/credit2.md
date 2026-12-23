# Harbor Credit 2.0 demo

Open the [analyst](http://127.0.0.1:8898/) and the [ontology](http://127.0.0.1:10445/) in separate tabs. The local analyst uses Ollama with paid requests disabled. The six report buttons also work without a model.

## A short walkthrough

1. Leave **Corporate credit · 2.0** and December 31, 2025 selected. Choose **Available credit** and then **Explain** on one row. The explanation shows how the commitment, amount drawn and reserved capacity determine what remains. Open **Source records and query details** to see the evidence.
2. Choose **Group limits**. Pick a breach and compare the exposure with the approved limit. A group with unresolved membership can require review. Unknown amounts stay unknown.
3. Choose **New analysis**, search for **AshAsh Energy**, and select **AshAsh Energy A58E8B Ltd**. Ask “Show the available credit and currency for each facility of the selected company.” The model chooses fields. The application reads the records and calculates the amounts. To compare, click **Available credit** with the same selection.
4. In Graph Explorer, zoom in or search for **Obligation**. The entire published ontology loads on opening the page. The definitions are separate from customer records. Return to the analyst and clear the selection before opening **Relationships** to inspect dated credit links across the bank.

The default edition is the synthetic corporate population `h16v5bank` in publication `credit2_bank`. The original populations are also available. The enrichment uses 250 synthetic groups in two batches. It has not been validated at the size of the original full bank. All five source systems stay separate. Each report reads the sources it needs. The graph supplies dated relationship endpoints and definitions. Amounts come from the source systems. The credit reports use source comparisons, ontology path checks and deterministic Python calculations.

## Restart on the installed demo machine

Keep the existing five source services and Ollama running. Use the repository Python environment, set `HC16_HOME` to the existing local installation and run these commands from the 2.0 worktree. Skip deployment when the separate containers are already healthy.

```sh
export HC16_HOME="$HOME/.local/share/harbor-credit/v16"
python -m scripts.deploy credit2_bank
deployment/credit2
```

The 2.0 services use the Docker project `harbor-credit2`, its own graph and job volumes, API port 8098 and a separate `credit2.env`. The original services remain on their existing ports. The analyst runs in the foreground. The deployment command reuses the immutable publication. Never reload an existing population name.

For a new installation with the baseline `r2` already provisioned and no existing credit bank, the one-time source and publication commands are below. These create synthetic data in separate namespaces on the existing five servers.

```sh
python -m scripts.h16_load h16v5bank corporate 250 1616
python -m scripts.h16_publish credit2_bank h16v5bank --baseline r2
```

## Scope

The demo supports 14 published month ends, with a later knowledge date for credit report corrections. It uses synthetic contract terms and model outputs. Some cover is contractual only because the necessary legal or valuation evidence is unavailable. The example exposure model accepts one trade per netting set. A direct report runs a specified query. A free-form question depends on the local model and may need clarification.

This is a development preview. Full Draft 5 acceptance, including joint liability and transfers across reporting entities, multi-trade model portfolios, SHACL validation of expanded facts, all source failure and revocation cases, the full five-source worked example and the 30 case families, remains open. Existing study results apply to their original versions.
