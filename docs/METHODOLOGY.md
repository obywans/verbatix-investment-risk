# Methodology

Version 1.0 (`METHODOLOGY_VERSION` in `app/services/scoring.py`). Every number the platform shows as "Calculated" follows the rules below. The code is the reference. This document describes it.

## 1. Data and provenance

| Data | Source | Access | Stored with |
|---|---|---|---|
| Annual financial statements (ESEF, IFRS, xBRL-JSON) | filings.xbrl.org (XBRL International index of ESEF filings of EU/EEA/UK issuers) | public JSON:API, no key | filing id, file URL, report URL, SHA-256 of the file, retrieval time, period end |
| Exchange rates, key interest rates, Euribor, euro-area inflation | ECB Data Portal, `data-api.ecb.europa.eu` | public SDMX REST, no key | request URL, retrieval time, period of each observation |
| Country inflation and GDP growth (Europe, Asia, Africa) | World Bank Indicators API, `api.worldbank.org/v2` | public, no key | request URL, retrieval time, year of each observation |

Facts are stored only when they belong to the filer (the LEI in the entity field), have an IFRS concept from a fixed list (`app/services/xbrl.py`), a monetary unit, and no extra dimension. One exception: `Equity` restricted to the retained-earnings component is stored as `RetainedEarnings`.

Dates: xBRL-JSON writes the end of a day as the next midnight. `2025-01-01T00:00:00` as an instant means the balance at 31 December 2024. The parser shifts it back one day.

Each figure of a filing comes from that filing, not from the comparatives of a later filing. If one filing has two facts for the same concept and period with different values, both are dropped and counted in `filings.conflicts`. No value is guessed.

One filing is kept per period end (lowest validation error count, then lowest id). Filings of one issuer in several languages normally carry the same numbers. One pair was compared (Volvo FY2023, en and sv): identical at the period end, one prior-period cash comparative differed. This is one reason a figure is taken only from the filing of its own period.

### Licences and terms (checked on 2026-12-13)

- ECB statistics: free use if the ECB is cited as source and any modification is stated (https://www.ecb.europa.eu/services/disclaimer/html/index.en.html).
- World Bank datasets: CC BY 4.0 by default, attribution required (https://datacatalog.worldbank.org/public-licenses).
- filings.xbrl.org: the site shows only "© 2021-23 XBRL All Rights Reserved" and no licence for the data. The filings are public regulatory reports of the issuers. The test fixtures in this repository are trimmed extracts of them. Check the issuer and XBRL International terms before you redistribute them further.

Coverage limit: company statements come only from ESEF filers (EU/EEA/UK). Asia and Africa are covered by World Bank macro data only. Eurostat was probed and dropped: the HICP dataset (`prc_hicp_manr`) reported an update date of 2026-02-06 and a title ending in 1997-2025, so it looked stale. The ECB HICP series is used instead.

## 2. Inputs

| Input | Kind | IFRS concepts (first found wins) |
|---|---|---|
| total_assets | balance (instant) | Assets |
| current_assets | balance (instant) | CurrentAssets |
| current_liabilities | balance (instant) | CurrentLiabilities |
| equity | balance (instant) | Equity |
| cash | balance (instant) | CashAndCashEquivalents |
| inventories | balance (instant) | Inventories |
| receivables | balance (instant) | TradeAndOtherCurrentReceivables, CurrentTradeReceivables |
| payables | balance (instant) | TradeAndOtherCurrentPayables, CurrentTradePayables |
| retained_earnings | balance (instant) | RetainedEarnings |
| total_liabilities | balance (instant) | Liabilities |
| revenue | period (duration) | Revenue |
| cost_of_sales | period (duration) | CostOfSales |
| gross_profit | period (duration) | GrossProfit |
| operating_profit | period (duration) | ProfitLossFromOperatingActivities |
| profit_before_tax | period (duration) | ProfitLossBeforeTax |
| net_income | period (duration) | ProfitLoss |
| depreciation_amortisation | period (duration) | DepreciationAndAmortisationExpense |
| interest_expense | period (duration) | InterestExpense, FinanceCosts |
| operating_cash_flow | period (duration) | CashFlowsFromUsedInOperatingActivities |
| debt | balance (instant) | Borrowings; else current + non-current borrowings; else current + non-current financial liabilities. Lease liabilities are added when both lease concepts are tagged. |

Derived inputs, always marked "derived" with their formula:

- `total_liabilities` = Assets - Equity, when Liabilities is not tagged.
- `gross_profit` = Revenue - CostOfSales, when GrossProfit is not tagged.
- `ebit` = operating profit.
- `ebitda` = operating profit + depreciation and amortisation.
- `net_debt` = debt - cash and cash equivalents.

Proxy: when `InterestExpense` is not tagged, `FinanceCosts` is used. It is broader than interest. The ratio shows a note.

Not used: company-specific extension concepts (for example Volvo tags its borrowings with extension concepts). The result is "missing data", not a guess.

## 3. Ratios

Period figures cover the fiscal year. Balance figures are year-end. A ratio is "n/a" with a reason when an input is missing or the denominator is zero or negative.

| Key | Name | Formula | Unit |
|---|---|---|---|
| current_ratio | Current ratio | current assets / current liabilities | x |
| quick_ratio | Quick ratio | (current assets - inventories) / current liabilities | x |
| cash_ratio | Cash ratio | cash and equivalents / current liabilities | x |
| debt_to_equity | Debt to equity | debt / equity | x |
| equity_ratio | Equity ratio | equity / total assets | % |
| liabilities_to_assets | Liabilities to assets | total liabilities / total assets | % |
| net_debt_to_ebitda | Net debt to EBITDA | (debt - cash) / EBITDA | x |
| interest_coverage | Interest coverage | EBIT / interest expense | x |
| gross_margin | Gross margin | gross profit / revenue | % |
| operating_margin | Operating margin | operating profit / revenue | % |
| ebitda_margin | EBITDA margin | EBITDA / revenue | % |
| net_margin | Net margin | net income / revenue | % |
| roe | Return on equity | net income / equity (year-end) | % |
| roa | Return on assets | net income / total assets (year-end) | % |
| asset_turnover | Asset turnover | revenue / total assets | x |
| inventory_turnover | Inventory turnover | cost of sales / inventories | x |
| receivable_days | Receivable days | receivables / revenue * 365 | days |
| payable_days | Payable days | payables / cost of sales * 365 | days |
| cfo_to_debt | Operating cash flow to debt | operating cash flow / debt | % |
| altman_z | Altman Z' (1983, private-firm version) | 0.717*X1 + 0.847*X2 + 3.107*X3 + 0.420*X4 + 0.998*X5; X1=(CA-CL)/TA, X2=RE/TA, X3=EBIT/TA, X4=Equity/Liabilities, X5=Revenue/TA | score |

Altman Z' uses `0.717*X1 + 0.847*X2 + 3.107*X3 + 0.420*X4 + 0.998*X5` with X1 = (current assets - current liabilities) / total assets, X2 = retained earnings / total assets, X3 = EBIT / total assets, X4 = book equity / total liabilities, X5 = revenue / total assets. Zones: below 1.23 distress, 1.23 to 2.90 grey, above 2.90 safe. The coefficients and cut-offs were checked in one secondary source whose page shows all of them: https://www.creditguru.com/index.php/bankruptcy-and-insolvency/altman-z-score-insolvency-predictor-for-private-firms (formula with 3.107, 0.998, 0.420, 0.717, 0.847; zones 1.23 and 2.9). The Wikipedia page was fetched and does not give the Z' values. The original publication (Altman, 1983) was not read. Z' is skipped for companies marked `financial`. It was calibrated on manufacturing firms. Treat it as a screening aid. For groups with a captive finance arm (for example Volvo) the consolidated liabilities include customer financing and lower Z'.

## 4. Risk score

The score runs from 0 (lowest risk) to 100 (highest risk).

1. Each available metric gets a sub-score. It is linear between a "good" value (0) and a "bad" value (100) and clamped outside. The same formula works in both directions.
2. A metric whose value is undefined but whose situation is the worst case gets 100 (equity zero or negative with debt; negative EBITDA with positive net debt).
3. Score = weighted average of the sub-scores of the available metrics. The weights are renormalised over the available metrics.
4. Confidence = available weight / total weight (100). Labels: high at 0.80 or more, medium at 0.50 or more, low below 0.50.
5. If less than 30 weight points are available, no score is issued (`insufficient_data`).
6. Rating: below 25 low, below 50 moderate, below 75 elevated, 75 or more high.

| Metric | Component | Weight | Good at | Bad at |
|---|---|---|---|---|
| current_ratio | liquidity | 12 | 1.5 | 0.8 |
| quick_ratio | liquidity | 8 | 1 | 0.5 |
| net_debt_to_ebitda | leverage | 15 | 1 | 5 |
| debt_to_equity | leverage | 10 | 0.5 | 3 |
| equity_ratio | leverage | 5 | 40 | 10 |
| interest_coverage | coverage | 20 | 8 | 1.5 |
| operating_margin | profitability | 8 | 15 | 0 |
| roa | profitability | 6 | 6 | 0 |
| net_margin | profitability | 6 | 10 | 0 |
| altman_z | distress | 10 | 2.9 | 1.23 |

Component weights: liquidity 20, leverage 30, coverage 20, profitability 20, distress 10. The thresholds are fixed analyst conventions. They are not calibrated on default data. Each score stores its inputs, sub-scores, contributions, missing metrics and an explanation (`score_runs.result`).

## 5. Scenarios

A scenario is a pro-forma on one filing. Parameters are explicit and echoed in the result.

| Parameter | Effect |
|---|---|
| `revenue_change_pct` r, `cost_offset_share` v | Revenue changes by R*r. Operating profit and gross profit change by dRev*(1-v). Cost of sales changes by dRev*v. |
| `rate_shock_bp` b, `floating_debt_share` s | Interest expense changes by debt*s*b/10000. Needs debt and interest expense, otherwise "not computable". |
| `fx_depreciation_pct` d, `foreign_revenue_share`, `foreign_debt_share` | Foreign revenue is translated: revenue and operating profit change by R*share*d, costs held constant. Foreign debt is revalued: debt changes by debt*share*d and the loss goes to equity. With no declared exposure an FX shock changes no ratio and the result says so. ESEF does not tag the currency split, so the analyst declares it. |
| `tax_rate` | Tax effect on the profit change (default 0: no tax shield, conservative). |

The one-year change in net income moves equity, retained earnings, cash, current assets and total assets by the same amount. Total liabilities stay unchanged. A debt revaluation is not a cash flow and does not move cash. Ratios and the score are recomputed with the same code as the baseline.

## 6. Monitoring

- An evaluation recomputes the baseline score of every filing of every monitored company and stores it (`score_runs`).
- Rule metrics: `score`, `confidence` or any ratio key. A threshold rule tests the latest filing. A change rule compares the latest filing with the previous one (absolute or percent).
- One alert per rule, company and period. The alert states are open, acknowledged and closed. A closed alert is not reopened for the same period.
- Evaluation runs on demand (`POST /api/evaluations`) and on a schedule (`EVALUATION_INTERVAL_SECONDS`). The scheduler is an asyncio task inside the API process. Run one API process.
- Delivery: HTTP POST of a JSON body to the rule webhook, or to `ALERT_WEBHOOK_URL`. A failed delivery is retried at the next evaluation, up to 3 attempts. Every attempt is logged and stored. Only an admin can set a rule webhook.

## 7. AI interpretation

Optional and separate. The prompt contains calculated values only. The output is stored as text, labelled "AI interpretation (not a calculation)" in the API, the UI and the reports, and never changes a score. With no provider configured the feature is off and the status endpoint says why.

## 8. Limits

- Annual data: a figure can be up to a year old. Quarterly data is not ingested.
- No averaging of balances for ROE, ROA and turnovers.
- Thresholds and weights are not statistically calibrated.
- Company coverage is EU/EEA/UK ESEF filers.
- Scenarios are first-order and pro-forma.

## 9. Project cash-flow model

This module is a calculation, not an AI interpretation. It takes the signed cash-flow lines of ONE investment project (inflow +, outflow -) and returns NPV, IRR, payback and scenario results. It does not forecast, rate or recommend. The discount rate is an input stored on the model. The tool never chooses it.

Lines have a period t (integer, t >= 0, t = 0 is the start), a category and an amount. Categories: revenue, operating_cost, capex, tax, working_capital, terminal_value, other. The category matters only for scenarios.

| Result | Formula |
|---|---|
| Net cash flow CF_t | Sum of the amounts of all lines with period t. A period with no line has CF_t = 0. |
| NPV at rate r | Sum over t of CF_t / (1+r)^t. Period 0 is not discounted. r is a decimal (0.10 = 10 percent). |
| IRR | The rate where NPV = 0, found by bisection on [-99 percent, 1000 percent]. It is null, with a reason, when the net cash flows never change sign or when NPV does not cross zero in that range. With more than one sign change several IRR can exist: the value shown is the one bisection found and the reason says so. |
| Payback (years) | Cumulative CF_0..CF_t. At the first period t where the cumulative sum reaches 0, payback = (t-1) + (-cumulative_{t-1}) / CF_t (linear inside the period). Null when it is not recovered in the horizon. It is not discounted. |
| Total outflow at t=0 | Sum of the negative line amounts of period 0 (gross, not net of inflows at t=0). |

Scenario parameters (all optional, default no change): `revenue_pct`, `operating_cost_pct`, `capex_pct` multiply every line of that category by (1 + pct/100). `discount_rate` replaces the stored rate. Other categories are not changed. The result echoes the parameters that were applied (`scenario_applied`) and always includes the base result next to the scenario result.

Limits: a CSV upload replaces all lines of the model. Periods have no calendar meaning (the user decides if t is a year or a month, and payback is in those units). There is no inflation, financing or tax logic: the user supplies tax and working-capital lines.
