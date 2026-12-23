# Harbor Credit

For a new installation, start with [the demo setup](#first-installation). For a previously published bank, use [the restart instructions](#run-and-recover).

The [analyst workspace](http://127.0.0.1:8896/) is a local, read-only synthetic banking demo. See the [R5 targeted validation](harbor-v16-r5-results.md), [R4 full validation](harbor-v16-r4-results.md), [R3 rerun and follow-up](harbor-v16-r3-results.md), [first full run](harbor-v16-full-results.md), [local validation and limits](harbor-v16-validation.md) and [targeted repair results](harbor-v16-repairs.md) before using any result. Earlier deployments are documented alongside their historical results.

For direct, read-only inspection of Fuseki, open [Zazuko Graph Explorer](http://127.0.0.1:10444/) or see the [named graph guide](graph-explorer.md).

## Try it

1. Start the host from the repository root if it is not already running. Use the combined principal only for authorized synthetic corporate and personal access.
2. Choose a population and close. Search by name, alias, registration, product or source identifier. Select one or more records, or leave the scope empty for the selected population.
3. Ask the analyst a question. Inspect the actual plan and data coverage. Switch between REST and MCP within the same tab. Each uses the same server, authorization and job state.
4. Use **Explain** for supporting keys. **Total all** uses the completed ordered result. **Total page** uses the displayed page. **Project** computes a read-only scenario. **Check limit** independently checks the approved ceiling. Reload and select **Resume** to recover an unexpired job.

```sh
deployment/harbor analyst --principal combined
```

The host starts with model calls disabled. The plan editor, search and results work without a model. Hosted planning uses `gpt-6.2-sol` with medium reasoning when explicitly configured with `HC16_PROVIDER=openai`, `HC16_PAID_ENABLED=1` and a credential. Use the metered test host for an authorized validation run. Optional loopback inference requires an explicit `HC16_PROVIDER=local` selection. Service credentials stay on the host. Do not expose the trusted local host beyond loopback.

## Architecture

```mermaid
flowchart TB
  UI["Local analyst UI"] --> Host["Host, role token and interaction"]
  Host <--> AI["Explicitly selected model provider"]
  Host -->|REST or MCP| API["FastAPI · typed plans, policy and computations"]
  API <--> Jobs[("Private results, grants and disclosure history")]
  API --> Index[("Read-only identity decisions and directory")]
  API -->|SPARQL| Fuseki["Apache Jena Fuseki · ontology and dated paths"]
  Explorer["Zazuko Graph Explorer"] -->|Read-only SPARQL| Fuseki
  API --> K["KYC · MongoDB"]
  API --> C["Core Banking · PostgreSQL"]
  API --> L["Lending · MySQL"]
  API --> R["Risk · PostgreSQL"]
  API --> T["Trading · ClickHouse"]
  Pub["Offline publication and reconciliation"] --> Index
  Pub --> Fuseki
  Pub --> V["Private verification evidence"]
```

Of the three application services, only FastAPI joins the database network. Explorer and FastAPI reach Fuseki over the private application network. Source-owned tables, collections, grants, graph volumes, identity index and service state are isolated by release or project. The host owns the model connection. FastAPI evaluates the actual authorized plan. Local reads can use a single source. Graph-backed calculations verify graph assertions and read the covering native partitions. The service never consults expected answers. The directory is a search and identity index. It does not store balances or customer exposure.

- **Corporate** uses `h16corpdemo`. **Retail** uses `h16peopledemo`. **Cases** uses `h16diagdemo`. Each has 14 month-end views from December 2024 through January 2026. Their release and period identities are distinct. Corporate totals exclude retail customers.
- **Time** uses `as_of` for the reporting close, `known_at` for later recorded evidence and `membership_at` for an explicit regrouping date. `since` is inclusive. `date_basis` defaults to booking and can use value date. Posting fields `historical_root` and `reporting_root` distinguish ownership at booking and reporting.
- **Money** uses native minor units by currency or whole reporting dollars for USD measures. Discounts, rates and arbitrary formulas require an explicit interpretation. A missing value is unknown. `known_usd` is the supported attributed subtotal. `gross_usd` is withheld where ownership or a valuation is unresolved.
- **Scope** uses `parties` for individual legal parties and `groups` for ultimate roots and their worldwide controlled members. `movements` uses all confirmed servicing legs of active lines for each party and currency at close. Qualifying lines filter the party and currency without shrinking the movement window. Use `postings` for account activity including subsequently closed accounts.
- **Group members** can be listed individually with `source: "parties"`, selected party identifiers and `subject_scope: "group_members"` in authorized roles. The default exact scope preserves the original selection. Unresolved control stays uncertain.
- **Related counts** start from the directory entity to preserve zero counts and unresolved owners. For example, on borrowers use `["count","lines","f",true]` to count active facilities. Put a qualifying predicate in the fifth position. A top-level measure uses `["count"]`.
- **Dates and products** distinguish the requested valuation date from the reporting cutoff. Use trades for closing gross exposure when trades without marks must stay visible. Use an explicit product filter to restrict a list of active accounts to servicing accounts.
- **Identity** uses dated resolver decisions and explicit, exhaustive registration evidence where available. An unresolved owner can affect several predicates together. Certified attribution requires the applicable accepted identities. Controls and possible ancestry are checked before certification.

## Query interface

FastAPI on `127.0.0.1:8096` serves POST `/v2/{operation}`, streamable HTTP `/mcp` and GET `/ready`. The local host supplies a bearer credential and a random interaction ID. Use `discover` with a source and reporting date to list permitted fields, references and joins. The ten operations are `discover`, `find`, `query`, `status`, `cancel`, `page`, `explain`, `total`, `scenario` and `assess`.

To try this plan without a model, select the corporate demo (`h16corpdemo`), set **Reporting date** to **2025-12-31** and leave the scope at **Whole authorized population**. Open **Inspect or compose a query**, paste the JSON below into the editor and choose **Run plan**. Change **Interface** to MCP and repeat to compare it with REST. The plan counts groups by the industry of their ultimate parent.

```json
{
  "release": "h16corpdemo",
  "as_of": "2025-12-31",
  "source": "groups",
  "interpretation": "Count corporate groups by the industry of their ultimate parent.",
  "select": {"industry": "$activity"},
  "group_by": ["industry"],
  "measures": {"groups": ["count"]},
  "order": ["-groups", "industry"]
}
```

Field expressions start with `$`. Quantifiers bind a variable for each related fact. Put conditions on the same related record inside one quantifier. To require different records, bind two variables and compare their identifiers. Aggregates and ordering name projected columns. Formula inputs inherit authorization, units and nulls. Inspect the [plan validator](../hc16/planner.py) for the complete grammar. A validated plan can still misunderstand the business question.

## First installation

Use Python 3.11, Docker with Compose v2 or later, and a POSIX shell. From the repository root, run these commands **once on a fresh installation**. See the [README](../README.md#run-harbor-credit) for timing. If you already have a bank, use [Run and recover](#run-and-recover).

```sh
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements-test.txt
deployment/harbor install
deployment/harbor analyst --principal combined
```

The [installer](../deployment/harbor) starts five empty databases, creates local credentials and loads 125 corporate groups, 180 retail individuals and 64 diagnostic cases. It checks the records against the source inventories, publishes the `demo` bundle, builds and starts the three application containers, and verifies FastAPI and Fuseki. It stops if it finds existing releases or Compose volumes for these projects. Keep those volumes and their matching credentials.

The analyst runs in the foreground. Open [the analyst](http://127.0.0.1:8896/) to try the [example plan](#query-interface) over REST and MCP, or open [Graph Explorer](http://127.0.0.1:10444/). Use Ctrl-C to stop the analyst. No model or API key is required. The larger studies in the validation reports used separate populations. Their portfolio totals will differ from the demo.

### Check the regenerated data

The demo contains 163,872 rows across 29 tables and three partitions. Compare the counts and digests below in another terminal. Each digest covers every partition's row counts and content fingerprints, including duplicate records. Rebuilding can change compressed graph bytes, generated keys and publication IDs. The runtime verifier checks that all services agree on the **local** publication.

```sh
export HC16_HOME="$HOME/.local/share/harbor-credit/v16"
.venv/bin/python - <<'PY'
import json
from hc16.contract import digest
from hc16.native import root
for name in ("h16corpdemo", "h16peopledemo", "h16diagdemo"):
    data = json.loads((root() / "bundles" / "demo" / (name + ".json")).read_text())
    print(name, sum(data["counts"].values()), digest(data["parts"]))
PY
```

| Population | Rows | Expected partition digest |
| --- | ---: | --- |
| h16corpdemo | 87,602 | `9a6a33753c03d4cb47a9beaba7cfe7c8fe64e39c8ef52d6d1f7c05698e63241b` |
| h16peopledemo | 16,282 | `0095f937f0e3338c30a437c00e0d191c33c6c1eef7199deea05ba4313b1544c9` |
| h16diagdemo | 59,988 | `cf56d7f6f1e9a949c79c9cadb18a3f1020c217131c4e6c7e8b35efda88f590ed` |

## Run and recover

The [launcher](../deployment/harbor) defaults to `~/.local/share/harbor-credit/v16`. To use another directory, set `HC16_HOME` to its absolute path before loading, publishing and running. Keep this directory and `~/.config/enterprise-semantic-intelligence` owner-only. Run from the repository root.

```sh
docker compose up -d --wait
deployment/harbor compose up -d --wait --no-build --pull never
deployment/harbor verify
deployment/harbor analyst --principal combined
```

Use `deployment/harbor compose stop` to stop all three application services. Stop the databases separately with `docker compose stop`. Both retain data.

- **Missing images, application inputs or graph volume** — With the matching databases, `bundles/demo` and `secrets` intact, run `deployment/harbor deploy demo` for the demo. For another publication, use its original bundle name with `deployment/harbor deploy` to build, stage and start the application. The launcher writes `app.env`. Fuseki reloads the graph on an empty graph volume. Compose assigns project-scoped volumes. No existing Docker volume names are required.
- **Moving from the previous layout** — Stop the old services before reusing their ports. Back up and transfer the stopped semantic service's entire `/state` directory to the new project's empty state volume before starting it. Set `BUNDLE` to your original publication name. Use `deployment/harbor deploy "$BUNDLE" --prepare-only` and `deployment/harbor compose create` to provision the new volumes first. Keep the originals until you verify the transfer.
- **Database loss** — Restore a consistent backup with the matching credentials or regenerate a separate installation using the recipe above. A graph export alone cannot restore the bank.
- **History** — Back up the state volume, local publication directory and original experiment artifacts separately. Regeneration cannot recover old jobs, steward actions, disclosure history or the exact model traces. Git contains selected reports and redacted evidence. Avoid `down -v` and volume pruning when retaining data.

The semantic service verifies the mounted graph, manifest and identity files. On restart, interrupted work fails explicitly. Completed results stay sealed until expiry. Job TTL is two hours with periodic cleanup. Disclosure history persists independently. Keep `output/v16` private if linked to the deployment. It contains tokens, model traces and diagnostic evidence. For direct Python commands targeting the permanent installation, first run `export HC16_HOME="$HOME/.local/share/harbor-credit/v16"`. Use `scripts.access` as the local steward to revoke, restore or scope a relationship principal. Role scope defaults to no group access until provisioned. Use `--help` for syntax. Role provisioning and disclosure are separate from financial data publication.

## New release procedure

Use fresh namespaces and a fresh bundle. The loader requires the same local source-owner setup as the existing bank, including protected Docker access. It creates new synthetic tables and dedicated readers. Preserve the previous releases. Keep seed and expected results out of the agent and service.

```sh
.venv/bin/python -m scripts.h16_load "$NEW_CORP" corporate "$GROUPS_TO_CREATE" "$SEED"
.venv/bin/python -m scripts.h16_load "$NEW_RETAIL" retail 60 "$PERSON_SEED"
.venv/bin/python -m scripts.h16_load "$NEW_DIAG" cases 64 "$CASE_SEED"
.venv/bin/python -m scripts.h16_publish "$NEW_BUNDLE" "$NEW_RETAIL" "$NEW_DIAG" "$NEW_CORP"
.venv/bin/python -m scripts.h16_distribution "$NEW_CORP" "$NEW_AUDIT"
.venv/bin/python -m scripts.h16_cases "$NEW_CONTRASTS"
.venv/bin/python -m scripts.h16_attest "$NEW_BUNDLE" "$NEW_CONTRASTS" "$NEW_ATTESTATION" --rebuild
```

Inspect each receipt. A complete native inventory, successful inference and correct calculations are separate forms of evidence. The optional `--require-complete` gate requires affirmative coverage for each required business variant. A structural pass or a demonstration alone cannot clear it. Keep unresolved releases in local validation. Invalid copies belong only in the separate test corpus.
