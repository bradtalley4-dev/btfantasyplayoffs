"""Read-only provider snapshot, independent of competition seasons."""
from datetime import datetime, timezone
from bdl_adapter import Client, game_scores
from scoring import BASE,FORCED

def run(game_id, client=None):
    if not isinstance(game_id,str) or not game_id.isascii() or not game_id.isdigit() or len(game_id)>15:
        raise ValueError('Enter a numeric provider game ID')
    rows=(client or Client()).game_stats(game_id)
    coverage={k:{'available':sum(r['stats'].get(k) is not None for r in rows),'nonzero':sum(r['stats'].get(k) is not None and float(r['stats'][k])!=0 for r in rows)} for k in (*BASE,FORCED)}
    return {'game_id':game_id,'retrieved_at':datetime.now(timezone.utc).isoformat(),'records':len(rows),'coverage':coverage,'players':rows,'official_database_changed':False,'provider_accuracy_verified':False}

def discover(year, week, client=None):
    if type(year) is not int or not 2000<=year<=datetime.now(timezone.utc).year or type(week) is not int or not 1<=week<=18:
        raise ValueError('Enter a valid NFL season and regular-season week')
    client=client or Client()
    params={'seasons[]':[str(year)],'weeks[]':[str(week)],'per_page':100}
    seen=set(); games={}
    for _ in range(10):
        page=client.page(params,'games')
        for row in page['data']:
            if str(row.get('season'))!=str(year) or str(row.get('week'))!=str(week) or row.get('postseason') is not False: continue
            gid=str(row['id'])
            if not gid.isascii() or not gid.isdigit() or gid in games: raise ValueError('Invalid or duplicate game ID')
            home, away = game_scores(row)
            games[gid]={'id':gid,'away':row['visitor_team']['abbreviation'],'home':row['home_team']['abbreviation'],'status':row.get('status'),'date':row.get('date'), 'home_score':home, 'away_score':away, 'period':row.get('period'), 'clock':row.get('time')}
        cursor=page['meta'].get('next_cursor')
        if cursor is None: return {'games':list(games.values()),'season':year,'week':week}
        if not isinstance(cursor,(int,str)) or cursor in seen: raise ValueError('Invalid game pagination cursor')
        seen.add(cursor); params['cursor']=cursor
    raise ValueError('Game discovery pagination limit exceeded')
