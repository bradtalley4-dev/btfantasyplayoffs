"""Opt-in same-instance backup worker and read-only feed diagnostics."""
import os, csv, tempfile, threading, logging, argparse, json
from pathlib import Path
from scheduled_backup import run
from updates import HTTPSProvider
from scoring import BASE,FORCED

def backup_loop(database, directory, interval, stop, keep=None):
    while not stop.is_set():
        try:
            path=run(database,directory,keep)
            logging.info('Backup complete: %s',path.name)
        except Exception:
            logging.exception('Backup failed')
        if stop.wait(interval): break

def start(database,directory,interval):
    if interval<900: raise ValueError('Backup interval must be at least 900 seconds')
    keep=int(os.environ["BT_BACKUP_KEEP"]) if os.environ.get("BT_BACKUP_KEEP") else None
    if keep is not None and keep<2: raise ValueError("BT_BACKUP_KEEP must be at least 2")
    stop=threading.Event()
    worker=threading.Thread(target=backup_loop,args=(database,directory,interval,stop,keep),daemon=True)
    worker.start()
    return stop,worker

def inspect_feed(provider,kind):
    required=({'season','game_type','week','away_team','home_team','away_score','home_score','game_id','result'} if kind=='schedule' else set(BASE)|{'season','season_type','week','game_id','player_id','team','opponent_team'})
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'feed.csv'; provider.fetch(path)
        with path.open(encoding='utf-8-sig',newline='') as f:
            reader=csv.DictReader(f); missing=sorted(required-set(reader.fieldnames or [])); rows=sum(1 for _ in reader)
        return {'kind':kind,'rows':rows,'missing_columns':missing,'schema_ok':not missing and rows>0,'coverage_verified':False}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('kind',choices=['schedule','stats']);p.add_argument('url');a=p.parse_args()
    result=inspect_feed(HTTPSProvider(a.url),a.kind);print(json.dumps(result));raise SystemExit(0 if result['schema_ok'] else 1)

def inspect_coverage(provider, kind, year):
    """Read-only season-specific audit; blanks are not proof of zero."""
    from collections import Counter, defaultdict
    import math
    from identity import canonical
    rounds={19:'WC',20:'DIV',21:'CONF',22:'SB'}
    counts=Counter(); games=defaultdict(set); seen=set(); duplicates=0; invalid=0
    fields={k:Counter() for k in (*BASE,FORCED)}; positions=Counter(); ids=set()
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'feed.csv'; provider.fetch(path)
        with path.open(encoding='utf-8-sig',newline='') as f:
            reader=csv.DictReader(f)
            required=({'season','game_type','week','away_team','home_team','away_score','home_score','game_id','result'} if kind=='schedule' else set(BASE)|{'season','season_type','week','game_id','player_id','team','opponent_team'})
            missing=sorted(required-set(reader.fieldnames or []))
            if missing: return dict(kind=kind,year=year,schema_ok=False,missing_columns=missing,coverage_verified=False)
            for row in reader:
                if row['season']!=str(year): continue
                counts['season_rows']+=1
                if (row['game_type'] not in ('WC','DIV','CON','SB') if kind=='schedule' else row['season_type']!='POST'): continue
                counts['postseason_rows']+=1
                try:
                    week=int(row['week']); rnd=rounds[week]; parts=row['game_id'].split('_')
                    if len(parts)!=4 or parts[:2]!=[str(year),str(week)]: raise ValueError()
                    a,h=map(canonical,parts[2:]); game=f'{year}_{week}_{a}_{h}'
                    if not a or not h or a==h: raise ValueError()
                    if kind=='schedule':
                        if (canonical(row['away_team']),canonical(row['home_team']))!=(a,h) or row['game_type']!=('CON' if rnd=='CONF' else rnd): raise ValueError()
                        key=game
                        if row['result'].strip():
                            hs,aws=int(row['home_score']),int(row['away_score'])
                            if min(hs,aws)<0 or hs==aws or hs-aws!=int(row['result']): raise ValueError()
                            counts['consistent_score_rows']+=1
                    else:
                        p=row['player_id'].strip()
                        if not p or {canonical(row['team']),canonical(row['opponent_team'])}!={a,h}: raise ValueError()
                        key=(game,p); ids.add(p); positions[row.get('position') or 'unknown']+=1
                        for k,c in fields.items():
                            v=(row.get(k) or '').strip()
                            if not v: c['blank']+=1; continue
                            try:
                                n=float(v)
                                if not math.isfinite(n): raise ValueError()
                                c['nonzero' if n else 'zero']+=1
                            except ValueError: c['invalid']+=1
                    if key in seen: duplicates+=1
                    seen.add(key); games[rnd].add(game)
                except (ValueError,KeyError,TypeError,AttributeError): invalid+=1
    by_round={r:len(games[r]) for r in rounds.values()}
    return dict(kind=kind,year=year,schema_ok=True,missing_columns=[],rows=dict(counts),games_by_round=by_round,game_ids=sorted(set().union(*games.values())),full_playoff_shape=by_round=={'WC':6,'DIV':4,'CONF':2,'SB':1},duplicate_rows=duplicates,invalid_rows=invalid,unique_players=len(ids),positions=dict(positions),stat_fields={k:{x:c[x] for x in ('blank','zero','nonzero','invalid')} for k,c in fields.items()} if kind=='stats' else {},coverage_verified=False)
