"""No API, MySQL, network, or real sales forecasting needed for these contract tests."""
import copy,json,threading,tempfile
from pathlib import Path
from openpyxl import load_workbook
import server,public_research
from source_names import source_name
from client_qualification import diagnostics,comparison
from client_files import export_forecast
from client_industry import format_industry
from Integrated_X_Gate import projection_summary
def main():
    test=server.load_result(server.ROOT/'industry'/'baseline','Activa')
    r=test['report'];r['common_x_variables']=[]
    r['qualification_detail']={'variables':[{'variable':'Loans','column':2,'tested_sets':2,'qualified_sets':0,'reasons':{'Did not improve on historical-sales tuning benchmark':2},'best_set':{'candidate':'M22|ARDL|THEME','tuning_WAPE_pct':9,'Y_only_WAPE_pct':8},'descriptive_relationship':{'correlation':.6,'lag_months':2,'transformation':'Annual unit change'}},{'variable':'Fuel','column':3,'tested_sets':0,'qualified_sets':0}]}
    test['logic']={'all_assessments':[{'variable':'Loans','column_id':2,'relevance':'HIGH','direction':'POSITIVE','lag_months':2},{'variable':'Fuel','column_id':3,'relevance':'HIGH'}],'policy':'AUTOMOBILE_LOGIC_GATE_2'}
    d=diagnostics(test);assert d[0]['best_set_wape']==9 and 'benchmark' in d[0]['reason'];assert 'not established' in d[1]['reason']
    assert len(comparison(test)[0])==20
    assert source_name('https://www.autocarindia.com/article')=='Autocar India'
    quote='On November 15, 2026, the manufacturer announced a national financing campaign with 5% cashback.'
    raw={'candidates':[{'finishReason':'STOP','content':{'parts':[{'text':quote}]},'groundingMetadata':{'groundingChunks':[{'web':{'uri':'https://www.hdfc.bank.in/public-offer','title':'HDFC Bank'}}],'groundingSupports':[{'segment':{'text':quote,'endIndex':len(quote)},'groundingChunkIndices':[0]}]}}]}
    evidence=public_research.grounded_evidence(raw);assert evidence and evidence[0]['source_names']['https://www.hdfc.bank.in/public-offer']=='HDFC Bank'
    bad=copy.deepcopy(raw);bad['candidates'][0].pop('groundingMetadata');assert public_research.grounded_evidence(bad) is None
    months=[f['month'] for f in r['forecast']]
    def fake_assess(system,facts):
        e=facts['evidence'][0]
        return {'assessments':[{'id':e['id'],'quote':quote,'relevance':'DIRECT','driver':'FINANCE','scope':'NATIONAL','direction':'POSITIVE','overlap':'NO','reason':'Lower acquisition cost supports demand.','assumption':'Illustrative small incremental support during campaign.','event_key':'financing november 2026','observation_date':'2026-11-15','quantitative_support':True,'effects':{m:[0,.5,1.] if m=='2026-11' else [0,0,0] for m in months}}]}
    sc=public_research.fallback_scenario(test,threading.Event(),lambda:None,search_call=lambda s,f:evidence,assess_call=fake_assess,authorized=True,as_of='2026-12-17')
    assert sc and sc['status']=='COMPLETE' and sc['selected_ids'] and sc['revised_total_units']>r['total_units']
    test['dynamic_industry']=sc;txt=format_industry(test,server.table,server.fmt);assert 'HDFC Bank' in txt and 'Source 1' not in txt
    chart=server.forecast_chart(test);assert chart and len(chart['summary']['models'])==20 and any(s.get('kind')=='industry' for s in chart['series'])
    assert 'Recorded qualification reason' in server.explain(test,'logic')
    assert public_research.fallback_scenario(test,threading.Event(),lambda:None,authorized=False) is None
    with tempfile.TemporaryDirectory() as tmp:
        out=Path(tmp)/'forecast.xlsx';export_forecast(test,out);w=load_workbook(out,read_only=True)
        assert {'Core 20 models','All model configurations','Variable qualification','Industry evidence'}.issubset(w.sheetnames);w.close()
    assert projection_summary([{'component':'X','variable':'Loans','actual':2,'forecast':4,'seasonal_naive':3}])[0]['passed'] is False
    print('PASS_CLIENT_INTELLIGENCE: factual diagnostics, Core20 rows, grounded fallback, named publications, scenario arithmetic, chart and workbook')
if __name__=='__main__':main()
