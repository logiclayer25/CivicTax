"""Run an end-to-end smoke flow against a running local CivicTax API."""
import uuid
from pathlib import Path
import requests

BASE="http://127.0.0.1:8000/api"
client=requests.Session()
assert client.get(f"{BASE}/health").json()["status"]=="ok"
suffix=uuid.uuid4().hex[:10]
email=f"smoke-{suffix}@example.com";password="SmokeTest!2026"
registered=client.post(f"{BASE}/auth/register",json={"email":email,"name":"CivicTax Smoke User","password":password})
assert registered.status_code==201,registered.text
logged=client.post(f"{BASE}/auth/login",json={"email":email,"password":password})
assert logged.status_code==200,logged.text
client.headers["Authorization"]=f"Bearer {logged.json()['access_token']}"

cases={"property":{"built_up_area":1200,"property_age":8,"occupancy":"owner"},"income":{"salary":1200000,"other_income":20000,"deductions":100000,"regime":"old"},"professional":{"monthly_salary":30000,"employee":"Synthetic Employee"},"vehicle":{"vehicle_cost":1000000,"vehicle_age":2,"fuel_type":"petrol"}}
assessments={}
for category,inputs in cases.items():
    response=client.post(f"{BASE}/tax/calculate",json={"category":category,"inputs":inputs,"save":True})
    assert response.status_code==200,response.text
    assessments[category]=response.json()
    assert assessments[category]["rule_status"]=="SIMULATED"

fixture=Path(__file__).parent/"tests"/"fixtures"/"synthetic_property_bill.png"
with fixture.open("rb") as image:
    uploaded=client.post(f"{BASE}/documents",files={"file":(fixture.name,image,"image/png")})
assert uploaded.status_code==200,uploaded.text
doc=uploaded.json();assert doc["ocr_confidence"]>0 and doc["extracted_fields"].get("amount")==12500.0,doc
verify_inputs={"built_up_area":1200,"property_age":8,"occupancy":"owner"}
verified=client.post(f"{BASE}/documents/{doc['id']}/verify",json={"category":"property","inputs":verify_inputs})
assert verified.status_code==200 and verified.json()["status"]=="Potential discrepancy",verified.text
verify_pdf=client.get(f"{BASE}/documents/{doc['id']}/report.pdf")
assert verify_pdf.status_code==200 and verify_pdf.content.startswith(b"%PDF")

record_id=assessments["property"]["record_id"]
payment=client.post(f"{BASE}/payments",json={"amount":assessments['property']['final_amount'],"method":"UPI","record_id":record_id})
assert payment.status_code==200 and payment.json()["simulated"]
receipt=client.get(f"http://127.0.0.1:8000{payment.json()['receipt_url']}")
assert receipt.status_code==200 and receipt.content.startswith(b"%PDF")
assessment_pdf=client.get(f"{BASE}/records/{record_id}/report.pdf")
assert assessment_pdf.status_code==200 and assessment_pdf.content.startswith(b"%PDF")
csv_response=client.get(f"{BASE}/datasets/property.csv")
assert csv_response.status_code==200 and csv_response.text.count("\n")==31

print("PASS: registration/login, 4 tax calculations, image OCR, verification, payment, PDF reports/receipt, CSV download")
print(f"OCR confidence: {doc['ocr_confidence']:.3f}; extracted amount: INR {doc['extracted_fields']['amount']:.2f}")
