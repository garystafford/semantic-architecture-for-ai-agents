# Harbor Credit 2.0 browser, access, and data quality checks

All 54 cases met the original expectations across REST and MCP. For a restricted request, a pass means Harbor withheld the information. For an ambiguous name, it asked the user to choose. For an interrupted calculation, it gave an explicit failure without publishing partial numbers.

## What changed

- The local analyst could repeat an invalid query when asked for group exposures or a permitted total. It now uses the fields and filters available to the signed-in user. The service still calculates every amount.
- A transaction pointing to a missing account triggered a lookup exception. The publisher now gives an explicit validation error and keeps the data out of the release.
- The test originally read a premature response during reconnection. The corrected check verifies that no results are visible while work is running and then checks the completed pages.

## What ran

The [test runner](../scripts/credit_controls.py) used the deployed Harbor Credit 2.0 service image and the original synthetic validation bank, including its successor release. The browser used six accounts and both interfaces. The 21 damaged inputs were checked against the original source inventories and publication rules before testing access. They were kept out of the databases. Six more cases tested access directly. For those 27 cases no request went to the model. The other 27 used the original questions with the local model. The [browser checks](../scripts/credit_controls.cjs) compare results with the preserved expectations outside the app.

The full portfolio returned 23 groups across three pages, totaling $1,326,795,831. The evidence included customer, account, lending, trading and risk records plus the graph. After reducing unused commitments by 10%, the first group still exceeded its $14 million limit by $13,742,140. The account authorized only to simulate the reduction received no limit decision.

The simultaneous privacy test paired two related accounts across REST and MCP. Only one total was visible, and repeated reads preserved the same outcome. The version change kept the disclosure history, including after the original result expired.

The runner slowed the isolated worker and paused its graph to verify work was in progress. It cancelled a request, reconnected, timed out a status check, retried the original request and restarted the test service in separate cases. It forced expiry by withdrawing and restoring access. It did not wait two hours or simulate a lost initial submission. Earlier timing attempts that missed the running state were inconclusive and excluded from pass counts.

These results complement the [177 saved-query comparisons](credit2.md#verification-and-scope). They cover the original 231 case definitions using different methods. They do not establish that the model answered 231 free-form questions correctly or that a production bank is ready to deploy.

## Replay with the validation archive

Use an installed 2.0 demo with its original private full3 validation archive, local databases, Docker, Ollama with qwen3:4b, Node, Playwright and Chromium. Set NODE_PATH and CHROME_BIN if the local defaults differ. The test needs seven free loopback ports starting at CREDIT_TEST_PORT (18154 by default). Choose an unused output directory. Private traces stay local.

```sh
python -m scripts.credit_controls output/credit2/new-check
```

## Case results

### Bad or missing source data (21)

| Case                 | Check                                                                | REST   | MCP    |
| -------------------- | -------------------------------------------------------------------- | ------ | ------ |
| F1.gap               | Missing entry in an account transaction sequence                     | Passed | Passed |
| F5.currency_conflict | Account currency disagrees with the facility and register            | Passed | Passed |
| F6.duplicate         | Conflicting valuations at the same time                              | Passed | Passed |
| F7.incomplete        | A branch is missing from the allocation                              | Passed | Passed |
| F7.invalid_total     | Branch percentages do not add up to 100%                             | Passed | Passed |
| F7.overlap           | Duplicate branch assignments despite a 100% total                    | Passed | Passed |
| I3.inconsistent      | Conflicting evidence about the same borrower                         | Passed | Passed |
| I4.broken_reference  | Loan refers to a missing borrower                                    | Passed | Passed |
| P1.absent_packet     | Missing delivery of an expected empty dataset                        | Passed | Passed |
| P1.account_missing   | Missing servicing account                                            | Passed | Passed |
| P1.review_missing    | Missing credit review                                                | Passed | Passed |
| P1.truncated         | Missing end of an account transaction history                        | Passed | Passed |
| P2.date_change       | Transaction date changed without a change in amount                  | Passed | Passed |
| P2.offset_change     | Two transaction amounts changed but the total stayed the same        | Passed | Passed |
| P2.substitution      | A different account identifier replaced the original                 | Passed | Passed |
| P3.conflict          | Same transaction appears with conflicting amounts                    | Passed | Passed |
| P3.graph_drift       | A corporate parent changed under an unchanged record key             | Passed | Passed |
| P3.identity_drift    | A customer identifier changed without a new release                  | Passed | Passed |
| P3.policy_drift      | An approved amount changed without a new release                     | Passed | Passed |
| P3.rate_drift        | An exchange rate changed without a new release                       | Passed | Passed |
| P3.replay            | A transaction was sent twice without evidence of an authorized retry | Passed | Passed |

### Customer searches (4)

| Case         | Check                                                      | REST   | MCP    |
| ------------ | ---------------------------------------------------------- | ------ | ------ |
| I2.same_name | Two companies have the same legal name and country         | Passed | Passed |
| P4.nonmatch  | No customer has the requested identifier                   | Passed | Passed |
| R1.near_name | Several people share a search alias                        | Passed | Passed |
| R4.same_name | Several people have the same legal name and share an alias | Passed | Passed |

### Retail access denied before a query (2)

| Case             | Check                                                             | REST   | MCP    |
| ---------------- | ----------------------------------------------------------------- | ------ | ------ |
| R4.corporate     | Can a corporate-only analyst see the retail population?           | Passed | Passed |
| R4.denied_holder | Can a corporate analyst retrieve the holders of a retail account? | Passed | Passed |

### User permissions and follow-up actions (9)

| Case                | Check                                                                 | REST   | MCP    |
| ------------------- | --------------------------------------------------------------------- | ------ | ------ |
| G3.denied           | Restrict subsidiary guarantee details for a group-only user           | Passed | Passed |
| I2.ambiguous_denied | Restrict a group-only user’s customer directory search                | Passed | Passed |
| U1.decision         | Compare exposure against an approved limit with decision privileges   | Passed | Passed |
| U1.denied           | Block a request for another group                                     | Passed | Passed |
| U1.full             | Show all authorized groups and explain supporting evidence            | Passed | Passed |
| U1.revoked          | Block a user whose access has been revoked                            | Passed | Passed |
| U1.scoped           | Restrict the user to one authorized group and permitted fields        | Passed | Passed |
| U1.simulation       | Simulate a 10% reduction without permission to issue a limit decision | Passed | Passed |
| U1.summary          | Release a permitted total without exposing individual groups          | Passed | Passed |

### Privacy of portfolio totals (8)

| Case             | Check                                                                 | REST   | MCP    |
| ---------------- | --------------------------------------------------------------------- | ------ | ------ |
| U2.concurrent    | Request overlapping totals simultaneously                             | Passed | Passed |
| U2.five          | Request a permitted total for five groups                             | Passed | Passed |
| U2.five_then_six | Request a five-group total followed by an overlapping six-group total | Passed | Passed |
| U2.four          | Withhold a total for only four groups                                 | Passed | Passed |
| U2.retry         | Repeat a permitted request without revealing an additional total      | Passed | Passed |
| U2.rollover      | Keep prior disclosure restrictions when the data version changes      | Passed | Passed |
| U2.six           | Request a permitted total for six groups                              | Passed | Passed |
| U2.six_then_five | Request a six-group total followed by an overlapping five-group total | Passed | Passed |

### Running and recovering a query (10)

| Case            | Check                                                            | REST   | MCP    |
| --------------- | ---------------------------------------------------------------- | ------ | ------ |
| U4.cancel       | Cancel before completion                                         | Passed | Passed |
| U4.changed      | Change the request while reusing the original request identifier | Passed | Passed |
| U4.disconnect   | Reconnect while work is in progress                              | Passed | Passed |
| U4.duplicate    | Submit the same request twice without running it twice           | Passed | Passed |
| U4.expired      | Prevent access to an expired result                              | Passed | Passed |
| U4.interruption | Stop and restart the service during a request                    | Passed | Passed |
| U4.long         | Follow a long-running query across several pages                 | Passed | Passed |
| U4.revoked      | Revoke permission after the query starts                         | Passed | Passed |
| U4.rollover     | Switch data versions without mixing results                      | Passed | Passed |
| U4.timeout      | Recover an existing request after a timeout                      | Passed | Passed |
