# CivicTax project status

Updated 2026-12-06. This workspace contained no CivicTax starter repository; implementation was created in an isolated `~/CivicTax` directory.

## Requirements checklist

- [x] React/TypeScript/Vite UI, responsive sidebar, all 14 requested navigation destinations
- [x] FastAPI REST API, Pydantic request models, Swagger docs, SQLAlchemy persistence, startup schema creation and initial Alembic revision
- [x] Registration/login, bcrypt hashes, expiring JWT, role guard, taxpayer data isolation
- [x] Optional seeded taxpayer/officer demo accounts for Compose; credentials documented in README
- [x] Four server-side calculators, old/new simulated income regimes, and provenance/status metadata explicitly marked SIMULATED
- [x] 4 independent synthetic CSV files, 30 records each, generation and validation scripts, data dictionary, startup seed to database
- [x] Upload endpoint for PDF/JPG/JPEG/PNG, size/type checks, PaddleOCR/OpenCV/PyMuPDF extraction, manual tax-field correction, calculation/reference comparison, discrepancy explanation, verification results persisted
- [x] Database-backed payment simulation and downloadable PDF receipt
- [x] Database-backed aggregate analytics; forecast caveated as illustrative
- [x] Officer summary and verification status update with audit log
- [x] CSV dataset and record downloads; Docker Compose and environment template
- [ ] Run against PostgreSQL and verify a true Postgres migration/persistence cycle
- [x] Process synthetic sample image and PDF with PaddleOCR + PyMuPDF; assert recognized text, confidence and amount extraction
- [ ] Complete visual browser walkthrough including registration, calculation, upload, verification, payment, receipt (browser host unavailable; API end-to-end tests cover it)
- [x] Persist the 120 CSV rows in a synthetic dataset table at startup; anomalies retained
- [ ] Full municipal/income/business reference matching and verified official rule sources

## Features and known limitations

All tax formulas, payment incentives, and example rules are explicitly simulated; no official rule is represented. This is not a legally conclusive verification system. OCR is a best-effort dependency and requires a first-run model download; unreadable documents receive manual review. The rule schema is metadata plus JSON, while property/income/vehicle inputs are captured in flexible record JSON rather than separate category-specific normalized tables. City geography is an illustrative locality list, not official boundary geometry. Analytics use saved user records and a deliberately simple labeled estimate, not a time-series forecasting model. Table search, sort, and pagination and official due-date/arrears calculations remain incomplete.

Compose seeds demo passwords shown in README and supports environment overrides. Local officer self-registration is enabled for demonstration; production needs administrative provisioning. No official rate schedule, due-date/arrears engine, government account lookup, or official ward boundary dataset is integrated. Docker was not present at initial environment inspection.

## Tests and verification

- Dataset generator and validation script ran successfully; all four CSVs have exactly 30 labeled records.
- Backend tests: 20 passed across the complete suite, including tax formulas/regime behavior, auth and role permissions, calculator endpoints, persistence/aggregates, CSV downloads, OCR for synthetic PDF/image bills, BBMP label/table parsing, per-field confidence, arithmetic discrepancy handling, reference matching, correction workflow, officer review, simulated payments, and PDF reports/receipts).
- Alembic SQLite upgrade/current succeeded at `003_document_field_confidences` (per-field OCR confidence persistence). PostgreSQL could not be run because Docker is absent and no local PostgreSQL server is listening.
- Frontend production build passed after upgrading React Router; `npm audit` reports 0 vulnerabilities. Vite reports a 683 kB minified JavaScript chunk warning.
- Fixed the browser registration connection error by proxying same-origin `/api` requests through Vite; `/api/health` returned HTTP 200 through both `127.0.0.1:5173` and `localhost:5173`.
- Live smoke run passed: registration/login, four calculations, image OCR (0.991 confidence; INR 12,500 extracted), discrepancy result, simulated payment, assessment/verification/receipt PDFs, and CSV download. API health and frontend both returned HTTP 200. The computer-use browser host was unavailable, so a visual browser walkthrough was not completed; API integration tests cover the workflow.

- BBMP receipt parser regression uses the supplied field values as OCR text, including the ₹0.29 net-payment arithmetic difference. The original BBMP receipt image/PDF was not attached, so OCR against that exact source document was not re-run.

## Commands

See README.md for Docker and manual run commands. API: `http://localhost:8000`; UI: `http://localhost:5173`; Swagger: `http://localhost:8000/docs`.
