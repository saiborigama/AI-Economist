"""Bounded local document extraction. Files are never executed."""
import csv, io, math, zipfile
from pathlib import Path
import xml.etree.ElementTree as ET
from client_files import inspect_workbook
EXTENSIONS={'.xlsx','.csv','.txt','.md','.docx','.pdf'}
MAX_TEXT=120000
def inspect(path):
    ext=path.suffix.lower()
    if ext=='.xlsx':return {'kind':'workbook','sheets':inspect_workbook(path)}
    if ext=='.csv':
        with path.open(encoding='utf-8-sig',newline='') as f:
            reader=csv.reader(f);head=next(reader,[])
            if not head or len(head)>300:raise ValueError('CSV needs a header and at most 300 columns.')
            columns=[dict(header=h,numeric=0,sum=0.0,min=None,max=None,blank=0,text=0) for h in head]
            preview=[];n=0
            for row in reader:
                if not row:continue
                n+=1
                if n*len(head)>500000 or len(row)!=len(head):raise ValueError('CSV is too large or has inconsistent column counts.')
                if len(preview)<5:preview.append([v[:200] for v in row])
                for col,value in zip(columns,row):
                    if not value.strip():col['blank']+=1;continue
                    try:v=float(value);assert math.isfinite(v)
                    except (ValueError,AssertionError):col['text']+=1;continue
                    col['numeric']+=1;col['sum']+=v;col['min']=v if col['min'] is None else min(v,col['min']);col['max']=v if col['max'] is None else max(v,col['max'])
            return {'kind':'table','sheets':[dict(name=path.name,headers=head,rows=n,columns=columns,preview=preview)]}
    if ext=='.docx':
        with zipfile.ZipFile(path) as z:
            if len(z.infolist())>3000 or sum(i.file_size for i in z.infolist())>100*1024*1024:raise ValueError('Word document exceeds extraction limits.')
            xml=z.read('word/document.xml')
            if b'<!DOCTYPE' in xml.upper() or b'<!ENTITY' in xml.upper():raise ValueError('Unsafe XML.')
            ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
            tree=ET.fromstring(xml)
            text='\n'.join(''.join(t.text or '' for t in p.findall('.//w:t',ns)) for p in tree.findall('.//w:p',ns))
    elif ext=='.pdf':
        try:from pypdf import PdfReader
        except ImportError:raise ValueError('PDF reading needs the optional pypdf dependency; Excel, CSV, Word and text files are available now.')
        pdf=PdfReader(path)
        if pdf.is_encrypted:raise ValueError('Please upload an unlocked PDF.')
        if len(pdf.pages)>100:raise ValueError('PDF exceeds 100-page text extraction limit.')
        text='\n\n'.join(f'Page {i+1}:\n'+(page.extract_text() or '') for i,page in enumerate(pdf.pages))
    elif ext in {'.txt','.md'}:text=path.read_text(encoding='utf-8-sig')
    else:raise ValueError('Unsupported attachment type.')
    if not text.strip():raise ValueError('No readable text found. Scanned PDFs require OCR outside this application.')
    return {'kind':'document','text':text[:MAX_TEXT],'truncated':len(text)>MAX_TEXT}
