# Earlier releases and research

These references document the work that preceded [Harbor Credit 2.0](credit2.md). Each release used its own synthetic population, rules and test conditions. Its totals and scores apply only to that release. For the original interactive application, see [Meridian](meridian.md).

## Release history

| Topic | What the evidence covers |
|---|---|
| [Original service](harbor-credit.md) · [deployment files](https://github.com/garystafford/semantic-architecture-for-ai-agents/tree/73ad1f761e18810d30234c0a1738a0ee6b3aca87/) | The original group credit review and its service deployment |
| [Portfolio analytics](harbor-portfolio.md) · [verification](harbor-portfolio-verification.md) | A separate four-parent corporate portfolio and portfolio access controls |
| [Full-book reconciliation](harbor-full-portfolio.md) | A 25,000-group synthetic release and the effect of unresolved exposure on concentration |
| [Hosted agent preflight](harbor-preflight.md) · [redacted tool traces](harbor-preflight-live.json) | Six unscored interactions over REST and MCP, including cases where the agent withheld a concentration figure |
| [Harbor Credit 1.6 operations](harbor.md) · [validation](harbor-v16-validation.md) | Historical installation and test procedures for the intermediate release |
| [Architecture notes](architecture.md) · [agent design](agent-evolution.md) | Original design decisions and proposed extensions |

## Run the in-memory fixture

Use Python 3.11 at the repository root. The fixture requires neither Docker nor a model. It writes a Turtle graph to the output directory.

```sh
python3.11 -m venv .venv
. .venv/bin/activate
python -m pip install -e .
mkdir -p output
python -m esi --groups 1 --haircut 30 --validate --graph output/fixture.ttl
```

The [ontology guide](../ontology/README.md) covers the original mappings, validation rules and sample query. See [evaluation](evaluation.md) for the scope of the checks.

## Inspect the historical databases

The original database baseline and the [enterprise bank](enterprise.md) use different source schemas. For the original baseline, use a machine with its seeded volumes and credentials. Preserve the files in `~/.config/enterprise-semantic-intelligence/`. The [native study](../evals/native/native-review.md) used separate read-only accounts.

```sh
. .venv/bin/activate
python -m pip install -r requirements-test.txt
docker compose -f compose.data-sources.yaml up -d --wait
python -m esi --source database --haircut 30 --validate --graph output/meridian.ttl
python -m esi --source database --entity 'Meridian Logistics'
ESI_TEST_DATABASES=1 python -m pytest -q
```

<details>
<summary>Rebuild the historical 100-group baseline in a disposable environment</summary>

**Seeding replaces demo collections and tables across all five services.** Use dedicated, empty volumes. Keep these commands away from the installed bank. They play no part in starting either current demo.

```sh
docker compose -f compose.data-sources.yaml up -d --wait
python -m scripts.provision_native bootstrap-kyc
python -m esi --seed-db --groups 100 --history 10 --seed 42
python -m esi --verify-db --groups 100 --history 10 --seed 42
```

</details>

## Entity resolution studies

These studies ask how often records can be linked to the right legal entity and how many still need manual review. They run separately from the interactive demos.

- [ER0–ER5 results](er-results.md) and [protocol](er-protocol.md) cover the original 25,000-group comparison.
- [ER5–ER8 results](er-results-v2.md) and [protocol](er-protocol-v2.md) cover conflicting evidence, identity history and source reliability.
- [ER9](er9-offline.md) covers the offline comparison and hosted API cost estimate.

To reproduce the smaller 2,000-group runs, use the project Python environment and fresh output paths. Run the first study before the continuation so it can read the prior results.

```sh
python -m esi.linkage output/er-study/replication --snapshots fresh
python scripts/er_residuals.py output/er-study/replication/fresh
python -m esi.linkage.continuation output/er-study/v2-replication --snapshots replication --prior output/er-study/replication
```

## Historical run controls

The archived results describe past runs. New hosted runs require their own credentials and spending decisions. The Phase 8 and half-suite scripts read the key from a file selected with `ESI_OPENAI_ENV_FILE`. The Meridian S2 and Study 4.1 launchers require the manifest digest followed by `--approved-usd` and the exact run cap (20 and 12 respectively). The caps include any prior usage counted by the runner.

Historical checksums refer to the original files. Sanitized documentation and launchers have different hashes. Preserve the original checksums when reviewing prior results.
