"""Offline contract and scenario tests; no service calls or numerical engine fits."""
import copy,json,tempfile,threading
from pathlib import Path
from openpyxl import load_workbook
import server,dynamic_industry,public_research,forecast_cache
from industry_scenario import infer_sector,observed_sales,proxy
from client_files import export_forecast
from source_names import source_name

def main():
    data=server.load_result(server.ROOT/'industry'/'baseline','Activa')
    r=data['report'];r['request'].update(category='Shine 125',history_end='2026-10',geography='UNKNOWN',sales_definition='UNKNOWN')
    months=['2026-11','2026-12','2027-01'];vals=[148321,119418,156482]
    r['forecast']=[{'month':m,'baseline_units':v,'horizon':i+1,'raw_units':float(v),'preclip_units':float(v)} for i,(m,v) in enumerate(zip(months,vals))];r['total_units']=sum(vals);r['common_x_variables']=[]
    data['history']=[{'month':'2025-11','actual_sales':'150000'},{'month':'2026-10','actual_sales':'160000'}];data['top30']=[]
    q='In November 2026, India two-wheeler registrations fell 8% YoY.'
    url='https://www.autopunditz.com/synthetic-test'
    evidence=[{'id':'grounded-1','rank':1,'category':'Industry research','report_date':'','title':'Auto Punditz','source_links':[url],'source_names':{url:'Auto Punditz'},'excerpt':q}]
    def fake_assess(system,facts):
        return {'assessments':[{'id':'grounded-1','quote':q,'relevance':'SECTOR','driver':'DEMAND','scope':'NATIONAL','direction':'NEGATIVE','overlap':'NO','reason':'Sector observation, not measured target effect.','assumption':'No direct incremental event contribution.','event_key':'november national registrations','observation_date':'2026-11-30','quantitative_support':False,'effects':{m:[0,0,0] for m in months}}]}
    rows=dynamic_industry.validate(fake_assess('',{}),evidence,months,'2026-12-17')
    assert not rows[0]['eligible'] and 'Evidence does not justify an incremental numeric assumption' in rows[0]['qualification_reasons']
    assert infer_sector('Shine 125')=='TWO WHEELERS'
    assert infer_sector('Test Bike',[{'relevance':'DIRECT','quote':'Test Bike is a motorcycle.','source_links':[url]}])=='TWO WHEELERS'
    assert infer_sector('Mystery') is None
    m=proxy(data,rows,'2026-12-17');assert m and m['effects']['2026-11'][1]<0 and abs(m['effects']['2026-11'][1])<=2
    denied=copy.deepcopy(rows);denied[0]['overlap']='POSSIBLE';assert proxy(data,denied,'2026-12-17') is None
    d=public_research.fallback_scenario(data,threading.Event(),lambda:None,search_call=lambda *a:evidence,assess_call=fake_assess,authorized=True,as_of='2026-12-17')
    assert d and d['selected_ids'] and d['revised_total_units']<r['total_units'] and r['total_units']==424221
    obs={'quote':'Shine 125 recorded 123,456 units in India in November 2026 (wholesale dispatches).','relevance':'DIRECT','scope':'NATIONAL','date_supported':True,'source_links':['https://www.autopunditz.com/synthetic-test','https://www.livemint.com/synthetic-test']}
    o=observed_sales(data,[obs],'2026-12-17');assert o and o[0]['units']==123456 and not o[0]['comparable']
    r['request'].update(geography='India',sales_definition='wholesale');o=observed_sales(data,[obs],'2026-12-17');assert o[0]['comparable']
    d['reported_observations']=o;data['dynamic_industry']=d
    chart=server.forecast_chart(data);s=chart['summary'];assert len(s['months'])==3 and s['observations'][0]['units']==123456 and s['industry_events'][0]['sources'][0]['name']=='Auto Punditz'
    assert source_name('https://thebikejunction.com/test')=='BikeJunction'
    with tempfile.TemporaryDirectory() as td:
        root=Path(td);w=root/'test.xlsx';export_forecast(data,w);wb=load_workbook(w,read_only=True);assert 'Reported sales observations' in wb.sheetnames and 'Industry evidence' in wb.sheetnames;wb.close()
        a=root/'chat-a';b=root/'chat-b';slot=root/'cache';key=forecast_cache.key_for('workbook','Shine 125',3,'auto',True,'package')
        assert key!=forecast_cache.key_for('different','Shine 125',3,'auto',True,'package')
        assert key!=forecast_cache.key_for('workbook','Shine 125',6,'auto',True,'package')
        for rel in forecast_cache.files('Shine 125'):
            p=a/rel;p.parent.mkdir(exist_ok=True,parents=True);p.write_text(json.dumps({'test':'validated'}))
        report={'reusable_qualification':True,'economic_intelligence':{'status':'LIVE'}}
        forecast_cache.publish(slot,a,'Shine 125',report)
        assert len(forecast_cache.restore(slot,b,'Shine 125'))==2
        for rel in forecast_cache.files('Shine 125'):assert (a/rel).read_bytes()==(b/rel).read_bytes()
        assert forecast_cache.restore(slot,b,'Shine 125')==[]
        assert not (b/'results').exists()
    print('PASS_INDUSTRY_DASHBOARD: sector proxy, gate reasons, comparable observations, named publications, dashboard, XLSX, dataset-scoped qualification reuse')
if __name__=='__main__':main()
