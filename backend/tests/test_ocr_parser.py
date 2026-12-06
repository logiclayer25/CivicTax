from app.ocr import extract_fields_detailed, parse_bbmp_property_receipt, verify_calculation

BBMP_RECEIPT_TEXT = """BBMP PROPERTY TAX RECEIPT
Financial Year: 2024-2025
Application Number: 1600372077
Receipt No: 24251312530
Ward No. 82 - Garudacharpalya
Owner Name: S Ramesh Kumar and Devi B
Property Address: No 30 Shetty Layout, Garudachar Palya Main Road
Old PID: 97
Payment Date: 16-04-2024
Property Tax: 1862.40
Cesses: 484.22
Total Tax: 2346.62
Rebate: 117.33
Penalty: 0
Interest: 0
SWM Cess: 120
Net Tax Paid: 2349.00
Balance Tax Paid: 2349.00"""

def test_bbmp_receipt_parser_extracts_identifiers_and_labeled_amounts():
    category,fields,confidences=extract_fields_detailed(BBMP_RECEIPT_TEXT,[.93]*len(BBMP_RECEIPT_TEXT.splitlines()))
    assert category=="property"
    assert fields=={
        "application_number":"1600372077","receipt_number":"24251312530","financial_year":"2024-2025",
        "ward":"82 - Garudacharpalya","owner":"S Ramesh Kumar and Devi B",
        "property_address":"No 30 Shetty Layout, Garudachar Palya Main Road","old_pid":"97",
        "payment_date":"16-04-2024","property_tax":1862.40,"cesses":484.22,
        "total_tax":2346.62,"rebate":117.33,"penalty":0.0,"interest":0.0,
        "swm_cess":120.0,"net_tax_paid":2349.0,"balance_tax_paid":2349.0,
        "amount":2349.0,"tax_category":"property"
    }
    assert confidences["amount"]==.93

def test_bbmp_receipt_arithmetic_flags_29_paise_without_claiming_invalidity():
    fields,_=parse_bbmp_property_receipt(BBMP_RECEIPT_TEXT)
    result=verify_calculation("property",fields)
    assert result["status"]=="Requires manual review"
    assert result["expected_values"]["reference_available"] is False
    assert result["expected_values"]["reference_status"]=="no matching reference record available"
    checks={item["name"]:item for item in result["expected_values"]["arithmetic_checks"]}
    assert checks["property_tax_plus_cesses_equals_total_tax"]["passed"] is True
    assert checks["net_paid_components"]["expected"]==2349.29
    assert checks["net_paid_components"]["actual"]==2349.00
    assert checks["net_paid_components"]["difference"]==-0.29
    assert "incorrect receipt" in result["explanation"]

def test_bbmp_parser_does_not_use_an_unrelated_number_as_tax_amount():
    text="""BBMP Property Tax Receipt
Ward No. 9 - Example Ward
Old PID: 97
Application Number: 1234567890
Receipt Number: 9876543210
Owner Name: Example Owner"""
    fields,_=parse_bbmp_property_receipt(text)
    assert "amount" not in fields
    assert fields["ward"]=="9 - Example Ward"
    assert fields["old_pid"]=="97"

def test_generic_tax_bill_extraction_still_reads_labeled_amount():
    category,fields=extract_fields_detailed("Property Tax Bill\nAmount: INR 12500.00")[:2]
    assert category=="property"
    assert fields["amount"]==12500.0

def test_bbmp_parser_reads_adjacent_table_labels_on_one_ocr_line():
    text="Property Tax 1,862.40 Cesses 484.22 Total Tax 2,346.62"
    fields,_=parse_bbmp_property_receipt(text)
    assert fields["property_tax"]==1862.40
    assert fields["cesses"]==484.22
    assert fields["total_tax"]==2346.62
