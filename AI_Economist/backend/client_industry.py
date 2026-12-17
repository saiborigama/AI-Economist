"""Client display uses exact engine-calculated numbers and model-generated interpretations."""
import datetime as dt
import re
from source_names import links as publication_links

def format_industry(data,table,fmt):
    d=data.get('dynamic_industry')
    if not d:return ''
    if d['status']!='COMPLETE':
        status=d.get('status')
        msg={'LOCAL_ONLY':'Industry intelligence is not enabled for this request.','NO_DATABASE':'Industry research data was not connected.','DATE_MISMATCH':'The research date does not match the sales history.','INCOMPLETE':'Industry evidence could not be fully assessed.'}.get(status,'An industry scenario was not established.')
        return '### Industry outlook\n\n'+msg+' The statistical forecast remains the primary estimate.'
    rows=d['months'];selected=set(d['selected_ids']);assessments=d['assessments'];byid={r['id']:r for r in assessments}
    lines=['### Industry information and demand implications']
    # Normalized event IDs plus near-identical links/text; combine named references.
    def key(r):return str(r.get('event_key','')).casefold()
    ordered=[byid[i] for i in sorted(selected)]+sorted((r for r in assessments if r['id'] not in selected and r['relevance'] in ('DIRECT','SECTOR','INDIRECT')),key=lambda r:({'DIRECT':0,'SECTOR':1,'INDIRECT':2}[r['relevance']],r.get('retrieval_rank',999999),r['id']))
    seen=set();seen_links=set();shown=0
    for a in ordered:
        k=key(a)
        refs=set(a.get('source_links',[]))
        if k in seen or (refs and refs & seen_links and a['id'] not in selected):continue
        if a['id'] not in selected and shown>=7:continue
        seen.add(k);seen_links.update(refs);shown+=1
        if a.get('scenario_only'):
            lines += ['**Market demand and forecast revision.** '+a['reason']+' '+publication_links(a.get('source_links',[]),a.get('source_names'))]
        else:
            refs=[v for v in a.get('source_links',[]) if isinstance(v,str) and re.fullmatch(r'https?://[^\s()<>]+',v)]
            links=publication_links(refs,a.get('source_names'))
            lines += ['**'+a['driver'].replace('_',' ').title()+'.** '+a['reason']+(' '+links if links else '')]
    if not shown:lines+=['The available industry information does not establish an additional sales effect for this period.']
    if selected:
        lines+=['### Industry-informed outlook',f"Industry information considered through {d['as_of']}; actual sales available through {d['actuals_through']}.",table(['Month','Statistical forecast','Revision','Industry scenario'],[(v['month'],fmt(v['baseline_units']),f"{v['adjustment_pct_unrounded']:+.2f}%",fmt(v['revised_units'])) for v in rows]+[('Total',fmt(d['baseline_total_units']),f"{100*(d['revised_total_units']/d['baseline_total_units']-1):+.2f}%" if d['baseline_total_units'] else '—',fmt(d['revised_total_units']))])]
    else:lines+=['### Industry-informed outlook',f"Industry information was considered through {d['as_of']}."]
    lines+=['### Why these revisions?']
    if not selected:
        lines+=['The industry developments provide useful demand context, but I did not apply a numerical revision because the evidence does not sufficiently support one.']
    elif d.get('market_proxy'):
        p=d['market_proxy'];lines += [f"The reported market growth of {p['growth_pct']:+.2f}% implies a first-month sales level of {fmt(round(p['market_implied_units']))} units when applied to the target’s prior-year sales. The revised estimate uses a conservative 20% of the difference from the statistical estimate, with a two-percentage-point limit. The assumed effect reduces by half and then to one-quarter in the following months. This is an illustrative market-based scenario, not a measured sales impact."]
    else:
        for v in rows:
            ids=d['selected_by_month'][v['month']]
            if ids:lines += [v['month']+': '+'; '.join(byid[i]['assumption'] for i in ids)]
    if d['scenario_total_low_units']!=d['scenario_total_high_units']:
        lines += [f"Scenario range: {fmt(d['scenario_total_low_units'])}–{fmt(d['scenario_total_high_units'])} units, based on the stated economic assumptions."]
    reviews=assessments+d.get('additional_reviewed_evidence',[])
    if reviews:
        lines += ['### Industry evidence qualification',table(['Driver','Decision','Recorded reason','Publications'],[(a.get('driver','').title(),'Applied' if a.get('id') in selected else 'Context only','; '.join(a.get('qualification_reasons',[])) or ('Selected under scenario rules' if a.get('id') in selected else 'No month-specific contribution selected under evidence and overlap limits'),publication_links(a.get('source_links',[]),a.get('source_names'))) for a in reviews])]
    if d.get('reported_observations'):
        lines += ['### Reported sales observations',table(['Month','Reported units','Sales measure','Treatment','Publications'],[(a['month'],fmt(a['units']) if a.get('units') is not None else '—',a.get('measure','Not confirmed'),a['reason'],publication_links([u['url'] for u in a.get('sources',[])],{u['url']:u['name'] for u in a.get('sources',[])})) for a in d['reported_observations']])]
    lines+=['The statistical forecast remains the primary estimate; industry revisions are conditional on the economic assumptions.']
    return '\n\n'.join(lines)
