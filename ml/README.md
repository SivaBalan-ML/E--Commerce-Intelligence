# Churn model (real transaction data)

Run from the project folder (needs pandas, numpy, scikit-learn, openpyxl, matplotlib):

```
python ml/train.py
```

It writes `ml/results/metrics.json`, `monthly_sales.csv` and `figures/decision_tree.png`. The admin site shows these results.

## Data
UCI Online Retail II: Chen, D. (2012), https://doi.org/10.24432/C5CG6D, licence CC BY 4.0. A UK-based online gift retailer, December 2009 to December 2011, prices in GBP. Download the zip into `data/raw/`.

## Cleaning
| Step | Rows |
|---|---|
| raw rows | 1,067,371 |
| after removing exact duplicates | 1,033,036 |
| after removing non-product codes | 1,027,056 |
| after removing invalid quantity or price | 1,021,128 |

Lines without a customer ID (226,965) count toward monthly sales but not toward churn.

## Method
- **Churn:** bought in the 365 days before the cutoff, no order in the 90 days from it.
- **Split by time:** features use only purchases before each cutoff. Label windows do not overlap.
- **Choosing:** settings and decision thresholds were picked by training on the first two cutoffs and validating on the third. Methods were then refitted on all three and scored on the test cutoff.
- **Features:** recency_days, tenure_days, orders, spend, avg_order_value, avg_gap_days, orders_last_90d, spend_last_90d, distinct_products, cancelled_invoices.

| Cutoff | Use | Customers | Churned |
|---|---|---|---|
| 2010-12-14 | train | 4,217 | 69.4% |
| 2011-03-14 | train | 4,285 | 62.8% |
| 2011-06-12 | train | 4,318 | 63.9% |
| 2011-09-10 | test | 4,306 | 49.3% |

## Test results
| Method | ROC-AUC (95% CI) | Precision | Recall | F1 | Accuracy | Churned in top 10% |
|---|---|---|---|---|---|---|
| Recency rule | 0.707 (0.692–0.722) | 0.56 | 0.89 | 0.69 | 0.60 | 72% |
| Logistic Regression | 0.766 (0.753–0.780) | 0.60 | 0.94 | 0.73 | 0.66 | 77% |
| Decision Tree | 0.755 (0.741–0.770) | 0.58 | 0.96 | 0.72 | 0.63 | 74% |
| Random Forest | 0.768 (0.754–0.781) | 0.60 | 0.94 | 0.73 | 0.66 | 78% |
| Gradient Boosting | 0.769 (0.757–0.783) | 0.59 | 0.95 | 0.73 | 0.65 | 79% |

Flagging every customer as churned gives F1 0.66 and accuracy 0.49.

Selected on validation: **Gradient Boosting**. Confusion matrix: 2,017 churners caught, 105 missed, 1,396 false alarms, 788 correctly left alone.

## What the results support
- All four models rank customers better than the recency rule (the 95% interval for the gain is above zero).
- Logistic Regression, Random Forest and Gradient Boosting are effectively tied; the Decision Tree is slightly lower but easiest to draw (`results/figures/decision_tree.png`). Do not claim one is clearly best.
- The Decision Tree was added after the other test scores were known. Its depth was still chosen on validation only.
- The scores are moderate, not high.

## Limitations
- **Seasonal shift:** churn was 63–69% in the training windows and 49% in the test window (September to December, the pre-Christmas season). The models predict about 66% on average, so they overestimate risk and raise many false alarms.
- **One test window** from one retailer, with many wholesale buyers. This is not validation for any other business.
- Customers recur across time windows, as they would in real monthly scoring.
- The intervals resample customers only; they do not cover variation between seasons.
- Only two years of data, so yearly seasonality is seen at most twice.

# Customer behaviour mining

```
python ml/mine.py
```

Needs pandas, numpy, scikit-learn and matplotlib. FP-Growth is written in `mine.py`, so no extra library is used. Outputs in `ml/results/`: `mining.json`, `customer_segments.csv`, `rules.csv` and charts in `figures/`.

## K-Means segments
- Inputs: recency, number of orders and spend over the 365 days to 2011-12-10, log-scaled and standardised.
- Spend is gross purchases; cancelled orders are not subtracted.
- The number of groups is the one with the best silhouette from 3 to 6.

| Groups | Inertia | Silhouette | Davies-Bouldin | Stability |
|---|---|---|---|---|
| 2 | 6,393 | 0.433 | 0.90 | 0.99 |
| 3 | 4,821 | 0.343 | 1.04 | 0.97 |
| 4 | 3,910 | 0.335 | 1.01 | 0.92 |
| 5 | 3,294 | 0.317 | 0.99 | 0.94 |
| 6 | 2,842 | 0.312 | 1.02 | 0.93 |
| 7 | 2,545 | 0.309 | 0.97 | 0.97 |
| 8 | 2,329 | 0.305 | 0.99 | 0.84 |

| Segment | Customers | Share of spend | Median days since order | Median orders | Median spend |
|---|---|---|---|---|---|
| Frequent high spenders | 666 (16%) | 64% | 8 | 10 | £3,736 |
| Regular shoppers | 1,635 (38%) | 28% | 29 | 3 | £1,050 |
| Occasional, lapsing | 1,960 (46%) | 8% | 135 | 1 | £295 |

**Limitations:** a silhouette of about 0.34 means the groups overlap; they are useful slices of a continuous spread, not sharply separate types. Two groups score higher (0.43) but only split active from inactive customers. Three and four groups score almost the same. The group names are our own descriptions.

## FP-Growth association rules
- A basket is one invoice from an identified customer.
- Rules are mined from 30,019 invoices before 10 September 2011 and re-measured on 6,575 later ones.
- Thresholds: support at least 1% (301 baskets), confidence at least 30%, lift above 1, up to 3 items.

| Result | Value |
|---|---|
| Frequent itemsets | 897 |
| Rules | 531 |
| Median confidence, mining period | 50% |
| Median confidence, later period | 47% |
| Rules still with lift above 1 later | 99.8% |

Example: buyers of the red retrospot napkins and red spotty cups also bought the matching plates in 87% of baskets (97% in the later period).

**Limitations:** the ten strongest rules all link items from one product range, which a shop owner may already know. Many buyers are wholesalers with large baskets. A rule shows items bought together, not that one purchase causes the other. Lift values from the two periods have different base rates, so compare confidence instead.

# Sales forecasting

```
python ml/forecast.py
```

- Weekly net sales (cancellations subtracted) in 104 complete weeks.
- Each forecast uses only weeks known at the time; models are refitted before every week.
- Settings were chosen on 26 weeks from 2010-12-06; the test is the 26 weeks from 2011-06-06. Average test week: £216,892.
- Model inputs: recent weeks, optionally with time of year and a trend.

## 1 week ahead
| Method | MAE (£) | RMSE (£) | MSE | MAPE | Validation MAE (£) |
|---|---|---|---|---|---|
| Last known week | 45,267 | 56,338 | 3.17e+09 | 21.1% | 41,659 |
| Average of last 4 weeks | 34,798 | 48,700 | 2.37e+09 | 15.2% | 47,375 |
| Same week last year | 31,753 | 41,703 | 1.74e+09 | 15.4% | 28,959 |
| Linear Regression | 43,401 | 55,816 | 3.12e+09 | 19.0% | 41,087 |
| Random Forest | 35,269 | 45,229 | 2.05e+09 | 15.8% | 38,856 |

## 4 weeks ahead
| Method | MAE (£) | RMSE (£) | MSE | MAPE | Validation MAE (£) |
|---|---|---|---|---|---|
| Last known week | 48,408 | 63,359 | 4.01e+09 | 21.2% | 65,698 |
| Average of last 4 weeks | 45,914 | 61,169 | 3.74e+09 | 19.8% | 59,539 |
| Same week last year | 31,753 | 41,703 | 1.74e+09 | 15.4% | 28,959 |
| Linear Regression | 52,678 | 71,794 | 5.15e+09 | 21.3% | 74,791 |
| Random Forest | 38,054 | 45,217 | 2.04e+09 | 17.6% | 58,777 |

**Finding:** "same week last year" had the lowest error at both horizons, on validation and on test. Neither Linear Regression nor Random Forest beat it, so it is the method to use.

**Why this is plausible:** sales follow a strong yearly pattern, and with two years of data the models see at most one earlier cycle. Giving them last year's value as an input was not tried: there are too few weeks to both train and validate it.

**Limitations:** 26 test weeks from one retailer is a small test. MSE is in squared pounds. LSTM, ARIMA and XGBoost were not built. Chart: `results/figures/forecast_test.png`.

# Database and admin site

```
python ml/build.py
```

Runs all three scripts, then writes `data/warehouse.db` (SQLite star schema plus results) and `results/churn_model.joblib`.

- Admin churn scores are for customers active in the year to the last day of the data, using the model evaluated above.
- "High-risk customers who spent the most" ranks by spend net of cancellations. The model's own spend inputs are gross, so a cancelled order still counts there.
- The 30 demo shoppers take histories spread from lowest to highest risk, leaving out the top 10% of spenders.
