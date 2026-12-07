# CivicTax project status

Updated 2026-12-06. Audit was performed against the existing repository and its React/Vite + FastAPI/SQLAlchemy architecture was preserved.

## Requirements checklist

- [x] Existing frontend routes, backend APIs, OCR parser, tax calculators, database models/migrations, datasets, and tests inspected before edits.
- [x] Baseline before changes: 20 backend tests passed; frontend TypeScript/Vite production build passed.
- [x] Four original synthetic category CSVs remain intact at 30 records each.
- [x] Added a separate reproducible, explicitly SYNTHETIC multi-year payment panel (1,920 rows, 240 pseudonymous taxpayers, eight financial years).
- [x] Random Forest late-payment classifier trained and saved; group-separated taxpayer holdout; precision, recall, F1, confusion matrix and feature importance recorded.
- [x] K-Means taxpayer segmentation trained and exposed with cluster profiles and plotted synthetic cohort points.
- [x] Isolation Forest model trained and exposed alongside missing/inconsistent record checks; indicators are advisory and do not assert fraud.
- [x] Replaced fixed +5% forecast with a backtested comparison of naive-last, rolling-three-year mean and linear-trend models on sourced BBMP aggregate history.
- [x] Added authenticated ML summary, segmentation, payment-risk and record-anomaly endpoints and connected the Predictive Analytics page to them.
- [x] PostgreSQL isolated test cluster started; all Alembic migrations upgraded successfully; end-to-end PostgreSQL smoke test passed for registration, role isolation, assessment, OCR document/verification persistence, payment/receipt, officer review and audit logs.
- [x] Current backend suite passed: 28 tests. Frontend production build passed.
- [x] Uploaded the actual BBMP receipt image available in the workspace through the API; extracted its identifiers, ward, owner, address, year, tax amounts and per-field confidences; confirmed the ₹0.29 arithmetic variance returns manual review.
- [x] README and this status file updated with provenance, model approach, observed evaluation, local run instructions and limitations.

## Implemented ML experiment results

Payment behavior: 75/25 grouped taxpayer split (180 train taxpayers, 60 held-out taxpayers; no overlap), 1,260 training and 420 test rows. Current deterministic run: precision 0.7159, recall 0.6300, F1 0.6702; confusion matrix `[[295, 25], [37, 63]]` for on-time/late labels. Scores describe generated data only and are not claims about real taxpayers.

Revenue: seven yearly BBMP tax-and-cess aggregate observations, four expanding-window test folds, comparing naive-last MAE 248.450/RMSE 322.104/MAPE 9.135%, rolling-three-year mean MAE 435.279/RMSE 471.458/MAPE 16.581%, and linear trend MAE 175.024/RMSE 228.784/MAPE 6.472% (INR crore except MAPE). Linear trend is selected by lowest MAE; limited history means this is an experiment, not an operational forecast.

## Data sources and limits

- Public BBMP aggregate series is Table 2.5, Karnataka State Finance Commission report: https://sfc.karnataka.gov.in/uploads/media_to_upload1712313467.pdf#page=21. The series is called tax and cess revenue; figures from other publications with different labels/periods are not mixed into it.
- National direct-tax statistics are documented from CBDT's time series publication: https://www.incometax.gov.in/documents/20117/14614782/Final-time-series-data.pdf/828c1129-0145-5030-e98d-630d4c5ccb6c. They are context only, not local revenue forecast inputs.
- Payment behavior and the amount reference distribution used for anomaly screening are synthetic. The four original 30-record CSV datasets remain separate and synthetic.
- No individual public payment histories, official tax account lookup, real payment gateway, official current rate API, or verified Bengaluru ward boundary dataset is integrated.
- Forecasting uses only seven annual observations; risk model targets generated outcomes. Neither should drive real-world revenue or taxpayer decisions.

## Known limitations

- Tax formulas and payment adjustments remain configurable demonstration rules, not official legal calculations.
- PaddleOCR may require an initial model download; unreadable files remain in manual review. OCR results are advisory, not legally conclusive.
- Payment gateway flows are simulations. No real funds transfer.
- Synthetic cohort risk examples do not map to app users' personal histories. No real user risk score is inferred from the small local tax-record database.
- Wards/locality view remains illustrative; geographic boundaries and official ward-level statistics are unavailable.
- Existing SQLAlchemy JSON record payloads remain flexible; the audit did not replace the existing schema with a new domain model.
- Frontend build emits a Vite warning that the main minified JavaScript chunk exceeds 500 kB; build succeeds.
- Docker is not installed in this environment. PostgreSQL was instead verified using a temporary local cluster.

## Verification log

- Baseline: `backend/.venv311/bin/pytest -q` — 20 passed; `frontend/npm run build` — passed.
- Updated backend: `backend/.venv311/bin/pytest -q` — 28 passed (10 dependency/runtime deprecation or warning messages; no failures).
- Frontend: `frontend/npm run build` — passed; Vite reports 715.33 kB minified JS chunk warning.
- ML train/evaluation: `cd backend && .venv311/bin/python train_models.py` — generated 1,920 synthetic rows, saved all requested model artifacts and metrics, and printed actual holdout/backtest scores above.
- PostgreSQL: `DATABASE_URL=postgresql+psycopg://civictax@127.0.0.1:55432/civictax .venv311/bin/alembic upgrade head` — passed against a temporary local PostgreSQL cluster at `003_document_field_confidences` (head). `postgres_smoke_test.py` — passed persistence, role isolation, document, verification, simulated receipt and officer audit checks; verified one persisted tax record, uploaded document, payment, and audit log in the test DB. The temporary database server was shut down after verification.
- Running local app endpoints: `/api/health` returned `{"status":"ok","database":"connected","rule_mode":"simulated"}` and the Vite frontend returned HTTP 200.
- Four original dataset sizes were checked by the backend test suite (30 records per dataset); synthetic PDF/image OCR and BBMP receipt arithmetic/reference workflow remain covered by existing tests.
- OCR regression: actual uploaded receipt processed at 82.9% mean text confidence. Extracted FY 2024-2025, application 1600372077, receipt 24251312530, ward 82 - Garudacharpalya, owner, address, old PID 97, payment date, all tax components and payment totals. Verification correctly reports Requires manual review because computed components differ from displayed net paid by INR 0.29. A synthetic spatial/table parser fixture and crop-batch regression are included in the test suite.

## Run commands

See README.md for Docker and developer setup. Backend API: `http://localhost:8000`, frontend: `http://localhost:5173`, Swagger: `http://localhost:8000/docs`. Train synthetic ML artifacts using `cd backend && .venv/bin/python train_models.py`.
