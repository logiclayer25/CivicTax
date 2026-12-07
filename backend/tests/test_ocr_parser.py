from app.ocr import extract_fields_detailed, parse_bbmp_property_receipt, parse_bbmp_property_receipt_regions, verify_calculation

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

def test_spatial_bbmp_table_parser_associates_neighbouring_label_and_cell_values():
    def box(text,x,y,w=90,h=24,confidence=.95):
        return {"text":text,"confidence":confidence,"box":[[x,y],[x+w,y],[x+w,y+h],[x,y+h]]}
    regions=[
        box("2024-2025",154,227),box("Application No",290,246),box("1600372077",538,227,170),
        box("Ward No & Name as declared",800,258,240),box("82-Garudacharpalya",1084,224,210),
        box("Receipt No.",147,409),box("24251312530",363,392,240),box("Date:",608,409),box("16-04-2024",841,392),
        box("Owner's",147,544),box("S RAMESH KUMAR AND DEVIB",350,521,300),box("Name:",147,568),
        box("Property Address:",806,536),box("NO 30 SHETTY LAYOUT Garudachar Palya",1047,504,400),box("Main Road,,",1195,534),
        box("Old PID No/",1489,498),box("97",1747,519),
        box("Property Tax",309,786),box("1862.40",326,843),box("Cesses",501,779),box("484.22",489,843),
        box("Total Tax",638,786),box("2346.62",636,845),box("Rebate Availed",759,800),box("117.33",787,843),
        box("Penalty",930,784),box("0.00",943,845),box("Interest",1071,784),box("0.00",1088,845),
        box("SWM Cess",1210,800),box("120.00",1227,845),box("Net Tax to be",1346,731),box("Paid",1380,809),
        box("2349.00",1365,845),box("Balance Tax",1641,788),box("Paid",1670,809),box("2349.00",1653,845),
    ]
    fields,confidences=parse_bbmp_property_receipt_regions(regions)
    assert fields["application_number"]=="1600372077"
    assert fields["receipt_number"]=="24251312530"
    assert fields["ward"]=="82 - Garudacharpalya"
    assert fields["owner"]=="S RAMESH KUMAR AND DEVI B"
    assert fields["property_address"]=="NO 30 SHETTY LAYOUT Garudachar Palya Main Road,,"
    assert fields["old_pid"]=="97"
    assert fields["property_tax"]==1862.40 and fields["total_tax"]==2346.62
    assert fields["net_tax_paid"]==2349.0 and fields["balance_tax_paid"]==2349.0
    assert 0 < confidences["application_number"] <= 1
