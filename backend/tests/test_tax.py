from app.tax import calculate, simulate_payment
import pytest

@pytest.mark.parametrize(('category','inputs'),[
 ('property',{'built_up_area':1200,'property_age':10,'occupancy':'owner'}),
 ('income',{'salary':1200000,'other_income':0,'deductions':100000}),
 ('professional',{'monthly_salary':30000}),
 ('vehicle',{'vehicle_cost':1000000,'vehicle_age':2})])
def test_calculators_return_simulated_amount(category,inputs):
    result=calculate(category,inputs)
    assert result['final_amount']>=0
    assert result['rule_status']=='SIMULATED'
    assert 'not an official' in result['notice']

def test_zero_property_and_income_are_zero():
    assert calculate('property',{})['final_amount']==0
    assert calculate('income',{})['final_amount']==0

def test_income_regimes_are_applied_and_reported():
    inputs={'salary':1200000,'other_income':0,'deductions':150000}
    old=calculate('income',{**inputs,'regime':'old'})
    new=calculate('income',{**inputs,'regime':'new'})
    assert old['breakdown']['regime']=='old' and old['breakdown']['eligible_deductions_applied']==150000
    assert new['breakdown']['regime']=='new' and new['breakdown']['eligible_deductions_applied']==0
    assert old['final_amount']!=new['final_amount']

def test_professional_tax_includes_annualized_amount():
    result=calculate('professional',{'monthly_salary':30000})
    assert result['breakdown']['monthly_deduction']==200
    assert result['breakdown']['annual_estimate']==2400

def test_payment_scenarios_are_distinguished():
    before=simulate_payment(1000,'before_due');on=simulate_payment(1000,'on_due');late=simulate_payment(1000,'after_due')
    assert before['final_amount']<on['final_amount']<late['final_amount']

def test_invalid_category():
    with pytest.raises(ValueError):calculate('bogus',{})
