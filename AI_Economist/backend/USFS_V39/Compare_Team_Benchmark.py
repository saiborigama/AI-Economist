"""Compare independently supplied numerical benchmark after forecasting. Never imported by engine."""
import argparse,csv,json
from pathlib import Path
from Output_Report import rows,write_csv
p=argparse.ArgumentParser();p.add_argument('run');p.add_argument('benchmark');a=p.parse_args();out=Path(a.run);r=json.loads((out/'results/Forecast_Report.json').read_text(encoding='utf-8'));b=rows(a.benchmark);f=r['forecast'];target=r['request']['category'];assert len(b)==len(f) and len({x['month'] for x in b})==len(f),'Benchmark month count/duplicates';assert all(x['target'].strip().casefold()==target.casefold() and x['source'].strip() and x['approved_by'].strip() for x in b),'Benchmark scope/source/approval missing';m={x['month']:x for x in b};assert set(m)=={x['month'] for x in f},'Benchmark months differ';rr=[]
for x in f:
 q=m[x['month']];v=int(q['team_forecast_units']);assert v>=0;rr.append(dict(month=x['month'],engine_units=x['baseline_units'],team_units=v,difference_units=x['baseline_units']-v,team_source=q['source'],approved_by=q['approved_by']))
write_csv(out/'results/Team_Benchmark_Comparison.csv',list(rr[0]),rr);print(json.dumps(rr,indent=2))
