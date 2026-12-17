"""Model names from actual catalog, with distinct configurations preserved."""
import json
from pathlib import Path
CATALOG=json.loads((Path(__file__).parent/'USFS_V39'/'Expanded_Model_Catalog.json').read_text(encoding='utf-8'))
NAMES={r['key']:r['name'] for r in CATALOG}
NAMES.update({r['id']:r['name'] for r in CATALOG})
NAMES.update({'LAST_MONTH':'Last observation naive','SEASONAL_NAIVE':'Seasonal naive','SEASONAL_RECENT_CHANGE':'Seasonal recent change','ARIMA_110':'ARIMA (1,1,0)','SARIMA_011_011':'Seasonal ARIMA','ELASTIC_DIRECT':'Direct Elastic Net','RIDGE_RECURSIVE_Y':'Recursive Ridge with sales lags','XGB_DIRECT':'Direct XGBoost','ETS_ADD':'Additive ETS','ETS_MUL':'Multiplicative ETS','RIDGE':'Ridge regression','GB':'Gradient boosting','XGB':'XGBoost','RF':'Random forest','LGBM':'LightGBM','SIMPLE_AVERAGE':'Equal-weight ensemble','INVERSE_WAPE_WEIGHTED':'Inverse-WAPE weighted ensemble','ADAPTIVE':'Adaptive ensemble','ADAPTIVE_ENSEMBLE':'Adaptive ensemble','SINGLE_INCUMBENT':'Single model'})
def model_name(identifier):
    raw=str(identifier)
    parts=raw.split('|')
    if parts[0]=='ADAPTIVE' and len(parts)>1:return 'Adaptive ensemble — '+NAMES.get(parts[1],parts[1].replace('_',' '))
    for i,p in enumerate(parts):
        if p in NAMES:
            # Configuration labels matter even when model families match.
            suffix=[q for q in parts[i+1:] if q and NAMES.get(q)!=NAMES[p]]
            return NAMES[p]+(' ('+', '.join(suffix)+')' if suffix else '')
    for i,p in enumerate(parts):
        if p.startswith(('ARIMA_','SARIMA_','RIDGE_','ELASTIC_','XGB_','ETS_')):
            return p.replace('_',' ') + (' ('+', '.join(parts[i+1:])+')' if parts[i+1:] else '')
    return raw.replace('|',' / ').replace('_',' ') or 'Model name unavailable'
