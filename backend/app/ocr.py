"""OCR text parsing and advisory tax document checks.

The BBMP parser is label driven: it uses receipt labels and nearby values rather
than treating the first number on a page as the tax amount.
"""
import re
from .tax import calculate

CATEGORIES={
    "property":r"property\s+tax|property\s+bill|property\s+id|bbmp",
    "income":r"income\s+tax|assessment\s+year|financial\s+year",
    "professional":r"professional\s+tax|pt\s+deduction",
    "vehicle":r"motor\s+vehicle|vehicle\s+tax|vehicle\s+registration|road\s+tax",
}

def parse_amount(raw: str) -> float:
    token=raw.replace(",", "").replace("₹", "").strip()
    # OCR sometimes renders Indian grouping separators as periods, e.g.
    # "12.500.00" for 12,500.00. The final one/two digit group is decimal.
    if token.count(".")>1:
        parts=token.split(".")
        token="".join(parts[:-1])+(("."+parts[-1]) if len(parts[-1]) in (1,2) else parts[-1])
    return float(token)

def _lines(text: str) -> list[str]:
    return [re.sub(r"\s+", " ", x).strip(" |\t") for x in text.replace("\r", "\n").split("\n") if x.strip(" |\t")]

def _label_value(lines: list[str], labels: str, *, allow_next=True) -> tuple[str|None,int|None]:
    """Return text after a known label, including a value on the next OCR line."""
    rx=re.compile(rf"^\s*(?:{labels})\b\s*(?:[:#-]|\s)?\s*(.*)$",re.I)
    for i,line in enumerate(lines):
        m=rx.search(line)
        if not m: continue
        value=m.group(1).strip(" :#-|.")
        if value and not re.fullmatch(r"(?:rs\.?|inr|amount|no\.?|number)",value,re.I): return value,i
        # Do not treat a document heading such as "BBMP Property Tax Receipt"
        # as a field label. A bare label line can still take its value from the
        # following line.
        if allow_next and i+1<len(lines) and (re.search(r"[:#-]\s*$",line) or re.match(rf"^\s*(?:{labels})\s*$",line,re.I)):
            return lines[i+1],i+1
    return None,None

def _number_from_label(lines: list[str], labels: str) -> tuple[float|None,int|None]:
    # First support a label with its value on the next OCR line; then scan
    # inline table rows where several label/value pairs share one line.
    value,index=_label_value(lines,labels)
    if value is not None:
        first=re.search(r"(?<![A-Za-z])(?:₹\s*|INR\s*|Rs\.?\s*)?([0-9][0-9,.]*)(?![0-9])",value,re.I)
        if first:
            try:return parse_amount(first.group(1)),index
            except ValueError:pass
    candidates=[]
    candidates.extend((line,i) for i,line in enumerate(lines) if i!=index)
    for candidate,i in candidates:
        # Inline matching starts at the label itself, so the amount is the
        # nearest following number rather than an unrelated number on the page.
        m=re.search(rf"(?:^|\b)(?:{labels})\b\s*(?:[:#-]\s*)?(?:₹\s*|INR\s*|Rs\.?\s*)?([0-9][0-9,.]*)(?![0-9])",candidate,re.I)
        if not m:continue
        try:return parse_amount(m.group(1)),i
        except ValueError:continue
    return None,index

def _normalize_fy(value: str) -> str|None:
    match=re.search(r"(20\d{2})\s*[-–/]\s*(20\d{2}|\d{2})",value)
    if not match:return None
    start,end=match.groups()
    if len(end)==2:end=start[:2]+end
    return f"{start}-{end}"

def parse_bbmp_property_receipt(text: str) -> tuple[dict,dict[str,int|None]]:
    """Parse common BBMP e-payment/property tax receipt fields from OCR text.

    Returns normalized field values and source line indices for confidence
    attribution. Missing values are omitted, never guessed from unrelated text.
    """
    lines=_lines(text); fields={}; sources={}
    def capture(key,labels,transform=None):
        value,index=_label_value(lines,labels)
        if value is not None:
            value=re.split(r"\s{2,}|\s+[|]\s+",value)[0].strip(" :#-|.")
            if transform:value=transform(value)
            if value not in (None,""):fields[key]=value;sources[key]=index
    capture("application_number",r"application\s+(?:no\.?|number|#)")
    capture("receipt_number",r"receipt\s+(?:no\.?|number|#)")
    capture("financial_year",r"(?:financial\s+year|assessment\s+year|fy)",_normalize_fy)
    # Ward labels often render as "Ward No. 82 - Locality". Explicitly skip
    # the word No. so it can never become the ward value.
    ward_value,ward_idx=_label_value(lines,r"ward(?:\s*(?:no\.?|number|#))?")
    if ward_value:
        m=re.match(r"(?:no\.?\s*)?(\d{1,4})(?:\s*[-–:]\s*(.*))?",ward_value,re.I)
        if m:
            fields["ward"]=m.group(1)+(f" - {m.group(2).strip()}" if m.group(2) else "");sources["ward"]=ward_idx
    capture("owner",r"(?:property\s+)?owner(?:\s+name)?")
    capture("property_address",r"(?:property\s+)?address")
    capture("old_pid",r"old\s+pid")
    capture("payment_date",r"(?:date\s+of\s+payment|payment\s+date|paid\s+on)",lambda x:(re.search(r"\b\d{1,2}[-/]\d{1,2}[-/]\d{2,4}\b",x) or [None])[0])
    amount_labels={
        "property_tax":r"property\s+tax",
        "cesses":r"(?<!swm )(?<!management )(?:total\s+)?cess(?:es)?",
        "total_tax":r"total\s+(?:property\s+)?tax",
        "rebate":r"rebate",
        "penalty":r"penalty|fine",
        "interest":r"interest",
        "swm_cess":r"(?:swm|solid\s+waste\s+management)\s+cess",
        "net_tax_paid":r"net\s+(?:amount\s+)?(?:tax\s+)?paid|net\s+payable|amount\s+paid",
        "balance_tax_paid":r"balance\s+(?:tax\s+)?paid",
    }
    # More specific labels must be evaluated before their shorter substrings.
    ordered=sorted(amount_labels.items(),key=lambda item:len(item[1]),reverse=True)
    for key,labels in ordered:
        amount,index=_number_from_label(lines,labels)
        if amount is not None:fields[key]=amount;sources[key]=index
    # A BBMP receipt's displayed payment amount is the net paid/balance paid,
    # never an arbitrary number (e.g. ward 9 or PID 97) elsewhere on the page.
    for key in ("balance_tax_paid","net_tax_paid","total_tax"):
        if key in fields:fields["amount"]=fields[key];sources["amount"]=sources.get(key);break
    if "amount" not in fields:
        amount,index=_number_from_label(lines,r"(?:amount\s+(?:due|payable|paid)|bill\s+amount|amount)")
        if amount is not None:fields["amount"]=amount;sources["amount"]=index
    fields["tax_category"]="property"
    sources["tax_category"]=next((i for i,line in enumerate(lines) if re.search(r"\bBBMP\b|property\s+tax",line,re.I)),None)
    return fields,sources

def parse_bbmp_property_receipt_regions(regions: list[dict]) -> tuple[dict,dict[str,float|None]]:
    """Extract BBMP receipt fields from OCR text regions and their coordinates.

    BBMP receipts are multi-column forms. Labels and cell values often appear
    as separate OCR boxes (and may be on adjacent baselines), so associate
    nearby boxes spatially, then use the tax table's column headers to find the
    amount row. This complements the text-only parser used by plain OCR input.
    """
    if not regions:return {},{}
    prepared=[]
    for item in regions:
        text=str(item.get("text","")).strip()
        box=item.get("box") or []
        if not text or len(box)<4:continue
        xs=[float(p[0]) for p in box];ys=[float(p[1]) for p in box]
        prepared.append({"text":text,"confidence":item.get("confidence"),"left":min(xs),"right":max(xs),"top":min(ys),"bottom":max(ys),"x":(min(xs)+max(xs))/2,"y":(min(ys)+max(ys))/2})
    fields={};confidence={}
    def put(key,region,value=None):
        if region is None:return
        value=region["text"] if value is None else value
        if value not in (None,""):
            fields[key]=value;confidence[key]=region.get("confidence")
    def anchors(pattern):return [r for r in prepared if re.search(pattern,r["text"],re.I)]
    def right_value(anchor,pattern,*,max_dy=60,max_dx=700):
        candidates=[r for r in prepared if r is not anchor and r["left"]>=anchor["right"]-8 and abs(r["y"]-anchor["y"])<=max_dy and r["left"]-anchor["right"]<=max_dx and re.search(pattern,r["text"],re.I)]
        return min(candidates,key=lambda r:(abs(r["y"]-anchor["y"]),r["left"]-anchor["right"])) if candidates else None
    def capture_near(key,label_pattern,value_pattern,transform=None):
        for anchor in anchors(label_pattern):
            value=right_value(anchor,value_pattern)
            if value:
                put(key,value,transform(value["text"]) if transform else None);return
    application_anchors=[r for r in anchors(r"application\s*(?:no\.?|number|#)") if not re.search(r"sas\s+base",r["text"],re.I)]
    for anchor in application_anchors:
        value=right_value(anchor,r"\b\d{7,14}\b")
        if value:
            put("application_number",value,re.search(r"\d{7,14}",value["text"]).group(0));break
    capture_near("receipt_number",r"receipt\s*(?:no\.?|number|#)",r"\b\d{8,16}\b",lambda x:re.search(r"\d{8,16}",x).group(0))
    capture_near("payment_date",r"(?:date\s*:|payment\s+date)",r"\b\d{1,2}[-/]\d{1,2}[-/]\d{2,4}\b",lambda x:re.search(r"\d{1,2}[-/]\d{1,2}[-/]\d{2,4}",x).group(0))
    capture_near("ward",r"ward\s+no\s*&\s*name|ward\s*(?:no\.?|number)",r"\d{1,4}\s*[-–:]\s*[A-Za-z][\w -]*",lambda x:re.sub(r"\s*[-–:]\s*"," - ",x.strip()))
    owner_anchor=next(iter(anchors(r"owner(?:'s)?\s*(?:name)?")),None)
    if owner_anchor:
        owner_candidates=[r for r in prepared if r is not owner_anchor and r["left"]>=owner_anchor["right"]-8 and r["left"]-owner_anchor["right"]<=700 and abs(r["y"]-owner_anchor["y"])<=70 and len(re.findall(r"[A-Za-z]{2,}",r["text"]))>=2 and not re.search(r"property|payment|ward|address|pid|name\s*:",r["text"],re.I)]
        owner=min(owner_candidates,key=lambda r:(abs(r["y"]-owner_anchor["y"]),r["left"]-owner_anchor["right"])) if owner_candidates else None
        if owner:
            owner_text=owner["text"].strip()
            # OCR may collapse a common name and a one-letter initial (such as DEVIB).
            # Separate only known complete name tokens followed by a final initial.
            common_name_tokens=("DEVI","KUMAR","LAL","BAI","RAO","REDDY","GOWDA","NAIR","SINGH","DAS","PATEL","SHETTY","MURTHY")
            tokens=owner_text.split()
            if tokens:
                last=tokens[-1].upper()
                split=next((name for name in common_name_tokens if last==name+last[-1] and len(last)==len(name)+1),None)
                if split:tokens[-1]=split+" "+last[-1];owner_text=" ".join(tokens)
            put("owner",owner,owner_text)
    address_anchor=next(iter(anchors(r"property\s+address")),None)
    if address_anchor:
        pid_anchor=next((r for r in prepared if re.search(r"old\s+pid",r["text"],re.I) and r["x"]>address_anchor["x"]),None)
        right_limit=pid_anchor["left"] if pid_anchor else float("inf")
        address_parts=[r for r in prepared if r["left"]>=address_anchor["right"]-8 and r["left"]<right_limit and abs(r["y"]-address_anchor["y"])<=55 and not re.search(r"property\s+address|old\s+pid|khatha|survey\s+no",r["text"],re.I)]
        address_parts=sorted(address_parts,key=lambda r:(r["y"],r["left"]))
        if address_parts:put("property_address",address_parts[0]," ".join(r["text"] for r in address_parts))
    pid_anchor=next(iter(anchors(r"old\s+pid")),None)
    if pid_anchor:
        pid=right_value(pid_anchor,r"\b\d{1,8}\b",max_dy=70,max_dx=500)
        if pid:put("old_pid",pid,re.search(r"\d{1,8}",pid["text"]).group(0))
    fiscal=[r for r in prepared if re.search(r"20\d{2}\s*[-–/]\s*(?:20)?\d{2}",r["text"])]
    if fiscal:
        item=min(fiscal,key=lambda r:r["top"]);match=re.search(r"20\d{2}\s*[-–/]\s*(?:20)?\d{2}",item["text"])
        normalized=_normalize_fy(match.group(0))
        if normalized:put("financial_year",item,normalized)
    # Use the tax table headings and nearest numeric cells below each heading.
    amount_headers={
        "property_tax":r"^property\s+tax$","cesses":r"^cesses?$","total_tax":r"^total\s+tax$",
        "rebate":r"rebate\s+availed","penalty":r"^penalty$","interest":r"^interest$",
        "swm_cess":r"swm\s*cess","net_tax_paid":r"net\s+tax\s+to\s+be|^paid$","balance_tax_paid":r"balance\s+tax",
    }
    numeric=re.compile(r"^\s*(?:₹|rs\.?|inr\s*)?([0-9][0-9,]*(?:\.[0-9]{1,2})?)\s*$",re.I)
    for key,pattern in amount_headers.items():
        for anchor in anchors(pattern):
            candidates=[]
            for item in prepared:
                m=numeric.match(item["text"])
                dy=item["y"]-anchor["y"]
                if m and 8<=dy<=150 and abs(item["x"]-anchor["x"])<=110:
                    try:candidates.append((dy+abs(item["x"]-anchor["x"])*.15,item,parse_amount(m.group(1))))
                    except ValueError:pass
            if candidates:
                _,item,value=min(candidates,key=lambda candidate:candidate[0]);put(key,item,value);break
    if "balance_tax_paid" in fields:fields["amount"]=fields["balance_tax_paid"];confidence["amount"]=confidence.get("balance_tax_paid")
    elif "net_tax_paid" in fields:fields["amount"]=fields["net_tax_paid"];confidence["amount"]=confidence.get("net_tax_paid")
    elif "total_tax" in fields:fields["amount"]=fields["total_tax"];confidence["amount"]=confidence.get("total_tax")
    fields["tax_category"]="property"
    category_region=next((r for r in prepared if re.search(r"bbmp|property\s+tax\s+receipt",r["text"],re.I)),None)
    confidence["tax_category"]=category_region.get("confidence") if category_region else None
    return fields,confidence

def extract_fields_detailed(text: str, line_confidences: list[float]|None=None, line_regions:list[dict]|None=None) -> tuple[str,dict,dict]:
    lower=text.lower()
    category=next((name for name,pattern in CATEGORIES.items() if re.search(pattern,lower)),"unknown")
    fields={};sources={};confidences={}
    if category=="property" and re.search(r"\bBBMP\b|application\s*(?:no|number)|receipt\s*(?:no|number)|old\s+pid",text,re.I):
        fields,sources=parse_bbmp_property_receipt(text)
        if line_regions:
            spatial_fields,spatial_confidences=parse_bbmp_property_receipt_regions(line_regions)
            fields.update(spatial_fields)
            confidences=spatial_confidences
        else:confidences={}
    else:
        lines=_lines(text)
        # General receipt amount: only accept a semantic amount label. A bare
        # currency amount fallback used to misread unrelated page numbers.
        bill,index=_number_from_label(lines,r"(?:amount\s+(?:due|payable|paid)|net\s+(?:amount\s+)?(?:tax\s+)?paid|total\s+amount|tax\s+payable|bill\s+amount|amount)")
        if bill is not None:fields["amount"]=bill;sources["amount"]=index
        labeled=[
            ("built_up_area",r"(?:built[ -]?up\s+area|area)(?:\s*\(?(?:sq\.?\s*ft|sqft)\)?\)?)"),
            ("property_age",r"(?:property\s+age|age\s+of\s+property)"),
            ("monthly_salary",r"(?:monthly\s+salary|gross\s+monthly\s+salary)"),
            ("salary",r"(?:annual\s+salary|annual\s+income|gross\s+income)"),
            ("other_income",r"other\s+income"),("deductions",r"(?:eligible\s+deductions|deductions)"),
            ("vehicle_cost",r"(?:vehicle\s+cost|purchase\s+cost|vehicle\s+value)"),("vehicle_age",r"vehicle\s+age"),
        ]
        for key,pattern in labeled:
            value,index=_number_from_label(lines,pattern)
            if value is not None:fields[key]=value;sources[key]=index
        for key,pattern in [("property_id",r"property\s+(?:id|no\.?|number)\s*[:#-]?\s*([A-Z0-9-]+)"),("registration_number",r"(?:vehicle\s+)?registration\s+(?:no\.?|number)\s*[:#-]?\s*([A-Z0-9-]+)"),("ward",r"ward\s*(?:no\.?|number|#)?\s*[:#-]?\s*(\d{1,4}(?:\s*[-–:]\s*[A-Z][\w ]*)?)"),("financial_year",r"financial\s+year\s*[:#-]?\s*([0-9]{4}\s*[-–/]\s*(?:20)?[0-9]{2})")]:
            m=re.search(pattern,text,re.I)
            if m:fields[key]=m.group(1).strip();sources[key]=next((i for i,x in enumerate(lines) if m.group(0).lower() in x.lower()),None)
        if re.search(r"\bowner\s*occupied|\bowner\b",lower):fields["occupancy"]="owner"
        elif re.search(r"\brented\b|\btenant\b",lower):fields["occupancy"]="rented"
        if re.search(r"\b(old regime|old tax regime)\b",lower):fields["regime"]="old"
        elif re.search(r"\b(new regime|new tax regime)\b",lower):fields["regime"]="new"
        fuel=re.search(r"\b(petrol|diesel|electric|cng)\b",lower)
        if fuel:fields["fuel_type"]=fuel.group(1)
        if category!="unknown":fields["tax_category"]=category
        if category!="unknown":sources["tax_category"]=next((i for i,line in enumerate(lines) if re.search(CATEGORIES[category],line,re.I)),None)
    if not (category=="property" and line_regions):
        confidences={}
        for key,index in sources.items():
            confidences[key]=(round(float(line_confidences[index]),4) if line_confidences and index is not None and index<len(line_confidences) else None)
    return category,fields,confidences

def extract_fields(text: str) -> tuple[str,dict]:
    """Backward-compatible tuple API used by callers and tests."""
    category,fields,_=extract_fields_detailed(text)
    return category,fields

def verify_calculation(category: str, fields: dict, reference_amount: float|None=None, reference_record: dict|None=None) -> dict:
    """Compare extracted receipt arithmetic and, when available, a reference.

    OCR success alone is never proof of correctness. A BBMP receipt without a
    matching record remains manual review even if its internal arithmetic ties.
    """
    if category=="property" and any(k in fields for k in ("property_tax","total_tax","net_tax_paid")):
        checks=[]
        def check(name,actual,expected):
            if actual is not None and expected is not None:
                difference=round(float(actual)-float(expected),2)
                checks.append({"name":name,"actual":round(float(actual),2),"expected":round(float(expected),2),"difference":difference,"passed":abs(difference)<=0.01})
        if fields.get("property_tax") is not None and fields.get("cesses") is not None:
            check("property_tax_plus_cesses_equals_total_tax",fields.get("total_tax"),fields["property_tax"]+fields["cesses"])
        if fields.get("balance_tax_paid") is not None and fields.get("net_tax_paid") is not None:
            check("balance_paid_matches_net_paid",fields["balance_tax_paid"],fields["net_tax_paid"])
        if fields.get("total_tax") is not None and fields.get("net_tax_paid") is not None:
            component_keys=("rebate","penalty","interest","swm_cess")
            if all(fields.get(key) is not None for key in component_keys):
                expected=fields["total_tax"]-float(fields["rebate"])+float(fields["penalty"])+float(fields["interest"])+float(fields["swm_cess"])
                check("net_paid_components",fields["net_tax_paid"],expected)
        required_receipt_fields=("property_tax","cesses","total_tax","rebate","penalty","interest","swm_cess","net_tax_paid")
        missing=[key for key in required_receipt_fields if fields.get(key) is None]
        failed=[c for c in checks if not c["passed"]]
        reference_available=reference_amount is not None
        reference_difference=round(float(fields.get("amount",0))-float(reference_amount),2) if reference_available and fields.get("amount") is not None else None
        if reference_available:
            check("receipt_amount_matches_reference",fields.get("amount"),reference_amount)
            failed=[c for c in checks if not c["passed"]]
        status="Requires manual review" if failed else "Missing information" if missing else "Requires manual review" if not reference_available else "Verified"
        # Receipt arithmetic differences are advisory and should not be treated
        # as proof the source receipt is incorrect.
        if failed:status="Requires manual review"
        return {"status":status,"expected_values":{"reference_available":reference_available,"reference_status":"matched" if reference_available else "no matching reference record available","reference_amount":round(float(reference_amount),2) if reference_available else None,"arithmetic_checks":checks,"calculated_net_paid":next((c["expected"] for c in checks if c["name"]=="net_paid_components"),None),"receipt_amount":fields.get("amount")},"differences":{"arithmetic":failed,"receipt_minus_reference":reference_difference},"missing_fields":missing,"calculation":None,"explanation":("A receipt arithmetic difference needs manual review; the displayed values alone do not establish an incorrect receipt. " if failed else "The receipt is missing fields needed for arithmetic validation. " if missing else "Receipt fields were extracted, but no matched application, receipt, or property reference is available. ")+"OCR and arithmetic checks are advisory, not an official tax assessment."}
    required={"property":["built_up_area"],"income":["salary"],"professional":["monthly_salary"],"vehicle":["vehicle_cost"]}
    missing=[] if reference_amount is not None else [key for key in required.get(category,[]) if fields.get(key) in (None,"")]
    bill=fields.get("amount")
    if bill in (None,""):missing.append("amount")
    if category not in required:missing.append("tax_category")
    if missing:return {"status":"Missing information","expected_values":None,"differences":None,"missing_fields":sorted(set(missing)),"explanation":"Add the missing values or correct the extracted fields, then run the calculation check."}
    try:calculation=calculate(category,fields)
    except (ValueError,TypeError):return {"status":"Missing information","expected_values":None,"differences":None,"missing_fields":["valid_calculation_inputs"],"explanation":"The extracted fields need correction before a calculation can be compared."}
    expected=reference_amount if reference_amount is not None else calculation["final_amount"]
    difference=round(float(bill)-float(expected),2);tolerance=max(1.0,float(expected)*.01)
    status="Potential discrepancy" if abs(difference)>tolerance else "Verified" if reference_amount is not None else "Requires manual review"
    compared_to="matched saved assessment" if reference_amount is not None else "simulated calculation (not a reference record)"
    return {"status":status,"expected_values":{"expected_amount":round(float(expected),2),"calculated_tax":calculation["final_amount"],"bill_amount":round(float(bill),2),"compared_to":compared_to,"reference_available":reference_amount is not None},"differences":{"bill_minus_expected":difference,"tolerance":round(tolerance,2)},"missing_fields":[],"calculation":calculation,"explanation":f"Bill amount compared with {compared_to}. This is an advisory arithmetic check, not an official assessment or fraud finding."}
