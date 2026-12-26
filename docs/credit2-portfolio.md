# Harbor Credit 2.0 corporate portfolio

The December 31, 2025 synthetic book represents a large-corporate lending portfolio at one bank. A corporate group can include several legal entities. Reported gross exposure includes the full committed amount of each credit line, the face amount of active guarantees and positive trading marks. Those gross figures differ from funded balances, net counterparty exposure and regulatory exposure at default.

## What changed

| Year-end measure | Original demo | Current demo |
|---|---:|---:|
| Corporate groups | 226 | 258 |
| Groups with complete gross exposure | 183 | 258 |
| Groups with both exposure and limit | 171 | 258 |
| Groups above limit | 150 | 1 |
| Gross USD exposure | $40,044,698,024 subtotal | $54,938,327,539 total |

The two dollar figures cover different populations. Their difference does not measure portfolio growth. The same 250 initial groups, seed, account transactions and facility contracts underpin both releases. The new release changes how often control changes, how customers identify themselves at onboarding, the time series of currency rates, internal ratings and how credit officers set initial and replacement limits.

- The synthetic source issues complete registration evidence to each business line at onboarding. The application still resolves each local identifier independently. Earlier ambiguous and incomplete source cases remain in the separate regression bank.
- Credit officers size gross approvals from original facilities, outstanding guarantee commitments and a trading allowance at the approval date. The synthetic policy adds a seeded 5–50% buffer and rounds up to $1 million or $5 million bands. Subsequent market values and closing balances do not set the limits.
- A separate commitment policy considers joint borrowers and Harbor’s original participation in syndicated loans. Within a scope each facility contributes once. Expired reviews still require a decision by Credit Risk.
- A few larger borrowers acquire smaller companies. Control changes bring the acquired exposure into the buyer’s group without automatically increasing its approved limit. Divested firms can have their own approvals.
- Customer ratings use a seeded mix with small changes at review. Currency paths vary by month and the Hong Kong dollar has a narrower band. The balances and exchange rates are synthetic.

## How to interpret realism

In the new book, 69.2% of rated gross exposure has a grade of BBB or better. Six groups lack a current rating and remain in the dollar totals. JPMorgan Chase reported 67% investment grade for its 2025 wholesale subtotal in [Wholesale credit exposure – maturity and ratings profile](https://www.sec.gov/Archives/edgar/data/19617/000162828026008131/jpm-20251231.htm). Its internal facility ratings and treatment of derivatives differ from Harbor’s group measure.

Borrowers drew 47.4% of committed loan amounts. [Bank of America’s 2025 commercial credit discussion](https://www.sec.gov/Archives/edgar/data/70858/000007085826000157/bac-20251231.htm) reports 55% utilization for a broader mix that also includes letters of credit and guarantees. These comparisons establish scale and a plausible mix. Neither institution publishes a directly comparable target for this demo’s internal limit breaches. The single breach is a synthetic outcome. The underwriting buffers, acquisition frequency and checks for unusual distributions are modeling choices.

## Verification and recovery

The [reconciliation](../scripts/credit_portfolio_checks.py) regenerates the issued source records from seed 1616 in a separate process. It uses ownership events, statements, signed limits, contract terms, currency rates and trading marks to calculate expected group figures. It compares those figures with paginated responses from the installed app. Only query inputs go to the app. The app reads the five native stores and the graph. The [231-case portfolio regression](credit2-regression.md) keeps the original cases and adds full-portfolio checks for the corporate questions. The older archived replay still uses its original data.

From the installed worktree with HC16_HOME configured, run the following with a fresh destination.

```sh
HC16_PORT=8098 python -m scripts.credit_portfolio_checks output/credit2/portfolio-recheck
```

The current population is `h16v5port2` in bundle `credit2_docker`. It uses **Bennett Motor Group Ltd** for the parent company in the credit limit walkthrough. The Docker deployment republishes the current ontology and policies over the same source population. The party ID, group membership, and financial records are unchanged.

Use the matching historical code and policy version for rollback. To restore the earlier $54.94 billion publication (`h16v5port`) on this machine, run `python -m scripts.deploy credit2_portfolio`. For the older 226-group book, run `python -m scripts.deploy credit2_book`. After a switch, refresh the analyst and start a new analysis. Keep the older population and its test results separate.

To reproduce the demo from the original seed on a fresh installation with the five database services and the Alba example, use these commands. The loader and publisher require unused release and bundle names.

```sh
python -m scripts.h16_load h16v5port2 corporate 250 1616
python -m scripts.h16_publish credit2_docker h16v5port2 h16worked --baseline r2
python -m scripts.deploy credit2_docker
```
