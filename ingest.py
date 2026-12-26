"""Offline nflverse snapshot adapter. Does not claim live coverage or finality."""
import csv, math, argparse, json, time
from collections import Counter
from decimal import Decimal, InvalidOperation
from lifecycle import LifecycleStore
from scoring import BASE
from stat_controls import RECOVERY, recovery, import_values
from identity import resolve, player_id

def equivalent_stats(old, new):
    """Compare numeric values, not JSON number/string representation."""
    try:
        return set(old)==set(new) and all(not isinstance(old[k], bool) and Decimal(str(old[k])).is_finite() and Decimal(str(old[k]))==Decimal(str(new[k])) for k in new)
    except (InvalidOperation, TypeError, ValueError):
        return False

def ingest(store, season, path, *, partial=False, player_map=None):
    fields=store.rules(season)["QB"]
    pool={p['id']:p for p in store.pool(season)}
    eligible={r[0] for r in store.db.execute("SELECT code FROM team WHERE season=?",(season,))}
    games={}; records={}; skipped=Counter()
    with open(path, newline='', encoding='utf-8-sig') as f:
        reader=csv.DictReader(f)
        required=set(BASE)|{'season','season_type','week','game_id','player_id','team','opponent_team'}
        if not required<=set(reader.fieldnames or []): raise ValueError('Missing columns: '+str(required-set(reader.fieldnames or [])))
        for row in reader:
            if row['season']!=season or row['season_type']!='POST': continue
            game=row['game_id']; parts=game.split('_'); week=int(row['week']); rnd={19:'WC',20:'DIV',21:'CONF',22:'SB'}.get(week)
            if len(parts)!=4 or parts[:2]!=[season,str(week)] or not rnd: raise ValueError('Invalid game '+game)
            away,home=(resolve(t,eligible) for t in parts[2:]); meta=(rnd,home,away)
            game=f"{season}_{week}_{away}_{home}"
            row["team"]=resolve(row["team"],eligible); row["opponent_team"]=resolve(row["opponent_team"],eligible)
            if {row['team'],row['opponent_team']}!={home,away}: raise ValueError('Team mismatch')
            games[game]=meta
            p=player_id(row['player_id'],pool,player_map)
            if p not in pool: skipped['outside_pool']+=1; continue
            if pool[p]['team']!=row['team']: skipped['team_mismatch']+=1; continue
            stats={k:float(row[k]) if (row.get(k) or '').strip() else None for k in fields}
            total=recovery(row)
            stats[RECOVERY]=float(total) if total is not None else None
            if not all(math.isfinite(v) for v in stats.values() if v is not None): raise ValueError('Nonfinite statistic')
            key=(game,p)
            if key in records: raise ValueError('Duplicate player-game '+str(key))
            records[key]=stats
    if not games or not records: raise ValueError('No matching postseason data')
    if not partial and Counter(v[0] for v in games.values())!=Counter({'WC':6,'DIV':4,'CONF':2,'SB':1}): raise ValueError('Expected complete historical playoff schedule')
    changes=Counter()
    with store.tx():
        if store.archived(season): raise ValueError('Season archived')
        eligible={r[0] for r in store.db.execute("SELECT code FROM team WHERE season=?",(season,))}
        combined={r[0]:tuple(r[1:]) for r in store.db.execute("SELECT id,round,home,away FROM game WHERE season=?",(season,))}
        combined.update(games)
        limits={"WC":6,"DIV":4,"CONF":2,"SB":1}
        if any(n>limits[r] for r,n in Counter(v[0] for v in combined.values()).items()): raise ValueError("Too many games in round")
        seen=set()
        for rnd,home,away in combined.values():
            if home==away or not {home,away}<=eligible or any((rnd,t) in seen for t in (home,away)): raise ValueError("Invalid or duplicate team matchup")
            seen.update((rnd,t) for t in (home,away))
        for game,meta in games.items():
            old=store.db.execute('SELECT round,home,away FROM game WHERE season=? AND id=?',(season,game)).fetchone()
            if old and old!=meta: raise ValueError('Game metadata conflict')
            store.db.execute('INSERT OR IGNORE INTO game VALUES (?,?,?,?,?)',(season,game,*meta))
        for (game,p),stats in records.items():
            old=store.db.execute('SELECT values_json FROM stat WHERE season=? AND game=? AND player=?',(season,game,p)).fetchone()
            stats=import_values(store.db,(season,game,p),stats)
            if not stats:
                changes['pending']+=1
                continue
            if old and equivalent_stats(json.loads(old[0]),stats):
                changes['unchanged']+=1; continue
            changes['corrected' if old else 'new']+=1
            store.db.execute('INSERT OR REPLACE INTO stat VALUES (?,?,?,?)',(season,game,p,json.dumps(stats)))
        store.db.execute('INSERT INTO audit VALUES (?,?,?)',(season,time.time(),f'Statistics import: {len(records)} player-game snapshots'))
    missing=[]
    for game,(_,home,away) in games.items():
        for p,info in pool.items():
            if info['team'] in (home,away) and (game,p) not in records: missing.append((game,p))
    return dict(games=len(games),records=len(records),skipped=dict(skipped),pool_game_rows_absent=len(missing),pending_rows=changes["pending"],finality_verified=False,partial=partial,changes={k:changes[k] for k in ('new','corrected','unchanged')})

if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('database'); parser.add_argument('season'); parser.add_argument('csv'); a=parser.parse_args(); s=LifecycleStore(a.database)
    try: print(json.dumps(ingest(s,a.season,a.csv),indent=2))
    finally: s.db.close()
