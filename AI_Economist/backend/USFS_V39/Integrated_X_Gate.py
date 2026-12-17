"""V3.4 tuning-only selection gate. Model formulas stay in their original engines.
All variant fits are checkpointed. A retained X model uses its tested fixed set.
"""
import csv,json,math,os
from pathlib import Path
from collections import defaultdict
from Checkpoint_Run import atomic, digest, Paused
import Progressive_Search as PS

TOL=1e-8

def wape(rows):
    den=sum(abs(float(r['actual'])) for r in rows)
    return 100*sum(abs(float(r['forecast'])-float(r['actual'])) for r in rows)/den if den>0 else None

def theme_lookup():
    c=json.loads((Path(__file__).parent/'Economic_Themes.json').read_text())
    import re
    from Forecast_By_Name import norm
    d={norm(n):k for k,ns in c['themes'].items() for n in ns}
    return lambda n:d.get(norm(re.sub(r' \[col \d+\]$','',n)),'Unmapped')

POLICY='V35_COMMON_X_COUNT_TUNING_GATE'

def common_anchor(anchor, minimum):
    """Rank on the first tuning origin only, pooling ordinal ranks across slots.
    A common set must fit the smallest original slot capacity. No fixed count.
    Search is bounded, not exhaustive over the full X universe.
    """
    if not anchor or any(not js for js in anchor.values()):
        raise ValueError('Missing nonempty anchor for one or more X slots')
    cap=min(map(len,anchor.values()))
    low=max(1,max(minimum(k) for k in anchor))
    if cap<low:raise ValueError('No shared model capacity')
    scores=defaultdict(float);coverage=defaultdict(int)
    for js in anchor.values():
        for r,j in enumerate(js,1):scores[j]+=1/r;coverage[j]+=1
    rank=sorted(scores,key=lambda j:(-coverage[j],-round(scores[j],12),j))
    return rank,cap,low

def variants(anchor, names, theme, minimum):
    rank,cap,low=common_anchor(anchor,minimum)
    full=rank[:cap]
    def mapping(js):return {k:list(js) for k in anchor}
    # Each feasible count tested; additionally test individual and theme ablations.
    yield 'COMMON_FULL',mapping(full)
    for count in range(low,cap):yield f'COMMON_COUNT_{count:03d}',mapping(rank[:count])
    for j in full:
        js=[v for v in full if v!=j]
        yield 'DROP_VARIABLE:'+str(j+2)+' '+names[j],mapping(js) if len(js)>=low else None
    for th in sorted({theme(names[j]) for j in full}):
        js=[v for v in full if theme(names[v])!=th]
        yield 'DROP_THEME:'+str(th),mapping(js) if len(js)>=low else None

def logical_variants(anchor, minimum):
    """Optional extra candidates only; never remove any original variant."""
    raw=os.environ.get('USFS_LOGIC_GUIDANCE')
    if not raw:return
    guidance=json.loads(raw)
    rank,cap,low=common_anchor(anchor,minimum)
    groups=[('LOGIC_HIGH',{'HIGH'}),('LOGIC_HIGH_MEDIUM',{'HIGH','MEDIUM'})]
    for label,levels in groups:
        js=[j for j in rank if guidance.get(str(j+2)) in levels]
        js.sort(key=lambda j:0 if guidance.get(str(j+2))=='HIGH' else 1)
        js=js[:cap]
        if len(js)>=low:yield label,{k:list(js) for k in anchor}

def projection_summary(rows):
    groups=defaultdict(list)
    for r in rows:groups[(r['component'],r['variable'])].append(r)
    out=[]
    for (component,variable),rr in sorted(groups.items()):
        valid=all(r['actual'] is not None and r['seasonal_naive'] is not None and r['forecast'] is not None for r in rr)
        mae=sum(abs(r['forecast']-r['actual']) for r in rr)/len(rr) if valid else None
        naive=sum(abs(r['seasonal_naive']-r['actual']) for r in rr)/len(rr) if valid else None
        ok=valid and mae<=naive+1e-10*max(1.,abs(naive))
        out.append(dict(component=component,variable=variable,cases=len(rr),MAE=mae,seasonal_naive_MAE=naive,passed=ok))
    return out

def gate(*,eligible,all_candidates,labels,is_x,original_rows,tune,dates,ms,H,names,theme,anchor_for,minimum,make_predict,journal,out,metrics,matched=None):
    """Screen all planned candidates. Original tuning WAPE is the first gate;
    every originally eligible X candidate enters a bounded common-set search. The original adaptive score is recorded, not used to discard potential common sets.
    Same tuning origins and Y actuals for every comparison. No holdout reads here.
    """
    out=Path(out);by={labels(s):(s,m) for s,m in eligible};rows=defaultdict(list)
    for r in original_rows:
        if r['window']=='TUNING':rows[r['candidate']].append(r)
    yonly=[(s,m) for s,m in eligible if not is_x(s)]
    if not yonly and any(is_x(s) for s,m in eligible):
        raise ValueError('X gate requires eligible Y-only comparator on identical tuning cases')
    best_y=min(yonly,key=lambda z:z[1]['WAPE_pct']) if yonly else None
    base=best_y[1]['WAPE_pct'] if best_y else None
    decisions=[];records=[];case_rows=[];future=[];effective=[];maps={};stability=[]
    expected=len(tune)*H
    def save():
        atomic(out/'x_gate_decisions.json',{'policy':POLICY,'best_y_only_candidate':labels(best_y[0]) if best_y else None,'best_y_only_WAPE_pct':base,'expected_tuning_cases':expected,'decisions':decisions})
        atomic(out/'x_gate_variants.json',records)
        atomic(out/'x_gate_selected_sets.json',maps)
        def table(name,rr,fields):
            p=out/name;tmp=p.with_suffix('.tmp')
            with tmp.open('w',newline='',encoding='utf-8') as f:
                w=csv.DictWriter(f,fields,extrasaction='ignore',lineterminator='\n');w.writeheader();w.writerows(rr)
            tmp.replace(p)
        table('x_gate_validation.csv',case_rows,['candidate','variant','origin','target','horizon','actual','forecast'])
        table('x_gate_future_x.csv',future,['candidate','variant','component','origin','horizon','x_month','variable','x_model','actual','forecast','seasonal_naive'])
        table('x_gate_stability.csv',stability,['candidate','origin','slot','anchor_variables','adaptive_variables','intersection_count','union_count','jaccard'])
    for s in all_candidates:
        cid=labels(s);original=by.get(cid);d={'candidate':cid,'uses_x':is_x(s),'original_tuning_WAPE_pct':original[1]['WAPE_pct'] if original else None,'status':None}
        if original is None:d['status']='ORIGINAL_TUNING_INELIGIBLE';decisions.append(d);continue
        if not is_x(s):d['status']='Y_ONLY_ELIGIBLE';effective.append(original);decisions.append(d);continue
        if matched:
            sibling=matched(s); d['matched_y_only_candidate']=labels(sibling) if sibling is not None else None
            sm=by.get(d['matched_y_only_candidate']);d['matched_y_only_WAPE_pct']=sm[1]['WAPE_pct'] if sm else None
        # Anchor selection comes from the first tuning origin's past-only fit.
        try:anchor=anchor_for(s,tune[0]);assert anchor and any(anchor.values()),'Empty X anchor'
        except Exception as e:d.update(status='REJECTED_ANCHOR',error=type(e).__name__+': '+str(e));decisions.append(d);continue
        if os.getenv('USFS_REQUIRE_LOGICAL_X')=='1':
            guidance=json.loads(os.getenv('USFS_LOGIC_GUIDANCE','{}'))
            anchor={slot:[j for j in js if guidance.get(str(j+2)) in ('HIGH','MEDIUM')] for slot,js in anchor.items()}
            if not anchor or any(not js for js in anchor.values()):
                d['status']='REJECTED_NO_LOGIC_APPROVED_X';decisions.append(d);continue
        d['anchor_origin']=ms(dates[tune[0]]);d['anchor']=anchor
        try:rank,cap,low=common_anchor(anchor,minimum)
        except ValueError as e:d.update(status='REJECTED_COMMON_CAPACITY',error=str(e));decisions.append(d);continue
        d.update(common_rank=rank,common_count_min=low,common_count_max=cap,common_anchor=rank[:cap])
        # Origin-by-origin stability, from actual original adaptive selections.
        for o in tune:
            try:ad=anchor_for(s,o)
            except Exception:continue
            for slot,js in anchor.items():
                a,b=set(rank[:cap]),set(ad.get(slot,[]));u=a|b
                stability.append(dict(candidate=cid,origin=ms(dates[o]),slot=slot,anchor_variables=json.dumps(js),adaptive_variables=json.dumps(ad.get(slot,[])),intersection_count=len(a&b),union_count=len(u),jaccard=len(a&b)/len(u) if u else 1.))
        best=None;seen={};full_wape=None
        def evaluate_variant(variant,mapping,origins):
            pred=make_predict(s,mapping,tune[0]);rr=[];xx=[];errors=[]
            for o in origins:
                def compute():
                    try:
                        vals,details,pre,projections=pred(o,False)
                        return {'rows':[dict(candidate=cid,variant=variant,origin=ms(dates[o]),target=ms(dates[o+h]),horizon=h,actual=float(pred.y[o+h]),forecast=float(v)) for h,v in enumerate(vals,1)],'future_x':projections,'error':None}
                    except Exception as e:return {'rows':[],'future_x':[],'error':type(e).__name__+': '+str(e)}
                rec=journal.get('X_GATE',cid+'|'+variant,ms(dates[o]),compute)
                rr.extend(rec['rows']);xx.extend(rec['future_x'])
                if rec['error']:errors.append({'origin':ms(dates[o]),'error':rec['error']})
            return rr,xx,errors
        planned=[]
        for variant,mapping in variants(anchor,names,theme,minimum):
            r={'candidate':cid,'variant':variant,'status':None,'fixed_set':mapping}
            if mapping is None:r['status']='NOT_APPLICABLE_MINIMUM_X';records.append(r);continue
            token=digest(mapping)
            if token in seen:r.update(status='DUPLICATE_FIXED_SET',equivalent_variant=seen[token]);records.append(r);continue
            seen[token]=variant;planned.append((variant,mapping,r))
        if PS.enabled():
            oo=PS.screen_origins(tune);scored=[]
            for variant,mapping,r in planned:
                rr,xx,errors=evaluate_variant(variant,mapping,oo)
                wm=wape(rr) if rr else None
                r.update(screen_WAPE_pct=wm,screen_cases=len(rr),screen_future_x_pass=all(x['passed'] for x in projection_summary(xx)))
                if not errors and len(rr)==len(oo)*H and wm is not None:scored.append((wm,len(next(iter(mapping.values()))),variant))
            # Retain the full anchor plus the strongest alternative and best
            # reduced-count set. Full tuning is still mandatory for each winner.
            winners={'COMMON_FULL'};ss=sorted(scored)
            winners.update(v for _,_,v in ss[:1])
            counts=[z for z in ss if z[2].startswith('COMMON_COUNT_')]
            if counts:winners.add(counts[0][2])
            for v,m,r in planned:
                if v not in winners:r['status']='SCREENED_OUT';records.append(r)
            planned=[z for z in planned if z[0] in winners]
        # Additional logical sets are evaluated after the original screen.
        # They cannot displace an original shortlist slot.
        active_tokens={digest(m) for _,m,_ in planned}
        for variant,mapping in logical_variants(anchor,minimum):
            token=digest(mapping)
            if token in active_tokens:continue
            active_tokens.add(token)
            planned.append((variant,mapping,{'candidate':cid,'variant':variant,'status':None,'fixed_set':mapping}))
        if low==1 and os.getenv('USFS_REQUIRE_LOGICAL_X')=='1':
            for j in rank[:3]:
                mapping={slot:[j] for slot in anchor};token=digest(mapping)
                if token in active_tokens:continue
                active_tokens.add(token);variant='LOGIC_SINGLE_'+str(j+2)
                planned.append((variant,mapping,{'candidate':cid,'variant':variant,'status':None,'fixed_set':mapping}))
        for variant,mapping,r in planned:
            rr,xx,errors=evaluate_variant(variant,mapping,tune)
            case_rows.extend(rr);future.extend(dict(candidate=cid,variant=variant,**x) for x in xx)
            m=metrics(rr) if rr else None;wm=m['WAPE_pct'] if m else None
            fm=projection_summary(xx);future_ok=all(x['passed'] for x in fm)
            ok=not errors and len(rr)==expected and wm is not None and wm<base-TOL and future_ok
            if variant=='COMMON_FULL':full_wape=wm
            r.update(common_count=len(next(iter(mapping.values()))),future_x_scope='PROJECTED_OR_JOINT_X' if fm else 'NO_UNKNOWN_X_INPUT_REQUIRED',status='ELIGIBLE_FIXED_X' if ok else 'REJECTED_FIXED_X',metrics=m,complete=len(rr)==expected and not errors,errors=errors,future_x_metrics=fm,future_x_pass=future_ok,delta_WAPE_vs_full_anchor_pp=wm-full_wape if wm is not None and full_wape is not None else None)
            records.append(r)
            if ok and (best is None or wm<best[1]['WAPE_pct']-TOL or (abs(wm-best[1]['WAPE_pct'])<=TOL and len(next(iter(mapping.values())))<len(next(iter(best[2].values()))))):best=(variant,m,mapping)
        if best:
            variant,m,mapping=best;maps[cid]={'variant':variant,'mapping':mapping,'anchor_index':tune[0],'common_variables':next(iter(mapping.values())),'common_count':len(next(iter(mapping.values())))};effective.append((s,m));d.update(status='QUALIFIED_FIXED_X',selected_variant=variant,effective_tuning_WAPE_pct=m['WAPE_pct'])
        else:d['status']='REJECTED_NO_QUALIFIED_FIXED_X'
        decisions.append(d)
        if os.environ.get('USFS_LOCAL_LEAN')!='1':save()
    save();atomic(out/'x_gate_effective_metrics.json',[{'candidate':labels(s),**m} for s,m in effective]);return effective,maps
