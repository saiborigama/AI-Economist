"""Export the actual retained pilot and its exact input variable register, not the rejected challenger."""
import csv,json,hashlib
from pathlib import Path
from openpyxl import load_workbook
from Forecast_By_Name import load_rows,norm
from Universal_Forecasting_Engine import read_input,ms
from Integrated_X_Gate import theme_lookup
ROOT=Path(__file__).resolve().parent

def read(p):return json.loads(Path(p).read_text(encoding='utf-8'))
def rows(p):
    with Path(p).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def write_csv(p,fields,data):
    with Path(p).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore',lineterminator='\n');w.writeheader();w.writerows(data)
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def lookup_target(target):
    rr=[r for r in rows(ROOT/'metadata/Target_Definitions.csv') if norm(r['target'])==norm(target)]
    if len(rr)>1:raise ValueError('Ambiguous target metadata: '+target)
    return rr[0] if rr else {'target':target,'geography':'UNKNOWN','sales_definition':'UNKNOWN (retail/wholesale/registrations not confirmed)','unit':'units (engine assumption; verify)','frequency':'Monthly (workbook)','source':'UNKNOWN','metadata_status':'UNCONFIRMED'}
def export(run, prompt=None, pilot_override=None, summary_override=None):
    run=Path(run);base=run/'baseline';summary=read(run/'baseline_summary.json');f=read(base/'forecast.json');source=summary['pilot_source'];retained_legacy=source=='INCUMBENT_PILOT' or f['selected_candidate'].startswith('LEGACY|')
    pilot=read(base/'legacy_42_results/forecast.json') if retained_legacy else f
    if pilot_override is not None:pilot=pilot_override;summary=summary_override;retained_legacy=False
    final=summary['pilot_forecast'];y,x,names,dates,info=read_input(base/'selected_input.xlsx');lag=read(ROOT/'Expanded_Config.json')['predictor_availability_lag_months']
    meta=lookup_target(info['target']);dd=rows(ROOT/'metadata/Data_Dictionary.csv');xd={int(r['column']):r for r in dd if r['sheet']=='X-VARIABLES'}
    for j,n in enumerate(names):
        original=info['predictor_header_map'][j]['original']; prior=xd.get(j+2,{})
        if prior.get('original_name')!=original or prior.get('canonical_name')!=n:
            candidates=[v for v in dd if v['sheet']=='X-VARIABLES' and v['original_name']==original]
            prior=candidates[0] if len(candidates)==1 else {}
        xd[j+2]={**{k:'UNKNOWN' for k in dd[0]},**prior,'sheet':'X-VARIABLES','column':j+2,'original_name':original,'canonical_name':n,'frequency':'Monthly (workbook)','metadata_status':prior.get('metadata_status','UNCONFIRMED')}
    def reg(model,fc,kind):
        drows=[];fixed=model.get('selected_fixed_x');selected= fixed.get('common_variables',[]) if fixed else []
        if model.get('ensemble_members'):
            for member in model['ensemble_members']:
                rr,_=reg(member['model'],fc,member['kind'])
                drows.extend({**r,'component':member['id']+'/'+r['component'],'component_weight':r['component_weight']*member['weight']} for r in rr)
            for h in range(1,len(fc)+1):
                if {r['source_column']-2 for r in drows if r['horizon']==h}!=set(selected):raise ValueError('Ensemble common X mismatch')
            return drows,selected
        def walk(details,component='MAIN',weight=1.):
            for d in details:
                if 'components' in d:
                    for i,c in enumerate(d['components']):yield from walk(c['details'],c['key'],weight*d.get('weights',[1.]*len(d['components']))[i])
                else:yield component,weight,d
        for comp,weight,d in walk(model['fit_details'],'LEGACY' if kind=='LEGACY' else 'MAIN'):
            if kind=='LEGACY':js=[names.index(n) for n in d.get('predictors',[])]
            else:js=[v['source_column']-2 for v in d.get('qualification',{}).get('selected',[])]
            if not js:continue
            if js!=selected:raise ValueError('Final fit does not match the qualified common X set')
            hlist=range(1,len(fc)+1) if d.get('horizon','ALL')=='ALL' else [int(d['horizon'])]
            for h in hlist:
                for k,j in enumerate(js):
                    known=len(dates)-1-lag;value=None;delta=None;xmonth=ms(dates[known]);typ='HISTORICAL_LAGGED_X';xmodel='NOT_REQUIRED';notes='Direct model uses the latest known X at origin.'
                    matrix=d.get('future_X',d.get('future_X_model_inputs'));joint=d.get('joint_x_forecasts');delay=d.get('ARDL_X_delay_months',lag)
                    if matrix is not None or joint is not None:
                        pos=len(dates)-1+h-delay;xmonth=ms(dates[0]+pos)
                        if joint is not None and k<len(joint[h-1]):value=joint[h-1][k];typ='JOINT_MODEL_X_FORECAST';notes='Joint delayed X prediction, not observed data.'
                        elif matrix is not None:
                            if comp=='NARDL' or (comp=='MAIN' and '|NARDL|' in model.get('selected_candidate','')):
                                # NARDL stores positive/negative cumulative transformations, not original X.
                                value=float(x[pos,j]) if pos<=known else float(x[pos-12,j]+__import__('numpy').median(x[known-5:known+1,j]-x[known-17:known-11,j]));typ='KNOWN_DELAYED_X' if pos<=known else 'SEASONAL_PROJECTED_X';notes='Raw delayed X before NARDL decomposition.'
                            else:
                                value=matrix[h-1][k];typ='KNOWN_DELAYED_X' if pos<=known else 'SEASONAL_PROJECTED_X';notes='Actual model input, observed only if within cutoff.'
                                if d.get('future_X_models'):
                                    xmodel=d['future_X_models'][k]['method'];typ='SAME_MONTH_FORECASTED_X';notes='Forecasted X for the sales target month; past-only X model contest.';delta=d['future_X_annual_changes'][h-1][k]
                    else:
                        value=float(x[known,j]);features=d.get('features',[])
                        if any(n.startswith(names[j]+'__') and ('annual_change' in n or 'yoy_units' in n) for n in features):delta=float(x[known,j]-x[known-12,j])
                    m=xd[j+2];drows.append(dict(month=fc[h-1]['month'],horizon=h,component=comp,component_weight=weight,source_column=j+2,variable=names[j],theme=theme_lookup()(names[j]),unit=m['unit'],source=m['source'],x_input_month=xmonth,x_input_type=typ,x_forecast_model=xmodel if xmodel!='NOT_REQUIRED' else ('EXISTING_MODEL_PROJECTION' if 'PROJECTED' in typ or 'FORECAST' in typ else xmodel),x_input_value=value,x_annual_change=delta,notes=notes))
        for h in range(1,len(fc)+1):
            actual={r['source_column']-2 for r in drows if r['horizon']==h}
            if actual!=set(selected):raise ValueError('Final month X register inconsistent with common X set')
        return drows,selected
    pr,ids=reg(pilot,final,'LEGACY' if retained_legacy else 'EXPANDED')
    out=run/'results';out.mkdir(exist_ok=True)
    fields=['month','horizon','component','component_weight','source_column','variable','theme','unit','source','x_input_month','x_input_type','x_forecast_model','x_input_value','x_annual_change','notes']
    write_csv(out/'Used_Variables.csv',fields,pr)
    write_csv(out/'Forecasted_X.csv',fields,[r for r in pr if 'PROJECTED' in r['x_input_type'] or 'FORECAST' in r['x_input_type']])
    forecast=[{**r,'selected_model':summary['pilot_candidate'],'x_count':len(ids),'x_variables':' | '.join(names[j] for j in ids),'promotion_gate':summary['promotion_gate']} for r in final]
    write_csv(out/'Forecast_Months.csv',['month','horizon','baseline_units','raw_units','preclip_units','selected_model','x_count','x_variables','promotion_gate'],forecast)
    hist=[{'month':ms(dates[i]),'actual_sales':int(y[i]),**{names[j]:float(x[i,j]) if __import__('numpy').isfinite(x[i,j]) else None for j in ids}} for i in range(len(y))]
    write_csv(out/'Historical_Used_Data.csv',['month','actual_sales',*[names[j] for j in ids]],hist)
    write_csv(out/'Used_Variable_Definitions.csv',list(dd[0]),[xd[j+2] for j in ids])
    # Do not mislabel rejected challenger as the pilot.
    if pilot_override is None and summary['promotion_gate'].startswith('NO_UPGRADE') and not f['selected_candidate'].startswith('LEGACY|'):
        cr,cids=reg(f,f['forecast'],'EXPANDED');write_csv(out/'Rejected_Challenger_Variables.csv',fields,cr)
        write_csv(out/'Rejected_Challenger_Forecast.csv',['month','horizon','baseline_units','raw_units','preclip_units'],f['forecast'])
    request={'original_prompt':prompt or 'Forecast '+info['target']+' sales for the next 3 months','category':info['target'],'geography':meta['geography'],'sales_definition':meta['sales_definition'],'sales_unit':meta['unit'],'frequency':meta['frequency'],'history_start':info['first_month'],'history_end':info['last_month'],'forecast_months':[r['month'] for r in final],'horizon_months':len(final),'workbook_sha256':summary.get('workbook_sha256',read(run/'run_identity.json')['input_sha256']),'metadata_status':'UNCONFIRMED' if meta['metadata_status']!='CONFIRMED' or any(xd[j+2]['metadata_status']!='CONFIRMED' for j in ids) else 'CONFIRMED','data_dictionary_sha256':sha(ROOT/'metadata/Data_Dictionary.csv'),'target_definitions_sha256':sha(ROOT/'metadata/Target_Definitions.csv'),'vintage_status':'UNKNOWN; historical revised data may differ from point-in-time data'}
    (out/'Forecast_Request.json').write_text(json.dumps(request,indent=2)+'\n',encoding='utf-8')
    comparison=f.get('approach_comparison',[])
    from Future_X_Models import approach
    pilot_approach=pilot['ensemble_approach'] if pilot_override is not None else ('HISTORICAL_X' if ids else 'Y_ONLY') if retained_legacy else approach(*pilot['selected_candidate'].split('|')[1:3],pilot.get('ardl_mode','KNOWN_ONLY'))
    write_csv(out/'Approach_Comparison.csv',['approach','status','candidate','tuning_WAPE_pct','tuning_cases','holdout_WAPE_pct','holdout_cases'],comparison)
    report={'selected_approach':pilot_approach,'approach_comparison':comparison,'challenger_future_x_holdout_metrics':f.get('challenger_future_x_holdout_metrics',[]),'challenger_future_x_holdout_pass':f.get('challenger_future_x_holdout_pass'),'future_x_challenger_decision':f.get('future_x_challenger_decision'),'request':request,'pilot_model':summary['pilot_candidate'],'promotion_gate':summary['promotion_gate'],'forecast':forecast,'total_units':sum(r['baseline_units'] for r in final),'common_x_count':len(ids),'common_x_variables':[names[j] for j in ids],'tuning_metrics':pilot['tuning_metrics'],'holdout_metrics':pilot['evaluation_metrics'],'statistical_benchmarks':pilot['evaluation_benchmarks'],'independent_team_benchmark':'NOT_SUPPLIED; compare after execution only','production_approved':False,'industry_adjustment_applied':False}
    (out/'Forecast_Report.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    lines=['USFS | Statistical baseline pilot (V3.7 core)','Target: '+info['target'],'Geography: '+meta['geography'],'Sales definition: '+meta['sales_definition'],'Model: '+summary['pilot_candidate'],'Selected approach: '+pilot_approach,'Promotion: '+summary['promotion_gate'],'Holdout WAPE: '+str(pilot['evaluation_metrics']['WAPE_pct'])+'%','Common X variables ('+str(len(ids))+'): '+(', '.join(names[j] for j in ids) or 'NONE - Y-only model'),'',*['%s: %s units'%(r['month'],format(r['baseline_units'],',')) for r in final],'Total: '+format(report['total_units'],','),'','Metadata: '+request['metadata_status'],'No industry adjustment; no production approval.','', 'Future-X challenger: '+str(f.get('future_x_challenger_decision',{}).get('status','NOT_AVAILABLE')),'Approach comparison (tuning WAPE; holdout only for preselected contenders):', *[r['approach']+': '+(str(r['tuning_WAPE_pct'])+'%' if r['tuning_WAPE_pct'] is not None else r['status']) for r in comparison]]
    (out/'Forecast_Report.txt').write_text('\n'.join(lines)+'\n',encoding='utf-8');return report
