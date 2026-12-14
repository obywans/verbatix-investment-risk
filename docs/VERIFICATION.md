# Verification log

Everything below was produced by running the commands shown, on 2026-12-13, on macOS (arm64), Python 3.12, Docker engine 29.5.2 (colima) and PostgreSQL 16 containers (Docker context: colima). The API calls were made with `curl` against the Docker Compose stack on http://localhost:8010 with the bearer token of the role named in each section. Admin password and tokens are not shown. Output is as printed, with these removals: shell timing lines, temporary file paths of my helper scripts, and passwords and tokens. Nothing else was changed. Data comes from the real public sources: filings.xbrl.org, the ECB Data Portal and the World Bank API.

## Summary

| Item | Result |
|---|---|
| Alembic migration (upgrade, downgrade base, upgrade, `alembic check`) | passed |
| `docker compose down -v` then `up -d --build --wait` | db and api healthy |
| Real ingestion of 2 companies (3 annual filings each) and 23 macro series through the compose stack | worked |
| Ratios checked by hand against the filings' own iXBRL reports (Telefonica FY2024, Volvo FY2024 and FY2025) | 0 difference on every ratio compared (7 numeric ratios per filing, 3 filings) |
| Score, missing data and confidence, history per filing | worked, shown below |
| Scenarios (revenue, rates, FX; "not computable" paths) | worked |
| Permission and error behaviour (401, 403, 404, 409, 422) | observed, shown below |
| Scheduled alert evaluation (every 60 s), alert lifecycle, webhook delivery with retry | worked |
| Report HTML and Markdown with calculated and AI sections separated | worked |
| OpenAPI document and Swagger UI | served (24 paths, 32 operations, `/docs` HTTP 200) |
| pytest offline suite (run exactly as in the README and CI) | 43 passed |
| pytest live tests against the real sources | 3 passed |
| ruff | passed |
| UI with real data, screenshots with Playwright | taken, in docs/screenshots |
| AI interpretation | Verified end to end with a local Ollama model (qwen2.5:3b): status, generation, storage, separate report section. The Anthropic path is NOT verified (no API key); only mock-transport tests cover it. The explicit "disabled" state was verified on the compose stack |
| GitHub Actions workflow | Not run when this document was written (no remote). It ran later on GitHub: see "Update 2026-12-14" at the end |

## Problems found and fixed during verification

- The first real download of a filing returned HTTP 406: the client sent the JSON:API `Accept` header on the file request. The file request now sends `Accept: application/json`.
- The first test run failed with `value too long for type character varying(3)`: the alert-rule `operator` column was too short for `down` and `any`. The model and the migration were corrected before release.
- A missing filing file at the source was first reported as 404. It is now a 502 (source error), because the listing and the file disagree.
- The UI printed the text "null" when an optional element was absent. A helper now drops empty elements.
- My first webhook receiver container could not read its script (the host temp folder is not shared with the Docker VM). The platform recorded the delivery as `failed` and retried it at the next scheduled evaluation once the receiver ran. This is shown below as evidence of the retry path.

## Migrations

Run against a scratch PostgreSQL 16 container (`vir-testdb`, port 5434).

### Upgrade, downgrade to base, upgrade, check

Command: `alembic upgrade head; alembic downgrade base; alembic upgrade head; alembic current; alembic check`

```
NOTICE:  drop cascades to 13 other objects
DETAIL:  drop cascades to table alembic_version
drop cascades to table companies
drop cascades to table evaluation_runs
drop cascades to table macro_series
drop cascades to table users
drop cascades to table alert_rules
drop cascades to table filings
drop cascades to table ingestion_runs
drop cascades to table macro_obs
drop cascades to table ai_summaries
drop cascades to table alerts
drop cascades to table facts
drop cascades to table score_runs
            List of relations
 Schema |      Name       | Type  | Owner 
--------+-----------------+-------+-------
 public | alembic_version | table | test
(1 row)

0001 (head)
No new upgrade operations detected.
            List of relations
 Schema |      Name       | Type  | Owner 
--------+-----------------+-------+-------
 public | ai_summaries    | table | test
 public | alembic_version | table | test
 public | alert_rules     | table | test
 public | alerts          | table | test
 public | companies       | table | test
 public | evaluation_runs | table | test
 public | facts           | table | test
 public | filings         | table | test
 public | ingestion_runs  | table | test
 public | macro_obs       | table | test
 public | macro_series    | table | test
 public | score_runs      | table | test
 public | users           | table | test
(13 rows)
```


## Clean Docker start

### Compose from empty volumes

Command: `docker compose down -v; docker compose up -d --build --wait`

```
Volume verbatix-investment-risk_pgdata Removing 
 Network verbatix-investment-risk_default Removing 
 Volume verbatix-investment-risk_pgdata Removed 
 Network verbatix-investment-risk_default Removed 
 Container verbatix-investment-risk-api-1 Creating 
 Container verbatix-investment-risk-api-1 Created 
 Container verbatix-investment-risk-db-1 Starting 
 Container verbatix-investment-risk-db-1 Started 
 Container verbatix-investment-risk-db-1 Waiting 
 Container verbatix-investment-risk-db-1 Healthy 
 Container verbatix-investment-risk-api-1 Starting 
 Container verbatix-investment-risk-api-1 Started 
 Container verbatix-investment-risk-api-1 Waiting 
 Container verbatix-investment-risk-db-1 Waiting 
 Container verbatix-investment-risk-db-1 Healthy 
 Container verbatix-investment-risk-api-1 Healthy 
SERVICE   STATUS                    PORTS
api       Up 5 seconds (healthy)    0.0.0.0:8010->8000/tcp, [::]:8010->8000/tcp
db        Up 11 seconds (healthy)   5432/tcp
            List of relations
 Schema |      Name       | Type  | Owner 
--------+-----------------+-------+-------
 public | ai_summaries    | table | vir
 public | alembic_version | table | vir
 public | alert_rules     | table | vir
 public | alerts          | table | vir
 public | companies       | table | vir
 public | evaluation_runs | table | vir
 public | facts           | table | vir
 public | filings         | table | vir
 public | ingestion_runs  | table | vir
 public | macro_obs       | table | vir
 public | macro_series    | table | vir
 public | score_runs      | table | vir
 public | users           | table | vir
(13 rows)

{"status":"ok"}
```


## Real ingestion

Two issuers were ingested by LEI: TELEFONICA SA (549300EEJH4FEPDBBR25, ES) and Aktiebolaget Volvo (549300HGV012CNC8JD22, SE). Each ingestion downloads three annual xBRL-JSON files of 9 to 23 MB. Both took about 108 s on average (3 min 36 s for the pair).

### Ingestion calls (admin, analyst and viewer users were created first)

Command: `POST /api/ingest/company`

```
{"company_id":1,"lei":"549300EEJH4FEPDBBR25","name":"TELEFONICA SA","stored":["2025-12-31","2024-12-31","2023-12-31"],"skipped_existing":[],"run_id":1}
HTTP 201
{"company_id":2,"lei":"549300HGV012CNC8JD22","name":"Aktiebolaget Volvo","stored":["2025-12-31","2024-12-31","2023-12-31"],"skipped_existing":[],"run_id":2}
HTTP 201
```


### Macro ingestion

Command: `POST /api/ingest/macro {"preset": true}`

```
series ingested: 23 failed: [] observations: 1891
HTTP 200
```


### What is stored in PostgreSQL

Command: `psql`

```
name        | period_end | currency | accounting_standard | facts_in_file | facts_stored | conflicts |  sha256_prefix   |    retrieved_at     
--------------------+------------+----------+---------------------+---------------+--------------+-----------+------------------+---------------------
 Aktiebolaget Volvo | 2023-12-31 | SEK      | IFRS                |          1078 |           43 |         0 | a2f346b0a3e2e142 | 2026-12-13 22:00:11
 Aktiebolaget Volvo | 2024-12-31 | SEK      | IFRS                |          1078 |           43 |         0 | 0c94baf177aa73d6 | 2026-12-13 21:58:53
 Aktiebolaget Volvo | 2025-12-31 | SEK      | IFRS                |          1044 |           43 |         0 | 1187f2e785c7ebcc | 2026-12-13 21:58:29
 TELEFONICA SA      | 2023-12-31 | EUR      | IFRS                |           906 |           58 |         0 | 0c2ddc57e0e28068 | 2026-12-13 21:58:13
 TELEFONICA SA      | 2024-12-31 | EUR      | IFRS                |           927 |           58 |         0 | 7e47c675f2cc134e | 2026-12-13 21:57:50
 TELEFONICA SA      | 2025-12-31 | EUR      | IFRS                |           743 |           47 |         0 | 281048fc0e33087b | 2026-12-13 21:56:45
(6 rows)

                  fxo_id                   |        concept         | start_date |  end_date  |       value       | unit 
-------------------------------------------+------------------------+------------+------------+-------------------+------
 549300EEJH4FEPDBBR25-2024-12-31-ESEF-ES-0 | ifrs-full:Assets       |            | 2024-12-31 | 100502000000.0000 | EUR
 549300EEJH4FEPDBBR25-2024-12-31-ESEF-ES-0 | ifrs-full:FinanceCosts | 2024-01-01 | 2024-12-31 |   2998000000.0000 | EUR
 549300EEJH4FEPDBBR25-2024-12-31-ESEF-ES-0 | ifrs-full:Revenue      | 2024-01-01 | 2024-12-31 |  41315000000.0000 | EUR
(3 rows)

  source   |             series_key             | obs |   first    |    last    | latest_value |      retrieved      
-----------+------------------------------------+-----+------------+------------+--------------+---------------------
 ECB       | EXR/M.CNY.EUR.SP00.A               | 143 | 2015-01    | 2026-11    |   7.37585238 | 2026-12-13 22:00:37
 ECB       | EXR/M.GBP.EUR.SP00.A               | 143 | 2015-01    | 2026-11    |   0.83531714 | 2026-12-13 22:00:30
 ECB       | EXR/M.SEK.EUR.SP00.A               | 143 | 2015-01    | 2026-11    |  11.10174286 | 2026-12-13 22:00:33
 ECB       | EXR/M.USD.EUR.SP00.A               | 143 | 2015-01    | 2026-11    |   1.10635238 | 2026-12-13 22:00:24
 ECB       | FM/B.U2.EUR.4F.KR.MRR_FR.LEV       |  23 | 2015-12-09 | 2026-09-16 |   2.65000000 | 2026-12-13 22:00:39
 ECB       | FM/M.U2.EUR.RT.MM.EURIBOR3MD_.HSTA | 143 | 2015-01    | 2026-11    |   2.78747620 | 2026-12-13 22:00:49
 ECB       | ICP/M.U2.N.000000.4.ANR            | 132 | 2015-01    | 2025-12    |   1.90000000 | 2026-12-13 22:00:55
 WORLDBANK | CN/FP.CPI.TOTL.ZG                  |  39 | 1987       | 2025       |   0.05956469 | 2026-12-13 22:00:56
 WORLDBANK | CN/NY.GDP.MKTP.KD.ZG               |  65 | 1961       | 2025       |   4.95994886 | 2026-12-13 22:00:56
 WORLDBANK | ES/FP.CPI.TOTL.ZG                  |  66 | 1960       | 2025       |   2.67326741 | 2026-12-13 22:00:55
 WORLDBANK | ES/NY.GDP.MKTP.KD.ZG               |  65 | 1961       | 2025       |   2.82495401 | 2026-12-13 22:00:56
 WORLDBANK | FR/FP.CPI.TOTL.ZG                  |  66 | 1960       | 2025       |   0.94382476 | 2026-12-13 22:00:56
 WORLDBANK | FR/NY.GDP.MKTP.KD.ZG               |  65 | 1961       | 2025       |   0.84094996 | 2026-12-13 22:00:56
 WORLDBANK | GB/FP.CPI.TOTL.ZG                  |  66 | 1960       | 2025       |   3.88306882 | 2026-12-13 22:00:56
 WORLDBANK | GB/NY.GDP.MKTP.KD.ZG               |  65 | 1961       | 2025       |   1.38844208 | 2026-12-13 22:00:56
 WORLDBANK | IN/FP.CPI.TOTL.ZG                  |  66 | 1960       | 2025       |   2.39884954 | 2026-12-13 22:00:56
 WORLDBANK | IN/NY.GDP.MKTP.KD.ZG               |  65 | 1961       | 2025       |   7.56666179 | 2026-12-13 22:00:56
 WORLDBANK | NG/FP.CPI.TOTL.ZG                  |  66 | 1960       | 2025       |  23.01012358 | 2026-12-13 22:00:57
 WORLDBANK | NG/NY.GDP.MKTP.KD.ZG               |  65 | 1961       | 2025       |   4.01336181 | 2026-12-13 22:00:57
 WORLDBANK | SE/FP.CPI.TOTL.ZG                  |  66 | 1960       | 2025       |   0.67901526 | 2026-12-13 22:00:56
 WORLDBANK | SE/NY.GDP.MKTP.KD.ZG               |  65 | 1961       | 2025       |   1.54316373 | 2026-12-13 22:00:56
 WORLDBANK | ZA/FP.CPI.TOTL.ZG                  |  66 | 1960       | 2025       |   3.20550474 | 2026-12-13 22:00:56
 WORLDBANK | ZA/NY.GDP.MKTP.KD.ZG               |  65 | 1961       | 2025       |   1.11462608 | 2026-12-13 22:00:56
(23 rows)

 id |  kind   |        target        | status | records 
----+---------+----------------------+--------+---------
  1 | filings | 549300EEJH4FEPDBBR25 | ok     |       3
  2 | filings | 549300HGV012CNC8JD22 | ok     |       3
  3 | macro   | preset               | ok     |    1891
(3 rows)
```

The facts shown are the figures printed in the Telefonica FY2024 report (EUR 100,502 million assets, 41,315 revenue, 2,998 finance costs). `facts_stored` is lower than `facts_in_file` on purpose: only the facts the parser uses are kept (filer's own facts, no extra dimensions, listed IFRS concepts, monetary units).


## Ratios checked against the filing

`tools/hand_check.py` reads the displayed numbers (text, scale, sign) from the filing's own human-readable iXBRL report (`report_url`) and recomputes the ratios with plain arithmetic that shares no code with the application. It then prints them next to the API values. The report is a different file from the xBRL-JSON that the application parsed.

### Telefonica FY2024 (EUR)

Command: `python tools/hand_check.py <report.xhtml> 2024-12-31 --api http://localhost:8010 --company-id 1`

```
concept                                           displayed scale sign                value
Assets                                              100,502     6           100,502,000,000
CurrentAssets                                        22,369     6            22,369,000,000
CurrentLiabilities                                   25,734     6            25,734,000,000
Equity                                               22,749     6            22,749,000,000
CashAndCashEquivalents                                8,062     6             8,062,000,000
Inventories                                             954     6               954,000,000
CurrentFinancialLiabilities                           5,590     6             5,590,000,000
NoncurrentFinancialLiabilities                       33,192     6            33,192,000,000
CurrentLeaseLiabilities                               2,226     6             2,226,000,000
NoncurrentLeaseLiabilities                            6,077     6             6,077,000,000
Revenue                                              41,315     6            41,315,000,000
ProfitLossFromOperatingActivities                     2,395     6             2,395,000,000
ProfitLoss                                              209     6               209,000,000
DepreciationAndAmortisationExpense                    8,799     6             8,799,000,000
FinanceCosts                                          2,998     6             2,998,000,000
InterestExpense                              (not tagged without dimensions in this report)
CostOfSales                                  (not tagged without dimensions in this report)
GrossProfit                                  (not tagged without dimensions in this report)

ratio                      hand (from report)          application     abs diff
current_ratio                        0.869239             0.869239     0.00e+00
equity_ratio                        22.635370            22.635370     0.00e+00
operating_margin                     5.796926             5.796926     0.00e+00
net_margin                           0.505870             0.505870     0.00e+00
roe                                  0.918722             0.918722     0.00e+00
gross_margin                              n/a                  n/a             
interest_coverage                    0.798866             0.798866     0.00e+00
net_debt_to_ebitda                   3.486064             3.486064     0.00e+00
```


### Volvo FY2024 (SEK)

Command: `python tools/hand_check.py <report.xhtml> 2024-12-31 --api http://localhost:8010 --company-id 2`

```
concept                                           displayed scale sign                value
Assets                                              714.564     6           714,564,000,000
CurrentAssets                                       358.309     6           358,309,000,000
CurrentLiabilities                                  261.298     6           261,298,000,000
Equity                                              197.361     6           197,361,000,000
CashAndCashEquivalents                               85.171     6            85,171,000,000
Inventories                                          78.359     6            78,359,000,000
CurrentFinancialLiabilities                  (not tagged without dimensions in this report)
NoncurrentFinancialLiabilities               (not tagged without dimensions in this report)
CurrentLeaseLiabilities                      (not tagged without dimensions in this report)
NoncurrentLeaseLiabilities                   (not tagged without dimensions in this report)
Revenue                                             526.816     6           526,816,000,000
ProfitLossFromOperatingActivities                    66.611     6            66,611,000,000
ProfitLoss                                           50.576     6            50,576,000,000
DepreciationAndAmortisationExpense           (not tagged without dimensions in this report)
FinanceCosts                                 (not tagged without dimensions in this report)
InterestExpense                                       1.592     6             1,592,000,000
CostOfSales                                         382.767     6           382,767,000,000
GrossProfit                                         144.049     6           144,049,000,000

ratio                      hand (from report)          application     abs diff
current_ratio                        1.371266             1.371266     0.00e+00
equity_ratio                        27.619779            27.619779     0.00e+00
operating_margin                    12.644073            12.644073     0.00e+00
net_margin                           9.600316             9.600316     0.00e+00
roe                                 25.626137            25.626137     0.00e+00
gross_margin                        27.343323            27.343323     0.00e+00
interest_coverage                   41.841080            41.841080     0.00e+00
```


### Volvo FY2025 (SEK)

Command: `python tools/hand_check.py <report.xhtml> 2025-12-31 --api http://localhost:8010 --company-id 2`

```
concept                                           displayed scale sign                value
Assets                                              648.590     6           648,590,000,000
CurrentAssets                                       305.570     6           305,570,000,000
CurrentLiabilities                                  250.874     6           250,874,000,000
Equity                                              178.477     6           178,477,000,000
CashAndCashEquivalents                               73.361     6            73,361,000,000
Inventories                                          65.963     6            65,963,000,000
CurrentFinancialLiabilities                  (not tagged without dimensions in this report)
NoncurrentFinancialLiabilities               (not tagged without dimensions in this report)
CurrentLeaseLiabilities                      (not tagged without dimensions in this report)
NoncurrentLeaseLiabilities                   (not tagged without dimensions in this report)
Revenue                                             479.183     6           479,183,000,000
ProfitLossFromOperatingActivities                    48.506     6            48,506,000,000
ProfitLoss                                           34.707     6            34,707,000,000
DepreciationAndAmortisationExpense           (not tagged without dimensions in this report)
FinanceCosts                                 (not tagged without dimensions in this report)
InterestExpense                                       1.819     6             1,819,000,000
CostOfSales                                         362.314     6           362,314,000,000
GrossProfit                                         116.869     6           116,869,000,000

ratio                      hand (from report)          application     abs diff
current_ratio                        1.218022             1.218022     0.00e+00
equity_ratio                        27.517692            27.517692     0.00e+00
operating_margin                    10.122646            10.122646     0.00e+00
net_margin                           7.242953             7.242953     0.00e+00
roe                                 19.446203            19.446203     0.00e+00
gross_margin                        24.389221            24.389221     0.00e+00
interest_coverage                   26.666300            26.666300     0.00e+00
```


Reading these results:

- Telefonica debt is current + non-current financial liabilities (5,590 + 33,192) plus lease liabilities (2,226 + 6,077) = 47,085 EUR million. Cash is 8,062. EBITDA is 2,395 + 8,799 = 11,194. Net debt to EBITDA is (47,085 - 8,062) / 11,194 = 3.486, as the application returns.
- Telefonica interest coverage uses FinanceCosts (2,998) because InterestExpense is not tagged. The ratio carries a note about it.
- Volvo tags neither borrowings nor depreciation with standard IFRS concepts without dimensions. Debt, net debt to EBITDA, EBITDA margin and debt to equity are therefore reported as missing, not guessed. The score confidence is 0.75.
- Only 2 companies and 3 filings were compared. This is a sample, not proof for every issuer.

## Score, history and missing data

### Telefonica, score and ratios per filing

Command: `GET /api/companies/1/history`

```
periods    ['2023-12-31', '2024-12-31', '2025-12-31']
score      [75.72, 78.39, 83.28]
rating     ['high', 'high', 'high']
confidence [1.0, 1.0, 1.0]
current_ratio        [0.887, 0.8692, 0.886]
net_debt_to_ebitda   [3.4115, 3.4861, 4.072]
interest_coverage    [0.8603, 0.7989, 0.539]
operating_margin     [6.3785, 5.7969, 3.7557]
roe                  [-2.1184, 0.9187, -23.3154]
altman_z             [0.7974, 0.7737, 0.6561]
```


### Volvo, score and ratios per filing

Command: `GET /api/companies/2/history`

```
periods    ['2023-12-31', '2024-12-31', '2025-12-31']
score      [20.26, 18.9, 28.5]
rating     ['low', 'low', 'moderate']
confidence [0.75, 0.75, 0.75]
current_ratio        [1.3272, 1.3713, 1.218]
net_debt_to_ebitda   [None, None, None]
interest_coverage    [57.2271, 41.8411, 26.6663]
operating_margin     [12.0818, 12.6441, 10.1226]
roe                  [27.6266, 25.6261, 19.4462]
altman_z             [1.5804, 1.4959, 1.4241]
```


### Volvo latest score: explanation and missing data

Command: `GET /api/companies/2/analysis`

```
2025-12-31 28.5 moderate confidence 0.75 medium
Score 28.5 (moderate) from 8 of 10 metrics covering 75/100 weight points.
Largest contributions: altman_z 11.78; current_ratio 6.44; operating_margin 3.47.
Not computed: net_debt_to_ebitda, debt_to_equity. Confidence is reduced accordingly.
missing: [('net_debt_to_ebitda', 'missing inputs: net_debt, ebitda'), ('debt_to_equity', 'missing inputs: debt')]
debt item: None
altman: 1.4241100861511868 grey
```


Altman Z' for Volvo is in the grey zone. Volvo consolidates a captive finance arm, which lifts liabilities. The methodology lists this limit.

## Scenarios

### Telefonica FY2025, revenue -10 percent and rates +200 bp on 50 percent of debt (analyst)

Command: `POST /api/companies/1/scenarios`

```
applied:
  revenue -10% with 0% of the change offset by costs: operating profit -3,512,000,000
  rates +200 bp on 50% of debt: interest expense +419,210,000
score 83.28 -> 95.95 delta 12.67
current_ratio        base 0.8860  stressed 0.7277
net_debt_to_ebitda   base 4.0720  stressed 7.5978
interest_coverage    base 0.5390  stressed -0.7651
operating_margin     base 3.7557  stressed -6.9381
equity_ratio         base 19.3529  stressed 15.7537
```


### Volvo, effects that cannot be computed (analyst)

Command: `POST /api/companies/2/scenarios`

```
applied: []
not computable:
  rate shock: debt is not reported, so the interest effect is not computable
  fx shock: no foreign-currency exposure declared; an FX move without exposure changes no ratio
score 28.5 -> 28.5
```


## Permissions, errors and validation

### curl results

```
--- 401 no token
{"detail":"Not authenticated"} HTTP 401
--- 401 bad token
{"detail":"Not authenticated"} HTTP 401
--- 401 wrong password
{"detail":"Invalid credentials"} HTTP 401
--- 403 viewer ingests
{"detail":"Requires role: analyst or admin"}
HTTP 403
--- 403 analyst creates user
{"detail":"Requires role: admin"}
HTTP 403
--- 403 analyst sets webhook
{"detail":"Only an admin may set a webhook URL on a rule"}
HTTP 403
--- 403 viewer runs evaluation
{"detail":"Requires role: analyst or admin"}
HTTP 403
--- 404 unknown company
{"detail":"Company 999 not found"}
HTTP 404
--- 404 unknown LEI at source
{"detail":"Not found at the filings source: /api/entities/5493000000000000000X"}
HTTP 404
--- 409 duplicate user
{"detail":"Email already registered"}
HTTP 409
--- 422 bad LEI
{"detail":[{"type":"string_pattern_mismatch","loc":["body","lei"],"msg":"String should match pattern '^[A-Za-z0-9]{20}$'","input":"short","ctx":{"pattern":"^[A-Za-z0-9]{20}$"}}]}
HTTP 422
--- 422 bad scenario
{"detail":[{"type":"greater_than_equal","loc":["body","revenue_change_pct"],"msg":"Input should be greater than or equal to -100","input":-500,"ctx":{"ge":-100.0}}]}
HTTP 422
--- 422 bad rule metric
{"detail":[{"type":"value_error","loc":["body","metric"],"msg":"Value error, unknown metric; use one of score, confidence, current_ratio, quick_ratio, cash_ratio, debt_to_equity, equity_ratio, liabilities_to_assets, net_debt_to_ebitda, interest_coverage, gross_margin, operating_margin, ebitda_margin, net_margin, roe, roa, asset_turnover, inventory_turnover, receivable_days, payable_days, cfo_to_debt, altman_z","input":"nonsense","ctx":{"error":{}}}]}
HTTP 422
--- 422 short password
{"detail":[{"type":"string_too_short","loc":["body","password"],"msg":"String should have at least 12 characters","input":"short","ctx":{"min_length":12}}]}
HTTP 422
```


## Monitoring: scheduled evaluation, alerts, webhook

The compose stack ran with `EVALUATION_INTERVAL_SECONDS=60`. No manual call triggered the evaluations below. Two rules were created by the admin at 22:02:46 UTC. The first scheduled tick after that (22:03:16) opened four alerts.

### Rules

```
{"id":1,"name":"Score above 25 (webhook)","company_id":null,"metric":"score","kind":"threshold","operator":"gt","threshold":25.0,"change_mode":null,"severity":"high","webhook_url":"http://vir-hook:9000/hook","active":true,"created_at":"2026-12-13T22:02:46.995648Z"}
HTTP 201
{"id":2,"name":"Interest coverage falls 20 percent vs previous filing","company_id":null,"metric":"interest_coverage","kind":"change","operator":"down","threshold":20.0,"change_mode":"percent","severity":"medium","webhook_url":"http://vir-hook:9000/hook","active":true,"created_at":"2026-12-13T22:02:47.012643Z"}
HTTP 201
22:02:46
```


### First scheduled evaluation after the rules existed. The webhook receiver was not reachable yet, so delivery failed

```
7 scheduled 2026-12-13T22:03:16 companies 2 alerts_opened 4 webhooks_delivered 0 errors 0
6 scheduled 2026-12-13T22:02:16 companies 2 alerts_opened 0 webhooks_delivered 0 errors 0
5 scheduled 2026-12-13T22:01:16 companies 2 alerts_opened 0 webhooks_delivered 0 errors 0
4 scheduled 2026-12-13T22:00:16 companies 2 alerts_opened 0 webhooks_delivered 0 errors 0
--- alerts
4 open medium failed 1 | Aktiebolaget Volvo, period 2025-12-31: interest_coverage moved 41.84 -> 26.67 (-36.27%) against a down limit of 20%
3 open high failed 1 | Aktiebolaget Volvo, period 2025-12-31: score = 28.5 is gt 25
2 open medium failed 1 | TELEFONICA SA, period 2025-12-31: interest_coverage moved 0.7989 -> 0.539 (-32.53%) against a down limit of 20%
1 open high failed 1 | TELEFONICA SA, period 2025-12-31: score = 83.28 is gt 25
--- webhook receiver log
python: can't open file '/s/hook.py': [Errno 2] No such file or directory
--- api log lines
{"ts": "2026-12-13T21:58:16.770530+00:00", "level": "INFO", "logger": "app.alerts", "msg": "evaluation finished", "trigger": "scheduled", "companies": 1, "alerts": 0, "delivered": 0, "errors": 0}
{"ts": "2026-12-13T21:59:16.786622+00:00", "level": "INFO", "logger": "app.alerts", "msg": "evaluation finished", "trigger": "scheduled", "companies": 1, "alerts": 0, "delivered": 0, "errors": 0}
{"ts": "2026-12-13T22:00:16.830270+00:00", "level": "INFO", "logger": "app.alerts", "msg": "evaluation finished", "trigger": "scheduled", "companies": 2, "alerts": 0, "delivered": 0, "errors": 0}
{"ts": "2026-12-13T22:01:16.868578+00:00", "level": "INFO", "logger": "app.alerts", "msg": "evaluation finished", "trigger": "scheduled", "companies": 2, "alerts": 0, "delivered": 0, "errors": 0}
{"ts": "2026-12-13T22:02:16.905313+00:00", "level": "INFO", "logger": "app.alerts", "msg": "evaluation finished", "trigger": "scheduled", "companies": 2, "alerts": 0, "delivered": 0, "errors": 0}
{"ts": "2026-12-13T22:03:17.586433+00:00", "level": "INFO", "logger": "app.alerts", "msg": "evaluation finished", "trigger": "scheduled", "companies": 2, "alerts": 4, "delivered": 0, "errors": 0}
```


### Receiver started, next scheduled tick (22:04:17) delivered the four alerts

```
9 scheduled 2026-12-13T22:05:17 companies 2 alerts_opened 0 webhooks_delivered 0 errors 0
8 scheduled 2026-12-13T22:04:17 companies 2 alerts_opened 0 webhooks_delivered 4 errors 0
7 scheduled 2026-12-13T22:03:16 companies 2 alerts_opened 4 webhooks_delivered 0 errors 0
--- alerts
4 open medium delivery delivered attempts 2 | Aktiebolaget Volvo, period 2025-12-31: interest_coverage moved 41.84 -> 26.67 (-36.27%) against a down limit of 20%
3 open high delivery delivered attempts 2 | Aktiebolaget Volvo, period 2025-12-31: score = 28.5 is gt 25
2 open medium delivery delivered attempts 2 | TELEFONICA SA, period 2025-12-31: interest_coverage moved 0.7989 -> 0.539 (-32.53%) against a down limit of 20%
1 open high delivery delivered attempts 2 | TELEFONICA SA, period 2025-12-31: score = 83.28 is gt 25
--- webhook receiver log (payloads received)
RECEIVED /hook {"event":"alert.opened","alert_id":1,"severity":"high","rule":"Score above 25 (webhook)","company":{"id":1,"lei":"549300EEJH4FEPDBBR25","name":"TELEFONICA SA"},"metric":"score","value":83.28,"previous_value":78.39,"message":"TELEFONICA SA, period 2025-12-31: score = 83.28 is gt 25","created_at":"2026-12-13T22:03:16.911297+00:00"}
RECEIVED /hook {"event":"alert.opened","alert_id":2,"severity":"medium","rule":"Interest coverage falls 20 percent vs previous filing","company":{"id":1,"lei":"549300EEJH4FEPDBBR25","name":"TELEFONICA SA"},"metric":"interest_coverage","value":0.539027,"previous_value":0.798866,"message":"TELEFONICA SA, period 2025-12-31: interest_coverage moved 0.7989 -> 0.539 (-32.53%) against a down limit of 20%","created_at":"2026-12-13T22:03:16.911297+00:00"}
RECEIVED /hook {"event":"alert.opened","alert_id":3,"severity":"high","rule":"Score above 25 (webhook)","company":{"id":2,"lei":"549300HGV012CNC8JD22","name":"Aktiebolaget Volvo"},"metric":"score","value":28.5,"previous_value":18.9,"message":"Aktiebolaget Volvo, period 2025-12-31: score = 28.5 is gt 25","created_at":"2026-12-13T22:03:16.940124+00:00"}
RECEIVED /hook {"event":"alert.opened","alert_id":4,"severity":"medium","rule":"Interest coverage falls 20 percent vs previous filing","company":{"id":2,"lei":"549300HGV012CNC8JD22","name":"Aktiebolaget Volvo"},"metric":"interest_coverage","value":26.6663,"previous_value":41.84108,"message":"Aktiebolaget Volvo, period 2025-12-31: interest_coverage moved 41.84 -> 26.67 (-36.27%) against a down limit of 20%","created_at":"2026-12-13T22:03:16.940124+00:00"}
--- api log
{"ts": "2026-12-13T22:03:17.155013+00:00", "level": "WARNING", "logger": "app.alerts", "msg": "alert delivery failed", "alert_id": 1, "url": "http://vir-hook:9000/hook", "error": "ConnectError: [Errno -2] Name or service not known"}
{"ts": "2026-12-13T22:03:17.360355+00:00", "level": "WARNING", "logger": "app.alerts", "msg": "alert delivery failed", "alert_id": 2, "url": "http://vir-hook:9000/hook", "error": "ConnectError: [Errno -2] Name or service not known"}
{"ts": "2026-12-13T22:03:17.469102+00:00", "level": "WARNING", "logger": "app.alerts", "msg": "alert delivery failed", "alert_id": 3, "url": "http://vir-hook:9000/hook", "error": "ConnectError: [Errno -2] Name or service not known"}
{"ts": "2026-12-13T22:03:17.578746+00:00", "level": "WARNING", "logger": "app.alerts", "msg": "alert delivery failed", "alert_id": 4, "url": "http://vir-hook:9000/hook", "error": "ConnectError: [Errno -2] Name or service not known"}
{"ts": "2026-12-13T22:04:17.623382+00:00", "level": "INFO", "logger": "app.alerts", "msg": "alert delivered", "alert_id": 1, "url": "http://vir-hook:9000/hook", "status": 200}
{"ts": "2026-12-13T22:04:17.625703+00:00", "level": "INFO", "logger": "app.alerts", "msg": "alert delivered", "alert_id": 2, "url": "http://vir-hook:9000/hook", "status": 200}
{"ts": "2026-12-13T22:04:17.627106+00:00", "level": "INFO", "logger": "app.alerts", "msg": "alert delivered", "alert_id": 3, "url": "http://vir-hook:9000/hook", "status": 200}
{"ts": "2026-12-13T22:04:17.628495+00:00", "level": "INFO", "logger": "app.alerts", "msg": "alert delivered", "alert_id": 4, "url": "http://vir-hook:9000/hook", "status": 200}
```


The payload shows the alert id, severity, rule, company (LEI and name), metric, value, previous value (the previous filing), message and creation time. The API logs are JSON lines. The delivery limit is 3 attempts per alert.

### Alert lifecycle

Command: `PATCH /api/alerts/1`

```
ack -> acknowledged 2026-12-13T22:05:44
HTTP 200
{"detail":"Cannot move an alert from acknowledged to acknowledged"}
HTTP 409
close -> closed 2026-12-13T22:05:44
{"detail":"Cannot move an alert from closed to acknowledged"}
HTTP 409
{"id":10,"trigger":"manual","started_at":"2026-12-13T22:05:44.738134Z","finished_at":"2026-12-13T22:05:44.751194Z","companies_evaluated":2,"alerts_opened":0,"webhooks_delivered":0,"errors":0}
```


The same-period guard also held: a manual evaluation after the alert was closed opened 0 new alerts.

## Reports

### Report structure

Command: `GET /api/companies/1/report?format=html|markdown`

```
15922 /tmp/vir_report.html
<h1>Investment risk report: TELEFONICA SA
<h2>1. Risk score
<h2>2. Ratios
<h2>3. Evidence: source figures
<h2>4. Score history (one value per filing)
<h2>5. Macro context (not part of the score)
<h2>6. Latest stress scenario
<h2>7. Open alerts
<h2>8. Limitations
<h2>9. AI interpretation (not a calculation)
class='calc'
class='ai'
---- markdown
# Investment risk report: TELEFONICA SA

LEI 549300EEJH4FEPDBBR25 | country ES | sector type non_financial | period end 2025-12-31 | currency EUR | generated 2026-12-13 22:05 UTC | methodology 1.0

> **[Calculated]** Deterministic figures below.

## 1. Risk score

Score: 83.28 / 100 (0 = lowest risk) | rating: high | confidence: 1.0 (high)

- Score 83.28 (high) from 10 of 10 metrics covering 100/100 weight points.
- Largest contributions: interest_coverage 20.0; net_debt_to_ebitda 11.52; current_ratio 10.53.
## 3. Evidence: source figures

Source filing 549300EEJH4FEPDBBR25-2025-12-31-ESEF-ES-0 (ESEF, xBRL-JSON) downloaded from https://filings.xbrl.org/549300EEJH4FEPDBBR25/2025-12-31/ESEF/ES/0/549300EEJH4FEPDBBR25-2025-12-31-1-es.json on 2026-12-13 21:56 UTC; SHA-256 of the file: 281048fc0e33087b2176ae6e6c7af6f2a42c1d32d40203633bf64d9b8a5266b7. Human-readable report: https://filings.xbrl.org/549300EEJH4FEPDBBR25/2025-12-31/ESEF/ES/0

| Input | Value (EUR) | IFRS concept(s) | Derivation | Period | Source filing | Retrieved |
|---|---|---|---|---|---|---|
| total_assets | 92,017,000,000 | Assets |  | 2025-12-31 | 549300EEJH4FEPDBBR25-2025-12-31-ESEF-ES-0 | 2026-12-13 |
```


The calculated block and the AI block are separate sections with their own labels in both formats. Every input row names the concept, period, source filing id, retrieval date. The header gives the file URL and its SHA-256. The AI section reads "No AI interpretation stored for this filing." because no provider is configured.

## AI interpretation

### Disabled state (compose stack, no provider configured)

```
{"enabled":false,"reason":"No provider configured (set ANTHROPIC_API_KEY and ANTHROPIC_MODEL, or OLLAMA_URL and OLLAMA_MODEL)","label":"AI interpretation (not a calculation)"}
HTTP 200
{"detail":"AI interpretation is disabled or unavailable: No provider configured (set ANTHROPIC_API_KEY and ANTHROPIC_MODEL, or OLLAMA_URL and OLLAMA_MODEL)"}
HTTP 503
```

### Enabled state with a real local model

Ollama and three models (qwen2.5:3b, llama3.2:1b, qwen2.5:1.5b) were already installed on the machine. I did not install them. I started a temporary `ollama serve` on port 11999 and a local API process on port 8020 against the scratch database, ingested one real Telefonica filing, and stopped both processes afterwards. The command was `GET /api/ai/status`, then `POST /api/companies/1/ai-summary`, then `GET /api/companies/1/report?format=markdown`.

```
{"enabled":true,"provider":"ollama","model":"qwen2.5:3b","label":"AI interpretation (not a calculation)"}
AI interpretation (not a calculation) | ollama qwen2.5:3b
For TELEFONICA SA as of the period end 2025-12-31, the financial ratios indicate a high-risk score (83.28 out of 100) attributed to components such as high debt-to-equity ratios, low cash ratio, and negative profitability metrics. The liquidity ratios (current, quick, and cash ratios) are notably low, suggesting the company may struggle with immediate cash flow. The ratio of net debt to EBITDA is also quite high, indicating that the company is heavily reliant on its earnings to service its debt. The profitability metrics, including gross margin, operating margin, and net margin, are all negative, which is concerning as it implies the company is incurring losses. The asset turnover and inventory turnover are also missing, making a complete assessment of the company's efficiency and liquidity difficult. These figures suggest a substantial risk for creditors and highlight areas needing significant improvement in management.
(generation time: 4.9 s)
```

The report then shows this text under the heading "9. AI interpretation (not a calculation)", after all calculated sections, followed by the provider, model and timestamp. The text is stored and shown only in that section. It also shows why the separation matters. This small model made errors that the calculated sections contradict: it says that gross margin and operating margin are negative, but gross margin is not computed (the filing does not tag it) and the operating margin is +3.76 percent. Only the net margin is negative. The platform does not check or correct this text. It is labelled "not a calculation" for that reason.

The Anthropic provider path is not verified against the live API (no key). The tests use a mock HTTP transport. They check the request shape, that the prompt contains only calculated values, storage, and that the text appears only in the AI-labelled section of the report. They do not test model quality.

## OpenAPI

```
title: Verbatix Investment Risk Intelligence | version: 0.1.0 | openapi: 3.1.0 | paths: 24 | operations: 32
['/api/ai/status', '/api/alert-rules', '/api/alert-rules/{rule_id}', '/api/alerts', '/api/alerts/metrics', '/api/alerts/{alert_id}', '/api/auth/login', '/api/auth/me', '/api/companies', '/api/companies/{company_id}', '/api/companies/{company_id}/ai-summary', '/api/companies/{company_id}/analysis', '/api/companies/{company_id}/filings', '/api/companies/{company_id}/history', '/api/companies/{company_id}/report', '/api/companies/{company_id}/scenarios', '/api/evaluations', '/api/ingest/company', '/api/ingest/macro', '/api/ingestions', '/api/macro/series', '/api/macro/series/{series_id}/observations', '/api/users', '/health']
/docs HTTP 200
/openapi.json HTTP 200
```

## Tests and lint

### pytest (offline, real recorded responses)

Command: `pytest -v`

```
tests/test_alerts.py::test_rule_validation PASSED
tests/test_alerts.py::test_threshold_alert_is_opened_once_and_has_lifecycle PASSED
tests/test_alerts.py::test_no_alert_when_condition_is_false PASSED
tests/test_alerts.py::test_change_rule_compares_with_previous_filing PASSED
tests/test_alerts.py::test_company_scoped_rule_and_inactive_rule PASSED
tests/test_alerts.py::test_unmonitored_company_is_skipped PASSED
tests/test_alerts.py::test_webhook_delivery_payload_and_retry PASSED
tests/test_alerts.py::test_failed_webhook_is_retried_up_to_three_times PASSED
tests/test_alerts.py::test_scheduler_loop_runs_evaluations_on_its_own PASSED
tests/test_alerts.py::test_check_rule_unit PASSED
tests/test_analytics.py::test_real_telefonica_fy2024_ratios_match_hand_calculation PASSED
tests/test_analytics.py::test_real_volvo_has_no_debt_so_leverage_is_missing_and_confidence_drops PASSED
tests/test_analytics.py::test_edge_cases_zero_and_negative_denominators PASSED
tests/test_analytics.py::test_negative_ebitda_with_net_debt_is_worst_case PASSED
tests/test_analytics.py::test_altman_skipped_for_financials_and_computed_otherwise PASSED
tests/test_analytics.py::test_subscore_is_linear_and_clamped_in_both_directions PASSED
tests/test_analytics.py::test_too_little_data_gives_no_score PASSED
tests/test_analytics.py::test_scenario_revenue_shock_math PASSED
tests/test_analytics.py::test_scenario_rate_shock_and_missing_debt PASSED
tests/test_analytics.py::test_scenario_fx_needs_declared_exposure_and_moves_debt PASSED
tests/test_analytics.py::test_scenario_api_persists_and_validates PASSED
tests/test_auth.py::test_health PASSED
tests/test_auth.py::test_login_and_me PASSED
tests/test_auth.py::test_wrong_password_and_unknown_user_are_401 PASSED
tests/test_auth.py::test_no_or_bad_token_is_401 PASSED
tests/test_auth.py::test_roles_and_user_management PASSED
tests/test_auth.py::test_viewer_is_read_only PASSED
tests/test_ingest_api.py::test_ingest_company_stores_filings_facts_and_baseline PASSED
tests/test_ingest_api.py::test_ingest_errors PASSED
tests/test_ingest_api.py::test_company_patch_changes_altman_applicability PASSED
tests/test_ingest_api.py::test_history_and_404s PASSED
tests/test_ingest_api.py::test_macro_ingest_and_observations PASSED
tests/test_ingest_api.py::test_macro_errors_and_preset_partial_failure PASSED
tests/test_reports_ai.py::test_report_html_separates_calculated_from_ai_and_cites_sources PASSED
tests/test_reports_ai.py::test_report_escapes_html_in_company_data PASSED
tests/test_reports_ai.py::test_ai_disabled_is_explicit PASSED
tests/test_reports_ai.py::test_ai_summary_uses_only_calculated_values_and_is_labelled PASSED
tests/test_reports_ai.py::test_ai_provider_failure_is_503 PASSED
tests/test_xbrl.py::test_period_conversion_instant_and_duration PASSED
tests/test_xbrl.py::test_real_telefonica_fy2024_values_and_dates PASSED
tests/test_xbrl.py::test_volvo_retained_earnings_comes_from_equity_component PASSED
tests/test_xbrl.py::test_other_entity_and_dimensioned_facts_are_ignored PASSED
tests/test_xbrl.py::test_conflicting_duplicates_are_dropped_not_guessed PASSED
================= 43 passed, 3 deselected, 1 warning in 11.38s =================
```


### pytest -m live (real network calls)

Command: `pytest -m live -v`

```
tests/test_live.py::test_live_filings_entity_and_listing PASSED
tests/test_live.py::test_live_ecb_and_worldbank PASSED
tests/test_live.py::test_live_single_filing_parses PASSED
================= 3 passed, 43 deselected, 1 warning in 41.20s =================
```


### ruff

Command: `ruff check .`

```
All checks passed!
ruff 0.17.7
```


The offline fixtures are real responses recorded by `tools/record_fixtures.py` (ECB CSV, World Bank JSON, filings.xbrl.org entity and filing lists, and xBRL-JSON files trimmed to the used facts). Original sizes and SHA-256 hashes are in `tests/fixtures/MANIFEST.json`. The offline suite runs against PostgreSQL 16 with the schema built by the Alembic migration. It covers parsing (including date conversion and conflicting duplicates), ratio math, scoring edge cases, scenarios, ingestion, roles, validation, alert rules and lifecycle, webhook delivery and retries, the scheduler loop, reports and HTML escaping, and AI on/off.

## UI

### Playwright run (Chromium) against the compose stack, analyst login

Command: `python tools/ui_screenshots.py`

```
console/page errors: ['Failed to load resource: the server responded with a status of 404 (Not Found)']
 
256 .
128 ..
45732 01-companies.png
434043 02-company-score-history.png
95506 03-scenario.png
20959 04-ai-disabled-panel.png
237592 05-macro.png
170412 06-alerts.png
```


The page logged one failed request, identified by the response listener of the script: `HTTP 404 GET http://localhost:8010/api/companies/1/ai-summary`. The API returns 404 when no summary is stored, and the UI shows "No AI interpretation stored." for it. No JavaScript error was raised.

- docs/screenshots/01-companies.png: company list with latest score.
- docs/screenshots/02-company-score-history.png: score card, history charts, ratio table, scenario form, AI panel (disabled), alerts.
- docs/screenshots/03-scenario.png: scenario result with base and stressed score.
- docs/screenshots/04-ai-disabled-panel.png: the AI panel, visibly separate from calculated sections.
- docs/screenshots/05-macro.png: ECB series chart and series table.
- docs/screenshots/06-alerts.png: alerts, rules, evaluation log.

The screenshots show that the flows ran (sign-in, navigation, scenario, charts, alerts). They are not an automated assertion suite for the UI.

## What was not verified

- GitHub Actions: no remote existed when this document was written, so `.github/workflows/ci.yml` had not been executed. It mirrors the local commands (ruff, pytest against a PostgreSQL 16 service). It ran later on GitHub: see "Update 2026-12-14" at the end.
- The Anthropic provider path against the live API (see above).
- Webhook delivery to an external HTTPS endpoint. The receiver was a container on the compose network.
- Language versions: for one filing pair (Volvo FY2023, en and sv) the facts at the period end were identical; one prior-period cash comparative differed between the two files. Other issuers were not compared.
- Other issuers: only Telefonica and Volvo were ingested and hand-checked. Issuers with other taxonomies (non-IFRS ESEF extensions) will have more missing data.
- The Altman Z' coefficients and zones were confirmed in secondary sources only.
- The data licence of filings.xbrl.org: the site states none. See docs/METHODOLOGY.md.
- Several API workers: the scheduler is an in-process asyncio task, so run one process.

## Update 2026-12-14: GitHub Actions

The sections above were written before the repository existed on GitHub, so the workflow in `.github/workflows/ci.yml` had not run. The repository has been public since 2026-12-13. The workflow runs on every push. Result read from the GitHub Actions run list on 2026-12-14: 2 of 2 runs finished with `success`.

| Workflow | Event | Result | Started | Commit | Run id |
|---|---|---|---|---|---|
| CI | push | success | 2026-12-13 22:16:10 UTC | 19abb17 | 49171318449 |
| CI | push | success | 2026-12-13 22:16:10 UTC | 19abb17 | 49171318293 |

This update records only the workflow outcome. It does not repeat the local checks above, and it does not change them.


## MCP server and platform packaging (2026-12-14)

Run on macOS (arm64), Python 3.12.13, mcp 2.3.0, Docker engine 29.10.2 (colima). Output is as printed. The admin e-mail and password come from `.env` and are not shown. Because stderr and stdout were merged, the HTTP log lines of the child process come first.

### Real stdio check against the live stack

The stack used its own project name and host port, with a fresh database volume:

```
COMPOSE_PROJECT_NAME=vir-mcp-check API_PORT=18003 docker compose up -d --build --wait
curl -s localhost:18003/health
{"status":"ok"}
```

The check script starts the console script `verbatix-risk-mcp` as a child process over stdio, with the SDK client (initialize, list_tools, tool calls). It calls the real filings.xbrl.org source for Telefonica (one filing, about one minute):

```
VERBATIX_API_URL=http://localhost:18003 VERBATIX_API_EMAIL=... VERBATIX_API_PASSWORD=... python tools/mcp_stdio_check.py
HTTP Request: POST http://localhost:18003/api/auth/login "HTTP/1.1 200 OK"
HTTP Request: GET http://localhost:18003/api/ai/status "HTTP/1.1 200 OK"
HTTP Request: GET http://localhost:18003/api/macro/series "HTTP/1.1 200 OK"
HTTP Request: POST http://localhost:18003/api/ingest/company "HTTP/1.1 201 Created"
HTTP Request: GET http://localhost:18003/api/companies "HTTP/1.1 200 OK"
HTTP Request: GET http://localhost:18003/api/companies/1/analysis "HTTP/1.1 200 OK"
HTTP Request: POST http://localhost:18003/api/companies/1/scenarios "HTTP/1.1 201 Created"
HTTP Request: GET http://localhost:18003/api/companies/1/report?format=markdown "HTTP/1.1 200 OK"
HTTP Request: GET http://localhost:18003/api/companies/1/history "HTTP/1.1 200 OK"
HTTP Request: GET http://localhost:18003/api/alerts "HTTP/1.1 200 OK"
HTTP Request: GET http://localhost:18003/api/alert-rules "HTTP/1.1 200 OK"
HTTP Request: GET http://localhost:18003/api/companies/999999/analysis "HTTP/1.1 404 Not Found"
Tool 'get_company_analysis' failed: 'Error executing tool get_company_analysis: Not found (404): Company 999999 not found'
initialize: ok, server = verbatix-risk
list_tools: 10 -> ai_status, get_company_analysis, get_company_history, get_report, ingest_company, list_alert_rules, list_alerts, list_companies, macro_series, run_scenario
ai_status: ok, label='configuration' 
  ai_status.status = {'enabled': False, 'reason': 'No provider configured (set ANTHROPIC_API_KEY and ANTHROPIC_MODEL, or OLLAMA_URL and OLLAMA_MODEL)', 'label': 'AI interpretation (not a calculation)'}
macro_series: ok, label='source data (ECB, World Bank), stored with provenance' 
  macro series stored: 0
ingest_company: calling the real filings.xbrl.org source for 549300EEJH4FEPDBBR25 (slow)
ingest_company: ok, label='ingestion result (source data stored with provenance)' 
list_companies: ok, label='stored data' 
  companies: [(1, 'TELEFONICA SA')]
get_company_analysis: ok, label='calculated' 
  score 83.28 rating high confidence 1.0 period 2025-12-31
run_scenario: ok, label='calculated' 
  base 83.28 stressed 97.71 delta 14.43
get_report: ok, label='report: calculated sections, plus an AI section only where it says so' 
  report chars: 9717 | first line: # Investment risk report: TELEFONICA SA
get_company_history: ok, label='calculated' 
list_alerts: ok, label='calculated' 
list_alert_rules: ok, label='configuration' 
not-found case: is_error = True | Error executing tool get_company_analysis: Not found (404): Company 999999 not found
```

Then `docker compose down -v` for project `vir-mcp-check` only. No container of that project remained. Other projects were not touched.

### Test suite

```
pytest -q   ->  52 passed, 3 deselected (the 3 live tests)
ruff check . -> All checks passed!
```

The 43 earlier tests still pass. 9 new tests in `tests/test_mcp.py` use an in-memory MCP client, the MCP server, the real FastAPI app (ASGI) and the real PostgreSQL 16 test database. They cover all ten tools, the exact tool list (no approval, delete, user or webhook tool), authentication failure (bad token, no credentials, wrong password), login with e-mail and refresh after a 401, permission failure (403 for a viewer), not found (404), an unreachable API and the absence of the token in tool output.

### Architecture check of the image (what was and was not run)

- Dependencies resolve to binary wheels only for both targets: `uv pip compile pyproject.toml --python-version 3.12 --python-platform x86_64-unknown-linux-gnu --only-binary :all:` and the same with `aarch64-unknown-linux-gnu`. Both exit 0. No dependency needs a compiler on either architecture. The base image `python:3.12-slim` and `postgres:16` are multi-arch. The Dockerfile has no architecture-specific line.
- The image built locally for arm64 only (`docker build`, the package `verbatix_risk_mcp` imports inside it). The amd64 build and the `publish-image.yml` workflow were NOT run here: they run on GitHub when a `v*` tag is pushed.
- The CI job `portability` (Ubuntu, Windows, macOS) was NOT run here. Its commands were run on macOS only: `pip install -e ".[dev]"`, `ruff check .`, `python tools/smoke_portability.py` (prints `openapi ok: 0.2.0 24 paths` and the ten tool names).
- Nothing was tested on Windows.

## Image check on an x86_64 host (2026-12-14)

Host: Ubuntu 26.04 LTS, x86_64, 4 cores, Docker 29.10 with Compose 5.8, separate from the development Mac (arm64). The check pulled the published image `ghcr.io/obywans/verbatix-investment-risk:0.2.1` without building anything, started it with `docker-compose.image.yml` and a fresh database, then removed only its own containers and volume. Secrets were random values created for the run. The script printed one line per check:

```
== pull + up (risk 0.2.1)
== arch: amd64/linux size=308987354
== host arch: x86_64
== health: {"status":"ok"}
== openapi: 0.2.1 24 paths
== login /api/auth/login: 200
== login wrong password: 401
== no token on protected route: 401
== with token: 200
== mcp command in image: /usr/local/bin/verbatix-risk-mcp Traceback (most recent call last):   File "<string>", line 1, in <module> ModuleNotFoundError: No module named 'mcp'
== api log lines with error/traceback:
```

Reading of the output: the API started on x86_64, ran its migration and answered; the version is the published one; a wrong password gives 401; a protected route gives 401 without a token and 200 with one. The lines with "error" in the log are INFO messages of the `uvicorn.error` logger.

Finding: the image contains the command `verbatix-risk-mcp`, but `import mcp` fails inside the image. The MCP SDK was not installed in the image. This is fixed in 0.2.2 (see CHANGELOG).

### After the fix (published image 0.2.2)

The same script, run on the same host against the published image `0.2.2`:

```
== pull + up (risk 0.2.2)
== arch: amd64/linux size=345965556
== host arch: x86_64
== health: {"status":"ok"}
== openapi: 0.2.2 24 paths
== login /api/auth/login: 200
== login wrong password: 401
== no token on protected route: 401
== with token: 200
== mcp command in image: /usr/local/bin/verbatix-risk-mcp mcp sdk ok
== api log lines with error/traceback:
```

The MCP SDK now imports inside the image.

## Native run on Windows (2026-12-14)

Machine: a mini PC with an Intel N100 processor (4 cores, 16 GB of memory), Windows 11 Pro build 22631. No Docker: its firmware has virtualization disabled. The check used Python 3.12.10 (the last 3.12 release with a Windows installer) installed for one user, and PostgreSQL 16.11 from the EnterpriseDB binaries zip, started on 127.0.0.1 only with a throwaway test database. The source was `git archive` of the tag `v0.2.2`. The same script ran the steps below and printed this output:

```
== host: Microsoft Windows 11 Pro build 22631, Intel(R) N100
== python: Python 3.12.10
== venv + pip install -e .[dev,mcp]
venv reused from the previous run (pip install exit code was 0)
== database (PostgreSQL 16 portable, 127.0.0.1:5434)
postgres ready: True
== ruff
All checks passed!
== pytest
....................................................                     [100%]
52 passed, 3 deselected in 37.00s
== native run: alembic + uvicorn
health: {"status":"ok"}
openapi: 0.2.2, 24 paths
login: 200 token=True
wrong password: 401
no token on protected route: 401
with token: 200
servidor detenido
== DONE risk
```

Reading of the output: ruff passes; the full test suite passes against a real PostgreSQL on Windows (the live-network tests are deselected, as in CI); the application starts with `uvicorn`, applies its migrations, and answers health, OpenAPI, login, wrong password (401), and a protected route with (200) and without (401) a token. The login password and the secret key were random values created for the run.

Two earlier attempts failed because of the check script, not because of the project: PostgreSQL refuses to start under an administrator account, and the script first made a secret key shorter than 32 characters. The script was fixed and rerun. The output above comes from the rerun.

## Project cash-flow model (Unreleased)

All data is synthetic ("Example Project A", fixture `tests/fixtures/projects/example_project_a.csv`). Checked on a scratch PostgreSQL 16 container and a local uvicorn process.

### Lint and tests

Commands: `ruff check .` and `pytest -q`

```
All checks passed!
69 passed, 3 deselected in 15.65s
```

52 existing tests and 17 new tests (`tests/test_project_model.py`). Hand-checked values are in the comments of the tests: flows [-100, 110] give IRR 10 percent and NPV 0 at 10 percent; flows [-100, 60, 60] give NPV 4.132231 at 10 percent and payback 1.666667; Example Project A gives NPV 97.2201 at 10 percent.

### Migration 0002 (upgrade, downgrade, upgrade, check)

Commands: `alembic downgrade 0001; alembic current; alembic upgrade head; alembic current; alembic check`

```
0001
0002 (head)
No new upgrade operations detected.
```

The test `test_migration_upgrade_downgrade_upgrade` runs the same cycle inside pytest.

### curl against the running app (local uvicorn, port 8091)

```
$ curl GET /api/projects (no token)
HTTP 401

$ POST /api/projects as viewer
{"detail":"Requires role: analyst or admin"} HTTP 403

$ POST /api/projects as analyst
{"id":1,"name":"Example Project A","currency":"EUR","discount_rate":0.1,"created_at":"2026-12-14T02:11:44.617411Z","line_count":0,"lines":[]} HTTP 201

$ POST /api/projects/1/lines/csv as analyst (response cut to 200 chars)
{"id":1,"name":"Example Project A","currency":"EUR","discount_rate":0.1,"created_at":"2026-12-14T02:11:44.617411Z","line_count":11,"lines":[{"id":1,"period":0,"category":"capex","label":"Example build

$ POST /api/projects/1/lines/csv with a bad category (analyst)
{"detail":"CSV rejected, nothing stored. row 3: category must be one of revenue, operating_cost, capex, tax, working_capital, terminal_value, other"} HTTP 422

$ POST /api/projects/1/lines/csv as viewer
{"detail":"Requires role: analyst or admin"} HTTP 403

$ POST /api/projects/1/evaluate as viewer, revenue +10 percent
{"project_id":1,"name":"Example Project A","base":{"label":"Calculation (not an AI interpretation)","inputs":{"currency":"EUR","discount_rate":0.1,"periods":4,"line_count":11},"flows":[{"period":0,"net_cash_flow":-1100.0},{"period":1,"net_cash_flow":350.0},{"period":2,"net_cash_flow":400.0},{"period":3,"net_cash_flow":730.0}],"total_outflow_t0":-1100.0,"npv":97.2201,"irr":0.14359707,"irr_reason":null,"payback_years":2.479452,"scenario_applied":{}},"scenario":{"label":"Calculation (not an AI interpretation)","inputs":{"currency":"EUR","discount_rate":0.1,"periods":4,"line_count":11},"flows":[{"period":0,"net_cash_flow":-1100.0},{"period":1,"net_cash_flow":410.0},{"period":2,"net_cash_flow":470.0},{"period":3,"net_cash_flow":805.0}],"total_outflow_t0":-1100.0,"npv":265.9654,"irr":0.21743921,"irr_reason":null,"payback_years":2.273292,"scenario_applied":{"revenue_pct":10.0}}}
HTTP 200

$ GET /api/projects as viewer
[{"id":1,"name":"Example Project A","currency":"EUR","discount_rate":0.1,"created_at":"2026-12-14T02:11:44.617411Z","line_count":11,"lines":null}] HTTP 200

$ DELETE /api/projects/1 as viewer
HTTP 403
```

### UI

Command: `python tools/ui_screenshot_projects.py` (Chromium via Playwright, analyst login, CSV upload, revenue slider at +10 percent)

```
console/page errors: none
```

Screenshot: `docs/screenshots/07-project-cashflow.png`. It shows that the flow ran. It is not an automated UI test suite.

### Not verified

- Several IRR on flows with more than one sign change: only the warning text path is implemented, no hand-checked case in the tests.
- CSV files near the size limit are rejected after the body is read (limit 1 MB); no reverse proxy limit was tested.
- GitHub Actions on this branch (nothing was pushed).

## CI on more operating systems (2026-12-14)

GitHub Actions run 49376112248 (https://github.com/obywans/verbatix-investment-risk/actions/runs/49376112248), branch `ci-more-os`.

- Full test suite on PostgreSQL: Ubuntu 24.04 x86_64 success, Ubuntu 24.04 arm64 success.
- Install, ruff and OpenAPI smoke test: Ubuntu 22.04, 24.04, 26.04 and 24.04 arm64 success. Windows Server 2022 and 2025 success.
- macOS 15 arm64: success. macOS 15 Intel: success. macOS 26 arm64: cancelled by GitHub, no runner took the job.
- Windows 11 arm64 (earlier run on the same branch): install failed. pip reported `ResolutionImpossible` for `psycopg-binary`, which has no wheel for Windows on arm64. The job was removed from the matrix.

Update (2026-12-14, 20:56): GitHub Actions run 49383785851 on branch `main` (https://github.com/obywans/verbatix-investment-risk/actions/runs/49383785851): macOS 15 arm64, macOS 26 arm64 and macOS 15 Intel all success. The earlier cancelled macOS arm64 jobs are now verified.

Update (2026-12-14, 22:05): macOS 26 on arm64 removed from the CI matrix because of repeated runner cancellations. Its last result in this section is the one that counts.

Update (2026-12-14, 22:30): macOS 15 on arm64 moved to a weekly workflow, `.github/workflows/macos-arm-weekly.yml`. On push, GitHub cancelled that job again for lack of runners (run for commit 37d940c; no code error).
