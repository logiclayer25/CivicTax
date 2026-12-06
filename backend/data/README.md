# Synthetic dataset dictionary

Each CSV contains exactly 30 records; every row is marked `SYNTHETIC`. Records are invented for academic exercises and are not government records. Each file includes intentionally malformed examples: a missing last domain field at row 8, a malformed value at row 15, and a duplicate identifier at row 23.

* `property_tax.csv`: property ID, illustrative ward/zone, property type, occupancy, built-up area, age, usage classification, assessment value, synthetic label.
* `income_tax.csv`: synthetic taxpayer identifier, FY/AY, salary, other income, deductions, regime, advance tax and TDS, synthetic label.
* `professional_tax.csv`: synthetic employee/employer IDs, monthly salary, jurisdiction string, paid months and illustrative annual tax, synthetic label.
* `vehicle_tax.csv`: synthetic registration string, vehicle class/category, age, cost, fuel and registration date, synthetic label.

These rows do not cite or imply official rates. Anomalies are intended for validation, not accusations of misconduct.
