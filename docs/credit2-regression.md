# Testing Harbor Credit on the $54.94 billion portfolio

The original 231 cases cover banking questions, data quality, user permissions and how the browser behaves during a long request. The suite keeps each original ID, question, user role and reporting date. It checks both REST and MCP. A case counts once, and both interfaces must pass.

## December 28 local retest

All 231 cases passed on both REST and MCP after fixes and retries. The [case ledger](regression-results.csv) matches the new run in every column. Qwen3 4B ran locally through Ollama. No hosted model calls were made.

| Check | Cases | Result on each interface |
| --- | ---: | --- |
| Corporate and retail boundary cases | 172 | 166 matched, four requested clarification, and two withheld a result as required |
| Browser interactions using the model | 32 | 32 passed, including reconnection, interrupted queries, restricted totals, and release changes |
| Controls before model use | 27 | 21 damaged inputs rejected and six access checks blocked |
| Additional full-portfolio checks | 151 | 149 matched and two requested clarification |

The final row reuses eligible corporate questions and does not increase the 231-case total. Two questions lost contact with the service on both interfaces during a concurrent graph import. All four affected requests passed when rerun separately. Earlier attempts were retained.

The local run used the four-tab browser and the five reference databases. It included fixes to the test runner, the restricted dashboard, report resume, MCP discovery, and the credit bindings inherited by the rollover fixture. The affected checks were repeated after their fixes. The [eleven-container tests](operational-verification.md) separately exercised changing source data and historical reports.

## December 25 policy revision

The [case-by-case results](regression-results.csv) record the final outcomes of the Qwen3 4B local validation run. All 231 scenarios met their expectations on both interfaces after retries. Of those, 204 used the model and 27 had to stop before any model request. The scenario ledger recorded eight failed attempts across three boundary scenarios before their successful retries. The 151 additional full-portfolio checks yielded 149 matches and two clarification requests on each interface. Blank full-portfolio cells mean that a separate full-portfolio question did not apply.

The earlier hosted run below predates the policy overhaul. Neither the December 25 run nor the earlier hosted run tested the later four-tab redesign. For the current browser and service checks, see [verification and scope](credit2.md#verification-and-scope).

## December 23 run with GPT-6.2 Sol

**204 of 204 AI scenarios passed on both REST and MCP after repairs.** Of these, 194 passed on the first attempt. The 27 controls that must block AI also passed on both interfaces. The installed bank reported $54,938,327,539 in gross exposure across 258 corporate groups.

| Coverage                                                 | Distinct questions or tests | Outcome on each interface                                                             |
| -------------------------------------------------------- | --------------------------: | ------------------------------------------------------------------------------------- |
| Corporate and retail cases with specific test conditions |                         172 | 166 answers matched, four clarification requests and two results withheld as required |
| Browser workflows using AI                               |                          32 | All passed, including paging, permissions, privacy and recovery                       |
| Additional checks on the full portfolio                  |                         151 | 149 answers matched and two ambiguous or missing names triggered clarification        |
| Controls without AI                                      |                          27 | All stopped before a model request                                                    |

The full-portfolio checks repeat the corporate questions using actual identifiers in the synthetic bank. All 151 passed the first time on both interfaces.

### What needed fixing

- **One payment question.** On REST, Sol marked the request as unsupported and asked for clarification. The correct result was the entry with its recorded purpose left blank. The agent now distinguishes the entry identifiers from the requested detail. All four related questions passed on both interfaces and both populations after the change.
- **Nine paging scenarios.** The agent chose a general query with different column names. Each first page had the correct values, but the browser checks stopped before verifying the remaining pages. The report selector now explains the member count and default page size. All 18 browser retests passed with the original assertions, including the order of all 258 groups, totals and access checks.

The input questions, expected answers, credit calculations and pass criteria stayed the same. The final results combine unaffected first attempts with the latest attempts for each repaired path. The privacy and version-change group also ran again to save six missing job records before the temporary services shut down.

### Evidence and cost

The analyst used the OpenAI Responses API with medium reasoning and standard service. The [verification code](../scripts/portfolio_sol.py) matched the recorded outputs to unique provider responses. There were 408 primary submissions, 302 additional portfolio submissions and ten follow-up submissions for privacy and version changes. These used 722 model calls. For 700 completed jobs, the audit checked native reads against the source inventories. Clarifications, expected failures and cancellations accounted for the remaining submissions.

Including preflight and superseded attempts, 810 calls used 179,882 input tokens (37,580 cached) and 16,231 output tokens. At [standard rates](https://developers.openai.com/api/docs/models/gpt-6.2-sol), the estimated total was **$0.45** against a $7 limit. Even pricing every input token at the highest short-context cache-write rate kept the total below $1.07. Private receipts and service tickets stay outside the repository.

## December 23 run with Qwen3 4B

All 231 scenarios passed on both interfaces after fixes and retries. The full corporate book contained 258 groups and $54,938,327,539 in gross exposure. Across the 151 corporate questions asked against that book, 149 produced matching answers and two correctly requested clarification. The other checks covered the browser, the retail population and controls. These results describe a synthetic bank using the local Qwen3 4B model.

The first attempts exposed errors in choosing the requested exposure, resolving the ownership date, distinguishing payment fields, selecting the valuation day and ordering the group list. The verifier also initially missed a co-borrower. Some simultaneous local requests timed out. The retained run includes the failed attempts and fresh responses for the affected questions. A fresh browser session verified the group limit walkthrough and the other documented examples on the running analyst. This run predates the change to the name Bennett Motor Group Ltd. The company ID and financial figures are unchanged.

## Which records does each test use?

| Cases | What gets tested            | Data                                                                                                                                                                                                                                                 |
| ----: | --------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
|   151 | Corporate questions         | Each question runs twice on each interface. One run uses the complete 258-group portfolio. Another uses a separate case that preserves the original condition, such as an ownership dispute, a missing valuation or a maturity exactly 90 days away. |
|    21 | Personal banking questions  | Separate retail records include individual borrowers, account holders, deposits and overdrafts. The corporate portfolio has no retail customers.                                                                                                     |
|    34 | Browser behavior            | The full portfolio supports permissions, paging, totals, interruptions and version changes. Privacy tests use a subset of the portfolio so the threshold for disclosing an aggregate can be tested on either side.                                   |
|    21 | Damaged source deliveries   | The test changes a copy of records read from the bank, checks it against the original inventory, checks publication rules and confirms that users cannot access the rejected version.                                                                |
|     4 | Additional permission tests | Restricted users attempt directory and query operations against the separate test records.                                                                                                                                                           |

The 34 browser cases include two users who must be stopped before asking a question. Together with the 21 damaged deliveries and four additional permission tests, that makes 27 cases where invoking AI would be inappropriate. The other 204 require a recorded model response. The 34 browser cases use Chromium. For the remaining cases the driver calls the same analyst application through its HTTP handler in memory. The analyst calls the configured model and the running bank service. The service reads the applicable native stores and published relationships. Individual questions can use fewer than five sources.

## What a pass means

- The full portfolio check uses issued customer, borrower, account and trade identifiers. For example, a payment question gets an actual account and sequence number. The expected amounts come from separately regenerated records checked against the issued inventories. The check compares the requested fields, every returned row, multiplicity, dates and applicable follow-up calculations.
- The original condition can be absent from the full portfolio. A search for Brazilian companies illustrates the distinction. The original empty-result case must return no companies on its small test population. The same search must return every matching company on the full portfolio.
- The separate cases use original scenario inputs with rescaled contracts and the portfolio currency schedule. Their structural expectations come from the archived regression answers. The verifier adjusts identifiers, recalculates changes in values and applies rounding. The analyst receives the question and its inputs. It never sees the archived plan or expected rows.
- An ambiguous or missing customer must trigger clarification without a query. Invalid allocation weights and conflicting loan servicing ownership must withhold the answer for the specified reason. Unexpected clarifications, wrong amounts and failed requests fail the check.
- Browser checks include all 258 groups in order across 26 pages, the last eight records, totals, user-specific access, privacy under concurrent requests, cancelled jobs and obsolete tickets.
- The model chooses from reports compatible with the user's request or extracts the account, sequence and requested payment detail. The service performs the financial calculations. This tests the supported questions and their outcomes. The results apply to these supported questions. They do not measure accuracy on unrestricted banking questions.

## Replay with the archived test populations

These instructions assume the private validation archive, including the `credit2_portfolio2` test bundle and the scenario inputs. A fresh installation creates the demo portfolio and the Alba example. For repeatable checks on a fresh bank, use the [live verification commands](credit2.md#verification-and-scope).

Use a separate directory for each provider. The default test configuration runs Ollama locally with paid requests disabled. For a hosted run, follow the GPT-6.2 Sol instructions below after creating the directory and before starting any tests.

Use the project Python environment, the installed five source systems, the selected model, the project Chromium installation, the archived `full3` inventory, and its `repair2/audit` corrections. The local analyst must have access to the existing bank. Keep the test receipts private. They contain query tickets.

Run from the repository root in a shell with the project environment active. Choose a fresh output directory. Preparing the test versions creates isolated source tables and graph bundles. It leaves the demo version in place.

```sh
export HC16_HOME="$HOME/.local/share/harbor-credit/v16"
unset HC16_SOL_LEDGER
export HC16_VALIDATION=0 HC16_PAID_ENABLED=0
export HC16_PORT=8098
umask 077
mkdir -p output
out=$(mktemp -d output/credit-check.XXXXXXXX)
```

### Using an isolated local build

These checks require the reference databases, including the archived test populations. Running the operational demo alone does not install that data. For an isolated run, keep the original release directories intact. Check each bundle with `scripts.verify_runtime.check_bundle`. A bundle published before versioned definitions must be republished in a fresh test directory with the current publisher. Do not turn off manifest verification.

For the December 28 local run, the full portfolio used the installer's `credit2_docker` bundle. The archived test bundles lacked the current definitions. In a separate test home, `scripts.publish_graph.publish(name, [], original_bundle)` rebuilt `credit2_boundary` and `credit2_newscope` with their original release maps. For `credit2_scopes`, the publisher added the existing `h16psmall` records to `credit2_docker` and retained its credit bindings. This requires the original issuance register for the restricted population.

- To use a candidate build, export `CREDIT_TEST_BUILD` with the tag shared by the local semantic and ontology images. The harness checks both running image IDs. It leaves installed tags alone.
- If Docker has exhausted its default subnet pool, set `CREDIT_TEST_SUBNET` to an unused private IPv4 /24. Use a different range and port per concurrent service. The external database network stays unchanged.
- To run the full portfolio with the installed application stopped, start `CREDIT_TEST_PORT=18265 python -m scripts.portfolio_boundary "$out/portfolio-service" --portfolio` in a separate shell. Wait for `READY`. Set `HC16_PORT=18265` for the invalid-data and live portfolio commands below. Signal shutdown with `touch "$out/portfolio-service/finish"` even if a check fails. Browser checks start their own service.

### Hosted runs only

The following commands enable paid OpenAI calls. Configure `ESI_OPENAI_ENV_FILE` with the path of a private file containing `OPENAI_API_KEY`. Use a single ledger for preflight, browser tests, both interfaces and all retries. Initializing a new directory starts a separate budget.

```sh
python -m scripts.portfolio_sol init "$out"
export HC16_SOL_LEDGER="$out/usage.sqlite"
export HC16_PAID_ENABLED=1
```

The [meter](../scripts/portfolio_sol.py) reserves funds before each request, enforces a total strictly below $7 and retains the reservation on uncertain usage. It uses integer nanodollars and conservative input pricing for the limit. The cost estimate uses standard input, cached input and output rates. Check [Sol pricing](https://developers.openai.com/api/docs/models/gpt-6.2-sol) before a new run. Use `python -m scripts.portfolio_sol status "$out"` to inspect usage. Private receipts include provider IDs, tokens and output hashes.

### Run the checks

If the isolated test populations are missing, prepare them once with `python -m scripts.portfolio_cohorts prepare` and `python -m scripts.portfolio_variants load`. Reuse existing verified bundles on the installed machine. The following commands run with either provider.

```sh
python -m scripts.portfolio_rejections "$out/invalid"
python -m scripts.portfolio_controls "$out/browser" blocked roles jobs
python -m scripts.portfolio_controls "$out/privacy" privacy rollover
python -m scripts.portfolio_controls "$out/pages" pages
python -m scripts.portfolio_ai "$out/book" live
```

Start the isolated service in a second shell with the same project environment, `HC16_HOME` and value of `out`. The service itself needs no model credential. Wait for the ready message and the permission checks.

```sh
CREDIT_TEST_PORT=18264 python -m scripts.portfolio_boundary "$out/permissions"
```

In the first shell, run the boundary questions and reconcile the receipts.

```sh
HC16_PORT=18264 python -m scripts.portfolio_ai "$out/edge" boundary
python -m scripts.portfolio_report "$out" --browser browser privacy pages \
    --denied permissions --invalid invalid --live book --boundary edge
touch "$out/permissions/finish"
```

The finish signal closes the temporary service. Use it even if verification fails. For a targeted retry, supply case IDs after the mode to the AI driver and choose a new directory. Pass the earlier and later directory names in execution order after `--live` or `--boundary`. The latest attempt for each case and interface determines its outcome, including a later failure. The verifier writes `attempts.csv` for the question runs and requires full coverage and agreement before it writes `scenarios.csv` and `report.json`. Retain the browser logs, original results and any interrupted attempts alongside the report.
