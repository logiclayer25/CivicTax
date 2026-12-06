import csv, random
from pathlib import Path
random.seed(42)
out=Path(__file__).parent/'data';out.mkdir(exist_ok=True)
spec={
 'property':(['property_id','ward','zone','property_type','occupancy','built_up_area_sqft','property_age_years','usage','assessment_value_inr'],lambda i:[f'PROP-{i:04}',random.choice(['Central','South','East','North']),random.choice(['A','B','C']),random.choice(['Apartment','Independent']),random.choice(['owner','rented']),random.randint(400,3500),random.randint(0,45),random.choice(['residential','commercial']),random.randrange(2000000,30000000,100000)]),
 'income':(['taxpayer_id','financial_year','assessment_year','annual_salary_inr','other_income_inr','eligible_deductions_inr','regime','advance_tax_inr','tds_inr'],lambda i:[f'SYN-{i:04}','2025-26','2026-27',random.randrange(300000,3000000,25000),random.randrange(0,200000,10000),random.randrange(0,250000,10000),random.choice(['old','new']),random.randrange(0,300000,10000),random.randrange(0,250000,10000)]),
 'professional':(['employee_id','employer_id','monthly_salary_inr','jurisdiction','months_paid','annual_tax_inr'],lambda i:[f'EMP-{i:04}',f'ORG-{random.randrange(1,15):03}',random.randrange(10000,150000,5000),'Karnataka',12,random.choice([0,1800,2400])]),
 'vehicle':(['registration_number','vehicle_class','registration_category','vehicle_age_years','vehicle_cost_inr','fuel_type','registration_date'],lambda i:[f'SYN-KA-{i:04}',random.choice(['two_wheeler','car','transport']),random.choice(['private','commercial']),random.randrange(0,16),random.randrange(50000,3000000,25000),random.choice(['petrol','diesel','electric']),f'{random.randrange(2010,2026)}-01-15'])}
for category,(headers,rowfn) in spec.items():
 with (out/f'{category}_tax.csv').open('w',newline='') as f:
  w=csv.writer(f,lineterminator='\n');w.writerow(headers+['synthetic_label'])
  rows=[rowfn(i) for i in range(1,31)]
  rows[7][-1:]=[''] # missing data anomaly
  rows[14][2]='-999' # invalid value anomaly
  rows[22][0]=rows[0][0] # duplicate ID anomaly
  for row in rows:w.writerow(row+['SYNTHETIC'])
