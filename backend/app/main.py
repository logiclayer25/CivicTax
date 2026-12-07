import os, uuid, re, csv, io
from pathlib import Path
from datetime import datetime, timedelta
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, Header, Body
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, Response, FileResponse
from pydantic import BaseModel, EmailStr
from sqlalchemy.orm import Session
from sqlalchemy import func
from jose import jwt, JWTError
from passlib.context import CryptContext
from reportlab.pdfgen import canvas
from .database import Base, engine, get_db
from .models import User, Record, TaxRule, Document, Payment, AuditLog, Ward, DatasetRow, VerificationResult
from .tax import calculate, simulate_payment
from .ocr import extract_fields_detailed, verify_calculation

SECRET = os.getenv("JWT_SECRET", "local-demo-secret-change-before-deployment")
ALGORITHM = "HS256"
pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")
app = FastAPI(title="CivicTax API", version="1.0.0", description="CivicTax academic demonstration API")
app.add_middleware(CORSMiddleware, allow_origins=os.getenv("CORS_ORIGINS", "http://localhost:5173").split(","), allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", "./uploads")); UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
OCR_ENGINE = None

def recognize_image_regions(ocr, image):
    """Run detector and recognize cropped text regions in bounded batches.

    Large tabular BBMP receipts can produce many OCR crops. PaddleOCR's single
    all-crops pass may fail on a malformed crop; chunking and recursively
    isolating a bad region preserves text from the rest of the receipt.
    """
    import cv2
    import numpy as np
    from paddleocr.tools.infer.utility import get_rotate_crop_image
    from paddleocr.tools.infer.predict_system import sorted_boxes

    detection = ocr.ocr(image, det=True, rec=False, cls=False)
    boxes = (detection or [[]])[0] or []
    ordered = sorted_boxes(np.asarray(boxes, dtype=np.float32)) if boxes else []
    crops = [];crop_boxes=[]
    for box in ordered:
        try:
            crop = get_rotate_crop_image(image, np.asarray(box, dtype=np.float32))
            if crop is not None and crop.size and min(crop.shape[:2]) >= 4:
                crops.append(crop);crop_boxes.append(box)
        except (cv2.error, ValueError):
            continue

    recognized = []
    def recognize_batch(batch,batch_boxes):
        if not batch:
            return
        try:
            rows = ocr.ocr(batch, det=False, rec=True, cls=True) or []
            # PaddleOCR wraps the crop batch in one page result, so flatten the
            # page's many (text, confidence) pairs instead of retaining only
            # the first recognized crop from each batch.
            batch_results=[]
            for group in rows:
                if not group:
                    continue
                items = group if isinstance(group[0], (tuple, list)) else [group]
                for item in items:
                    if len(item) >= 2:
                        batch_results.append((item[0], item[1]))
            if len(batch_results)!=len(batch):
                raise RuntimeError("OCR crop result count did not match detected text regions")
            recognized.extend((str(text),float(confidence),np.asarray(box).tolist()) for (text,confidence),box in zip(batch_results,batch_boxes))
        except Exception:
            if len(batch) == 1:
                return
            else:
                middle = len(batch) // 2
                recognize_batch(batch[:middle],batch_boxes[:middle])
                recognize_batch(batch[middle:],batch_boxes[middle:])

    for start in range(0, len(crops), 12):
        recognize_batch(crops[start:start + 12],crop_boxes[start:start + 12])
    return [(text,confidence,box) for text,confidence,box in recognized if text]

class Register(BaseModel):
    email: EmailStr
    name: str
    password: str
    role: str = "taxpayer"
class Login(BaseModel): email: EmailStr; password: str
class Calculate(BaseModel): category: str; inputs: dict; save: bool = True
class Pay(BaseModel): amount: float; method: str; record_id: int | None = None
class Verify(BaseModel): status: str; notes: str = ""
class Correction(BaseModel): fields: dict; category: str | None = None
class VerificationInput(BaseModel): category: str | None = None; inputs: dict = {}; reference_record_id: int | None = None

@app.on_event("startup")
def startup():
    Base.metadata.create_all(bind=engine)
    db = next(get_db())
    try:
        for name, locality in [("Central", "MG Road"), ("South", "Jayanagar"), ("East", "Whitefield"), ("North", "Yelahanka")]:
            if not db.query(Ward).filter_by(name=name).first(): db.add(Ward(name=name, locality=locality, illustrative=True))
        if not db.query(TaxRule).first():
            for cat in ["property", "income", "professional", "vehicle"]:
                db.add(TaxRule(category=cat, jurisdiction="Demonstration only", effective_from="2025-04-01", verification_status="SIMULATED", source_url="", last_verified="", rule_json={"description": "Illustrative formula; verify current official rule independently."}))
        for category in ("property", "income", "professional", "vehicle"):
            csv_path=Path(__file__).parent.parent/"data"/f"{category}_tax.csv"
            if csv_path.exists() and not db.query(DatasetRow).filter_by(category=category).first():
                with csv_path.open(newline="",encoding="utf-8") as source:
                    for index,row in enumerate(csv.DictReader(source),start=1):
                        db.add(DatasetRow(category=category,source_key=f"row-{index:03}",values=row,synthetic=True))
        if os.getenv("SEED_DEMO_USERS","false").lower()=="true":
            demos=[("taxpayer@civictax.com","CivicTax Taxpayer","taxpayer",os.getenv("DEMO_TAXPAYER_PASSWORD","TaxpayerDemo!2026")),("officer@civictax.com","CivicTax Officer","officer",os.getenv("DEMO_OFFICER_PASSWORD","OfficerDemo!2026"))]
            for email,name,role,password in demos:
                if not db.query(User).filter_by(email=email).first():db.add(User(email=email,name=name,role=role,password_hash=pwd.hash(password)))
        db.commit()
    finally: db.close()

def token_for(user):
    return jwt.encode({"sub": str(user.id), "role": user.role, "exp": datetime.utcnow()+timedelta(hours=8)}, SECRET, algorithm=ALGORITHM)
def current_user(authorization: str | None = Header(default=None), db: Session = Depends(get_db)):
    if not authorization or not authorization.startswith("Bearer "): raise HTTPException(401, "Authentication required")
    try: payload = jwt.decode(authorization[7:], SECRET, algorithms=[ALGORITHM]); user = db.get(User, int(payload["sub"]))
    except (JWTError, ValueError, KeyError): raise HTTPException(401, "Invalid or expired token")
    if not user: raise HTTPException(401, "User no longer exists")
    return user
def officer(user=Depends(current_user)):
    if user.role != "officer": raise HTTPException(403, "Officer role required")
    return user

@app.get("/api/health")
def health(db: Session = Depends(get_db)):
    try: db.query(User.id).limit(1).all()
    except Exception as e: raise HTTPException(503, f"Database unavailable: {e}")
    return {"status":"ok", "database":"connected", "rule_mode":"simulated"}

@app.post("/api/auth/register", status_code=201)
def register(data: Register, db: Session = Depends(get_db)):
    if data.role not in ("taxpayer", "officer"): raise HTTPException(400, "Role must be taxpayer or officer")
    if len(data.password)<8: raise HTTPException(400, "Password must contain at least 8 characters")
    if db.query(User).filter_by(email=data.email.lower()).first(): raise HTTPException(409, "Email already registered")
    user=User(email=data.email.lower(), name=data.name.strip(), password_hash=pwd.hash(data.password), role=data.role)
    db.add(user); db.commit(); db.refresh(user)
    return {"access_token":token_for(user),"token_type":"bearer","user":{"id":user.id,"name":user.name,"email":user.email,"role":user.role}}

@app.post("/api/auth/login")
def login(data: Login, db: Session=Depends(get_db)):
    user=db.query(User).filter_by(email=data.email.lower()).first()
    if not user or not pwd.verify(data.password,user.password_hash): raise HTTPException(401,"Invalid email or password")
    return {"access_token":token_for(user),"token_type":"bearer","user":{"id":user.id,"name":user.name,"email":user.email,"role":user.role}}

@app.get("/api/auth/me")
def me(user=Depends(current_user)): return {"id":user.id,"name":user.name,"email":user.email,"role":user.role}

@app.post("/api/tax/calculate")
def tax_calculate(data: Calculate, user=Depends(current_user), db: Session=Depends(get_db)):
    try: result=calculate(data.category,data.inputs)
    except ValueError as e: raise HTTPException(400,str(e))
    if data.save:
        ref=str(data.inputs.get("reference") or f"CT-{uuid.uuid4().hex[:10].upper()}")
        rec=Record(user_id=user.id,category=data.category,reference=ref,amount=result["final_amount"],details={**data.inputs,"calculation":result})
        db.add(rec); db.commit(); db.refresh(rec); result["record_id"]=rec.id; result["reference"]=ref
    return result

@app.get("/api/tax/rules")
def rules(db: Session=Depends(get_db), _=Depends(current_user)):
    return [{"category":x.category,"jurisdiction":x.jurisdiction,"effective_from":x.effective_from,"effective_to":x.effective_to,"verification_status":x.verification_status,"source_url":x.source_url,"last_verified":x.last_verified,"rule":x.rule_json} for x in db.query(TaxRule).all()]

@app.get("/api/records")
def records(user=Depends(current_user),db:Session=Depends(get_db)):
    q=db.query(Record)
    if user.role!="officer": q=q.filter(Record.user_id==user.id)
    return [{"id":r.id,"category":r.category,"reference":r.reference,"amount":r.amount,"status":r.status,"details":r.details,"created_at":r.created_at.isoformat()} for r in q.order_by(Record.created_at.desc()).all()]

@app.post("/api/payments")
def payment(data:Pay,user=Depends(current_user),db:Session=Depends(get_db)):
    if data.amount<=0 or data.method not in ("UPI","Card","Net banking"): raise HTTPException(400,"Enter a positive amount and supported payment method")
    rec=db.get(Record,data.record_id) if data.record_id else None
    if rec and user.role!="officer" and rec.user_id!=user.id: raise HTTPException(403,"Record access denied")
    transaction=f"SIM-{uuid.uuid4().hex[:12].upper()}"
    p=Payment(user_id=user.id,record_id=data.record_id,transaction_id=transaction,method=data.method,amount=data.amount)
    db.add(p)
    if rec: rec.status="Paid (simulated)"
    db.commit(); db.refresh(p)
    return {"id":p.id,"transaction_id":transaction,"amount":p.amount,"method":p.method,"status":p.status,"simulated":True,"receipt_url":f"/api/payments/{p.id}/receipt"}

def pdf_document(title: str, lines: list[str], filename: str) -> Response:
    buff=io.BytesIO(); c=canvas.Canvas(buff); c.setTitle(title); c.drawString(55,790,title[:90]); y=755
    for line in lines:
        for start in range(0,max(len(line),1),95):
            if y<55:c.showPage();y=790
            c.drawString(55,y,line[start:start+95]);y-=17
    c.save();return Response(buff.getvalue(),media_type="application/pdf",headers={"Content-Disposition":f"attachment; filename={filename}"})

@app.get("/api/records/{record_id}/report.pdf")
def record_report(record_id:int,user=Depends(current_user),db:Session=Depends(get_db)):
    record=db.get(Record,record_id)
    if not record or (user.role!="officer" and record.user_id!=user.id):raise HTTPException(404,"Tax record not found")
    return pdf_document("CivicTax simulated assessment report",[f"Reference: {record.reference}",f"Category: {record.category}",f"Amount: INR {record.amount:,.2f}",f"Status: {record.status}",f"Created: {record.created_at.isoformat()}","Rule status: SIMULATED", "This is an academic demonstration, not an official tax assessment."],f"{record.reference}-assessment.pdf")

@app.get("/api/payments")
def payments(user=Depends(current_user),db:Session=Depends(get_db)):
    q=db.query(Payment)
    if user.role!="officer":q=q.filter(Payment.user_id==user.id)
    return [{"id":p.id,"transaction_id":p.transaction_id,"amount":p.amount,"method":p.method,"status":p.status,"created_at":p.created_at.isoformat()} for p in q.order_by(Payment.created_at.desc()).all()]

@app.get("/api/payments/{payment_id}/receipt")
def receipt(payment_id:int,user=Depends(current_user),db:Session=Depends(get_db)):
    p=db.get(Payment,payment_id)
    if not p or (user.role!="officer" and p.user_id!=user.id): raise HTTPException(404,"Receipt not found")
    buff=io.BytesIO(); c=canvas.Canvas(buff); c.setTitle("CivicTax simulated payment receipt"); c.drawString(60,790,"CivicTax — SIMULATED PAYMENT RECEIPT")
    for i,line in enumerate([f"Transaction: {p.transaction_id}",f"Amount: INR {p.amount:,.2f}",f"Method: {p.method}",f"Status: {p.status}",f"Date: {p.created_at.isoformat()}","No money has been transferred."],1):c.drawString(60,760-i*24,line)
    c.save(); return Response(buff.getvalue(),media_type="application/pdf",headers={"Content-Disposition":f"attachment; filename={p.transaction_id}.pdf"})

@app.post("/api/documents")
async def upload(file:UploadFile=File(...),user=Depends(current_user),db:Session=Depends(get_db)):
    ext=Path(file.filename or "").suffix.lower()
    if ext not in (".pdf",".jpg",".jpeg",".png"):raise HTTPException(415,"Upload PDF, JPG, JPEG, or PNG")
    content=await file.read()
    if len(content)>10*1024*1024:raise HTTPException(413,"Maximum upload size is 10 MB")
    path=UPLOAD_DIR/f"{uuid.uuid4().hex}{ext}";path.write_bytes(content)
    text="";confidence=0.0;category="unknown";status="Requires manual review";fields={};field_confidences={}
    try:
        global OCR_ENGINE
        import cv2
        from paddleocr import PaddleOCR
        import numpy as np
        if ext==".pdf":
            import fitz
            pdf=fitz.open(stream=content,filetype="pdf")
            images=[]
            for page in list(pdf)[:2]:
                pix=page.get_pixmap(matrix=fitz.Matrix(2,2),alpha=False)
                images.append(cv2.imdecode(np.frombuffer(pix.tobytes("png"),np.uint8),cv2.IMREAD_COLOR))
        else:
            image=cv2.imdecode(np.frombuffer(content,np.uint8),cv2.IMREAD_COLOR); images=[image] if image is not None else []
        if OCR_ENGINE is None: OCR_ENGINE=PaddleOCR(use_angle_cls=True,lang="en",show_log=False,use_gpu=False)
        ocr=OCR_ENGINE
        lines=[]
        for image in images:
            if image is None:continue
            # Keep color input for Paddle's detector; recognition runs over
            # bounded text crops to avoid failures on a single bad receipt cell.
            lines.extend(recognize_image_regions(ocr,image))
        text="\n".join(t for t,_,_ in lines); confidence=round(sum(c for _,c,_ in lines)/len(lines),3) if lines else 0
        regions=[{"text":t,"confidence":c,"box":box} for t,c,box in lines]
        category,fields,field_confidences=extract_fields_detailed(text,[c for _,c,_ in lines],regions)
        # OCR readability is not verification. The calculation/reference check
        # determines the final status in the explicit verification workflow.
        status="Requires manual review"
    except Exception as exc:
        import logging
        logging.getLogger("civictax.ocr").exception("Document OCR pipeline failed")
        text=f"OCR unavailable or document unreadable: {type(exc).__name__}. Manual review required."; fields={}; status="Requires manual review"
    doc=Document(user_id=user.id,filename=Path(file.filename or "document").name,path=str(path),category=category,extracted_text=text,extracted_fields=fields,field_confidences=field_confidences,confidence=confidence,verification_status=status)
    db.add(doc);db.commit();db.refresh(doc)
    return {"id":doc.id,"filename":doc.filename,"category":category,"extracted_text":text,"extracted_fields":fields,"field_confidences":field_confidences,"ocr_confidence":confidence,"verification_confidence":None,"status":status,"explanation":"OCR confidence measures text readability. Verification requires arithmetic and/or reference checks; extraction alone is not verification.","simulated_data_warning":"Synthetic records cannot prove fraud."}

@app.get("/api/documents")
def documents(user=Depends(current_user),db:Session=Depends(get_db)):
    q=db.query(Document)
    if user.role!="officer":q=q.filter(Document.user_id==user.id)
    return [{"id":d.id,"filename":d.filename,"category":d.category,"status":d.verification_status,"ocr_confidence":d.confidence,"created_at":d.created_at.isoformat()} for d in q.order_by(Document.created_at.desc()).all()]

@app.get("/api/documents/{doc_id}/file")
def document_file(doc_id:int,user=Depends(current_user),db:Session=Depends(get_db)):
    from fastapi.responses import FileResponse
    d=db.get(Document,doc_id)
    if not d or (user.role!="officer" and d.user_id!=user.id):raise HTTPException(404,"Document not found")
    return FileResponse(d.path,filename=d.filename)

@app.get("/api/documents/{doc_id}/report.pdf")
def document_report(doc_id:int,user=Depends(current_user),db:Session=Depends(get_db)):
    d=db.get(Document,doc_id)
    if not d or (user.role!="officer" and d.user_id!=user.id):raise HTTPException(404,"Document not found")
    latest=db.query(VerificationResult).filter_by(document_id=d.id).order_by(VerificationResult.created_at.desc()).first()
    lines=[f"Document: {d.filename}",f"Category: {d.category}",f"Verification status: {d.verification_status}",f"OCR confidence: {d.confidence:.1%}","Verification confidence: not computed",f"Field OCR confidences: {d.field_confidences or {}}",f"Extracted fields: {d.extracted_fields}",f"Expected/reference values: {latest.expected_values if latest else 'Not calculated'}",f"Differences: {latest.differences if latest else 'Not calculated'}","This advisory report is not legally conclusive. Synthetic references do not prove fraud.","Original extracted text:"]+d.extracted_text.splitlines()
    return pdf_document("CivicTax bill verification report",lines,f"civictax-verification-{d.id}.pdf")

@app.post("/api/documents/{doc_id}/verify")
def verify(doc_id:int,data:VerificationInput=Body(default=VerificationInput()),user=Depends(current_user),db:Session=Depends(get_db)):
    d=db.get(Document,doc_id)
    if not d or (user.role!="officer" and d.user_id!=user.id):raise HTTPException(404,"Document not found")
    category=data.category or d.category
    fields={**(d.extracted_fields or {}),**data.inputs}
    reference_amount=None;matched_record=None;matched_by=None
    if data.reference_record_id:
        reference=db.get(Record,data.reference_record_id)
        if not reference or (user.role!="officer" and reference.user_id!=user.id):raise HTTPException(404,"Reference assessment not found")
        if reference.category!=category:raise HTTPException(400,"Reference assessment category does not match the document")
        matched_record=reference;reference_amount=reference.amount;matched_by="selected assessment"
    elif category=="property":
        # Match persisted assessment details against receipt identifiers. Keep
        # this portable by comparing normalized JSON values in Python rather
        # than relying on a database-specific JSON query operator.
        keys=("application_number","receipt_number","property_id","old_pid")
        wanted={k:"".join(ch for ch in str(fields.get(k,"" )).upper() if ch.isalnum()) for k in keys if fields.get(k) not in (None,"")}
        records=db.query(Record).filter(Record.category=="property").all()
        for candidate in records:
            if user.role!="officer" and candidate.user_id!=user.id:continue
            details=candidate.details or {}; haystack={}
            for key,value in details.items():
                norm="".join(ch for ch in str(value).upper() if ch.isalnum())
                haystack[key.lower()]=norm
            haystack["reference"]="".join(ch for ch in str(candidate.reference).upper() if ch.isalnum())
            aliases={"application_number":("application_number","application_no"),"receipt_number":("receipt_number","receipt_no"),"property_id":("property_id","old_pid","pid"),"old_pid":("old_pid","property_id","pid")}
            matched_key=next((key for key,needle in wanted.items() if any(haystack.get(alias)==needle for alias in aliases[key]) or haystack.get("reference")==needle),None)
            if matched_key:
                matched_record=candidate;reference_amount=candidate.amount;matched_by=matched_key;break
    unreadable=(not d.extracted_text.strip() or d.extracted_text.startswith("OCR unavailable or document unreadable:"))
    if unreadable and not data.inputs:
        result={"status":"Requires manual review","expected_values":{"reference_available":False,"reference_status":"not checked because OCR returned no readable text"},"differences":None,"missing_fields":["readable OCR text"],"calculation":None,"explanation":"No readable text was extracted from this upload. Try a clearer photo or PDF, or enter the bill values manually before running verification."}
    else:
        result=verify_calculation(category,fields,reference_amount)
    if matched_record and result.get("expected_values") is not None:
        result["expected_values"]["matched_record"]={"id":matched_record.id,"reference":matched_record.reference,"matched_by":matched_by or "selected assessment"}
    d.category=category;d.extracted_fields=fields;d.verification_status=result["status"]
    db.add(VerificationResult(document_id=d.id,user_id=user.id,category=category,status=result["status"],extracted_fields=fields,expected_values=result.get("expected_values") or {},differences=result.get("differences") or {},explanation=result["explanation"]))
    db.commit()
    return {"id":d.id,"status":d.verification_status,"category":category,"fields":fields,"field_confidences":d.field_confidences or {},"expected_values":result.get("expected_values"),"differences":result.get("differences"),"missing_fields":result.get("missing_fields"),"calculation":result.get("calculation"),"ocr_confidence":d.confidence,"verification_confidence":None,"explanation":result["explanation"]}

@app.patch("/api/documents/{doc_id}/correct")
def correct_extraction(doc_id:int,data:Correction,user=Depends(current_user),db:Session=Depends(get_db)):
    d=db.get(Document,doc_id)
    if not d or (user.role!="officer" and d.user_id!=user.id):raise HTTPException(404,"Document not found")
    d.extracted_fields=data.fields
    # Once a value is edited, its original OCR confidence no longer describes
    # the displayed value. Null means the value is user corrected.
    d.field_confidences={**(d.field_confidences or {}),**{key:None for key in data.fields}}
    if data.category:
        if data.category not in ("property","income","professional","vehicle"):raise HTTPException(400,"Invalid tax category")
        d.category=data.category
    d.verification_status="Requires manual review"
    db.commit()
    return {"id":d.id,"fields":d.extracted_fields,"status":d.verification_status}

@app.patch("/api/documents/{doc_id}/review")
def review(doc_id:int,data:Verify,user=Depends(officer),db:Session=Depends(get_db)):
    d=db.get(Document,doc_id)
    if not d:raise HTTPException(404,"Document not found")
    if data.status not in ("Verified","Potential discrepancy","Missing information","Requires manual review"):raise HTTPException(400,"Invalid verification status")
    d.verification_status=data.status; db.add(AuditLog(actor_id=user.id,action="review_document",entity="document",entity_id=d.id,details={"status":data.status,"notes":data.notes}));db.commit()
    return {"id":d.id,"status":d.verification_status}

@app.get("/api/analytics")
def analytics(user=Depends(current_user),db:Session=Depends(get_db)):
    records=db.query(Record).all() if user.role=="officer" else db.query(Record).filter_by(user_id=user.id).all()
    by={}
    for r in records:
        x=by.setdefault(r.category,{"category":r.category,"assessments":0,"assessed":0.0,"outstanding":0.0})
        x["assessments"]+=1;x["assessed"]+=r.amount
        if not r.status.startswith("Paid"):x["outstanding"]+=r.amount
    from .ml import detect_record_anomalies, revenue_forecast
    return {"source":"database aggregates","synthetic_history":False,"categories":list(by.values()),"total_assessed":round(sum(r.amount for r in records),2),"total_outstanding":round(sum(r.amount for r in records if not r.status.startswith("Paid")),2),"anomaly_indicators":detect_record_anomalies(records),"forecast":revenue_forecast()}

@app.get("/api/analytics/ml/summary")
def ml_summary(_=Depends(current_user)):
    from .ml import model_summary
    return model_summary()

@app.get("/api/analytics/ml/segments")
def ml_segments(_=Depends(current_user)):
    from .ml import taxpayer_segments
    return taxpayer_segments()

@app.get("/api/analytics/ml/payment-risk/{taxpayer_id}")
def ml_payment_risk(taxpayer_id:str,_=Depends(current_user)):
    from .ml import predict_payment_risk
    try:return predict_payment_risk(taxpayer_id)
    except KeyError:raise HTTPException(404,"Synthetic taxpayer profile not found")

@app.get("/api/analytics/ml/anomalies")
def ml_anomalies(user=Depends(current_user),db:Session=Depends(get_db)):
    from .ml import detect_record_anomalies
    records=db.query(Record).all() if user.role=="officer" else db.query(Record).filter_by(user_id=user.id).all()
    return {"source":"persisted PostgreSQL tax records","records":detect_record_anomalies(records),"note":"Anomaly indicators support manual review; they do not establish fraud."}

@app.get("/api/datasets/{category}.csv")
def dataset(category:str):
    path=Path(__file__).parent.parent/"data"/f"{category}_tax.csv"
    if category not in ("property","income","professional","vehicle") or not path.exists():raise HTTPException(404,"Dataset not found")
    return FileResponse(path,media_type="text/csv",filename=path.name)

@app.get("/api/datasets")
def dataset_catalog(user=Depends(current_user),db:Session=Depends(get_db)):
    return [{"category":c,"rows":db.query(DatasetRow).filter_by(category=c).count(),"label":"SYNTHETIC"} for c in ("property","income","professional","vehicle")]

@app.get("/api/reports/records.csv")
def export_records(user=Depends(current_user),db:Session=Depends(get_db)):
    q=db.query(Record)
    if user.role!="officer":q=q.filter_by(user_id=user.id)
    out=io.StringIO();w=csv.writer(out);w.writerow(["id","category","reference","amount","status"])
    for r in q.all():w.writerow([r.id,r.category,r.reference,r.amount,r.status])
    return StreamingResponse(iter([out.getvalue()]),media_type="text/csv",headers={"Content-Disposition":"attachment; filename=tax-records.csv"})

@app.get("/api/officer/summary")
def officer_summary(user=Depends(officer),db:Session=Depends(get_db)):
    return {"records":db.query(Record).count(),"outstanding":db.query(Record).filter(Record.status=="Outstanding").count(),"pending_documents":db.query(Document).filter(Document.verification_status!="Verified").count(),"wards":[{"name":w.name,"locality":w.locality,"illustrative":w.illustrative} for w in db.query(Ward).all()]}

@app.post("/api/tax/simulate-payment")
def payment_simulation(amount:float,scenario:str,user=Depends(current_user)):
    try:return simulate_payment(amount,scenario)
    except ValueError as e:raise HTTPException(400,str(e))
