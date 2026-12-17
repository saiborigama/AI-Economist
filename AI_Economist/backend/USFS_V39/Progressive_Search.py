"""V3.6 deterministic tuning-only screening; full V3.5 audit remains optional."""
import os
from collections import defaultdict
from Checkpoint_Run import atomic

def enabled():return os.environ.get('USFS_PROGRESSIVE')=='1'
def screen_origins(tune):
    return [tune[i] for i in sorted({round(k*(len(tune)-1)/2) for k in range(3)})]

def shortlist(specs,tune,assess,label,group,is_x,bench,out,limit=30):
    """Screen every candidate on a few spaced origins, then fully tune a diverse shortlist."""
    if not specs:return []
    # Three spaced origins give a quick but less noisy ranking than a single cut.
    # The complete tuning origins and untouched evaluation origins are still run
    # for the finalists, so screening never becomes the reported accuracy metric.
    oo=screen_origins(tune)
    scored=[]; records=[]
    for idx,s in enumerate(specs):
        m=assess(s,oo);records.append({'candidate':label(s),'screen_WAPE_pct':m['WAPE_pct'] if m else None,'screen_cases':m['cases'] if m else 0})
        if m:scored.append((m['WAPE_pct'],idx,s))
    buckets=defaultdict(list)
    for w,i,s in sorted(scored):buckets[(is_x(s),group(s))].append((w,i,s))
    # Protect benchmarks and model-family diversity before filling by screen WAPE.
    ranked=sorted(scored,key=lambda r:(r[0],r[1]))
    reserved=[r for r in ranked if bench(r[2])]
    buckets=defaultdict(list)
    for r in ranked:buckets[(is_x(r[2]),group(r[2]))].append(r)
    keep={r[2] for r in reserved[:3]}
    # Keep the best candidate per sufficiently represented model family.
    for bucket in sorted(buckets):
        if len(keep)>=limit:break
        if buckets[bucket]:keep.add(buckets[bucket][0][2])
    for _,_,s in ranked:
        if len(keep)>=limit:break
        keep.add(s)
    for r,s in zip(records,specs):r['shortlisted']=s in keep
    atomic(out/'progressive_screen.json',{'policy':'V37_PROGRESSIVE_2','screen_origin_indices':oo,'screened_count':len(specs),'shortlisted_count':len(keep),'candidates':records})
    print(f'Progressive screening: {len(specs)} screened on {len(oo)} origins; {len(keep)} shortlisted for full tuning',flush=True)
    return [s for s in specs if s in keep]
