"""Local-only workbook inspection and forecast export; no data sent to external APIs here."""
import math,re,zipfile
from pathlib import Path
from openpyxl import Workbook,load_workbook
from openpyxl.styles import Font,PatternFill,Alignment
from openpyxl.utils import get_column_letter

MAX_BYTES=20*1024*1024
MAX_CELLS=500000

def inspect_workbook(path):
    with zipfile.ZipFile(path) as z:
        if sum(i.file_size for i in z.infolist())>150*1024*1024 or len(z.infolist())>3000:
            raise ValueError('Workbook exceeds the supported size.')
        if 'xl/workbook.xml' not in z.namelist() or any('vbaProject' in i.filename for i in z.infolist()):
            raise ValueError('Please attach a standard .xlsx workbook.')
    w=load_workbook(path,read_only=True,data_only=True,keep_links=False)
    sheets=[]; count=0
    try:
        for ws in w.worksheets:
            ws.reset_dimensions(); it=iter(ws.values); head=list(next(it,()))
            if not head: sheets.append({'name':ws.title,'headers':[],'rows':0,'columns':[],'preview':[]});continue
            if len(head)>300:raise ValueError('Workbook has too many columns (maximum 300 per sheet).')
            columns=[{'header':str(v) if v is not None else f'Column {i+1}','numeric':0,'sum':0.0,'min':None,'max':None,'blank':0,'text':0} for i,v in enumerate(head)]
            rows=0; preview=[]
            for row in it:
                count+=max(len(head),len(row))
                if count>MAX_CELLS:raise ValueError('Workbook exceeds the supported 500,000-cell analysis limit.')
                if not any(v is not None for v in row):continue
                if len(row)>len(head) and any(v is not None for v in row[len(head):]):raise ValueError('Data appears beyond the header columns; please supply a complete header row.')
                rows+=1
                if len(preview)<5:preview.append([str(v)[:200] if v is not None else '' for v in row[:len(head)]])
                for i,c in enumerate(columns):
                    v=row[i] if i<len(row) else None
                    if v is None:c['blank']+=1
                    elif isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v):
                        c['numeric']+=1;c['sum']+=v;c['min']=v if c['min'] is None else min(c['min'],v);c['max']=v if c['max'] is None else max(c['max'],v)
                    else:c['text']+=1
            sheets.append({'name':ws.title,'headers':[c['header'] for c in columns],'rows':rows,'columns':columns,'preview':preview})
    finally:w.close()
    return sheets

def export_forecast(data,path):
    r=data['report'];req=r['request'];w=Workbook();ws=w.active;ws.title='Forecast'
    ws.append(['AI Economist | Sales Forecast']);ws.merge_cells('A1:D1')
    ws.append(['Vehicle category',req['category']]);ws.append(['Historical period',f"{req.get('history_start','Unknown')} to {req.get('history_end','Unknown')}"])
    ws.append(['Forecast month','Expected sales (units)']);
    for row in r['forecast']:ws.append([row['month'],int(row['baseline_units'])])
    ws.append(['Total',int(r['total_units'])]);ws.append(['Model',str(data.get('display_model',r['pilot_model']))]);ws.append(['Historical holdout WAPE',r.get('holdout_metrics',{}).get('WAPE_pct')]);ws.append(['Selected economic variables',', '.join(r.get('common_x_variables',[])) or 'None'])
    ws.append(['Scope','Model-based projection; not a guarantee.']);ws.append(['Source',data.get('source_name','Bundled historical workbook')])
    total_row=5+len(r['forecast'])
    for row in range(5,total_row+1):ws.cell(row,2).number_format='#,##0'
    ws.cell(total_row+2,2).number_format='0.00"%"'
    ws.column_dimensions['A'].width=34;ws.column_dimensions['B'].width=70;ws.freeze_panes='A5'
    def header(sheet,row):
        for cell in sheet[row]:cell.fill=PatternFill('solid',fgColor='173B50');cell.font=Font(color='FFFFFF',bold=True);cell.alignment=Alignment(vertical='center',wrap_text=True)
        sheet.row_dimensions[row].height=25
    header(ws,1);header(ws,4)
    for cell in ws[total_row]:cell.font=Font(bold=True,color='173B50');cell.fill=PatternFill('solid',fgColor='E4EEF2')
    for name,headers,records in [('Variables',['Forecast month','Variable','Input month','Input value','Input type'],[[a.get(k,'') for k in ('month','variable','x_input_month','x_input_value','x_input_type')] for a in data['used'] if a.get('variable')]),('Model weights',['Model','Weight'],list(zip(data.get('display_members',[]),r.get('ensemble_selection',{}).get('selected',{}).get('weights',[]))))]:
        s=w.create_sheet(name);s.append(headers)
        for record in records:
            s.append(record)
        if not records:s.append(['No applicable records'])
        header(s,1);s.freeze_panes='A2'
        for i in range(1,len(headers)+1):s.column_dimensions[get_column_letter(i)].width=32 if i!=2 else 52
        if name=='Variables':
            for cell in list(s.columns)[3][1:]:
                try:cell.value=float(cell.value);cell.number_format='#,##0.00'
                except (ValueError,TypeError):pass
        else:
            for cell in list(s.columns)[1][1:]:cell.number_format='0.0%'
    if data.get('industry'):
        h=data['industry']['handoff']; s=w.create_sheet('Industry scenario')
        s.append(['Month','Statistical forecast','Revision %','Change units','Experimental outlook','Scenario low','Scenario high'])
        for v in h['months']:
            s.append([v['month'],v['baseline_units'],v['adjustment_pct_unrounded']/100,v['adjustment_units'],v['revised_units'],v['scenario_low_units'],v['scenario_high_units']]);s.cell(s.max_row,3).number_format='0.00%'
        s.append(['Total',h['baseline_total_units'],h['experimental_revised_total_units']/h['baseline_total_units']-1,h['experimental_revision_units'],h['experimental_revised_total_units'],h['scenario_total_low_units'],h['scenario_total_high_units']]);s.cell(s.max_row,3).number_format='0.00%'
        header(s,1);s.freeze_panes='B2'
        for i in range(1,8):s.column_dimensions[get_column_letter(i)].width=24
        for row in s.iter_rows(min_row=2):
            for c in row[1:]:
                if c.column!=3:c.number_format='#,##0'
        t=w.create_sheet('Scenario assumptions');t.append(['Parameter','Value']);header(t,1);t.column_dimensions['A'].width=36;t.column_dimensions['B'].width=110
        for pair in [('As of',h['as_of']),('Actuals through',h['actuals_through']),('Status','Experimental; not a validated forecast'),('Stored result',str(data['industry']['replay'])),('Market proxy','Festive non-electric two-wheeler registrations; not monthly Activa sales'),('Transfer assumption','20% of proxy gap'),('Persistence','1.0 / 0.50 / 0.25'),('Accuracy improvement','Not established'),('Primary forecast','Statistical forecast retained')]:t.append(pair)
        for v in h['limitations']:t.append(['Limitation',v]);t.cell(t.max_row,2).alignment=Alignment(wrap_text=True,vertical='top');t.row_dimensions[t.max_row].height=45
    if data.get('dynamic_industry'):
        d=data['dynamic_industry'];s=w.create_sheet('Industry outlook');s.append(['Month','Statistical forecast','Revision %','Change units','Industry scenario','Scenario low','Scenario high']);header(s,1);s.freeze_panes='B2'
        if d['status']=='COMPLETE':
            for v in d['months']:
                s.append([v['month'],v['baseline_units'],v['adjustment_pct_unrounded']/100,v['adjustment_units'],v['revised_units'],v['scenario_low_units'],v['scenario_high_units']]);s.cell(s.max_row,3).number_format='0.00%'
            b=d['baseline_total_units'];a=d['revised_total_units'];s.append(['Total',b,a/b-1 if b else None,a-b,a,d['scenario_total_low_units'],d['scenario_total_high_units']]);s.cell(s.max_row,3).number_format='0.00%'
            e=w.create_sheet('Industry evidence');e.append(['Date in report','Category','Evidence','Economic interpretation','Direction','Assumption','Applied to months','Source references','Qualification reasons']);header(e,1);e.freeze_panes='C2'
            for v in d['assessments']+d.get('additional_reviewed_evidence',[]):
                e.append([v['report_date'],v['category'],v['quote'],v['reason'],v['direction'],v['assumption'],', '.join(m for m,ids in d['selected_by_month'].items() if v['id'] in ids),'; '.join(__import__('source_names').source_name(u,v.get('source_names',{}).get(u))+': '+u for u in v['source_links']),'; '.join(v.get('qualification_reasons',[])) or ('Applied' if v['id'] in d['selected_ids'] else 'No month-specific contribution selected')]);e.row_dimensions[e.max_row].height=55
                for cell in e[e.max_row]:cell.alignment=Alignment(wrap_text=True,vertical='top')
            for i,width in enumerate([18,27,65,65,17,65,30,65,65],1):e.column_dimensions[get_column_letter(i)].width=width
            if d.get('reported_observations'):
                q=w.create_sheet('Reported sales observations');q.append(['Month','Reported units','Sales measure','Geography','Comparable','Treatment','Named publications']);header(q,1)
                for a in d['reported_observations']:q.append([a['month'],a.get('units'),a.get('measure'),a.get('geography'),a.get('comparable'),a.get('reason'),'; '.join(u['name']+': '+u['url'] for u in a.get('sources',[]))])
                for i,width in enumerate([18,18,24,24,18,75,75],1):q.column_dimensions[get_column_letter(i)].width=width
                matched={a['month']:a['units'] for a in d['reported_observations'] if a.get('comparable') and a.get('units') is not None}
                if matched:
                    q=w.create_sheet('Planning outlook');q.append(['Month','Statistical forecast','Industry scenario','Matched reported units','Planning estimate','Basis']);header(q,1)
                    total=0
                    for f in d['months']:
                        m=f['month'];v=matched.get(m,f['revised_units'] if d.get('selected_ids') else f['baseline_units']);total+=v
                        q.append([m,f['baseline_units'],f['revised_units'] if d.get('selected_ids') else None,matched.get(m),v,'Reported volume' if m in matched else 'Conditional scenario' if d.get('selected_ids') else 'Statistical forecast'])
                    q.append(['Total',d['baseline_total_units'],d['revised_total_units'] if d.get('selected_ids') else None,None,total,'Separate planning view; primary forecast unchanged'])
                    for i,width in enumerate([18,24,24,24,24,60],1):q.column_dimensions[get_column_letter(i)].width=width

            t=w.create_sheet('Industry methodology');t.append(['Parameter','Value']);header(t,1);t.column_dimensions['A'].width=30;t.column_dimensions['B'].width=105
            for pair in [('Information as of',d['as_of']),('Actuals through',d['actuals_through']),('Evidence assessed',d['assessed']),('Primary estimate','Statistical forecast'),('Scenario assumptions','Conditional economic estimates; accuracy not yet established')]:t.append(pair)
            for assumption in d['assumptions']:t.append(['Methodology',assumption]);t.cell(t.max_row,2).alignment=Alignment(wrap_text=True);t.row_dimensions[t.max_row].height=45
        else:s.append([d.get('message','Industry outlook not available.')])
        for i in range(1,8):s.column_dimensions[get_column_letter(i)].width=25
        if data.get('client_narrative'):
            n=w.create_sheet('Outlook summary');n.append(['Economic commentary']);n.append([data['client_narrative']]);header(n,1);n.column_dimensions['A'].width=110;n['A2'].alignment=Alignment(wrap_text=True,vertical='top');n.row_dimensions[2].height=150
    from client_qualification import comparison,diagnostics
    families,models=comparison(data)
    def sheet(name,headers,records,widths):
        q=w.create_sheet(name);q.append(headers);header(q,1);q.freeze_panes='B2';q.auto_filter.ref=q.dimensions
        for rec in records:
            q.append(rec)
            for cell in q[q.max_row]:cell.alignment=Alignment(wrap_text=True,vertical='top')
        q.auto_filter.ref=q.dimensions
        for i,width in enumerate(widths,1):q.column_dimensions[get_column_letter(i)].width=width
        return q
    keys=['id','model','tuning','holdout','status','selected','approach','variables','failure']
    for name,records in [('Core 20 models',families),('All model configurations',models)]:
        sheet(name,['Configuration ID','Model','Tuning WAPE %','Holdout WAPE %','Qualification','Selected','Approach','Variables','Recorded failure'],[[v.get(k) for k in keys] for v in records],[38,42,15,15,35,13,19,60,70])
    dk=['variable','status','relevance','mechanism','direction','lag_hypothesis','reason','tested_sets','qualified_sets','best_set_model','best_set_wape','benchmark_wape','descriptive_correlation','descriptive_lag','transformation']
    sheet('Variable qualification',['Variable','Outcome','Relevance','Transmission channel','Expected direction','Hypothesised lag','Recorded reason','Sets tested','Sets qualified','Best tested set','Set tuning WAPE %','Comparator WAPE %','Descriptive Pearson r','Descriptive lag','Descriptive transformation'],[[v.get(k) for k in dk] for v in diagnostics(data)],[32,26,17,53,20,18,75,15,15,40,20,20,20,18,28])
    alts=r.get('approach_alternatives',[])
    if alts:sheet('Approach comparison',['Approach','Status','Model','Tuning WAPE %','Holdout WAPE %','Month','Units','Variables'],[[a.get('kind'),a.get('status'),a.get('candidate'),a.get('tuning_WAPE_pct'),a.get('holdout_WAPE_pct'),f.get('month'),f.get('baseline_units'),', '.join(a.get('variables',[]))] for a in alts for f in (a.get('forecast') or [{}])],[25,34,40,20,20,18,18,65])
    logic=data.get('logic',{}).get('selected_assessments',[])
    if logic:
        q=w.create_sheet('Economic linkage');q.append(['Selected variable','Relevance','Transmission channel','Expected direction','Hypothesised lag (months)','Caveat'])
        for row in logic:q.append([row.get(k) for k in ('variable','relevance','mechanism','direction','lag_months','caveat')])
        header(q,1);q.freeze_panes='B2'
        for i,width in enumerate([38,16,70,22,22,70],1):q.column_dimensions[get_column_letter(i)].width=width
        for row in q.iter_rows(min_row=2):
            for cell in row:cell.alignment=Alignment(wrap_text=True,vertical='top')
            q.row_dimensions[row[0].row].height=55
    if data.get('public_research'):
        q=w.create_sheet('Industry research');q.append(['Industry research and linked publications']);header(q,1)
        q.column_dimensions['A'].width=110
        for paragraph in data['public_research'].split('\n\n'):
            q.append([paragraph[:30000]]);q.cell(q.max_row,1).alignment=Alignment(wrap_text=True,vertical='top');q.row_dimensions[q.max_row].height=90
    from source_names import source_name,safe_url,MARKDOWN_LINK
    pubs={}
    d=data.get('dynamic_industry') or {}
    for v in d.get('assessments',[])+d.get('additional_reviewed_evidence',[]):
        for u in v.get('source_links',[]):
            if safe_url(u):pubs[u]=source_name(u,(v.get('source_names') or {}).get(u))
    for v in d.get('reported_observations',[]):
        for ref in v.get('sources',[]):
            u=ref.get('url')
            if safe_url(u):pubs[u]=source_name(u,ref.get('name'))
    for label,u in MARKDOWN_LINK.findall(data.get('public_research') or ''):
        if safe_url(u):pubs.setdefault(u,source_name(u,label))
    if pubs:
        q=w.create_sheet('Industry publications');q.append(['Publication','Article link']);header(q,1)
        q.freeze_panes='A2';q.column_dimensions['A'].width=42;q.column_dimensions['B'].width=100
        for u,name in pubs.items():
            q.append([name,u]); q.cell(q.max_row,1).hyperlink=u;q.cell(q.max_row,1).style='Hyperlink'
    # Treat all imported strings as text, never executable formulas.
    for s in w:
        for row in s:
            for cell in row:
                if cell.data_type=='f':cell.data_type='s'
    path.parent.mkdir(parents=True,exist_ok=True);w.save(path)
