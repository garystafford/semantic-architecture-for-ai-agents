# Harbor Credit v1.4 · Group exposure

This feature implements the first four phases for the fixed **31 December 2025** synthetic close. The group tools are `find_entities`, `analyze_exposure` and `project_credit`. Portfolio selection, industry enrichment, scoring and hosted model calls are outside this release.

See [Meridian verification](harbor-credit-verification.md) for the live results, release ID and limitations.

**Current local deployment.** Phases 5 and 6 supersede the initial bind-mount instructions below. Use [the named-volume configuration](harbor-portfolio.md#durable-deployment) to operate the combined services. The group-only instructions below record the earlier baseline.

## Baseline and isolation

The starting revision is `a79898f7e8c0201c94904d44dc0278da474b24ba`. The feature worktree excludes local edits to the original checkout's Study 4 v4.2 evaluation files and integrity test, including the untracked incremental test. No seed, database migration, identity rewrite or new database principal is required. The embedded path remains the default.

The [baseline](../esi/harbor/baseline.json) contains only table counts, order-independent content fingerprints and file hashes, taken from the prior native verification's source state. The original manifest alone has counts. It cannot establish source content or coverage beyond the declared bank. The independent reference traces stay outside the image and agent paths.

| Preserved input | SHA-256 |
|---|---|
| Bank manifest | `0f838937c29a947841bf34f47ae13c7cd00566224733e9b5407f7657d22380f6` |
| Resolution index | `da3b6f4726086c6a5140923f256820c05ce52f3b3c50c4eb21178546774eb734` |
| Original control trace | `98feb60922c548cf5dfca9bb7e9e953919aa288921d00cb9c7c2dba75a1edec0` |
| Original proposal trace | `4e66d260cc831caa4c97e94ec80205e065b22b8a4e2adab82aadb6c77223eeea` |

The [Compose project](../compose.harbor.yaml) adds two services. The API joins the existing bank network using its five read-only `study4_*` principals. Only the API can reach the private Fuseki network. The graph process needs a writable TDB2 volume for locking and exposes read-only endpoints. The host API listens on loopback port 8094. The original bank's five services and volumes retain their own Compose project.

## Publication and requests

1. [Inventory](../esi/harbor/inventory.py) streams all 15 tables, including the ledger. It verifies every table against the independent fingerprints and reconciles source directories, identity decisions and servicing keys. The private SQLite inventory holds approved KYC fields, link dispositions and keyed financial hashes. It contains no monetary rows. The manifest and SQLite resolution index mount read-only. Their bytes must match the pinned original files.
2. [Publication](../esi/harbor/release.py) stages the banking vocabulary, four FIBO mappings, approved KYC facts, accepted links and dated reference codes. It compares the full projection with the ordered source inventory in both directions. [Jena](../harbor/Harbor.java) validates batches with publication SHACL, checks the stored triples and binds OWL Micro only to the ontology and active graph. Active control requires an explicit right and inclusive validity dates. A blank end is open. The evidence graph retains historical, future and minority assertions. The reference lists are flat group codes. They make no claim about regional hierarchies, investment grade or portfolio eligibility.
3. [The runtime](../esi/harbor/operations.py) checks the release pointer, code, contracts, bank versions and caller grants. KYC searches only authorized parent keys. [SPARQL](../esi/harbor/graph.py) retrieves inferred members, direct edges and the restricted graph's identity projection. Python explains only returned members. The original SQLite decisions must agree before financial retrieval. A separate nonrecursive check compares the returned members, their outgoing ownership assertions and accepted directory records to the inventory. It cannot supply additional members. Projection and final confirmation recheck the selected native inputs. Changes outside the checked keys are outside this guarantee. Open reviews block affected groups under the existing bank policy. An unbounded product reference blocks a complete conclusion.
4. [Financial reads](../esi/harbor/finance.py) check returned keys and values by lookup field against the inventory. [The registry](../esi/harbor/contracts.py) binds the keys, adapter fields, dimensions and measures. The request graph uses financial SHACL. Core legs reconcile by servicing reference, resolved party and currency. Round cumulative minor units to whole USD at the dated FX rate, allocate differences to accounts, then subtract drawn from commitment. Count one close mark per trade, active guarantees once and pledged assets once separately. Ratings and the effective parent ceiling come from Risk. Missing limits preserve reconciled usage and withhold breach and projection. Unresolved attribution yields a matched subtotal for analysts. Conflicting evidence prevents the calculation.
5. Audit files in `output/harbor/audit` record policy decisions, SPARQL and native selections, accepted links, paths, original observations, conversions, contributions and disclosure. They are sensitive. Keep them separate from exported agent events. The service page omits the embedded demonstration's saved answers.

## Local operation

Use a Python 3.11 environment with the existing bank reader secrets in the private ESI configuration directory. Supply `BANK_DIR` as the absolute path to the original `output/enterprise/bank`. Set `BANK_NETWORK` if the original Compose network has a different name. Use a fresh output directory for initial extraction. Retain the generated keys locally. The default release directory is `output/harbor`. Set `HARBOR_HOME` to an absolute private directory for alternative Docker mounts and substitute that directory in the commands below. `HARBOR_READERS` can point at the existing read-only reader secret directory. Do not mount the bank directory as a whole. It contains evaluation data.

```sh
python -m pip install -e '.[databases,harbor,test]'
python -m esi.harbor.release init output/harbor
python -m esi.harbor.inventory "$BANK_DIR" output/harbor/extract
GRAPH_ID=$(python -m esi.harbor.release stage output/harbor)
export GRAPH_ID
export DIAGNOSTIC_ROOT=K41C2E6C503760455
sh harbor/deploy
```

The deploy script builds the images, runs the separate publisher if needed, checks its receipt and starts Fuseki. An unpublished API probe verifies the candidate release and reads the graph version and reference data. Only after that succeeds does deployment switch the pointer, recreate the API and run the local contract check. Reuse the staged graph ID for unchanged graph inputs. Never run two publishers against the same staging directory. Each Jena diagnostic constructs three independent models and never serves the modified one. The two indirect keys must disappear only in the middle result.

### Access

Keep the caller bearer token, the separate service secret and a random `X-Interaction` value in the trusted host. The group tools have identical grants on REST and Streamable HTTP MCP. Use the same headers on each call. Interactions expire after ten minutes, and a restart clears them. Run a single API worker. These are synthetic local grants, with file-backed revocation and no enterprise identity provider.

| Endpoint | Input and result |
|---|---|
| `GET /health`, `GET /ready` | Process health and release/graph readiness |
| `GET /v1/ontology/version` | Authorized role, projection capability, release and close |
| `GET /v1/entities` | Query parameter `query` returns permitted selections |
| `POST /v1/exposure/analyze` | `group_id` from lookup, optional integer `collateral_haircut_pct` |
| `POST /v1/credit/project` | `analysis_ref`, whole `additional_usd` and optional `proposed_limit_usd` |
| `GET /v1/confirmation/{ref}` | Recheck a permitted result before final rendering |
| `GET /v1/review/{ref}` | Reviewer-only scoped lineage, separately audited |
| `/mcp` | The three group tools only |

The host sends `Authorization: Bearer <caller token>`, `X-Service-Key` and `X-Interaction` (20–96 URL-safe characters). The initial [grant file](../esi/harbor/grants.json) scopes the demo to Meridian's UK parent. Analysts can project. Summary access accepts only the literal lookup `authorized group` and zero haircut, returns an opaque selection and renders the authorized whole-group result deterministically. Reviewers cannot use the group operations. Denied callers receive no lookup results. Create `output/harbor/state/<principal>.denied` to revoke a grant. Changes in the state directory invalidate existing interactions, including those of other callers. Begin a fresh interaction after regrant. A changed entitlement definition requires a new release.

The CLI enterprise `--ask` path and the demo server use the REST client when `HARBOR_URL=http://127.0.0.1:8094`, `HARBOR_SERVICE_FILE` names the generated `output/harbor/service` file, and `HARBOR_TOKEN` holds the caller token from the private token file. The host creates a new interaction per turn. The model sees a group selection and the host supplies the corresponding analysis reference for projection. The service host renders financial conclusions from confirmed report fields and projection results. It withholds the decision on incomplete evidence and rejects a turn without confirmed analysis. This restricts free-form answers in service mode. Service failures stop the turn. Leave `HARBOR_URL` unset for the embedded application. Hosted questions require the separate AI extra, credentials and spending authorization.

### Promotion, invalidation and recovery

The graph ID identifies the staged graph inputs. The release ID additionally covers source inventory and extraction metadata, implementation, contracts, reasoner, reference lists, validation and permissions. Each promotion atomically replaces `state/current` with a fresh epoch. A prior process will reject further requests on pointer changes. Keep the matching images, code, state, graph volume and source files together. A failed candidate check leaves the prior pointer in place. A failed startup or contract check after activation archives the failed pointer and attempts to restore the previous authorized API image and pointer, or stops the API when there is no authorized prior version. Inspect state before invalidating a release. The command `python -m esi.harbor.release invalidate output/harbor` revokes the **currently active** ID. A revoked ID cannot be promoted. Use a separate project and release directory for a different graph. Corrected data requires a separately reconciled baseline. Do not remove database volumes during rollback.

### Verification boundaries

- `python -m pytest -q tests/test_harbor.py` checks interface policies, evidence, accounting controls, expiry, release binding and withdrawal. The live check stays skipped unless `HARBOR_LIVE=1`.
- [The offline integration check](../tests/test_harbor_integration.py) needs a closed local TDB2 copy in `HARBOR_TEST_TDB`, the graph ID, bank directory, inventory, a JDK and the verified Fuseki jar at `output/fuseki.jar`. It executes real Jena SELECTs, reads the original identity index and checks generated financial fixtures against source hashes. It runs FastAPI in process. It cannot verify Docker networking or native request-time reads.
- `HARBOR_LIVE=1 python -m pytest -q tests/test_harbor.py::test_live_harbor` exercises the deployed host client, REST, MCP, all five native systems and restricted review. It never calls a model. Only that run can establish the full service path here. Independent implementation review and representative trace inspection remain prerequisites to requesting any scored run.
