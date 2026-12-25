# Zippto Night Owl

Should Zippto keep midnight-to-4 AM delivery, and should night delivery stay free?

**Answer:** end night free delivery, do not expand, keep Bengaluru (and Mumbai on watch), and test a 2-store setup in Gurugram and Hyderabad with a stop rule. See [CFO memo](reports/cfo_memo.md) and [full report](reports/zippto_night_owl_report.pdf).

- Dashboard: https://zippto-night-owl-aczofurqkk3bqnhf6cmlua.streamlit.app/
- Report link: https://drive.google.com/file/d/1FQE7uPlgxenMTip9tYg9jOgSKLDRiq4n/view?usp=sharing

## Headline results (28 Sep to 22 Nov 2026)
| Measure | Night | Day |
|---|---|---|
| Contribution per order (Rs) | -21.52 | 97.17 |
| Average order value (Rs) | 475.08 | 575.30 |
| On time (%), promise 15 vs 10 min | 80.31 | 66.58 |
| Refunded GMV (%) | 2.72 | 1.81 |

Free delivery: night orders per assigned user +14.9%, night contribution per assigned user down Rs 19.17, order lift gone by week 8 after launch.

## Run it
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
# put the dataset ZIP in data/raw/
python -m src.pipeline            # clean, SQL, checks, experiment, report
python -m pytest                  # run after the pipeline
python -m src.run_sql             # print the 12 queries and results
streamlit run dashboard/app.py
```

## How it fits together
```
ZIP -> src/clean.py (pandas) -> data/processed/*.parquet
    -> sql/01_views.sql (fact + store_nights) -> sql/02_answers.sql
    -> src/validate.py (separate pandas recomputation from the ZIP)
    -> src/experiment.py, src/extras.py -> src/report.py
    -> dashboard/app.py reads the same fact table
```

## Method
- Night is 00:00 <= IST time < 04:00. Timestamps ending in Z are converted to IST **before** deduplication.
- Canonical duplicate: app source, clean city spelling, earliest line. Conflicting copies stop the run.
- Refunds (`<order_id>-R`) are summed onto the original order and take its day/night label.
- Contribution = 22% x (GMV - discount) + fee - rider - Rs 7 - share of Rs 2,300 store-night cost.
- Experiment: intention to treat, one row per assigned customer, zeros included.

## Deploy (not done yet)
1. Push to a public GitHub repository. Check the competition rules first: `data/processed/` holds order-level data.
2. On share.streamlit.io choose the repo and `dashboard/app.py`, with public visibility.
3. Open the link in a private window to confirm no login is needed, then fill in the TODOs above.

The optional ask-the-data chat was not built.
