# CivicTax ML and revenue data

## `payment_behavior_history.csv`

All 1,920 rows are **SYNTHETIC**. It contains eight financial years (FY 2017–18 through FY 2024–25) for 240 pseudonymous demo taxpayers, with one tax category per synthetic taxpayer. The generator is `backend/generate_ml_data.py` and uses a fixed seed. It does not contain BBMP or real taxpayer records.

`average_payment_delay_days`, `previous_late_payment_frequency`, `previous_outstanding_dues_inr`, and `payment_consistency` are computed using only that taxpayer's earlier rows. The current row's `late_payment` is the target label. The model excludes current-year `days_after_due_date`, `amount_paid_inr`, and `outstanding_dues_inr` from predictor inputs. Model validation holds out whole taxpayers, so the same taxpayer never appears in both training and test data.

`assessed_amount_inr` and `amount_paid_inr` are illustrative synthetic values. `days_after_due_date` is a synthetic event variable, not an official due-date rule. `history_years` is included to identify early rows with little prior history. `synthetic_label` explicitly marks every row.

## `bbmp_revenue_history.csv`

This is a public aggregate, not synthetic individual data. Values are **tax and cess revenue in Rs. crore** reported for BBMP FY 2016–17 through FY 2022–23 in Table 2.5 of the [Karnataka State Finance Commission report](https://sfc.karnataka.gov.in/uploads/media_to_upload1712313467.pdf#page=21), which attributes the figures to BBMP. The forecast experiment uses only this single consistent series. Other BBMP budget and press reports use different labels, periods, and totals; those values were not mixed into this series.

There are only seven annual observations. The backtest is a small-sample forecasting experiment, not a statistically reliable or official collection forecast. It uses expanding-window evaluation with a three-year minimum training window and reports the observed held-out errors. The next-year value is a model estimate, not a BBMP target or official projection.

## `indian_direct_tax_collection.csv`

National direct-tax collections in Rs. crore, transcribed from the CBDT [Time Series Data FY 2000–01 to FY 2024–25](https://www.incometaxindia.gov.in/documents/20117/14614782/Final-time-series-data.pdf/828c1129-0145-5030-e98d-630d4c5ccb6c). FY 2024–25 is marked provisional. These national totals are context for Indian taxation only; they are **not** Bengaluru municipal revenue and are not inputs to the BBMP forecast or taxpayer-risk model.

## Original datasets

The four root CSVs (`property_tax.csv`, `income_tax.csv`, `professional_tax.csv`, and `vehicle_tax.csv`) remain the separate 30-record synthetic academic datasets. This ML folder does not replace or add rows to those files.
