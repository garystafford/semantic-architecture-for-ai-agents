# Harbor Credit 2.0 demo

Open the [analyst](http://127.0.0.1:8898/) and the [ontology](http://127.0.0.1:10445/) in separate tabs. The analyst uses a [configurable OpenAI model](#choose-a-model). **Ask analyst** uses the paid Responses API. Report buttons also work without a model.

## Explore the workspace

- **Dashboard** shows group exposure, drawn and undrawn credit, and the largest group exposures for the reporting date. The semantic service computes the totals across all pages. Check the coverage notice before interpreting the numbers. Gross exposure can also include guarantees and trading exposure.
- **Customers** lists companies and corporate groups. Browse without a search term, search by partial name, or select **Products** beside a company to see its records.
- **Products** lists credit facilities, accounts, trades, and guarantees. A company filter stays in effect across product types until you select **Show all**. **Analyze** opens the linked customer.
- **AI Analyst** runs reports on the selected customer or the full portfolio. **Clear selection** returns to the portfolio. When a model is configured, choosing a suggested question fills the text box. Only **Ask analyst** sends it.

The first request for each list can take several seconds. Switch tabs while it runs. **Refresh** requests a new query from the service. Changing the population, date, or interface clears the selection and restarts the view.

## Demonstrate a group limit

Choose **Corporate credit · 2.0** for December 31, 2025. Open **Customers**, search for **Bennett**, and choose **Analyze** on the row where the **Customer** column names **Bennett Motor Group Ltd**. The parent group also appears on each subsidiary’s row. Ask the analyst the following question.

> At the reporting close, is this corporate group over its approved limit? How would the position change if unused commitments fell by 50%?

The group has $370,831,100 in gross exposure against a $325 million limit. A 50% reduction in unused commitments would still leave the group $840,392 over its limit. Enter 55 under **Reduce unused commitments by (%)** and choose **Check group exposure and limit**. This scenario leaves $3,658,678 below the limit. Both calculations are read-only.

The [portfolio notes](credit2-portfolio.md) explain the 258 groups, $54.94 billion total, source checks and calibration assumptions.

## Small worked example

Choose **Five-source example · Alba** and December 31, 2025. Open **Customers**, search for **Alba**, and choose **Analyze** beside **Alba Manufacturing SpA**. Ask the analyst this question.

> At the reporting close, is this corporate group over its approved limit? How would the position change if unused commitments fell by 10%?

The original five-source example uses an internal gross exposure measure. KYC connects the Italian parent to the borrower through an intermediate company. Lending supplies the $1,000 commitment and $50 guarantee. Core confirms $500 drawn and $500 unused. Trading adds $150. Risk supplies the $1,175 approved limit. The group is $25 over. Cutting the unused amount by $50 leaves $1,150 of exposure and $25 available. The approved limit stays the same.

Use **Branch allocation** to see North at $650 and South at $350. **Share of total exposure** shows 60% of the $2,000 book. **Check group exposure and limit** can run a different reduction without a model. The scenario is read-only.

## Explore the larger bank

Select **Corporate credit · 2.0** and the same reporting date. Start a **New analysis** between unrelated questions. For a portfolio question leave the selection empty. The model selects fields or a supported report and the service applies the query to the selected records. The report buttons go directly to the service. Expand **Inspect or compose a query** to check the query.

| Selection                    | Ask the analyst                                                                                                              | Observed with Qwen3 4B during local validation                                                                                                                                          |
| ---------------------------- | ---------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| AshAsh Energy A58E8B Ltd     | What is the legal name and country of registration of the selected company?                                                  | AshAsh Energy A58E8B Ltd, US. The parent has a different name and country.                                                                                                              |
| AshAsh Energy A58E8B Ltd     | Show the available credit and currency for each facility of the selected company.                                            | USD 12,640,697.78, USD 53,585,570.05 and AUD 15,853,335.92 on a joint facility.                                                                                                         |
| PrairieStone Labs 3F73EB Ltd | If the selected company can no longer honor its guarantees, which borrowers are affected and how much protection is at risk? | Eight agreements. For MapleDelta Labs the contractual amount is CHF 18,829,897.48. Collateral already covers the outstanding amount, leaving CHF 0 of additional recognized protection. |
| Whole bank                   | Which Canadian subsidiaries guarantee a loan?                                                                                | 94 links where the provider is a Canadian subsidiary.                                                                                                                                   |
| Whole bank                   | Do guarantees form a circle?                                                                                                 | 149 links participate in cycles. **Explain** shows the return path.                                                                                                                     |
| Whole bank                   | Are two desks using the same collateral?                                                                                     | 28 assets. Allocation is withheld until the claims can be reconciled.                                                                                                                   |
| Whole bank                   | Which loans have joint borrowers?                                                                                            | 187 obligations. Each appears once across the selected borrowers.                                                                                                                       |
| Whole bank                   | Which trading portfolios have offsetting trades?                                                                             | 395 portfolios with a verified positive offset.                                                                                                                                         |
| Whole bank                   | Did an acquisition create a breach?                                                                                          | One commitment limit crossed. For OakLarch Foods, changing group membership raised Harbor’s share of commitments from $26,247,069.28 to $33,933,754.10 against a $30 million cap.       |

The acquisition comparison isolates the effect of membership. Actual changes in balances, approvals or waivers between dates can also affect historical breaches. **Group limits** compares Harbor's commitment share with each approved scope. The Alba example uses the original gross exposure rule. Do not compare the amounts across those measures or sum overlapping limits.

Choose **Explain** on a credit report row to see the calculation and supporting records. The graph viewer loads the entire published definition graph. Customer records are restricted to authorized service queries. The graph supplies dated relationship endpoints and versioned policy terms. Python checks those terms, reconciles the source records and performs the calculations. A conflicting or missing rule blocks the report.

## First installation

Use the [installation commands](../README.md#run-harbor) once on a fresh machine. Docker Compose needs the loopback ports in [the source stack](../compose.data-sources.yaml), plus 8098, 10445, and 8898. Allow time for image builds, data generation, and graph indexing. The [installer](../scripts/install_credit.py) creates the full credit portfolio and the small Alba example. Both use the same five databases. The additional test populations used for archived regression runs are separate.

Keep the bank directory and its private credentials together. The default path is `~/.local/share/harbor-credit/v16` for compatibility with existing installations. MongoDB provisioning also uses owner-only files in `~/.config/enterprise-semantic-intelligence`. The existing release identifiers, `HC16_*` environment variables, and RDF namespaces remain stable across upgrades.

## Restart on the installed demo machine

Use the original bank directory, Docker volumes, local volume overrides, and credentials. Run these commands from the repository root after installing the dependencies in the [setup instructions](../README.md#run-harbor). Skip the install command on an existing bank.

```sh
. .venv/bin/activate
export HC16_HOME="$HOME/.local/share/harbor-credit/v16"
docker compose -f compose.data-sources.yaml up -d --wait
python -m scripts.deploy credit2_docker
deployment/harbor verify
deployment/credit2
```

`deployment/harbor compose ps` shows the knowledge platform. The analyst runs in its own application project. To restart only the analyst or apply model settings, rerun `deployment/credit2`. If a first installation stopped partway through, inspect its data and volumes before proceeding. Loading the same release a second time can mix data from two installations.

## Choose a model

Set `OPENAI_API_KEY` or point `ESI_OPENAI_ENV_FILE` to a private file before starting the analyst. For persistent setup, keep only the OPENAI_API_KEY assignment in a private file named `analyst-openai.env` in the Harbor installation directory (`$HC16_HOME`, by default `~/.local/share/harbor-credit/v16`). Give it owner-only permissions (0600). The launcher mounts it as a read-only secret when neither OPENAI_API_KEY nor ESI_OPENAI_ENV_FILE is set. Restart the analyst after rotating the key. Without a key, reports remain available and the Ask analyst button is disabled. Set `HC16_PAID_ENABLED=0` to disable paid requests even with a key. No OpenAI request is made at startup. The agent sends questions and relevant synthetic context to OpenAI when you ask. The service checks access and calculates the amounts.

For **local validation only**, start Ollama with the configured model installed and run `deployment/credit2 --validate-local`. The [validation workspace](http://127.0.0.1:8899/) disables OpenAI requests.

The [analyst defaults](../deployment/credit2-models.json) are GPT-6.2 Sol with medium reasoning for OpenAI and Qwen3 4B for local validation. Override them when starting the analyst. Rerun the launcher to apply changes without reloading the bank.

```sh
HC16_OPENAI_MODEL="your-model-id" deployment/credit2
```

Use a model available to your account that supports the Responses API and strict JSON schemas. For a different model, the analyst omits the reasoning setting unless you set `HC16_REASONING_EFFORT` to a supported value. Set it to an empty string to omit it even for the default model. Pricing and results can change when you switch models.

For local validation, set `HC16_OLLAMA_MODEL` to an installed model tag and launch with `deployment/credit2 --validate-local`. The two modes never fall back to one another. The hosted regression meter rejects changes to the tested model or reasoning effort before sending a request.

## Verification and scope

See the [portfolio regression](credit2-regression.md) for the 231 recorded cases and the [agent comparison](agent-comparison.md) for the six-question study.

Run the following against the installed demo from the worktree with Node.js 20 or newer and the repository Python environment. The live checks use both REST and MCP with the local combined analyst account. They do not invoke a model.

```sh
export HC16_HOME="$HOME/.local/share/harbor-credit/v16"
python -m pytest -q
deployment/harbor verify
node deployment/verify-analyst.mjs
EXPLORER_PORT=10445 node deployment/explorer/verify.mjs
HC16_PORT=8098 python -m scripts.credit_checks worked
HC16_PORT=8098 python -m scripts.credit_checks selected
HC16_PORT=8098 python -m scripts.credit_checks credit
```

With Playwright and Chromium installed, `node deployment/verify-workspace.cjs` walks through the four tabs and `node deployment/explorer/verify-diagram.cjs` inspects the [ontology diagram](graph-explorer.md). Set `CHROME_CHANNEL=chrome` to use installed Chrome or `CHROME_BIN` for a specific executable. To verify every reporting date, run the [portfolio reconciliation](credit2-portfolio.md#verification-and-recovery).

The worked case checks source participation, exposure, limits, branch allocation, the book and peer denominators, shared collateral and the signed entries supporting one servicing balance. The separate unit example of a $5 million guarantee on $10 million owed by two borrowers also checks that a $1 million payment reduces the remaining protection to $4 million.

For comparison with the previous release, on a machine with the archived full3 bank, `python -m scripts.credit_regression output/replay.json` uses a new temporary service and the original source data. Supply an unused output file in an existing directory. The replay matched 177 cases across 24 families on both interfaces. Of the 231 original cases, 27 lacked an archived executable job and 27 required separate access or lifecycle checks. This comparison uses saved query plans and expected results. It does not test model interpretation of 231 questions.

The [54 complementary control cases](credit2-controls.md) use a separate browser test with both REST and MCP, the original five-source validation bank, six user roles and the local model for permitted questions. The test checks rejected source deliveries, customer searches, permissions, privacy of totals and recovery after interruptions. It runs against isolated copies of the 2.0 service. It leaves the demonstration bank and its job history in place.

The expanded synthetic bank has 250 initial groups across two batches and 14 month ends. Credit reports support later knowledge dates for corrections. Model outputs are synthetic. Missing evidence can leave an amount unknown. The examples above cover specific questions. Other wording may need clarification. These checks cover specific source failures and permission changes. Full-scale validation, bank-wide transfers and eliminations, and rollback remain outside their scope. Existing studies still describe the original releases.
