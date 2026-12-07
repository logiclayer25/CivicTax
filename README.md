# CivicTax

Bengaluru Unified Taxation & Intelligence Platform — academic demonstration. One platform for property, income, professional and motor vehicle tax workflows.

## Requirements

Docker Desktop with Compose (recommended), or Python 3.11/3.12, Node 20+, and PostgreSQL 15+. OCR uses PaddleOCR/PaddlePaddle, OpenCV, and PyMuPDF. On first OCR use, PaddleOCR downloads its English detection, recognition, and orientation models into `~/.paddleocr`, which requires network access. The API degrades gracefully to manual review if OCR dependencies, model files, or a readable document are unavailable.

## Run locally with Docker

1. Copy `.env.example` to `.env`; set unique local passwords and a long random `JWT_SECRET`.
2. Run `docker compose up --build`.
3. Open http://localhost:5173. FastAPI Swagger is at http://localhost:8000/docs; health is http://localhost:8000/api/health.

The API creates schema and simulated rule metadata on startup. To use Alembic explicitly, run `cd backend && alembic upgrade head` after configuring `DATABASE_URL`.

## Run without Docker

```sh
cd CivicTax
cp .env.example .env
python3 -m venv backend/.venv
source backend/.venv/bin/activate
pip install -r backend/requirements.txt
cd backend
export DATABASE_URL=sqlite:///./civictax.db
export JWT_SECRET=replace-with-a-long-random-secret
export SEED_DEMO_USERS=true
uvicorn app.main:app --reload
```

For a quick local development run, the API defaults to SQLite; set `DATABASE_URL` to a PostgreSQL SQLAlchemy URL for PostgreSQL persistence. The Vite dev server proxies `/api` to `127.0.0.1:8000`, so the browser can use either `localhost` or `127.0.0.1` for the frontend without cross-origin API calls. In another terminal:

```sh
cd CivicTax/frontend
npm install
npm run dev
```

## Accounts and security

Register from the UI and select Taxpayer or Revenue Officer. This local academic demo permits officer self-registration so role workflows can be demonstrated. Do not expose this policy publicly. Docker Compose seeds these demonstration accounts:

| Role | Email | Password |
|---|---|---|
| Taxpayer | `taxpayer@civictax.com` | `TaxpayerDemo!2026` |
| Officer | `officer@civictax.com` | `OfficerDemo!2026` |

Override both passwords in `.env` before use on a shared network. Passwords are bcrypt-hashed; JWTs expire after 8 hours. Set `JWT_SECRET` before deployment. Card numbers are never collected. Payments are simulated and transfer no money.

## Data and tax rules

All tax calculator formulas are demonstration formulas and the UI/API identify them as `SIMULATED`. No official rates, exemptions, rebates, due dates or penalties are asserted. Rule metadata has jurisdiction, effective date, status, and source fields; demonstration records carry no official source URL. Do not use estimates for filing or payment. Dataset descriptions and fields are in `backend/data/README.md`; download from Datasets in the app or `/api/datasets/{property|income|professional|vehicle}.csv`.

## OCR, verification, analytics, reports

Accepted uploads: PDF/JPG/JPEG/PNG, max 10 MB. PaddleOCR's detector and recognizer process bounded image crops; PDF pages are rendered with PyMuPDF. The BBMP parser associates separate OCR label/value regions by page position and table columns, preserves extracted text, and reports field-level confidence separately from verification. Manual correction, arithmetic review and reference matching are available. OCR success alone never marks a bill verified; unreadable uploads remain in manual review. Officer review actions are persisted in audit logs. Payment receipts, assessment summaries and verification summaries are downloadable PDFs; record exports are CSV.

## Machine learning and public data

`backend/data/ml/payment_behavior_history.csv` is a separate, deterministic **SYNTHETIC** 1,920-row history (240 pseudonymous taxpayers × 8 financial years). Recreate the data and fit artifacts with:

```sh
cd backend
.venv/bin/python train_models.py
```

The Random Forest predicts a synthetic late-payment label using only prior-history features. Evaluation uses `GroupShuffleSplit` by taxpayer, keeping all years for each taxpayer on one side of the split. The current reproducible run reports held-out precision 0.7159, recall 0.6300 and F1 0.6702 (420 rows from 60 held-out taxpayers; confusion matrix `[[295, 25], [37, 63]]`). These scores measure only the generated experiment and do not indicate performance on real taxpayers. K-Means creates four descriptive behavior segments from the generated history. Isolation Forest is applied to tax record amounts using a synthetic reference distribution, with missing/inconsistent-field checks; alerts are review indicators, never fraud findings. Artifacts and actual evaluation metrics are saved under `backend/models/`.

Revenue forecasting compares last-year, rolling-three-year mean and linear trend using expanding-window one-year-ahead backtests. It uses only the seven BBMP tax-and-cess annual observations in Table 2.5 of the [Karnataka State Finance Commission report](https://sfc.karnataka.gov.in/uploads/media_to_upload1712313467.pdf#page=21). The best observed MAE was the linear trend at Rs 175.024 crore (RMSE Rs 228.784 crore; MAPE 6.472% over four folds). Seven annual observations are far too few to support a reliable operational forecast; the next-period output is explicitly a model estimate. National direct-tax data from CBDT is documented separately for context and is not used as a Bengaluru collection series. Full provenance and column notes are in `backend/data/ml/README.md`.

The analytics UI calls authenticated `/api/analytics/ml/summary`, `/segments`, `/payment-risk/{taxpayer_id}` and `/anomalies` endpoints. PostgreSQL-backed analytics remain separate from synthetic model cohorts. Taxpayer risk examples are labeled synthetic; the anomalies endpoint returns only that role's database records (officers can see platform-wide records).

## API map

`/api/auth/*`, `/api/tax/calculate`, `/api/tax/rules`, `/api/tax/simulate-payment`, `/api/records`, `/api/documents`, `/api/payments`, `/api/analytics`, `/api/officer/summary`, `/api/datasets/*.csv`, `/api/reports/records.csv`. Interactive schema at `/docs`.

## Tests

From `backend`: `.venv/bin/pytest -q`. Frontend production build: from `frontend`, `npm run build`. To check migrations and persisted workflows against a configured PostgreSQL database, run `cd backend && DATABASE_URL=postgresql+psycopg://... .venv/bin/alembic upgrade head && DATABASE_URL=postgresql+psycopg://... .venv/bin/python postgres_smoke_test.py`. This smoke test creates uniquely named demo users and records in the selected test database. See `PROJECT_STATUS.md` for exact local verification results.

With the API running, `cd backend && .venv/bin/python smoke_test.py` runs an HTTP end-to-end smoke flow using the included synthetic sample image. Use the Python environment where `requests` is installed (the full requirements install includes it through PaddleOCR).
