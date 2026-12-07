import os
from pathlib import Path
import tempfile
import fitz
os.environ['DATABASE_URL']=f"sqlite:///{tempfile.gettempdir()}/civictax-test-{os.getpid()}.db"
from fastapi.testclient import TestClient
from app.main import app

def test_register_calculate_payment_flow():
    with TestClient(app) as client:
        r=client.post('/api/auth/register',json={'email':'audit@example.com','name':'Audit User','password':'password123'})
        assert r.status_code==201
        logged=client.post('/api/auth/login',json={'email':'audit@example.com','password':'password123'})
        assert logged.status_code==200
        token=logged.json()['access_token'];h={'Authorization':f'Bearer {token}'}
        c=client.post('/api/tax/calculate',headers=h,json={'category':'property','inputs':{'built_up_area':1000},'save':True})
        assert c.status_code==200 and c.json()['record_id']
        p=client.post('/api/payments',headers=h,json={'amount':c.json()['final_amount'],'method':'UPI','record_id':c.json()['record_id']})
        assert p.status_code==200 and p.json()['simulated']
        receipt=client.get(p.json()['receipt_url'],headers=h)
        assert receipt.status_code==200 and receipt.headers['content-type']=='application/pdf'
        assert 'SIMULATED PAYMENT RECEIPT' in fitz.open(stream=receipt.content,filetype='pdf')[0].get_text()
        assessment=client.get(f"/api/records/{c.json()['record_id']}/report.pdf",headers=h)
        assert assessment.status_code==200 and 'SIMULATED' in fitz.open(stream=assessment.content,filetype='pdf')[0].get_text()
        for category,inputs in [('income',{'salary':800000,'other_income':0,'deductions':50000}),('professional',{'monthly_salary':30000}),('vehicle',{'vehicle_cost':900000,'vehicle_age':3})]:
            result=client.post('/api/tax/calculate',headers=h,json={'category':category,'inputs':inputs,'save':True})
            assert result.status_code==200 and result.json()['final_amount']>=0
        assert len(client.get('/api/records',headers=h).json())==4
        analytics=client.get('/api/analytics',headers=h).json()
        assert analytics['source']=='database aggregates' and analytics['total_assessed']>0
        catalog=client.get('/api/datasets',headers=h).json()
        assert [x['rows'] for x in catalog]==[30,30,30,30]
        assert client.get('/api/datasets/property.csv').status_code==200

def test_demo_accounts_seed_and_login(monkeypatch):
    monkeypatch.setenv('SEED_DEMO_USERS','true')
    with TestClient(app) as client:
        response=client.post('/api/auth/login',json={'email':'taxpayer@civictax.com','password':'TaxpayerDemo!2026'})
        assert response.status_code==200 and response.json()['user']['role']=='taxpayer'

def test_officer_route_rejects_taxpayer():
    with TestClient(app) as client:
        r=client.post('/api/auth/register',json={'email':'taxpayer2@example.com','name':'User','password':'password123'})
        h={'Authorization':f"Bearer {r.json()['access_token']}"}
        assert client.get('/api/officer/summary',headers=h).status_code==403

def test_officer_can_review_document_and_audit_action():
    with TestClient(app) as client:
        user=client.post('/api/auth/register',json={'email':'reviewtaxpayer@example.com','name':'Taxpayer','password':'password123'}).json()
        h={'Authorization':f"Bearer {user['access_token']}"}
        upload=client.post('/api/documents',headers=h,files={'file':('manual.png',b'not-an-image','image/png')})
        assert upload.status_code==200
        officer=client.post('/api/auth/register',json={'email':'reviewofficer@example.com','name':'Officer','password':'password123','role':'officer'}).json()
        oh={'Authorization':f"Bearer {officer['access_token']}"}
        d=upload.json()
        reviewed=client.patch(f"/api/documents/{d['id']}/review",headers=oh,json={'status':'Verified','notes':'Reviewed in test'})
        assert reviewed.status_code==200 and reviewed.json()['status']=='Verified'
        assert client.get('/api/officer/summary',headers=oh).status_code==200

def test_synthetic_pdf_and_image_upload_verification_and_correction():
    fixture=Path(__file__).parent/'fixtures'
    with TestClient(app) as client:
        r=client.post('/api/auth/register',json={'email':'bills@example.com','name':'Bill User','password':'password123'})
        h={'Authorization':f"Bearer {r.json()['access_token']}"}
        reference=client.post('/api/tax/calculate',headers=h,json={'category':'property','inputs':{'built_up_area':1000,'property_age':0,'occupancy':'owner'}}).json()
        outcomes=[]
        for filename,mime in [('synthetic_property_bill.pdf','application/pdf'),('synthetic_property_bill.png','image/png')]:
            with (fixture/filename).open('rb') as f:
                uploaded=client.post('/api/documents',headers=h,files={'file':(filename,f,mime)})
            assert uploaded.status_code==200,uploaded.text
            data=uploaded.json(); assert data['extracted_text']; assert data['status'] in ('Verified','Potential discrepancy','Missing information','Requires manual review')
            assert data['ocr_confidence']>0, data
            assert 'AMOUNT' in data['extracted_text'].upper() or 'INR' in data['extracted_text'].upper()
            assert data['extracted_fields'].get('amount')==12500.0,data
            verified=client.post(f"/api/documents/{data['id']}/verify",headers=h)
            assert verified.status_code==200 and verified.json()['status']=='Missing information'
            report=client.get(f"/api/documents/{data['id']}/report.pdf",headers=h)
            assert report.status_code==200 and 'not legally conclusive' in fitz.open(stream=report.content,filetype='pdf')[0].get_text()
            inputs={'amount':12500.0,'built_up_area':1000,'property_age':0,'occupancy':'owner'}
            corrected=client.patch(f"/api/documents/{data['id']}/correct",headers=h,json={'category':'property','fields':inputs})
            assert corrected.status_code==200 and corrected.json()['fields']['amount']==12500.0
            discrepancy=client.post(f"/api/documents/{data['id']}/verify",headers=h,json={'category':'property','inputs':inputs})
            assert discrepancy.status_code==200 and discrepancy.json()['status']=='Potential discrepancy'
            assert discrepancy.json()['expected_values']['calculated_tax']==9600
            inputs['amount']=9600
            corrected=client.patch(f"/api/documents/{data['id']}/correct",headers=h,json={'category':'property','fields':inputs})
            verified=client.post(f"/api/documents/{data['id']}/verify",headers=h,json={'category':'property','inputs':inputs})
            assert verified.status_code==200 and verified.json()['status']=='Requires manual review'
            assert verified.json()['expected_values']['reference_available'] is False
            linked=client.post(f"/api/documents/{data['id']}/verify",headers=h,json={'category':'property','reference_record_id':reference['record_id']})
            assert linked.status_code==200 and linked.json()['expected_values']['compared_to']=='matched saved assessment'
            outcomes.append(data['status'])
        assert len(outcomes)==2

def test_bbmp_receipt_correction_matches_property_id_and_keeps_manual_review():
    fields={'application_number':'1600372077','receipt_number':'24251312530','financial_year':'2024-2025','ward':'82 - Garudacharpalya','owner':'S Ramesh Kumar and Devi B','property_address':'No 30 Shetty Layout, Garudachar Palya Main Road','old_pid':'97','payment_date':'16-04-2024','property_tax':1862.40,'cesses':484.22,'total_tax':2346.62,'rebate':117.33,'penalty':0,'interest':0,'swm_cess':120,'net_tax_paid':2349.0,'balance_tax_paid':2349.0,'amount':2349.0,'tax_category':'property'}
    with TestClient(app) as client:
        auth=client.post('/api/auth/register',json={'email':'bbmp@example.com','name':'BBMP User','password':'password123'}).json()
        h={'Authorization':f"Bearer {auth['access_token']}"}
        assessment=client.post('/api/tax/calculate',headers=h,json={'category':'property','inputs':{'built_up_area':1000,'property_id':'97','application_number':'1600372077','receipt_number':'24251312530'},'save':True}).json()
        upload=client.post('/api/documents',headers=h,files={'file':('receipt.png',b'not-an-image','image/png')})
        assert upload.status_code==200
        corrected=client.patch(f"/api/documents/{upload.json()['id']}/correct",headers=h,json={'category':'property','fields':fields})
        assert corrected.status_code==200
        checked=client.post(f"/api/documents/{upload.json()['id']}/verify",headers=h,json={'category':'property','inputs':fields})
        assert checked.status_code==200
        result=checked.json()
        assert result['status']=='Requires manual review'
        assert result['expected_values']['matched_record']['id']==assessment['record_id']
        assert result['expected_values']['matched_record']['matched_by']=='application_number'
        assert result['expected_values']['reference_available'] is True
        checks={item['name']:item for item in result['expected_values']['arithmetic_checks']}
        assert checks['net_paid_components']['difference']==-0.29
        receipt_match=client.post(f"/api/documents/{upload.json()['id']}/verify",headers=h,json={'category':'property','inputs':{**fields,'application_number':None}}).json()
        assert receipt_match['expected_values']['matched_record']['matched_by']=='receipt_number'
        pid_match=client.post(f"/api/documents/{upload.json()['id']}/verify",headers=h,json={'category':'property','inputs':{**fields,'application_number':None,'receipt_number':None}}).json()
        assert pid_match['expected_values']['matched_record']['matched_by']=='old_pid'

def test_unreadable_upload_is_reported_as_manual_review_not_missing_tax_fields():
    with TestClient(app) as client:
        auth=client.post('/api/auth/register',json={'email':'unreadable@example.com','name':'Unreadable Test','password':'password123'}).json()
        h={'Authorization':f"Bearer {auth['access_token']}"}
        uploaded=client.post('/api/documents',headers=h,files={'file':('bad.png',b'not an image','image/png')})
        assert uploaded.status_code==200
        checked=client.post(f"/api/documents/{uploaded.json()['id']}/verify",headers=h).json()
        assert checked['status']=='Requires manual review'
        assert checked['missing_fields']==['readable OCR text']
        assert 'clearer photo' in checked['explanation']
