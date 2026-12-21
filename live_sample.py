"""Read-only provider snapshot, independent of competition seasons."""
from datetime import datetime, timezone
from bdl_adapter import Client
from scoring import BASE

def run(game_id, client=None):
    if not isinstance(game_id,str) or not game_id.isascii() or not game_id.isdigit() or len(game_id)>15:
        raise ValueError('Enter a numeric provider game ID')
    rows=(client or Client()).game_stats(game_id)
    coverage={k:{'available':sum(r['stats'].get(k) is not None for r in rows),'nonzero':sum(r['stats'].get(k) is not None and float(r['stats'][k])!=0 for r in rows)} for k in BASE}
    return {'game_id':game_id,'retrieved_at':datetime.now(timezone.utc).isoformat(),'records':len(rows),'coverage':coverage,'players':rows,'official_database_changed':False,'provider_accuracy_verified':False}
