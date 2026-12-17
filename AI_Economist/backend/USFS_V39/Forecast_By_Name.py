"""USFS V1 pilot adapter: select one named Y column; never modify the engine."""
import argparse
import hashlib
import json
import re
import subprocess
import sys
import zipfile
from xml.etree import ElementTree as ET
from openpyxl.utils import get_column_letter
from pathlib import Path
from openpyxl import Workbook, load_workbook

ROOT = Path(__file__).resolve().parent

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def norm(value):
    return str(value).strip().casefold() if value is not None else ''

def load_rows(workbook, sheet):
    ws = workbook[sheet]
    ws.reset_dimensions()
    return list(ws.values)

def append_values(ws, rows):
    floats = {}
    for i, row in enumerate(rows, 1):
        ws.append(list(row))
        for j, v in enumerate(row, 1):
            if isinstance(v, str):
                ws.cell(i, j).data_type = 's'
            if isinstance(v, float):
                floats[f'{get_column_letter(j)}{i}'] = repr(v)
    return floats

def restore_float_precision(destination, sheets):
    # openpyxl writes ~16 significant digits; restore original float round-trip text.
    ns = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
    ET.register_namespace('', ns)
    temporary = destination.with_suffix('.precision.tmp')
    with zipfile.ZipFile(destination) as source, zipfile.ZipFile(temporary, 'w') as out:
        for item in source.infolist():
            data = source.read(item.filename)
            if item.filename in sheets:
                root = ET.fromstring(data)
                values = sheets[item.filename]
                found = set()
                for cell in root.iter(f'{{{ns}}}c'):
                    address = cell.get('r')
                    if address in values:
                        v = cell.find(f'{{{ns}}}v')
                        if v is None or v.text is None:
                            raise ValueError(f'Cannot preserve numeric cell {address}')
                        v.text = values[address]
                        found.add(address)
                if found != set(values):
                    raise ValueError('Missing numeric cells in precision verification')
                data = ET.tostring(root, encoding='utf-8', xml_declaration=True)
            out.writestr(item, data)
    temporary.replace(destination)

def normalized_rows(rows, width):
    return [tuple(list(r[:width]) + [None]*max(0,width-len(r))) for r in rows]

def extract(source, target, destination):
    with_source = load_workbook(source, read_only=True, data_only=True)
    try:
        y = load_rows(with_source, 'Y-VARIABLE')
        if not y:
            raise ValueError('Empty Y-VARIABLE sheet')
        headers = y[0]
        matches = [i for i, v in enumerate(headers[1:], 1) if norm(v) == norm(target)]
        available = [str(v).strip() for v in headers[1:] if norm(v)]
        if len(matches) != 1:
            raise ValueError(f'Target must match exactly one header. Available: {available}')
        idx = matches[0]
        out = Workbook()
        ws = out.active
        ws.title = 'Y-VARIABLE'
        selected_y = [(row[0] if row else None, row[idx] if len(row) > idx else None) for row in y]
        from Dataset_Validation import month
        observed=[month(r[0]) for r in selected_y[1:] if r[1] is not None]
        if observed:
            first=min(observed)
            selected_y=[selected_y[0]]+[r for r in selected_y[1:] if r[0] is not None and month(r[0])>=first]
        y_floats = append_values(ws, selected_y)
        if 'X-VARIABLES' not in with_source.sheetnames:
            raise ValueError('X-VARIABLES sheet required by this adapter')
        x = load_rows(with_source, 'X-VARIABLES')
        width=len(x[0]);
        while width and x[0][width-1] is None:width-=1
        x=normalized_rows(x,width)
        xx = out.create_sheet('X-VARIABLES')
        x_floats = append_values(xx, x)
        out.save(destination)
        restore_float_precision(destination, {'xl/worksheets/sheet1.xml':y_floats,'xl/worksheets/sheet2.xml':x_floats})
        check = load_workbook(destination, read_only=True, data_only=True)
        try:
            for name, expected, width in [('Y-VARIABLE',selected_y,2),('X-VARIABLES',x,len(x[0]))]:
                actual = normalized_rows(load_rows(check,name),width)
                exp = normalized_rows(expected,width)
                while actual and all(v is None for v in actual[-1]):actual.pop()
                while exp and all(v is None for v in exp[-1]):exp.pop()
                if actual != exp:raise ValueError(f'Extracted values differ: {name}')
        finally:
            check.close()
        return {'target_header':str(headers[idx]), 'target_column':idx+1, 'x_column_count':len(x[0])-1, 'source_sha256':sha(source), 'selected_input_sha256':sha(destination), 'source_workbook':str(source.resolve()), 'note':'Cached cell values only; no other sales columns included. Original unchanged.'}
    finally:
        with_source.close()

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('prompt', nargs='?', help='Forecast Jupiter sales for the next N months (1 to 12)')
    p.add_argument('--workbook', default='DATA FILE.xlsx')
    p.add_argument('--out')
    p.add_argument('--prepare-only', action='store_true')
    a = p.parse_args()
    prompt = a.prompt or input('Forecast request: ')
    m = re.fullmatch(r'\s*forecast\s+(.+?)\s+for\s+(?:the\s+)?next\s+(\d+)\s+months?\s*[.!]?\s*', prompt, re.I)
    if not m:
        p.error('Use: Forecast <exact sales column name> for the next N months (1 to 12)')
    target, horizon = m.group(1).strip(), int(m.group(2))
    if not 1 <= horizon <= 12:
        p.error('Horizon must be 1 to 12 months')
    source = Path(a.workbook)
    # First try literal name; optional trailing word "sales" is removed only if no exact match.
    wb = load_workbook(source, read_only=True, data_only=True)
    try:
        headers = load_rows(wb, 'Y-VARIABLE')[0][1:]
    finally:
        wb.close()
    if not any(norm(v) == norm(target) for v in headers) and target.lower().endswith(' sales'):
        target = target[:-6].strip()
    slug = re.sub(r'[^A-Za-z0-9_-]+', '_', target).strip('_') or 'target'
    if a.out:
        folder = Path(a.out)
        folder.mkdir(parents=True, exist_ok=False)
    else:
        i = 1
        while True:
            folder = Path(f'{slug}_Run_{i:02d}')
            try:
                folder.mkdir()
                break
            except FileExistsError:
                i += 1
    try:
        engine = ROOT / 'Universal_Forecasting_Engine.py'
        config = ROOT / 'Universal_Config.json'
        manifest = json.loads((ROOT/'Engine_Manifest.json').read_text(encoding='utf-8'))
        for path in (engine,config):
            expected = manifest[path.name]
            if sha(path) != expected['sha256'] or path.stat().st_size != expected['bytes']:
                raise ValueError(f'Manifest mismatch: {path.name}')
        selected = folder/'selected_input.xlsx'
        audit = extract(source,target,selected)
        audit.update({'prompt':prompt,'horizon':horizon,'engine_sha256':sha(engine),'config_sha256':sha(config)})
        if sha(source) != audit['source_sha256']:
            raise ValueError('Source changed during preparation')
        (folder/'selection_audit.json').write_text(json.dumps(audit,indent=2)+'\n',encoding='utf-8')
        if a.prepare_only:
            print(json.dumps({'status':'PREPARED_ONLY','target':audit['target_header'],'folder':str(folder)}))
            return 0
        command = [sys.executable,str(engine),'--workbook',str(selected.resolve()),'--horizon',str(horizon),'--out',str((folder/'results').resolve()),'--expected-input-sha256',audit['selected_input_sha256']]
        (folder/'command.json').write_text(json.dumps(command,indent=2)+'\n',encoding='utf-8')
        result = subprocess.run(command, capture_output=True, text=True, encoding='utf-8', errors='replace')
        (folder/'console.log').write_text(result.stdout+result.stderr,encoding='utf-8')
        (folder/'exit_code.txt').write_text(str(result.returncode)+'\n',encoding='utf-8')
        print(result.stdout,end=''); print(result.stderr,end='',file=sys.stderr)
        print('Output:',folder/'results')
        return result.returncode
    except Exception as exc:
        (folder/'selection_status.json').write_text(json.dumps({'status':'BLOCKED_OR_FAILED','error':str(exc)},indent=2)+'\n',encoding='utf-8')
        raise

if __name__ == '__main__':
    sys.exit(main())
