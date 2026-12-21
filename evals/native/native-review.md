# Study 4 · Authenticated native offline qualification

**December 19, 2026 · Draft 3.2 · Offline checks passed. Paid use remains disabled.**

The user approved enabling MongoDB authentication, configuring five read-only credentials and completing native offline checks while preserving the app and data. This record supersedes the KYC blocker in the [initial offline review](README.md). It confers no approval for model requests, scored runs or changed-data environments.

[Full test log](../../output/native/auth-001/full.txt) · [Native checks](test_native.py) · [Verification record](native-verification.json) · [Approved design](../../docs/native-query-study-design-draft-3-2.md)

## Outcome

All 138 tests passed with no skips. The total includes 82 app tests, 41 isolated study tests and 15 native checks. Zero hosted model requests were made. The five databases remained separate. KYC restarted on the original named volume. The four other database services stayed up. The web server restarted with the original application and key-file reference. Its page checksum, configured status, model and reasoning setting matched the pre-change state.

| System  | Local engine          | Study principal | Permitted bank objects              | Restricted read | Zero-row write |
| ------- | --------------------- | --------------- | ----------------------------------- | --------------- | -------------- |
| KYC     | MongoDB 7.0.50        | study4_kyc      | parties, ownership                  | Denied          | Denied         |
| Core    | PostgreSQL 16.16      | study4_core     | customers, accounts, postings       | Denied          | Denied         |
| Lending | MySQL 8.4.13          | study4_lending  | borrowers, lines, pledges, sureties | Denied          | Denied         |
| Trading | ClickHouse 25.3.14.14 | study4_trading  | counterparties, marks, fx           | Denied          | Denied         |
| Risk    | PostgreSQL 16.16      | study4_risk     | subjects, ratings, ceilings         | Denied          | Denied         |

All bank object names use the `e3_bank_` prefix. At the database boundary, tests targeted existing pilot objects with empty predicates and attempted writes matching zero rows. All five engines denied both operations. MongoDB also refused an anonymous collection listing and an anonymous find. Its study role permits find on two collections. The app retains a separate KYC read/write account for its existing data loading functions. The administrator is separate from both. Existing SQL app logins were left untouched.

Query checks exercised MongoDB find and aggregation, PostgreSQL joins and a recursive CTE, MySQL joins, ClickHouse aggregation, 100-row continuations on every source, restricted identity lookups, and query correction. The checks verified the SQL timeout settings. MongoDB requests carry a 30-second limit. No deliberately long queries were run to measure physical cancellation. These tests cover the exercised queries and actions, not all possible database behavior.

The [first native check](../../output/native/auth-001/native-first.txt) exposed an error classification mismatch. PyMySQL returned both SQLSTATE and numeric error 1054. The connector now uses the native number for correctable MySQL errors and recognizes the installed ClickHouse exception format. Permission and connection failures remain fatal. The [second native run](../../output/native/auth-001/native-second.txt) passed all 15 checks. A separate reviewer inspected the native implementation and test log and identified no outstanding blocker for this offline scope.

## What the Meridian check establishes

The test script supplied the queries and followed the ownership records. In each configuration it obtained records from all five native stores, resolved five group entities, and retrieved eight facilities and twelve accounts. A used no ontology. B and E loaded the OWL files at runtime and independently checked the two indirect control proofs. E's governed measure reproduced USD 322 million gross exposure and USD 72 million excess. These are deterministic integration checks on a published example. No model chose the queries or wrote an answer. This establishes no comparative model accuracy or causal benefit.

## Preservation and limitations

The pre-change scan used the original app adapters for integrity only. The authenticated scans before and after testing used the five study logins. All 15 table and collection counts and order-independent content digests matched across the three scans, totaling 10,942,531 bank records. All eight KYC collection hashes matched across the restart. Source versions and grants matched between the two authenticated scans. The identity index and bank manifest retained their original hashes. A compressed pre-change KYC backup and local evidence are in `output/native/auth-001/` outside version control. Keep that directory private.

The historical verifier reports one intentional working-tree difference in `esi/storage.py`. The app now supplies its KYC login. Its original bytes match both the local backup and the original recovery archive. The [separate history check](../../scripts/verify_native_history.py) verifies both exact versions, the 335 archived originals, the other 334 working copies, all 376 protected files, the 781 Study 2 files and archive, and all 327 Study 3 checksum entries. No historical checks, hashes, drafts or results were rewritten.

## Local operation

The running app is at [localhost](http://127.0.0.1:8876/). Local database secrets are in owner-only files under `~/.config/enterprise-semantic-intelligence/`. Keep them with the corresponding volumes. Never place those files in a study export. The app reads `mongo_app.secret`. Each reader loads its own `study4_<source>.secret`. Explicit environment overrides take precedence. The study never falls back to app credentials.

From the configured project root, repeat the checks without a model key.

```sh
ESI_TEST_NATIVE=1 ESI_TEST_DATABASES=1 ESI_TEST_ENTERPRISE=1 OPENAI_API_KEY='' ESI_OPENAI_ENV_FILE='' .venv/bin/python -B -m pytest -p no:cacheprovider -q tests evals/native
.venv/bin/python -B -m scripts.verify_native_history
```

For a **fresh installation only**, start Compose and run `python -m scripts.provision_native bootstrap-kyc` before any seed. This initializes the first administrator from inside the KYC container and creates the app user. After the bank exists, `python -m scripts.provision_native core risk lending trading kyc` provisions the five new readers. The existing installation was migrated in place by creating users before enabling authorization. The fresh-volume initialization branch was not exercised against the populated bank. Do not reseed or recreate users to recover a lost password.

## Next review gate

Independent holdout selection and sealed answers remain separate. The three paid Meridian demonstrations have not run. User review and separate spending authorization are required before any hosted call. Scoring needs its own approval following demonstration review. The native verification record is an offline checkpoint, not an execution authorization.
