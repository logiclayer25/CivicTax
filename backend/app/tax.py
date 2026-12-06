from datetime import date

RULE_NOTICE = "SIMULATED demonstration calculation; not an official government assessment. Verify applicable rules with the authority."

def calculate(category: str, data: dict) -> dict:
    """Transparent demo formulas. Rates are deliberately labeled simulated."""
    if category == "property":
        area = max(0, float(data.get("built_up_area", 0)))
        rate = float(data.get("annual_rate_per_sqft", 12))
        age = max(0, int(data.get("property_age", 0)))
        occupancy_factor = 0.8 if data.get("occupancy") == "owner" else 1.0
        original = area * rate * max(0.6, 1 - min(age, 40) * .01) * occupancy_factor
    elif category == "income":
        income = max(0, float(data.get("salary", 0)) + float(data.get("other_income", 0)))
        regime = str(data.get("regime", "new")).lower()
        if regime not in ("old", "new"): raise ValueError("regime must be old or new")
        deductions = min(income, max(0, float(data.get("deductions", 0)))) if regime == "old" else 0.0
        taxable = max(0, income - deductions)
        slabs = [(250000,0),(500000,.05),(1000000,.20),(float("inf"),.30)] if regime=="old" else [(300000,0),(700000,.05),(1000000,.10),(1200000,.15),(1500000,.20),(float("inf"),.30)]
        original=0.0; lower=0.0
        for upper,rate in slabs:
            original+=max(0,min(taxable,upper)-lower)*rate
            lower=upper
            if taxable<=upper:break
        original *= 1.04
    elif category == "professional":
        salary = max(0, float(data.get("monthly_salary", 0)))
        original = 200 if salary >= 25000 else (150 if salary >= 15000 else 0)
    elif category == "vehicle":
        cost = max(0, float(data.get("vehicle_cost", 0)))
        age = max(0, int(data.get("vehicle_age", 0)))
        original = cost * .13 * max(.5, 1 - age * .03)
    else:
        raise ValueError("Unknown tax category")
    breakdown={"base_tax": round(original, 2)}
    if category=="income":breakdown.update({"taxable_income":round(taxable,2),"regime":regime,"eligible_deductions_applied":round(deductions,2)})
    if category=="professional":breakdown.update({"monthly_deduction":round(original,2),"annual_estimate":round(original*12,2)})
    return {"category": category, "original_tax": round(original, 2), "rebate": 0.0, "interest": 0.0,
            "penalty": 0.0, "final_amount": round(original, 2), "rule_status": "SIMULATED",
            "notice": RULE_NOTICE, "breakdown": breakdown}

def simulate_payment(amount: float, scenario: str) -> dict:
    rebate = interest = penalty = 0.0
    if scenario == "before_due": rebate = amount * .05
    elif scenario == "after_due": interest, penalty = amount * .01, amount * .02
    elif scenario != "on_due": raise ValueError("scenario must be before_due, on_due, or after_due")
    return {"original_tax": round(amount, 2), "rebate": round(rebate, 2), "interest": round(interest, 2),
            "penalty": round(penalty, 2), "final_amount": round(max(0, amount - rebate + interest + penalty), 2),
            "rule_status": "SIMULATED"}
