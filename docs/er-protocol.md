# Paired entity resolution protocol v1

## Decision

Can cumulative ER1–ER5 reduce the percentage of corporate groups with an open identity review below 10%, with no increase in false automatic links or wrong definitive exposure reports? Evaluate the identity queue and the narrower exposure decision separately. No deployment or baseline replacement. Deterministic local runs only. Development and scoring use no hosted inference or paid services.

## Cohorts and controls

- Keep bank (25,000 groups, seed 42) and the previously inspected holdout (500 groups, seed 1199) separate. Use the stored read-only ER0 index and snapshots, checking counts and decision parity. Neither cohort is blind.
- Fit comparison weights on an independent 4,000-family synthetic training sample (seed 271828), omitting the two anchor families. Use the pilot or memory fixtures for setup tests only. After freezing code, check generalization once on 2,000 fresh families (seed 314159, group numbers 2–2001) with the same generator. Use the same cutoff and rates in all stages. Evaluate each cohort independently.
- Each stage inherits every prior decision. No stage may replace an accepted match, adjudicate competing identifiers, discard unresolved candidates from the identity queue, or use evaluation labels for matching. Compare a run with synthetic supplementary evidence and a paired existing-data-only run. ER1 and ER2 are explicit no-ops in the latter. Simulated evidence represents acquisition assumptions, not observed completeness. Do not tune acquisition rates to hit the target.
- Capture controlled scope from effective KYC edges independently of evaluation membership. All profiles, including orphans and duplicates, stay in the denominators. Store sparse promotion traces against frozen ER0, group dispositions, evidence inputs, model parameters, and file digests. One pass per deterministic condition. Freeze rules before bank and validation scoring. Abort on missing inputs or integrity failures, retain failed directories and log any repairs. No retries for an unfavorable result.

## Interventions

1. ER1 supplements 40% of source profiles in expectation with a synthetic business registry credential, independently sampled by local key. Require a unique valid credential, jurisdiction, and corroborating name and location or incorporation. Model some expired and invalid observations.
2. ER2 persists a second sampled feed of historical onboarding verifications with 50% expected availability, including expired and revoked entries. Resolve historical registration plus tax ID back to the master, require validity and current corroboration, and veto conflicting evidence. Generate both feeds during replay of business events, outside the resolver, without reading evaluation labels.
3. ER3 fits smoothed Fellegi–Sunter comparison weights on training pairs. Require at least 10,000:1 likelihood ratio, a unique nonconflicting candidate, incorporation, locality, and name evidence. No assumption that the likelihood ratio is a calibrated posterior probability.
4. ER4 traverses typed account–facility–borrower paths. Require one servicing contract per reference, currency consistency, independent strong anchors on all opposite endpoints, and one unopposed name and city candidate. No chaining through probabilistic or inferred links.
5. ER5 scopes exposure review to profiles supporting a current account, facility, guarantee, position, or limit. Keep other open identity reviews in the queue. Suppress definitive exposure outputs for material uncertainty. Rating-only issues stay visible separately. This stage changes blocking policy only.

## Grading

For every stage, compare automatic assignments against withheld profile labels. Report false links including orphan links, recall over linkable profiles, unresolved and reviewed profiles, and groups with at least one open concern. Count blocked exposure reports separately. Validate all released group totals, components, deduplicated collateral, membership, and limit decisions against independent ledger results. Report errors and reject unsafe variants, even when coverage improves. Record group-level paired transitions. Report zero observed errors with an explicit uncertainty caveat. Groups and profiles share generator mechanisms. Repetitions of a deterministic snapshot provide no independent evidence. The 10% target is strict. Do not treat the policy-only reduction as an identity resolution gain.

## Setup record

Pilot qualification initially stopped because its older verification manifest lacked a group count. For those manifests only, reconstruct the comparator from distinct persisted ER0 concerns and withheld control memberships. Retain the interrupted setup directory. Additional tests exercise a zero-linkable cohort, wrong collateral, and an incorrect orphan link. Cap fitted nonexact name weights at the exact-name weight before running the comparison, since sparse negative examples can give misspellings a larger likelihood ratio. All stages retain the same threshold. None of these setup fixes used the bank, holdout, or fresh comparison results.
