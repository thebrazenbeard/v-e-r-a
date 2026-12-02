"""Read-only projection of the pinned public source registry, not runtime admission."""
import json
from pathlib import Path


def inventory():
    path = Path(__file__).resolve().parents[1] / 'components.json'
    with path.open('rb') as f:
        raw = f.read(262145)
    if len(raw) > 262144:
        raise ValueError('registry too large')
    data = json.loads(raw)
    components = data.get('components')
    if not isinstance(components, list) or len(components) > 128:
        raise ValueError('invalid registry')
    rows=[]
    for row in components:
        if not isinstance(row,dict) or not isinstance(row.get('name'),str):
            raise ValueError('invalid registry row')
        result={}
        for key in ('name','upstream','state','reason'):
            value=row.get(key)
            result[key] = value if isinstance(value,str) else ''
        value=row.get('mirror_commit')
        result['commit']=value if isinstance(value,str) else ''
        result['source']='pinned public source registry'
        rows.append(result)
    return {'registry':'v-e-r-a/components.json', 'source_collection':rows,
            'portfolio_relevant':[], 'counts':{'source_collection':len(rows),'portfolio_only':0,'total_relevant':len(rows)},
            'authority':'source inventory only; no runtime admission'}
