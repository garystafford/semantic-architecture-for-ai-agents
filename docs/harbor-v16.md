# Harbor Credit v1.6

The [analyst workspace](http://127.0.0.1:8896/) is a local, read-only synthetic banking demo. See the [R5 targeted validation](harbor-v16-r5-results.md), [R4 full validation](harbor-v16-r4-results.md), [R3 rerun and follow-up](harbor-v16-r3-results.md), [first full run](harbor-v16-full-results.md), [local validation and limits](harbor-v16-validation.md) and [targeted repair results](harbor-v16-repairs.md) before using any result. The v1.4 service and the historical studies retain their original data and execution paths.

For direct, read-only inspection of Fuseki, open [Zazuko Graph Explorer](http://127.0.0.1:10444/) or see the [named graph guide](harbor-v16-graph-explorer.md).

## Try it

1. Start the host from the worktree if it is not already running. Use the combined principal only for authorized synthetic corporate and personal access.
2. Choose a population and close. Search by name, alias, registration, product or source identifier. Select one or more records, or leave the scope empty for the selected population.
3. Ask the analyst a question. Inspect the actual plan and data coverage. Switch between REST and MCP within the same tab. Each uses the same server, authorization and job state.
4. Use **Explain** for supporting keys. **Total all** uses the completed ordered result. **Total page** uses the displayed page. **Project** computes a read-only scenario. **Check limit** independently checks the approved ceiling. Reload and select **Resume** to recover an unexpired job.

```sh
.venv/bin/python -m demo.analyst --principal combined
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
  API --> K["KYC · MongoDB"]
  API --> C["Core Banking · PostgreSQL"]
  API --> L["Lending · MySQL"]
  API --> R["Risk · PostgreSQL"]
  API --> T["Trading · ClickHouse"]
  Pub["Offline publication and reconciliation"] --> Index
  Pub --> Fuseki
  Pub --> V["Private verification evidence"]
```

The two v1.6 containers share the five original database services. Source-owned tables, collections, grants, graph volumes, identity index and service state are isolated by release or project. The host owns the model connection. FastAPI evaluates the actual authorized plan. Local reads can use a single source. Graph-backed calculations verify graph assertions and read the covering native partitions. The service never consults expected answers. The directory is a search and identity index. It does not store balances or customer exposure.

- **Corporate** uses `h16corp2`. **Retail** uses `h16people2`. **Cases** uses `h16diag2`. Each has 14 month-end views from December 2024 through January 2026. Their release and period identities are distinct. Corporate totals exclude retail customers.
- **Time** uses `as_of` for the reporting close, `known_at` for later recorded evidence and `membership_at` for an explicit regrouping date. `since` is inclusive. `date_basis` defaults to booking and can use value date. Posting fields `historical_root` and `reporting_root` distinguish ownership at booking and reporting.
- **Money** uses native minor units by currency or whole reporting dollars for USD measures. Discounts, rates and arbitrary formulas require an explicit interpretation. A missing value is unknown. `known_usd` is the supported attributed subtotal. `gross_usd` is withheld where ownership or a valuation is unresolved.
- **Scope** uses `parties` for individual legal parties and `groups` for ultimate roots and their worldwide controlled members. `movements` uses all confirmed servicing legs of active lines for each party and currency at close. Qualifying lines filter the party and currency without shrinking the movement window. Use `postings` for account activity including subsequently closed accounts.
- **Group members** can be listed individually with `source: "parties"`, selected party identifiers and `subject_scope: "group_members"` in authorized roles. The default exact scope preserves the original selection. Unresolved control stays uncertain.
- **Related counts** start from the directory entity to preserve zero counts and unresolved owners. For example, on borrowers use `["count","lines","f",true]` to count active facilities. Put a qualifying predicate in the fifth position. A top-level measure uses `["count"]`.
- **Dates and products** distinguish the requested valuation date from the reporting cutoff. Use trades for closing gross exposure when trades without marks must stay visible. Use an explicit product filter to restrict a list of active accounts to servicing accounts.
- **Identity** uses dated resolver decisions and explicit, exhaustive registration evidence where available. An unresolved owner can affect several predicates together. Certified attribution requires the applicable accepted identities. Controls and possible ancestry are checked before certification.

## Query interface

FastAPI on `127.0.0.1:8096` serves POST `/v2/{operation}`, streamable HTTP `/mcp` and GET `/ready`. The local host supplies a bearer credential and a random interaction ID. Use `discover` with a source and reporting date to list permitted fields, references and joins. The ten operations are `discover`, `find`, `query`, `status`, `cancel`, `page`, `explain`, `total`, `scenario` and `assess`.

An example editable plan follows. The values are user inputs. They are absent from the planner's instructions. For a new question, change the relevant fields, population, scope, dates and conditions.

```json
{
  "release": "h16corp2",
  "as_of": "2025-12-31",
  "source": "groups",
  "interpretation": "Count Japanese groups with a rated Canadian descendant by parent industry.",
  "where": ["and",
    ["eq", "$country", "JP"],
    ["any", "descendants", "s", ["and",
      ["eq", "$s.country", "CA"],
      ["not", ["missing", "$s.grade"]]
    ]]
  ],
  "select": {"industry": "$activity"},
  "group_by": ["industry"],
  "measures": {"groups": ["count"]},
  "order": ["-groups", "industry"]
}
```

Field expressions start with `$`. Quantifiers bind a variable for each related fact. Put conditions on the same related record inside one quantifier. To require different records, bind two variables and compare their identifiers. Aggregates and ordering name projected columns. Formula inputs inherit authorization, units and nulls. Inspect the [plan validator](../hc16/planner.py) for the complete grammar. A validated plan can still misunderstand the business question.

## Run and recover

The current local project uses the pre-existing five-source Docker network and the two pinned Harbor base images in [deployment16/Dockerfile](../deployment16/Dockerfile). The app needs the worktree Python environment with the Harbor and database packages. The R2 publication and restricted secrets are local, outside version control. The service is not a self-contained public data distribution.

```sh
.venv/bin/python -m scripts.h16_deploy r2
curl -fsS http://127.0.0.1:8096/ready
.venv/bin/python -m demo.analyst --principal combined
```

To stop only v1.6 and retain Docker volumes, run the following.

```sh
docker compose -f compose.v16.yaml --env-file output/v16/r2.env -p harbor-v16 stop
```

The semantic service verifies the mounted graph, manifest and identity files. On restart, interrupted work fails explicitly. Completed results stay sealed until expiry. Job TTL is two hours with periodic cleanup. Disclosure history persists independently. Keep `output/v16` private. It contains tokens, model traces and diagnostic evidence. Use `scripts.h16_access` as the local steward to revoke, restore or scope a relationship principal. Role scope defaults to no group access until provisioned. Use `--help` for syntax. Role provisioning and disclosure are separate from financial data publication.

## New release procedure

Use fresh namespaces and a fresh bundle. The loader requires the same local source-owner setup as the existing bank, including protected Docker access. It creates new synthetic tables and dedicated readers. Preserve the previous releases. Keep seed and expected results out of the agent and service.

```sh
.venv/bin/python -m scripts.h16_load "$NEW_CORP" corporate 25000 "$SEED"
.venv/bin/python -m scripts.h16_load "$NEW_RETAIL" retail 60 "$PERSON_SEED"
.venv/bin/python -m scripts.h16_load "$NEW_DIAG" cases 64 "$CASE_SEED"
.venv/bin/python -m scripts.h16_publish "$NEW_BUNDLE" "$NEW_RETAIL" "$NEW_DIAG" "$NEW_CORP"
.venv/bin/python -m scripts.h16_distribution "$NEW_CORP" "$NEW_AUDIT"
.venv/bin/python -m scripts.h16_cases "$NEW_CONTRASTS"
.venv/bin/python -m scripts.h16_attest "$NEW_BUNDLE" "$NEW_CONTRASTS" "$NEW_ATTESTATION" --rebuild
```

Inspect each receipt. A complete native inventory, successful inference and correct calculations are separate forms of evidence. The optional `--require-complete` gate requires affirmative coverage for each required business variant. A structural pass or a demonstration alone cannot clear it. Keep unresolved releases in local validation. Invalid copies belong only in the separate test corpus.
