# Trusted Metrics: an AI analyst that only answers with certified numbers

**[Watch the launch video](https://ritikk079.github.io/assets/video/metrics.mp4)**

[![tests](https://github.com/ritikk079/trusted-metrics/actions/workflows/tests.yml/badge.svg)](https://github.com/ritikk079/trusted-metrics/actions/workflows/tests.yml)

**[Open the live dashboard](https://ritikk079.github.io/trusted-metrics/dashboard.html)** (runs in your browser, no download needed)

**Question:** Ask "what was our conversion rate last month?" twice. Do you get the same, correct number?

> **Status:** the metrics run on the real (obfuscated) Google Merchandise Store sample, 360,129 sessions from
> 1 November 2020 to 31 January 2021. Order and revenue metrics are currently **blocked**: 1,241 of 5,692 order rows
> have no order id or repeat one. The 40-question evaluation has been run on two models (see Results). The tests use a
> synthetic sample.

![Dashboard](images/dashboard.png)

## Why it is built this way

| Step | Why |
|---|---|
| 12 metrics defined once, in one file | Everyone gets the same definition |
| The AI only picks a metric or refuses | It cannot invent its own calculation |
| Data quality checks | Bad data does not become a number |
| Every metric calculated a second way and compared | Checks that the calculations are right |
| Real (obfuscated) data from Google's public GA4 sample | Not only invented data |
| Both approaches tested on 40 questions | Measures the difference instead of claiming it |

On the real sample, 1.35% of sessions ended in a purchase and 81.2% of sessions with a cart did not buy.

## Results

40 questions on the real sample, 2 December 2026, one run per row:

| Model | Prompt | AI writing its own SQL | Certified metrics |
|---|---|---|---|
| `gemini-3.5-flash-lite` | first | 22/40 | 39/40 |
| `gemini-3.5-flash-lite` | fixed | 23/40 | 40/40 |
| `gemini-3.1-flash-lite` | fixed | 20/40 | 39/40 |

By group, with the fixed prompt (AI writing its own SQL / certified metrics):

| Group | Questions | `3.5-flash-lite` | `3.1-flash-lite` |
|---|---|---|---|
| Should give a number | 18 | 18 / 18 | 18 / 18 |
| Should refuse: metric blocked by data checks | 10 | 0 / 10 | 0 / 10 |
| Should refuse: cannot be answered | 12 | 5 / 12 | 2 / 11 |

- On answerable questions both approaches scored the same. The difference comes from knowing when not to answer.
- The blocked group is not like for like: the engine enforces those refusals and the baseline is not told about them.
  Without that group, certified scored 30/30 and 29/30, against 23/30 and 20/30.
- With the first prompt, the one certified error was "last month": the model chose December 2020, although the last
  full month in the data is January 2021. The prompt now states those dates. It was fixed after seeing that miss, so
  the later 40/40 is not a score on unseen questions.
- The certified miss on `gemini-3.1-flash-lite` was "How is the shop doing?", which it answered with a number.
- These are single runs of two lighter models on 40 questions written for this project.
- Other models are not finished (`gemini-4-hydrogen` is limited to 20 free requests a day; `gemini-3.5-flash` and
  `gemini-3.8-flash` were too busy), so they are not compared yet. [Progress of every saved run](results/PROGRESS.md)
  is updated automatically after each daily run.

## How it works

```
data/*.csv -> data checks -> clean view -> metrics.yaml -> engine (SQL) -> AI analyst -> answer + SQL + log
```

| File | What it does |
|---|---|
| `metrics.yaml` | 12 certified metrics and 3 dimensions, each defined once |
| `trusted/db.py` | Loads the data, runs quality checks, blocks metrics if too much data is bad |
| `trusted/engine.py` | Builds the SQL; refuses unknown metrics, values and dates |
| `trusted/analyst.py` | The model chooses a metric or refuses; numbers come from the engine; every answer is logged |
| `trusted/gemini.py` | Small Gemini API client (standard library only) |
| `trusted/reference.py` | The same metrics written again in plain Python, used to check the SQL |
| `evaluate.py` | 40 questions: AI writing its own SQL vs. certified metrics |
| `run_model.py` | Resumes the evaluation for one more model, using a saved key or a hidden prompt |
| `compare.py` | One table row per saved evaluation run |
| `publish.py` | Commits and pushes the result files and the progress table, nothing else |
| `abtest.py` | Sample size, sample ratio mismatch, confidence interval, plain-language verdict |
| `export_dashboard.py` | Daily funnel table for Looker Studio |
| `build_dashboard.py` | Builds `dashboard.html`, a self-contained visual page, from `dashboard_template.html` |
| `tests.py` | 14 tests, no API key needed |

## Run it (PowerShell)

```powershell
pip install -r requirements.txt
```

```powershell
python make_sample.py
```

```powershell
python tests.py
```

```powershell
python ask.py --metric conversion_rate 2020-12-01 2020-12-31
```

```powershell
python abtest.py
```

## Use the real data

1. Open the BigQuery console (free sandbox) and check the terms of the GA4 sample dataset.
2. Run `bigquery/export_sessions.sql` and `bigquery/export_orders.sql`. Save each result as CSV via Google Drive.
3. Save them as `data/real/sessions.csv` and `data/real/orders.csv`. All scripts then use them automatically.

## Use the AI (Gemini free tier)

Create a key in Google AI Studio without enabling billing. Free-tier content may be used by Google to improve its
products, so send only public data. Set the key for the current terminal (never in a file here):

```powershell
$env:GEMINI_API_KEY = Read-Host "Paste Gemini key"
```

The default model is `gemini-4-hydrogen`; set `GEMINI_MODEL` to use another. Then:

```powershell
python ask.py "What was the conversion rate on mobile in December 2020?"
```

```powershell
python evaluate.py --yes --limit 3
```

Run `python evaluate.py --yes --resume` for all 40 questions once the short run looks right. If the free limit
stops it, run the same command again later.

## Visual dashboard

```powershell
python build_dashboard.py
```

Then open `dashboard.html` in a browser.

## Looker Studio

Run `python export_dashboard.py`, upload the CSV from `results/` to Looker Studio, and add:

- Conversion rate = `SUM(purchase_sessions) / SUM(sessions)`
- Cart abandonment = `SUM(abandoned_carts) / SUM(cart_sessions)`
- Average order value = `SUM(revenue_usd) / SUM(orders)`

Charts: funnel (sessions, viewed, cart, checkout, purchase), conversion by day, revenue by device and country.

## Limits

- The sample data is invented. Its numbers say nothing about a real shop.
- The real GA4 sample is obfuscated by Google and covers about three months.
- No refund, cost or ad-spend metrics.
- `channel` is the medium that first brought the user, not the medium of each visit.
- The A/B readout is an A/A split or a simulated effect. There was no real experiment.
- The comparison is not like for like: the baseline AI does not see the metric definitions. That gap is what
  is being measured, and the report should say so.
- The AI's one-sentence summary is not checked automatically. The rows and SQL shown under it are the answer.
- The evaluation checks the returned numbers, not the wording.
- When the data checks block a metric, a refusal is the correct answer for both systems. The baseline AI is not
  told about the block, and certified refusals there are enforced by the engine, so read that group separately.
- A refusal is scored as correct whatever reason the model gives.
