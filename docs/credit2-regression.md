# Testing Harbor Credit on the $54.94 billion portfolio

The original 231 cases cover banking questions, data quality, user permissions and how the browser behaves during a long request. The suite keeps each original ID, question, user role and reporting date. It checks both REST and MCP. A case counts once, and both interfaces must pass.

## December 23 run with Qwen3 4B

All 231 scenarios passed on both interfaces after fixes and retries. The full corporate book contained 258 groups and $54,938,327,539 in gross exposure. Across the 151 corporate questions asked against that book, 149 produced matching answers and two correctly requested clarification. The other checks covered the browser, the retail population and controls. These results describe a synthetic bank using the local Qwen3 4B model.

The first attempts exposed errors in choosing the requested exposure, resolving the ownership date, distinguishing payment fields, selecting the valuation day and ordering the group list. The verifier also initially missed a co-borrower. Some simultaneous local requests timed out. The retained run includes the failed attempts and fresh responses for the affected questions. A fresh browser session verified the RiverDelta walkthrough and the other documented examples on the running analyst.

## Which records does each test use?

| Cases | What gets tested | Data |
|---:|---|---|
| 151 | Corporate questions | Each question runs twice on each interface. One run uses the complete 258-group portfolio. Another uses a separate case that preserves the original condition, such as an ownership dispute, a missing valuation or a maturity exactly 90 days away. |
| 21 | Personal banking questions | Separate retail records include individual borrowers, account holders, deposits and overdrafts. The corporate portfolio has no retail customers. |
| 34 | Browser behavior | The full portfolio supports permissions, paging, totals, interruptions and version changes. Privacy tests use a subset of the portfolio so the threshold for disclosing an aggregate can be tested on either side. |
| 21 | Damaged source deliveries | The test changes a copy of records read from the bank, checks it against the original inventory, checks publication rules and confirms that users cannot access the rejected version. |
| 4 | Additional permission tests | Restricted users attempt directory and query operations against the separate test records. |

The 34 browser cases include two users who must be stopped before asking a question. Together with the 21 damaged deliveries and four additional permission tests, that makes 27 cases where invoking AI would be inappropriate. The other 204 require a recorded local model response. For 34 cases the driver operates Chromium. For the other AI requests it submits the question to the same analyst application through its HTTP handler in memory. The application contacts Ollama and the running bank service. The service reads the applicable native stores and published relationships. Individual questions can use fewer than five sources.

## What a pass means

* The full portfolio check uses issued customer, borrower, account and trade identifiers. For example, a payment question gets an actual account and sequence number. The expected amounts come from separately regenerated records checked against the issued inventories. The check compares the requested fields, every returned row, multiplicity, dates and applicable follow-up calculations.
* The original condition can be absent from the full portfolio. A search for Brazilian companies illustrates the distinction. The original empty-result case must return no companies on its small test population. The same search must return every matching company on the full portfolio.
* The separate cases use original scenario inputs with rescaled contracts and the portfolio currency schedule. Their structural expectations come from the archived regression answers. The verifier adjusts identifiers, recalculates changes in values and applies rounding. The analyst receives the question and its inputs. It never sees the archived plan or expected rows.
* An ambiguous or missing customer must trigger clarification without a query. Invalid allocation weights and conflicting loan servicing ownership must withhold the answer for the specified reason. Unexpected clarifications, wrong amounts and failed requests fail the check.
* Browser checks include all 258 groups in order across 26 pages, the last eight records, totals, user-specific access, privacy under concurrent requests, cancelled jobs and obsolete tickets.
* The local model chooses from reports compatible with the user's request or extracts the account, sequence and requested payment detail. The service performs the financial calculations. This tests the supported questions and their outcomes. It does not measure accuracy on unrestricted banking questions or a hosted AI model.

## Reproduce on the installed demo machine

These commands reproduce the local validation run. The validation scripts explicitly select Ollama and disable OpenAI calls. A GPT-6.2 Sol evaluation requires a separate hosted run.

Use the project Python environment, the installed five source systems, the local Ollama model, the project Chromium installation and the archived full3 inventory. The local analyst must have access to the existing bank. Keep the test receipts private. They contain query tickets.

Run from the repository root in a shell with the project environment active. Choose a fresh output directory. Preparing the test versions creates isolated source tables and graph bundles. It leaves the demo version in place.

```sh
export HC16_HOME="$HOME/.local/share/harbor-credit/v16"
export HC16_VALIDATION=0 HC16_PAID_ENABLED=0
export HC16_PORT=8098
umask 077
out=$(mktemp -d output/credit-check.XXXXXXXX)
python -m scripts.portfolio_cohorts prepare
python -m scripts.portfolio_variants load
python -m scripts.portfolio_rejections "$out/invalid"
python -m scripts.portfolio_controls "$out/browser" blocked roles jobs
python -m scripts.portfolio_controls "$out/privacy" privacy rollover
python -m scripts.portfolio_controls "$out/pages" pages
python -m scripts.portfolio_ai "$out/book" live
```

Start the isolated service in a second shell with the same environment and output directory. Wait for the ready message and the permission checks.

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
