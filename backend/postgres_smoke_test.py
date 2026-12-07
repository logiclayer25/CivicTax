"""End-to-end persistence smoke test against DATABASE_URL (intended for PostgreSQL)."""
import os
from uuid import uuid4

if not os.getenv("DATABASE_URL", "").startswith("postgresql"):
    raise SystemExit("Set DATABASE_URL to a PostgreSQL test database before running this script")

from fastapi.testclient import TestClient
from app.database import SessionLocal
from app.main import app
from app.models import AuditLog, Document, Payment, Record, User, VerificationResult

suffix = uuid4().hex[:10]
with TestClient(app) as client:
    taxpayer_response = client.post("/api/auth/register", json={"email": f"pg-taxpayer-{suffix}@example.com", "name": "Postgres Taxpayer", "password": "PostgresTest!123"})
    assert taxpayer_response.status_code == 201, taxpayer_response.text
    taxpayer = taxpayer_response.json()
    officer_response = client.post("/api/auth/register", json={"email": f"pg-officer-{suffix}@example.com", "name": "Postgres Officer", "password": "PostgresTest!123", "role": "officer"})
    assert officer_response.status_code == 201, officer_response.text
    officer = officer_response.json()
    taxpayer_headers = {"Authorization": f"Bearer {taxpayer['access_token']}"}
    officer_headers = {"Authorization": f"Bearer {officer['access_token']}"}

    calculated = client.post("/api/tax/calculate", headers=taxpayer_headers, json={"category": "property", "inputs": {"built_up_area": 1000, "property_id": "PG-TEST-1"}, "save": True})
    assert calculated.status_code == 200, calculated.text
    record_id = calculated.json()["record_id"]
    assert len(client.get("/api/records", headers=taxpayer_headers).json()) == 1
    other_response = client.post("/api/auth/register", json={"email": f"pg-other-{suffix}@example.com", "name": "Other Taxpayer", "password": "PostgresTest!123"})
    assert other_response.status_code == 201, other_response.text
    other = other_response.json()
    assert client.get("/api/records", headers={"Authorization": f"Bearer {other['access_token']}"}).json() == []

    uploaded = client.post("/api/documents", headers=taxpayer_headers, files={"file": ("unreadable.png", b"not an image", "image/png")})
    assert uploaded.status_code == 200, uploaded.text
    document_id = uploaded.json()["id"]
    corrected = client.patch(f"/api/documents/{document_id}/correct", headers=taxpayer_headers, json={"category": "property", "fields": {"amount": 99, "built_up_area": 1000}})
    assert corrected.status_code == 200
    verification = client.post(f"/api/documents/{document_id}/verify", headers=taxpayer_headers, json={"category": "property", "inputs": {"amount": 99, "built_up_area": 1000}})
    assert verification.status_code == 200
    paid = client.post("/api/payments", headers=taxpayer_headers, json={"amount": calculated.json()["final_amount"], "method": "UPI", "record_id": record_id})
    assert paid.status_code == 200 and paid.json()["simulated"] is True
    assert client.get(paid.json()["receipt_url"], headers=taxpayer_headers).headers["content-type"] == "application/pdf"
    reviewed = client.patch(f"/api/documents/{document_id}/review", headers=officer_headers, json={"status": "Requires manual review", "notes": "PostgreSQL persistence smoke test"})
    assert reviewed.status_code == 200

with SessionLocal() as db:
    assert db.get(User, taxpayer["user"]["id"]) is not None
    assert db.get(Record, record_id) is not None
    assert db.get(Document, document_id).extracted_text is not None
    assert db.query(VerificationResult).filter_by(document_id=document_id).count() == 1
    assert db.query(Payment).filter_by(transaction_id=paid.json()["transaction_id"]).count() == 1
    assert db.query(AuditLog).filter_by(entity="document", entity_id=document_id, action="review_document").count() == 1

print("PostgreSQL smoke test passed: auth, taxpayer isolation, assessment, OCR document, verification, simulated payment/receipt, officer review and audit log persisted.")
