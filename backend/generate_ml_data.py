"""Generate a deterministic, clearly synthetic multi-year payment panel."""
from __future__ import annotations

import csv
from pathlib import Path
import numpy as np

ROOT=Path(__file__).parent
OUT=ROOT/"data"/"ml"/"payment_behavior_history.csv"
CATEGORIES=("property","income","professional","vehicle")
YEARS=("2017-18","2018-19","2019-20","2020-21","2021-22","2022-23","2023-24","2024-25")

def _assessed_amount(rng:np.random.Generator,category:str)->float:
    params={"property":(9.8,.62),"income":(11.0,.82),"professional":(7.05,.40),"vehicle":(10.65,.70)}
    mu,sigma=params[category]
    return round(float(np.clip(rng.lognormal(mu,sigma),300,900000)),2)

def generate(path:Path=OUT,seed:int=20261206,taxpayer_count:int=240)->int:
    rng=np.random.default_rng(seed)
    rows=[]
    for person in range(1,taxpayer_count+1):
        taxpayer_id=f"SYN-TX-{person:04d}"
        category=CATEGORIES[(person-1)%len(CATEGORIES)]
        latent_risk=float(rng.beta(2.0,2.0))
        history=[]
        for year_index,financial_year in enumerate(YEARS):
            count=len(history)
            average_delay=float(np.mean([max(event["delay"],0) for event in history])) if count else 0.0
            late_frequency=float(np.mean([event["late"] for event in history])) if count else 0.0
            outstanding=float(sum(event["outstanding"] for event in history))
            consistency=float(np.mean([event["consistent"] for event in history])) if count else 0.5
            assessed=_assessed_amount(rng,category)
            arrears_ratio=min(outstanding/max(assessed,1),4.0)
            # The label uses only the pre-existing history plus a taxpayer-level
            # latent propensity. Current-year payment outcomes are generated
            # after the feature row and are never included in model inputs.
            logit=-2.25 + .020*average_delay + 2.45*late_frequency + .78*arrears_ratio -1.05*(consistency-.5) + 1.15*latent_risk
            probability=1/(1+np.exp(-logit))
            late=int(rng.random()<probability)
            unpaid=int(late and rng.random()<(.06+.16*latent_risk))
            delay=int(rng.integers(7,96)) if late else -int(rng.integers(0,31))
            if unpaid:delay=max(delay,90)
            paid=0.0 if unpaid else round(assessed*(1-rng.uniform(0,.04) if late else 1-rng.uniform(0,.008)),2)
            current_outstanding=round(max(assessed-paid,0),2)
            rows.append({
                "taxpayer_id":taxpayer_id,"financial_year":financial_year,"tax_category":category,
                "assessed_amount_inr":assessed,"amount_paid_inr":paid,"days_after_due_date":delay,
                "outstanding_dues_inr":round(outstanding,2),"average_payment_delay_days":round(average_delay,2),
                "previous_late_payment_frequency":round(late_frequency,4),
                "previous_outstanding_dues_inr":round(outstanding,2),
                "payment_consistency":round(consistency,4),"history_years":count,
                "late_payment":late,"synthetic_label":"SYNTHETIC"
            })
            history.append({"delay":delay,"late":late,"outstanding":current_outstanding,"consistent":int(not late and not unpaid)})
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("w",newline="",encoding="utf-8") as file:
        writer=csv.DictWriter(file,fieldnames=list(rows[0]),lineterminator="\n")
        writer.writeheader();writer.writerows(rows)
    return len(rows)

if __name__=="__main__":
    print(f"Wrote {generate()} SYNTHETIC payment-history rows to {OUT}")
