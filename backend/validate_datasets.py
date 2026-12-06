import csv
from pathlib import Path

DATA=Path(__file__).parent/'data'
for category in ('property','income','professional','vehicle'):
    path=DATA/f'{category}_tax.csv'
    with path.open(newline='',encoding='utf-8') as f: rows=list(csv.DictReader(f))
    assert len(rows)==30,(category,len(rows))
    assert all(row.get('synthetic_label')=='SYNTHETIC' for row in rows)
    assert len(rows[0])>=2
    print(f'{path.name}: 30 rows, labeled SYNTHETIC')
