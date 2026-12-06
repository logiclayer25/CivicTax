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

Accepted uploads: PDF/JPG/JPEG/PNG, max 10 MB. PaddleOCR and OpenCV process images; PyMuPDF renders PDF pages. The parser includes a reusable label and nearby-value BBMP property receipt reader for financial year, application and receipt numbers, ward, owner, address, PID, payment date, tax/cess/rebate/penalty/interest/SWM amounts, and paid totals. It avoids selecting arbitrary page numbers as the bill amount, preserves original OCR text, and returns per-field OCR confidence separately from verification status. Users can correct extracted values; edited values no longer display their original OCR confidence. Verification checks receipt arithmetic, attempts reference matching by application number, receipt number, and property ID, and clearly reports when no reference is available. A receipt with unresolved arithmetic or no reference remains for manual review; OCR success alone never marks it verified. The arithmetic check is advisory and does not establish official liability or fraud. Officers can assign review statuses; actions are persisted in audit logs. Analytics are aggregates over saved records; unusual amounts are review indicators, and the forecast is an illustrative 5% uplift, not a validated model. Payment receipts, assessment summaries, and verification summaries are downloadable PDFs. Record exports are CSV.

## API map

`/api/auth/*`, `/api/tax/calculate`, `/api/tax/rules`, `/api/tax/simulate-payment`, `/api/records`, `/api/documents`, `/api/payments`, `/api/analytics`, `/api/officer/summary`, `/api/datasets/*.csv`, `/api/reports/records.csv`. Interactive schema at `/docs`.

## Tests

From `backend`: `pytest -q`. Frontend production build: from `frontend`, `npm run build`. Tests use isolated SQLite; use PostgreSQL and Docker for an actual PostgreSQL integration run. See `PROJECT_STATUS.md` for what was actually verified in this workspace.

With the API running, `cd backend && .venv/bin/python smoke_test.py` runs an HTTP end-to-end smoke flow using the included synthetic sample image. Use the Python environment where `requests` is installed (the full requirements install includes it through PaddleOCR).
