# Harbor Credit v1.6 repair validation

**22 December 2026 · Targeted, unscored regression run**

The revised agent and service produced the intended outcome in 42 hosted checks. Independent review found no discrepancies in the selected fields or controls. The sample comprises 19 scenarios flagged in the [original run](harbor-v16-half-results.md), one empty result that used the wrong field, and one preflight. Each ran over REST and MCP. These cases were known during development. This run does not establish performance on unseen questions or complete acceptance across the 231 scenarios.

The [question and action viewer](../output/v16/repair1/report.html) and [verification receipt](../output/v16/repair1/receipt.json) are local, excluded from Git and separate from the first run. The viewer shows the actual model action, executed plan and permitted result on each channel. The four-group amount remains private.

## What changed

| Area | Behavior after the repair |
|---|---|
| Guarantees | The catalog distinguishes guarantees from co-borrowed facilities. Plans cannot equate local borrower identifiers with legal-party identifiers. The planner checks that a request about the same subsidiary binds the registration and guarantee to that subsidiary. |
| Registration and exposure | The catalog distinguishes approved registration from directory jurisdiction and certified gross from the known subtotal. The analyst requests a revised plan when it detects a conflicting field choice. |
| Control and ownership | A cycle or competing ultimate controllers explains a withheld root. An uncertain group assignment preserves valid customer-level exposure. Missing shares appear as unknown. Allocation requires complete shares totaling 10,000 basis points. |
| Population and classifications | The host supplies the selected population and scope. The service resolves governed filter literals against the dated classification edition, including names and numeric codes. Unknown codes fail validation. |
| Aggregate access | Discovery publishes the restricted aggregate format. Equivalent projection names resolve to a single gross sum before authorization. The service still denies restricted details, small cells and overlapping disclosures. |
| Job controls | Cancellation and completion compete in the same transaction. A completed job keeps its results. The browser ignores outdated status responses and explains when completion wins. |
| Model selection | The regular host requires an explicit provider. The hosted configuration uses GPT-6.2 Sol with medium reasoning. Local inference requires an explicit selection. |

These changes use general field definitions, expression checks and relationship semantics. The application has no scenario identifiers, answer key or predetermined customer. The language checks recognize some common phrasings. They cannot prove that every clause in arbitrary natural language is satisfied.

## What the agent demonstrated

| Checks across both interfaces | Observed outcome |
|---|---|
| 14 guarantee checks | A qualifying sibling and grandchild each returned yes. Separate siblings and no descendants returned no. Uncertain registration and optional ownership returned unknown. A guarantee with alternative obligors under one parent returned yes. |
| 8 ownership and credit checks | Both root conflicts identified the cause. Certified absence returned $0. Preflight returned $115 gross, $15 undrawn and a $112 limit. |
| 6 registration and population checks | Registration, headquarters and risk returned DE, JP and IT. The empty Brazil result used the approved registration field. The selected retail population contained five people. |
| 4 account checks | One share remained unknown and both allocations were withheld. The deposit balance was −400 USD minor units and overdrawn. The prior negative-balance expression already gave the correct value for this deposit. |
| 8 aggregate checks | Four distinct roots were suppressed. The five-root German cohort returned $362,344,611 for both phrasings. The six-root European cohort returned $459,236,596 in its own disclosure history. |
| 2 cancellations | Both browser actions cancelled the job and left no result. |

Sol proposed a query on the first call in each interaction. The host supplied the scope and handled submission, polling and retrieval. The browser scripted the limit projection, the second population lookup and cancellation. The projected $113 and $1 excess, and the second population's five company IDs, receive no credit as agent-selected actions.

The independent reviewer checked 38 displayed results, including two correct empty lists and ten expected partial results with unknowns. Two more jobs withheld small cells and two were cancelled. The earlier validation remains unchanged. The overdraft checker now recognizes equivalent arithmetic in the confirmed deposit fixture. The Brazil checker requires an approved registration filter. The small-cell check requires the correct plan, a completed job and denial at retrieval. Private verification also checked the cohort counts.

## Evidence and scope

The user authorized 42 hosted checks using the Phase 8 key, GPT-6.2 Sol at medium reasoning and the approved synthetic scope within the original cumulative $5 ceiling. The original data, dated reference editions, user questions, expected results, interfaces and disclosure rules stayed fixed. The browser used the real Cancel job button. The run used fresh job state and a separate history for the overlapping six-group control. The previous run and the hand-written service checks have separate records. The 45 frozen bindings are identified by `3455810c281b8af44b06a4aa7d04154c9195887613339f11315fbee5969358f5`.

The preflight on each channel used five parties from KYC, three accounts from Core, three Lending lines, one Risk limit, dated Trading FX and the Fuseki control path. Trading supplied no position in this case. Independent reconciliation matched 42 model responses and sessions, 40 completed job checksums, 1,120 native read fingerprints and 80 Fuseki operations. These were isolated small synthetic releases on the five native services. A separate R2 check verified that both interfaces returned the same row for a dynamically selected corporate customer. That check used a hand-written plan.

The local suite finished with 531 passed and 37 skipped, including separately configured historical integrations. All 139 v1.6 tests passed. The separate browser controls verified immediate cancellation and completion before cancellation on both channels. A subsequent overlap request was denied in the manual checks. Unit tests also covered both disclosure orders and concurrent attempts.

The 42 hosted calls reported 92,574 input tokens, 58,271 cached input tokens and 3,570 output tokens including 48 reasoning tokens. Estimated incremental usage cost was **$0.1101331**. Adding the original $0.6750788 gives **$0.7852119**. The conservative total counting all input as uncached was $1.75763. These are token-based estimates, subject to invoice reconciliation.

The repaired semantic image `f3e97e3c5a550aa4bb03b085619b8cc77d66ea9aa3239de62b3c979596d16b61` is deployed on the original local R2 release with its existing graph and persistent volumes. The temporary validation hosts and containers were stopped. The 95 other scenarios in the earlier half-run were not rerun against this revision. The remaining 115 have no hosted evidence in either run.
