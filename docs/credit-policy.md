# Harbor Credit 2.0 business policies

In the analyst workspace, **Facility utilization** shows both the primary borrower's balance and the balance including joint liability. **New group members** compares membership at two closes while keeping the financial amounts at the reporting date. **Trading exposure** reports the number of eligible future exposure results across the portfolio. Choose **Explain** to inspect the source evidence, calculation, exclusions and edition.

[Verification grid for the 40 findings](harbor-rule-verification.md)

## What the release contains

| Reviewed file                                              | Purpose                                                                                                                             |
| ---------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------- |
| [Bank definitions](../harbor/knowledge/bank.ttl)           | Roles, claims, security interests and relationship endpoints. The existing Finance ontology supplies transitive control.            |
| [Business policies](../harbor/knowledge/policy.json)       | Measure definitions, sources, inclusion rules, rounding, time limits, thresholds and decision tables.                               |
| [Credit terms](../harbor/knowledge/terms.ttl)              | Bank, component, role names, model parameters and other contract terms.                                                             |
| [Reference data](../harbor/knowledge/reference.json)       | Closing calendar, dated classifications, rating grades, labels and definitions.                                                     |
| [Restricted controls](../harbor/knowledge/restricted.json) | Matching thresholds, role projections and disclosure safeguards. These are excluded from the public ontology and discovery payload. |
| [Private bindings](../harbor/knowledge/bindings.json)      | Native projections and authorized paths for the planner and credit reports.                                                         |
| [Publication checks](../scripts/credit-measures.ttl)       | Required fields and cardinalities for definitions and editions.                                                                     |

The policy publisher creates a new release directory. The manifest binds the exact definitions, private mappings, reference data, source inventories, identity indexes and Fuseki graph. Its externally pinned SHA-256 identifies the deployment. The edition displayed in reports combines a readable family name with a prefix of the knowledge digest. A policy-only publication retains the original source inventory identifier. It cannot change financial records.

The service loads the approved release once. It checks its binding against the published graph and reads the five databases through their existing readers. The original populations in a mixed installation retain their [legacy calculation defaults](../harbor/legacy.json). The approval flag describes the synthetic bank's policy state. It does not authenticate a human signatory. Deployment still requires a trusted manifest ID and reviewed release.

## Publish a supported change

Edition 4 requires a full initial publication of the credit population. Existing installations must keep their previous image and manifest together. The candidate combines verified credit packets at query time. A change to the cover version, matching policy, control context, ontology or private mapping requires a fresh publication.

Copy all six files in `harbor/knowledge` to a review directory. A facility counts on its maturity date when `rules.calendar.scheduledEnd` is `inclusive`. Record validity and early termination are separate checks. For a joint-liability report, change only `attribution` from `primary` to `liable` in `policy.json`. For a stricter rating cutoff, change `rating.days`. For a different required run, change `derivatives.scenario`. Always keep evaluation answers outside that directory.

From the repository root, supply the reviewed directory, the installed bundle path, a **new** destination under a separate candidate root, and the trusted original manifest hash. The destination name must start with `credit2_`.

```sh
HARBOR_PUBLICATION="$review_dir" python -m scripts.publish_policy \
  "$base_bundle" "$candidate_root/credit2_review" "$trusted_manifest_id"
```

The command verifies the base, validates definitions and mappings, replaces only the public ontology graph, checks every copied inventory and index, and prints the candidate manifest ID. It does not activate the release. Use a matching service image, graph checksum and read-only bundle mount in the isolated Compose project. Leave the original graph and application available for rollback. Restore the earlier verified bundle and graph together and recheck user grants.

## Verify a candidate

Run `python -m pytest -q tests/test_policy_release.py tests/test_credit2.py tests/test_governed_rules.py` for local policy checks. For live verification, set `HC16_HOME` to the authorized client credentials directory and `HC16_PORT` to the isolated semantic service port. The client uses the combined role, a fresh interaction and no model. Supply a read-only baseline trace containing the original groups and their gross balances from every page.

```sh
python -m scripts.check_policy primary "$baseline_trace" "$evidence/primary.json"
```

Repeat with the corresponding release mounted for each stage. The test variants each change one field from the primary edition. Use a fresh output file every time.

| Stage    | Single change                 | Expected result                                                                       |
| -------- | ----------------------------- | ------------------------------------------------------------------------------------- |
| primary  | Default edition               | All six banking questions and every group match the reference.                        |
| joint    | attribution = liable          | The third facility counts once. Group limit and derivatives results remain unchanged. |
| rating   | rating.days = 0               | Only same-day ratings qualify. The older example rating becomes stale.                |
| run      | derivatives.scenario = stress | The base runs cannot certify future exposure. Missing amounts remain unknown.         |
| rollback | Restore primary               | Original binding, balances, rating, limit and derivatives results return.             |

These are deterministic service checks. They do not exercise language model planning. The [verification results](credit-policy-results.md) report the scope separately.

## Limits of this release

The five installed schemas are unchanged. A waiver expiry does not establish signed authorization. Harbor preserves the arithmetic excess and routes the decision for review. The current inventory lacks documented proportional shares, so unsupported assignments fail validation. New source evidence, new operators, different source projections or new permissions require a separate adapter or publication review. A policy change cannot issue SQL, grant access, supply missing bank evidence or add arbitrary code.
