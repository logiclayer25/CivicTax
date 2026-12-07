import os
import tempfile
os.environ['DATABASE_URL'] = f"sqlite:///{tempfile.gettempdir()}/civictax-ml-api-{os.getpid()}.db"
from fastapi.testclient import TestClient
from app.main import app


def test_ml_routes_require_auth_and_return_model_results():
    with TestClient(app) as client:
        assert client.get('/api/analytics/ml/summary').status_code == 401
        user = client.post('/api/auth/register', json={'email':'mlapi@example.com','name':'ML API','password':'password123'}).json()
        headers = {'Authorization': f"Bearer {user['access_token']}"}
        summary = client.get('/api/analytics/ml/summary', headers=headers)
        assert summary.status_code == 200, summary.text
        assert summary.json()['payment_risk']['taxpayer_overlap'] is False
        segments = client.get('/api/analytics/ml/segments', headers=headers)
        assert segments.status_code == 200 and segments.json()['synthetic']
        risk = client.get('/api/analytics/ml/payment-risk/SYN-TX-0001', headers=headers)
        assert risk.status_code == 200 and risk.json()['synthetic']
        assert client.get('/api/analytics/ml/payment-risk/unknown', headers=headers).status_code == 404
        assert client.get('/api/analytics/ml/anomalies', headers=headers).json()['records'] == []
        assessment = client.post('/api/tax/calculate', headers=headers, json={'category':'property','inputs':{'built_up_area':1000},'save':True})
        assert assessment.status_code == 200
        visible = client.get('/api/analytics/ml/anomalies', headers=headers).json()['records']
        assert len(visible) == 1 and visible[0]['record_id'] == assessment.json()['record_id']
        other = client.post('/api/auth/register', json={'email':'mlother@example.com','name':'Other','password':'password123'}).json()
        assert client.get('/api/analytics/ml/anomalies', headers={'Authorization':f"Bearer {other['access_token']}"}).json()['records'] == []
        officer = client.post('/api/auth/register', json={'email':'mlofficer@example.com','name':'Officer','password':'password123','role':'officer'}).json()
        platform = client.get('/api/analytics/ml/anomalies', headers={'Authorization':f"Bearer {officer['access_token']}"}).json()['records']
        assert any(item['record_id'] == assessment.json()['record_id'] for item in platform)
        assert len(platform) >= len(visible)
        analytics = client.get('/api/analytics', headers=headers).json()
        assert analytics['forecast']['evaluation']['fold_predictions']
