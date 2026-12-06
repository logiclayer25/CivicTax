import re
from .tax import calculate

CATEGORIES={
    "property":r"property\s+tax|property\s+bill|property\s+id",
    "income":r"income\s+tax|assessment\s+year|financial\s+year",
    "professional":r"professional\s+tax|pt\s+deduction",
    "vehicle":r"motor\s+vehicle|vehicle\s+tax|vehicle\s+registration|road\s+tax",
}

def parse_amount(raw: str) -> float:
    token=raw.replace(",", "").strip()
    if token.count(".")>1:
        parts=token.split(".")
        token="".join(parts[:-1])+(("."+parts[-1]) if len(parts[-1]) in (1,2) else parts[-1])
    elif token.count(".")==1:
        left,right=token.split(".")
        if len(right)==3: token=left+right
    return float(token)

def _number_after(pattern: str, text: str):
    match=re.search(pattern+r"\D{0,24}([0-9][0-9,.]*)",text,re.I)
    return parse_amount(match.group(1)) if match else None

def extract_fields(text: str) -> tuple[str,dict]:
    lower=text.lower()
    category=next((name for name,pattern in CATEGORIES.items() if re.search(pattern,lower)),"unknown")
    fields={}
    bill=_number_after(r"(?:amount(?:\s+due|\s+payable)?|total(?:\s+amount)?|tax\s+payable)",text)
    if bill is None:
        match=re.search(r"(?:₹|INR|Rs\.?\s*)([0-9][0-9,.]*)",text,re.I)
        bill=parse_amount(match.group(1)) if match else None
    if bill is not None:fields["amount"]=bill
    labeled=[
        ("built_up_area",r"(?:built[ -]?up\s+area|area)(?:\s*\(?(?:sq\.?\s*ft|sqft)\)?\)?)"),
        ("property_age",r"(?:property\s+age|age\s+of\s+property)"),
        ("monthly_salary",r"(?:monthly\s+salary|gross\s+monthly\s+salary)"),
        ("salary",r"(?:annual\s+salary|annual\s+income|gross\s+income)"),
        ("other_income",r"other\s+income"),
        ("deductions",r"(?:eligible\s+deductions|deductions)"),
        ("vehicle_cost",r"(?:vehicle\s+cost|purchase\s+cost|vehicle\s+value)"),
        ("vehicle_age",r"vehicle\s+age"),
    ]
    for key,pattern in labeled:
        value=_number_after(pattern,text)
        if value is not None:fields[key]=value
    for key,pattern in [("property_id",r"property\s+(?:id|no\.?|number)\s*[:#-]?\s*([A-Z0-9-]+)"),("registration_number",r"(?:vehicle\s+)?registration\s+(?:no\.?|number)\s*[:#-]?\s*([A-Z0-9-]+)"),("ward",r"ward\s*[:#-]?\s*([A-Z0-9-]+)"),("financial_year",r"financial\s+year\s*[:#-]?\s*([0-9]{4}[-–][0-9]{2,4})")]:
        match=re.search(pattern,text,re.I)
        if match:fields[key]=match.group(1)
    if re.search(r"\bowner\s*occupied|\bowner\b",lower):fields["occupancy"]="owner"
    elif re.search(r"\brented\b|\btenant\b",lower):fields["occupancy"]="rented"
    if re.search(r"\b(old regime|old tax regime)\b",lower):fields["regime"]="old"
    elif re.search(r"\b(new regime|new tax regime)\b",lower):fields["regime"]="new"
    fuel=re.search(r"\b(petrol|diesel|electric|cng)\b",lower)
    if fuel:fields["fuel_type"]=fuel.group(1)
    if category!="unknown":fields["tax_category"]=category
    return category,fields

def verify_calculation(category: str, fields: dict, reference_amount: float|None=None) -> dict:
    required={"property":["built_up_area"],"income":["salary"],"professional":["monthly_salary"],"vehicle":["vehicle_cost"]}
    missing=[] if reference_amount is not None else [key for key in required.get(category,[]) if fields.get(key) in (None,"")]
    bill=fields.get("amount")
    if bill in (None,""):missing.append("amount")
    if category not in required:missing.append("tax_category")
    if missing:
        return {"status":"Missing information","expected_values":None,"differences":None,"missing_fields":sorted(set(missing)),"explanation":"Add the missing values or correct the extracted fields, then run the calculation check."}
    try:calculation=calculate(category,fields)
    except (ValueError,TypeError):
        return {"status":"Missing information","expected_values":None,"differences":None,"missing_fields":["valid_calculation_inputs"],"explanation":"The extracted fields need correction before a calculation can be compared."}
    expected=reference_amount if reference_amount is not None else calculation["final_amount"]
    difference=round(float(bill)-float(expected),2)
    tolerance=max(1.0,float(expected)*.01)
    status="Verified" if abs(difference)<=tolerance else "Potential discrepancy"
    compared_to="saved assessment" if reference_amount is not None else "simulated calculation"
    return {"status":status,"expected_values":{"expected_amount":round(float(expected),2),"calculated_tax":calculation["final_amount"],"bill_amount":round(float(bill),2),"compared_to":compared_to},"differences":{"bill_minus_expected":difference,"tolerance":round(tolerance,2)},"missing_fields":[],"calculation":calculation,"explanation":f"Bill amount compared with {compared_to}. This is an advisory arithmetic check, not an official assessment or fraud finding."}
