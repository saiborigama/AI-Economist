"""V3.9 bounded ensemble overlay. Reuses full tuning predictions, not holdout to fit weights."""
import math,json,time
from pathlib import Path
from types import SimpleNamespace
from collections import defaultdict
from Checkpoint_Run import atomic
from Output_Report import read,rows,write_csv,export
from Universal_Forecasting_Engine import read_input,ms,rounded,run as legacy_run
from Expanded_Forecast_By_Name import Pilot,IntegratedPilot,C,BYKEY,metrics,future_x_records,clean
from Integrated_X_Gate import projection_summary
from Future_X_Models import approach
from threadpoolctl import threadpool_limits
ROOT=Path(__file__).resolve().parent
POLICY='V39_BOUNDED_ENSEMBLE_1'
CAP=5
TOL=1e-8
HORIZON=max(1,min(12,int(__import__('os').environ.get('USFS_FORECAST_HORIZON','3'))))

def casekey(r):return (r['origin'],r['target'],int(r['horizon']))
def cases(rr):
    d={casekey(r):(float(r['actual']),float(r['forecast'])) for r in rr}
    if len(d)!=len(rr) or not all(math.isfinite(v) for a in d.values() for v in a):raise ValueError('Invalid or duplicate historical cases')
    return d

def score(members,weights,data):
    first=data[members[0]];keys=sorted(first)
    if not keys or any(set(data[m])!=set(keys) for m in members):raise ValueError('Nonidentical historical cases')
    result=[]
    for k in keys:
        a=first[k][0]
        if any(data[m][k][0]!=a for m in members):raise ValueError('Historical actual mismatch')
        result.append({'actual':a,'forecast':sum(w*data[m][k][1] for m,w in zip(members,weights))})
    return metrics(result)

def plans(pool,data):
    # Family diversity + exclude exact duplicate historical prediction vectors.
    family=set();seen=set();ids=[]
    for d in sorted(pool,key=lambda d:(d['tuning_metrics']['WAPE_pct'],d['id'])):
        cid=d['id'];vec=tuple(data[cid][k][1] for k in sorted(data[cid]))
        if d['family'] in family or vec in seen:continue
        family.add(d['family']);seen.add(vec);ids.append(cid)
        if len(ids)==CAP:break
    if len(ids)<2:return []
    lookup={r['id']:r for r in pool};result=[]
    for count in range(2,len(ids)+1):
        subset=ids[:count];w=[1/max(lookup[c]['tuning_metrics']['WAPE_pct'],1e-9) for c in subset];total=sum(w)
        for method,weights in [('SIMPLE_AVERAGE',[1/count]*count),('INVERSE_WAPE_WEIGHTED',[v/total for v in w])]:
            result.append({'method':method,'members':subset,'weights':weights,'tuning_metrics':score(subset,weights,data)})
    return result

def collect(run,names):
    base=run/'baseline';pool=[];comparison=[];data={}
    for engine,p in [('EXPANDED',base),('LEGACY',base/'legacy_42_results')]:
        prefix='LEGACY|' if engine=='LEGACY' else ''
        decisions={r['candidate']:r for r in read(p/'x_gate_decisions.json')['decisions']};maps=read(p/'x_gate_selected_sets.json');eff={r['candidate']:r for r in read(p/'x_gate_effective_metrics.json')};screen=read(p/'progressive_screen.json')['candidates'] if (p/'progressive_screen.json').exists() else []
        scr={r['candidate']:r for r in screen};tune=defaultdict(list);fixed=defaultdict(list);failures=defaultdict(list)
        for r in rows(p/'candidate_failures.csv'):failures[r['candidate']].append(r['error'])
        hold={r['candidate']:r for r in rows(p/'candidate_metrics.csv') if r['window']=='EVALUATION'}
        for r in rows(p/'validation.csv'):
            if r['window']=='TUNING':tune[r['candidate']].append(r)
        for r in rows(p/'x_gate_validation.csv'):
            if r['candidate'] in maps and r['variant']==maps[r['candidate']]['variant']:fixed[r['candidate']].append(r)
        for c in dict.fromkeys([*scr,*decisions]):
            d=decisions.get(c,{});s=scr.get(c,{});m=eff.get(c);cid=prefix+c;fx=maps.get(c);h=hold.get(c,{})
            comparison.append({'model':cid,'engine':engine,'screen_WAPE_pct':s.get('screen_WAPE_pct'),'shortlisted':s.get('shortlisted',c in decisions),'qualification':d.get('status','SCREENED_OUT' if s.get('screen_WAPE_pct') is not None else 'SCREEN_FAILED'),'original_tuning_WAPE_pct':d.get('original_tuning_WAPE_pct'),'effective_tuning_WAPE_pct':m['WAPE_pct'] if m else None,'historical_holdout_WAPE_pct':h.get('WAPE_pct'),'holdout_cases':h.get('cases'),'x_variables':' | '.join(names[j] for j in fx['common_variables']) if fx else '', 'fixed_variant':fx['variant'] if fx else None,'failure_count':len(failures[c]),'first_failure':failures[c][0] if failures[c] else d.get('error')})
            if not m:continue
            rr=cases(fixed[c] if fx else tune[c]);actual_score=score([cid],[1],{cid:rr})
            if len(rr)!=m['cases'] or abs(actual_score['WAPE_pct']-m['WAPE_pct'])>1e-7:raise ValueError('Effective tuning rows mismatch: '+cid)
            key=c.split('|')[0 if engine=='LEGACY' else 1];sel=c.split('|')[-1]
            # Group comparable model families across both engines, not just IDs.
            family=key.replace('ETS_ADD','ETS').replace('ARIMA_110','ARIMA').replace('SARIMA_011_011','SARIMA')
            if key.startswith('RIDGE'):family='RIDGE'
            if key.startswith('XGB'):family='XGB'
            if key.startswith('ELASTIC'):family='ELASTIC'
            family={'LAST':'LAST_MONTH','SEASONAL':'SEASONAL_NAIVE','RECENT':'SEASONAL_RECENT_CHANGE'}.get(family,family)
            ap=('HISTORICAL_X' if fx else 'Y_ONLY') if engine=='LEGACY' else approach(key,sel)
            pool.append({'id':cid,'engine':engine,'candidate':c,'family':family,'approach':ap,'selected_fixed_x':fx,'tuning_metrics':{k:v for k,v in m.items() if k!='candidate'}});data[cid]=rr
    return pool,comparison,data

class Fits:
    def __init__(self,run,horizon=None):
        self.horizon=HORIZON if horizon is None else int(horizon)
        if not 1<=self.horizon<=12:raise ValueError('Invalid ensemble horizon')
        self.run=run;self.work=run/'baseline/selected_input.xlsx';self.y,self.x,self.names,self.dates,self.info=read_input(self.work);self.cache={};self.scratch=run/'ensemble_scratch';self.scratch.mkdir(exist_ok=True)
        self.future_cache={}
    def fit(self,d,o,final=False):
        k=(d['id'],o,final)
        if k in self.cache:return self.cache[k]
        fixed=d.get('selected_fixed_x');target=self.info['target'];fx=[]
        if d['engine']=='LEGACY':
            model={'selected_candidate':d['candidate'],'selected_fixed_x':fixed};a=SimpleNamespace(workbook=str(self.work),horizon=self.horizon,refit_state=model,refit_origin=o)
            legacy_run(a,read(ROOT/'Universal_Config.json'),self.scratch,None);f=read(self.scratch/'forecast.json');v=[r['raw_units'] for r in f['forecast']];pre=[r['preclip_units'] for r in f['forecast']];details=f['fit_details']
        else:
            _,key,sel=d['candidate'].split('|');args=(self.y,self.x,self.names,self.dates,target,self.horizon,C['predictor_availability_lag_months'],'KNOWN_ONLY');p=IntegratedPilot(*args,mapping=fixed['mapping'],anchor_index=fixed['anchor_index']) if fixed else Pilot(*args);p.future_x_cache=self.future_cache
            v,details,pre=p.predict(key,o,sel,final)
            if o+self.horizon<len(self.y):fx=future_x_records(p,key,details,o)
        if len(v)!=self.horizon or not all(math.isfinite(float(z)) and z>=0 for z in v):raise ValueError('Invalid refit forecast')
        result={'selected_candidate':d['candidate'],'selected_fixed_x':fixed,'fit_details':details,'forecast':[{'month':ms(self.dates[o]+h),'horizon':h,'raw_units':float(v[h-1]),'preclip_units':float(pre[h-1]),'baseline_units':rounded(v[h-1])} for h in range(1,self.horizon+1)],'future_x_records':fx}
        self.cache[k]=clean(result);return self.cache[k]
    def holdout(self,d,origins):
        rr=[];xx=[]
        for o in origins:
            f=self.fit(d,o);xx.extend(f['future_x_records'])
            for r in f['forecast']:rr.append({'origin':ms(self.dates[o]),'target':r['month'],'horizon':r['horizon'],'actual':float(self.y[o+r['horizon']]),'forecast':r['raw_units']})
        projection=projection_summary(xx)
        return cases(rr),projection,all(r['passed'] for r in projection) and (d['approach']!='FORECASTED_X' or bool(projection))

def apply(run,prompt,stored=None):
    """The existing V3.8.1 result is the incumbent. Never select on holdout rankings."""
    start=time.monotonic();out=run/'results';base=run/'baseline';old=read(out/'Forecast_Report.json');fit=Fits(run,len(old['forecast']));lookup={};origins=[];qualification=stored is None
    with threadpool_limits(limits=1):
        if qualification:
            pool,comparison,data=collect(run,fit.names);lookup={d['id']:d for d in pool}
            prior=old['pilot_model'];inc={'method':'SINGLE_INCUMBENT','members':[prior],'weights':[1.0],'tuning_metrics':old['tuning_metrics'],'holdout_metrics':old['holdout_metrics'],'status':'RETAINED_INCUMBENT'}
            if prior not in lookup:raise ValueError('Incumbent not in qualified tuning pool')
            options=plans(pool,data);candidates=[inc,*options];chosen=inc
            # One tuning-selected challenger only. No holdout-based member/weight selection.
            best_single=min(d['tuning_metrics']['WAPE_pct'] for d in pool)
            viable=[v for v in options if v['tuning_metrics']['WAPE_pct']<min(best_single,inc['tuning_metrics']['WAPE_pct'])-TOL]
            for v in options:v['status']='NOT_SELECTED_ON_TUNING'
            benchmark=[v['WAPE_pct'] for v in old['statistical_benchmarks'].values() if v and v.get('WAPE_pct') is not None]
            audit=read(base/'data_audit.json');dateidx={ms(d):i for i,d in enumerate(fit.dates)};origins=[dateidx[s] for s in audit['evaluation_origins']]
            if viable:
                v=min(viable,key=lambda r:(r['tuning_metrics']['WAPE_pct'],len(r['members']),r['method']));v['status']='HOLDOUT_EVALUATION_FAILED'
                try:
                    hd={};checks={};ok=True
                    for cid in v['members']:
                        dd,xx,xok=fit.holdout(lookup[cid],origins);hd[cid]=dd;checks[cid]={'passed':xok,'metrics':xx};ok &= xok
                        hm=score([cid],[1.0],{cid:dd})
                        for row in comparison:
                            if row['model']==cid:row.update(ensemble_member_holdout_WAPE_pct=hm['WAPE_pct'],ensemble_member_holdout_cases=hm['cases'])
                    v['member_future_x_checks']=checks;v['holdout_metrics']=score(v['members'],v['weights'],hd)
                    if ok and len(benchmark)==3 and v['holdout_metrics']['WAPE_pct']<min([inc['holdout_metrics']['WAPE_pct'],*benchmark])-TOL:
                        v['status']='PROMOTED_ENSEMBLE_PILOT';inc['status']='REPLACED_BY_ENSEMBLE';chosen=v
                    else:v['status']='REJECTED_X_HOLDOUT' if not ok else 'REJECTED_Y_HOLDOUT'
                except Exception as e:v['error']=type(e).__name__+': '+str(e)
            # A weak incumbent is not production qualified. Optional fallback is a
            # preselected tuning benchmark, not the best ex-post holdout benchmark.
            if chosen is inc and len(benchmark)==3 and inc['holdout_metrics']['WAPE_pct']>min(benchmark)+TOL:
                bp=[d for d in pool if d['family'] in ('LAST_MONTH','SEASONAL_NAIVE','SEASONAL_RECENT_CHANGE')]
                if bp:
                    d=min(bp,key=lambda r:(r['tuning_metrics']['WAPE_pct'],r['id']));v={'method':'TUNING_SELECTED_BENCHMARK_FALLBACK','members':[d['id']],'weights':[1.0],'tuning_metrics':d['tuning_metrics'],'status':'FALLBACK_NOT_QUALIFIED'};candidates.append(v)
                    try:
                        hd,xx,ok=fit.holdout(d,origins);v['holdout_metrics']=score([d['id']],[1.0],{d['id']:hd})
                        if ok and v['holdout_metrics']['WAPE_pct']<=min(benchmark)+TOL and v['holdout_metrics']['WAPE_pct']<inc['holdout_metrics']['WAPE_pct']-TOL:
                            v['status']='PROMOTED_BENCHMARK_PILOT';inc['status']='REPLACED_BY_BENCHMARK';chosen=v
                    except Exception as e:v['error']=type(e).__name__+': '+str(e)
            # Lock one candidate of each input type on tuning before evaluating either.
            alternatives=[]
            for kind in ('Y_ONLY','ECONOMIC_X'):
                candidates_kind=[d for d in pool if bool(d.get('selected_fixed_x'))==(kind=='ECONOMIC_X')]
                if not candidates_kind:
                    alternatives.append({'kind':kind,'status':'NO_TUNING_QUALIFIED_CANDIDATE'});continue
                d=min(candidates_kind,key=lambda r:(r['tuning_metrics']['WAPE_pct'],r['id']))
                alt={'kind':kind,'candidate':d['id'],'tuning_WAPE_pct':d['tuning_metrics']['WAPE_pct'],'status':'HOLDOUT_FAILED',
                     'variables':[fit.names[j] for j in (d.get('selected_fixed_x') or {}).get('common_variables',[])]}
                try:
                    dd,xx,xok=fit.holdout(d,origins);hm=score([d['id']],[1.0],{d['id']:dd})
                    alt.update(holdout_WAPE_pct=hm['WAPE_pct'],holdout_cases=hm['cases'],future_x_pass=xok,future_x_metrics=xx,status='HOLDOUT_EVALUATED' if xok else 'FUTURE_X_NOT_QUALIFIED')
                except Exception as exc:alt['error']=type(exc).__name__+': '+str(exc)
                alternatives.append(alt)
            ya,xa=alternatives
            if xa.get('status')=='HOLDOUT_EVALUATED':
                xa['status']='QUALIFIED_ECONOMIC' if ya.get('status')=='HOLDOUT_EVALUATED' and xa['holdout_WAPE_pct']<ya['holdout_WAPE_pct']-TOL and len(benchmark)==3 and xa['holdout_WAPE_pct']<min(benchmark)-TOL else 'HOLDOUT_NOT_BETTER'
            state={'approach_alternatives':alternatives,'policy':POLICY,'pool':pool,'comparison':comparison,'candidates':candidates,'selected':chosen,'original_incumbent':prior,'best_single_tuning_WAPE_pct':best_single}
        else:
            state=stored;pool=state['pool'];comparison=state['comparison'];lookup={d['id']:d for d in pool};chosen=state['selected']
            if old['pilot_model']!=state['original_incumbent']:raise ValueError('Refit incumbent mismatch')
        finalfits={};forecastrows=[];origin=len(fit.y)-1
        top30=sorted(pool,key=lambda d:(d['tuning_metrics']['WAPE_pct'],d['id']))[:30]
        alts=state.get('approach_alternatives',[])
        alt_ids=[a['candidate'] for a in alts if a.get('status') in ('HOLDOUT_EVALUATED','QUALIFIED_ECONOMIC')]
        report_pool=list({d['id']:d for d in [*top30,*[lookup[c] for c in chosen['members']],*[lookup[c] for c in alt_ids]]}.values())
        for d in report_pool:
            cid=d['id'];fixed=d['selected_fixed_x'];names=[fit.names[j] for j in fixed['common_variables']] if fixed else []
            try:
                # The top-30 comparison pool gets final projections, without invented holdout metrics.
                f=fit.fit(d,origin,cid in chosen['members']);finalfits[cid]=f
                for r in f['forecast']:forecastrows.append({'model':cid,'approach':d['approach'],'x_count':len(names),'x_variables':' | '.join(names),'tuning_WAPE_pct':d['tuning_metrics']['WAPE_pct'],'status':'TUNING_QUALIFIED_FINAL_FIT','final_member':cid in chosen['members'],**r})
            except Exception as e:
                forecastrows.append({'model':cid,'approach':d['approach'],'x_count':len(names),'x_variables':' | '.join(names),'tuning_WAPE_pct':d['tuning_metrics']['WAPE_pct'],'status':'FINAL_FIT_FAILED: '+type(e).__name__+': '+str(e),'final_member':cid in chosen['members']})
        if any(cid not in finalfits for cid in chosen['members']):
            errors=[r['model']+': '+r['status'] for r in forecastrows if r['model'] in chosen['members'] and r['model'] not in finalfits]
            raise ValueError('Selected ensemble member final fit failed; no silent substitution: '+'; '.join(errors))
        # Single incumbent forecast must be unchanged by independent final refitting.
        prior=state['original_incumbent'];require_same=finalfits.get(prior)
        if require_same and any(abs(a['raw_units']-b['raw_units'])>1e-7 for a,b in zip(require_same['forecast'],old['forecast'])):raise ValueError('Incumbent refit disagrees with original forecast')
        if chosen['method']!='SINGLE_INCUMBENT':
            members=[finalfits[c] for c in chosen['members']];weights=chosen['weights'];ids=sorted({j for c in chosen['members'] for j in (lookup[c]['selected_fixed_x'] or {}).get('common_variables',[])})
            fc=[]
            for h in range(fit.horizon):
                v=sum(w*f['forecast'][h]['raw_units'] for w,f in zip(weights,members));pre=sum(w*f['forecast'][h]['preclip_units'] for w,f in zip(weights,members));fc.append({'month':members[0]['forecast'][h]['month'],'horizon':h+1,'raw_units':v,'preclip_units':pre,'baseline_units':rounded(v)})
            tag='ADAPTIVE|'+chosen['method'];model={'selected_candidate':tag,'selected_fixed_x':{'common_variables':ids} if ids else None,'ensemble_members':[{'id':c,'kind':lookup[c]['engine'],'weight':w,'model':f} for c,w,f in zip(chosen['members'],weights,members)],'ensemble_approach':'MIXED_ENSEMBLE' if len({lookup[c]['approach'] for c in chosen['members']})>1 else lookup[chosen['members'][0]]['approach'],'tuning_metrics':chosen['tuning_metrics'],'evaluation_metrics':chosen['holdout_metrics'],'evaluation_benchmarks':old['statistical_benchmarks'],'forecast':fc}
            summary={'pilot_source':'ADAPTIVE_ENSEMBLE','pilot_candidate':tag,'pilot_forecast':fc,'promotion_gate':chosen['status'],'workbook_sha256':old['request']['workbook_sha256']};export(run,prompt,pilot_override=model,summary_override=summary)
        report=read(out/'Forecast_Report.json');report['ensemble_selection']={'policy':POLICY,'selected':chosen,'original_incumbent':state['original_incumbent'],'best_single_tuning_WAPE_pct':state.get('best_single_tuning_WAPE_pct'),'comparison':state['candidates'],'qualification_time_metrics':True,'elapsed_seconds':round(time.monotonic()-start,2)}
        report['approach_alternatives']=[]
        for a in alts:
            b=dict(a);cid=b.get('candidate')
            if cid in alt_ids:
                if cid in finalfits:b['forecast']=finalfits[cid]['forecast']
                else:b['status']='FINAL_REFIT_FAILED'
            report['approach_alternatives'].append(b)
        atomic(out/'Forecast_Report.json',report)
        with (out/'Forecast_Report.txt').open('a',encoding='utf-8') as f:f.write('\nAdaptive selection: '+chosen['method']+' | '+chosen['status']+'\nMembers: '+', '.join(f'{c} ({w:.4f})' for c,w in zip(chosen['members'],chosen['weights']))+'\n')
        for r in comparison:r['final_member']=r['model'] in chosen['members']
        write_csv(out/'All_Model_Comparison.csv',['model','engine','screen_WAPE_pct','shortlisted','qualification','original_tuning_WAPE_pct','effective_tuning_WAPE_pct','historical_holdout_WAPE_pct','holdout_cases','x_variables','fixed_variant','failure_count','first_failure','ensemble_member_holdout_WAPE_pct','ensemble_member_holdout_cases','final_member'],comparison)
        write_csv(out/'Eligible_Model_Forecasts.csv',['model','approach','x_count','x_variables','tuning_WAPE_pct','status','final_member','month','horizon','raw_units','preclip_units','baseline_units'],forecastrows)
        write_csv(out/'Top_30_Model_Forecasts.csv',['rank','model','approach','x_variables','tuning_WAPE_pct','holdout_WAPE_pct','month','horizon','raw_units','baseline_units','selected_final_model'],[{'rank':i+1,'model':d['id'],'approach':d['approach'],'x_variables':' | '.join(fit.names[j] for j in (d['selected_fixed_x'] or {}).get('common_variables',[])),'tuning_WAPE_pct':d['tuning_metrics']['WAPE_pct'],'holdout_WAPE_pct':next((q.get('historical_holdout_WAPE_pct') for q in comparison if q['model']==d['id']),None),**fc,'selected_final_model':d['id'] in chosen['members']} for i,d in enumerate(top30) for fc in finalfits.get(d['id'],{}).get('forecast',[])])
        write_csv(out/'Ensemble_Comparison.csv',['method','status','model_count','members','weights','tuning_WAPE_pct','holdout_WAPE_pct','holdout_cases','error'],[{**r,'model_count':len(r['members']),'members':' | '.join(r['members']),'weights':json.dumps(r['weights']),'tuning_WAPE_pct':r['tuning_metrics']['WAPE_pct'],'holdout_WAPE_pct':r.get('holdout_metrics',{}).get('WAPE_pct'),'holdout_cases':r.get('holdout_metrics',{}).get('cases')} for r in state['candidates']])
        write_csv(out/'Model_Weights.csv',['model','weight','approach'],[{'model':c,'weight':w,'approach':lookup[c]['approach']} for c,w in zip(chosen['members'],chosen['weights'])])
        return state
