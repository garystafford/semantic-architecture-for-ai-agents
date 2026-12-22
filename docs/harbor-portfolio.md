# Harbor Credit · Four-parent portfolio

The December 22, 2026 instruction covers phases 5 and 6 of the adopted v1.4 design and portfolio addendum 1.0, including local validation, independent review and permanent Docker mounts. The release is isolated from the existing Meridian bank. Full-scale generation, hosted model calls and scoring remain separate.

See the [live reconciliation and independent review](harbor-portfolio-verification.md). The [phase 7 release](harbor-full-portfolio.md) uses the same endpoint and a separate full-sized book. Check the returned snapshot. Only `hc_port1` represents this four-parent example.

## What the question means

At the December 31, 2025 close, which corporate groups have an ultimate controlling parent registered in Europe, primarily engaged in manufacturing, with an internal rating below investment grade? What share of total corporate gross commitment exposure do these groups represent?

A German plant owned by a US group takes the group classification of its US parent for this calculation. The plant retains its own jurisdiction and activity in KYC. The qualifying British parent consolidates its US and Singapore subsidiaries worldwide.

### Source contracts

| Authority | Evidence added in the new snapshot |
|---|---|
| MongoDB KYC | Dated registration and principal activity, primary and secondary designations, signed-off parent coverage and direct edge references |
| PostgreSQL Core | Servicing account inventory, multiple legs, two CIFs for one legal entity |
| MySQL Lending | Separate facility and guarantee registers, inclusive expiry, shared collateral |
| ClickHouse Trading | Contract register independent of dated marks and FX, active and canceled trades |
| PostgreSQL Risk | Review event metadata, supersession, multiple local subjects, scale and recording time |

[Source generation](../scripts/portfolio_sources.py) uses seed 1401 and the `e3_hc_port1_` prefix. It issues contracts before generating observations. Existing bank tables and permissions stay intact. New `hc_port1_*` readers have access to just the new tables in their respective stores. The original [identity resolver](../esi/enterprise/resolve.py) builds a separate SQLite index from native KYC and directory reads. Neither the resolver nor the service receives generator answer labels.

The service checks all pages and all source fingerprints for this small release on each authorized request. It uses [Fuseki](../harbor/Portfolio.java) to query the dated facts, reference concepts and accepted identity links. A separate OWL Micro model applies only to the ontology and active control assertions. The application checks each returned control path and quarantines disputed components. [Source mappings](../esi/harbor/book_source.py) and [reference policy](../esi/harbor/book_policy.json) are pinned with the release.

[Root classification](../esi/harbor/book_classification.py) uses the registration in force, an approved primary activity and the latest effective review known at cutoff. The reference subset follows [UN M49](https://unstats.un.org/unsd/methodology/m49/overview/) and [ISIC Rev. 5](https://unstats.un.org/unsd/classifications/ISIC/revision), including [computer services](https://unstats.un.org/unsd/classifications/Econ/Structure/Detail/EN/2095/62). Only BB, B and CCC qualify on the synthetic six-grade scale. A 365-day-old review remains current. A 366-day-old review is stale.

[Valuation](../esi/harbor/book_finance.py) reconciles every instrument to its register before applying the segment. It rounds account legs by differences of rounded cumulative balances, values active guarantees and close marks once and keeps collateral separate. The temporary RDF graph uses financial SHACL. A collateral-only missing rate is explicitly flagged. The corporate denominator includes all groups. Known amounts with unknown classification appear separately. A missing amount stays unknown. An unexplained change to a pinned release fails reconciliation.

## Calling the service

Use an authorized local host with the separate portfolio bearer token, the service key and a fresh random interaction identifier. The portfolio token is a local demonstration grant, distinct from analyst, summary, reviewer and denied credentials. Never put tokens in prompts or shell history.

| Interface | Operation |
|---|---|
| REST | `POST http://127.0.0.1:8094/v1/portfolio/analyze` |
| Streamable HTTP MCP | `analyze_portfolio` on `http://127.0.0.1:8094/mcp` |

The body or tool arguments may be empty. The only supported values are `as_of` equal to `2025-12-31` and `segment` equal to `europe_manufacturing_below_investment_grade`. Output includes the confirmed release, status, eligible amount, book amount, percentage, coverage and an opaque audit reference. No arbitrary query or member drill-down is accepted.

Run the following from the feature worktree to obtain the live aggregate through REST. This operation creates a restricted audit record and makes no model call.

```sh
.venv/bin/python - <<'PY'
from pathlib import Path
import json, secrets, httpx
home = Path("output/milestone-b")
headers = {
    "Authorization": "Bearer " + json.loads((home/"tokens.json").read_text())["portfolio"],
    "X-Service-Key": (home/"service").read_text().strip(),
    "X-Interaction": secrets.token_urlsafe(24),
}
with httpx.Client(trust_env=False, timeout=None) as c:
    result = c.post("http://127.0.0.1:8094/v1/portfolio/analyze", json={}, headers=headers)
    result.raise_for_status()
    print(json.dumps(result.json(), indent=2))
PY
```

## Durable deployment

The [deployment script](../scripts/portfolio_deploy.py) is specific to this synthetic bank and original release. It stages immutable inputs by streaming a fixed allowlist into named Docker volumes. The graph process receives only its own graph credential. FastAPI mounts the pinned inputs and readers read-only. Audit writes go to a dedicated volume. Both TDB2 datasets require writable volumes for database locking and expose only query endpoints. No browser or model has direct graph access.

For normal restarts, keep the local images, private release directory and named volumes together. The commands below select **the four-parent release**. Running them when phase 7 is active rolls the service back. Use the [phase 7 instructions](harbor-full-portfolio.md) for normal operation of the full release.

```sh
root=output/milestone-b
release="$root/$(cat "$root/active")"
docker compose --env-file "$release/compose.env" -f compose.portfolio.yaml ps
docker compose --env-file "$release/compose.env" -f compose.portfolio.yaml up -d --no-build
```

Both containers use `unless-stopped`. System cleanup of temporary folders does not remove the named volumes. Explicit volume deletion or Docker resets can destroy state. Protect the Docker daemon, local credential files and audit records. Local access is file-based and does not implement an enterprise identity provider. For a policy, permission or source correction, prepare a fresh complete release. Retain prior validated images, volumes and manifest together for rollback. Never roll back to a revoked release.

## Validation boundaries

The [portfolio tests](../tests/test_portfolio.py) separate isolated fault cases from the live operator checks. The offline cases use generated native-shaped records and the existing resolver. Graph tests execute real Java inference and SPARQL with an in-process transport adapter. The live test uses the two Docker services, five read-only source connections and separate REST and MCP interactions. These checks do not establish full-bank coverage or hosted agent behavior.
