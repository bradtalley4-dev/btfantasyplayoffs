"""Game-specific decisions. Only a commissioner can certify an absence."""
import json
import math
import time
from decimal import Decimal, ROUND_HALF_UP
from statistics import mean
from backend import DEF, digest, player_positions, slot_position
from scoreboard import games

SCHEMA = """
CREATE TABLE IF NOT EXISTS kickoff(
 season TEXT, game TEXT, at INTEGER NOT NULL, source TEXT, PRIMARY KEY(season,game));
CREATE TABLE IF NOT EXISTS absence(
 season TEXT, game TEXT, player TEXT, credit TEXT, basis TEXT,
 PRIMARY KEY(season,game,player));
CREATE TABLE IF NOT EXISTS swap(
 season TEXT, game TEXT, name TEXT, player TEXT, target TEXT, state TEXT, at REAL,
 PRIMARY KEY(season,game,name,player));
"""

def require(condition, message):
    if not condition:
        raise ValueError(message)


def base_credit(pool, p):
    def reliable(row):
        return ((row.get('reference_games') or 0) >= 4 and row.get('reference_ppg') is not None
                and math.isfinite(row['reference_ppg']) and not row.get('partial'))
    avg = p.get('reference_ppg')
    if avg is not None and math.isfinite(avg):
        basis = 'regular-season average (partial data)' if p.get('partial') else 'regular-season average'
    else:
        peers = [x['reference_ppg'] for x in pool.values() if x['pos']==p['pos'] and reliable(x)]
        require(peers, 'No reliable position average. Import regular-season statistics first.')
        avg, basis = mean(peers), 'playoff pool '+p['pos']+' average'
    return str((Decimal(str(max(0,avg)))/2).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)), basis


def adjustments(store, y):
    """Index only decisions in effect. Never change the underlying NFL statistics."""
    result = {}
    now = time.time()
    rows = store.db.execute("""
        SELECT a.game,g.round,a.player,a.credit,i.name,s.target,p.name
        FROM absence a JOIN game g ON g.id=a.game AND g.season=a.season
        JOIN kickoff k ON k.season=a.season AND k.game=a.game
        LEFT JOIN game_score gs ON gs.game=a.game AND gs.season=a.season
        JOIN invite i ON i.season=a.season JOIN entry e USING(token_hash)
        LEFT JOIN swap s ON s.game=a.game AND s.season=a.season AND s.name=i.name AND s.player=a.player
        LEFT JOIN player p ON p.season=a.season AND p.id=s.target
        WHERE a.season=? AND (gs.status IN ('live','halftime','reported','final')
          OR (k.at<=? AND gs.status='scheduled'))""",(y,now))
    for game,r,player,credit,name,target,label in rows:
        result.setdefault(name,{}).setdefault(player,{})[r] = dict(
            game=game,target=target,credit=None if target else credit,label=label or 'Injury credit')
    return result


def eligible(pool, picks, slot, blocked, other, wc):
    original = pool[picks[slot]]
    pos = slot_position(original['name'],original['pos'],slot[-1])
    positions = DEF if slot.endswith('-D') else {pos}
    return sorted(pid for pid,p in pool.items() if p['team']==original['team']
                  and positions.intersection(player_positions(p['name'],p['pos']))
                  and pid not in picks.values() and pid not in blocked and pid not in other
                  and (wc or p.get('status') not in ('OUT','SUS','IR','PUP','NFI')))


def handle(store, data, *, admin=False, token=''):
    db=store.db
    y=data.get('season')
    action=data.get('action','view')
    with store.tx():
        now=time.time()
        if not admin:
            row=db.execute('SELECT season,name FROM invite JOIN entry USING(token_hash) WHERE token_hash=?',
                           (digest(token),)).fetchone()
            if not row or y!=row[0]:
                raise PermissionError('Submitted invitation required')
            owner=row[1]
        deadline,locked,_=store.state(y)
        writable=not store.archived(y)
        closed=bool(locked or now>=deadline)
        schedule=games(store,y)
        times=dict(db.execute('SELECT game,at FROM kickoff WHERE season=?',(y,)))
        entries={n:json.loads(payload) for n,payload in db.execute(
            'SELECT name,payload FROM invite JOIN entry USING(token_hash) WHERE season=?',(y,))
            if admin or n==owner}
        pool={p['id']:p for p in store.pool(y)}
        grants={(g,p):dict(credit=c,basis=b) for g,p,c,b in db.execute(
            'SELECT game,player,credit,basis FROM absence WHERE season=?',(y,))}
        choices={(g,n,p):dict(target=t,state=s,at=at) for g,n,p,t,s,at in db.execute(
            'SELECT game,name,player,target,state,at FROM swap WHERE season=?',(y,))
            if admin or n==owner}
        def options(g,n,p,slot):
            return eligible(pool,entries[n]['picks'],slot,
                {i for game,i in grants if game==g},
                {v['target'] for (game,name,i),v in choices.items() if game==g and n==name and i!=p and v['state']!='declined'},wc)
        if action=='view':
            result=[]
            for game in schedule:
                g=game['game']
                at=times.get(g)
                wc=game['round']=='WC'
                opened=bool(writable and (wc or closed) and at and now<at
                            and (wc or game['status']=='scheduled'))
                affected={}
                for n,entry in entries.items():
                    if admin and not closed and not wc:
                        continue
                    for slot,p in entry['picks'].items():
                        if wc and any(game_id==g and user==n and item['state']=='approved' and item['target']==p
                                      for (game_id,user,_),item in choices.items()):
                            continue
                        if pool[p]['team'] not in (game['home'],game['away']):
                            continue
                        grant=grants.get((g,p))
                        if not wc and not admin and not grant:
                            continue
                        choice=choices.get((g,n,p),{})
                        if not admin and not opened and not choice and not grant:
                            continue
                        item=affected.setdefault(p,dict(player=p,grant=grant,entries=[]))
                        item['entries'].append(dict(name=n,slot=slot,choice=choice,
                            options=options(g,n,p,slot) if (opened and not admin) or (admin and wc and at and writable) else []))
                history=[dict(name=n,player=p,**v) for (game,n,p),v in choices.items()
                         if game==g and v['state'] in ('approved','declined')]
                if admin or affected or history:
                    result.append(dict(**game,kickoff=at,opened=opened,affected=list(affected.values()),history=history))
            return dict(games=result,writable=writable,closed=closed,
                        picks=None if admin else entries[owner]['picks'],players={
                i:{k:p.get(k) for k in ('name','pos','team','status')} for i,p in pool.items()})
        require(writable,'Archived season')
        g=data.get('game')
        game=next((x for x in schedule if x['game']==g),None)
        require(game,'Unknown matchup')
        wc=game['round']=='WC'
        at=times.get(g)
        processing=wc and admin and action in ('approve','decline')
        if not processing:
            require((game['status']=='scheduled' or (wc and action=='request'))
                    and (at is None or now<at),'Game closed or kickoff passed')
        require(wc or closed or action=='kickoff','Close entries before injury approval')
        p=data.get('player')
        n=data.get('name') if admin else owner
        target=data.get('target')
        if action=='kickoff':
            require(admin and data.get('confirmed') is True,'Commissioner confirmation required')
            value=data.get('kickoff')
            require(type(value) is int and now<value<now+120*86400,'Enter a future kickoff within 120 days')
            require(not any(key[0]==g for key in (*grants,*choices)),'Kickoff locked after first decision')
            db.execute('INSERT OR REPLACE INTO kickoff VALUES (?,?,?,?)',(y,g,value,'manual'))
            detail=str(value)
        else:
            require(at and (processing or now<at) and data.get('kickoff')==at,'Verify kickoff and refresh')
            require(p in pool and pool[p]['team'] in (game['home'],game['away']),'Wrong player or game')
            require(data.get('confirmed') is True,'Confirmation required')
            if action=='cover':
                require(admin and not wc and (g,p) not in grants,'Approval unavailable')
                require(any(p in e['picks'].values() for e in entries.values()),'No affected entries')
                require(data.get('injury_out') is True and data.get('eligible_at_lock') is True,
                        'Confirm official injury absence and original eligibility')
                require(pool[p].get('status')!='SUS','Suspensions are ineligible')
                credit,basis=base_credit(pool,pool[p])
                db.execute('INSERT INTO absence VALUES (?,?,?,?,?)',(y,g,p,credit,basis))
                db.execute("UPDATE swap SET target=NULL,state='fallback' WHERE season=? AND game=? AND target=?",(y,g,p))
                detail=f'{p} injury OUT confirmed, eligible at lock or returned, {credit} from {basis}'
            else:
                require(n in entries,'Submitted participant required')
                picks=entries[n]['picks']
                slot=next((k for k,i in picks.items() if i==p),None)
                require(slot,'Player no longer selected')
                prev=choices.get((g,n,p),{})
                require(data.get('previous')==prev.get('at'),'Decision changed. Refresh first.')
                source=''
                if wc:
                    require(prev.get('state')!='approved','Already approved')
                    require(not any(game_id==g and user==n and item['state']=='approved' and item['target']==p
                                    for (game_id,user,_),item in choices.items()),
                            'Only the original inactive pick can be swapped')
                    if admin:
                        require(action in ('approve','decline'),'Commissioner approval required')
                        source=data.get('source')
                        require(source in ('website','text','email','call'),'Specify request source')
                        if prev.get('state')=='requested':
                            require(source=='website','Process the existing request first')
                        if source=='website' or action=='decline':
                            require(prev.get('state')=='requested' and prev['target']==target,'No matching request')
                        if source!='website':
                            received=data.get('received')
                            require(type(received) is int and 0<received<at and received<=now and
                                    data.get('verified_request') is True,'Verify the original pre-kickoff request time')
                            source+=f' received at {received}'
                        if action=='approve':
                            require(not any(key[1:]==(n,target) and value['state']=='approved'
                                            for key,value in choices.items()),'Cannot restore a replaced player')
                            require(data.get('active') is True,'Confirm replacement was active for this game')
                            announced=data.get('announced')
                            require(data.get('inactive') is True and type(announced) is int and
                                    0<announced<=now and announced<at,'Confirm the player was officially ruled OUT before scheduled kickoff')
                            source+=f' inactive confirmed, OUT at {announced}'
                        state='approved' if action=='approve' else 'declined'
                    else:
                        require(action=='request','Only a commissioner can approve a swap')
                        state='requested'
                else:
                    require(not admin and action=='choose' and (g,p) in grants,'Approved absence required')
                    state='credit' if target is None else 'replacement'
                if state=='approved':
                    require(not db.execute('SELECT 1 FROM absence WHERE season=? AND player IN (?,?)',(y,p,target)).fetchone(),
                            'Later insurance approvals conflict with this swap')
                if state not in ('credit','declined'):
                    require(target in options(g,n,p,slot),'Ineligible or duplicate replacement')
                if state=='approved':
                    picks[slot]=target
                    db.execute('UPDATE entry SET payload=? WHERE token_hash=(SELECT token_hash FROM invite WHERE season=? AND name=?)',
                               (json.dumps(entries[n]),y,n))
                db.execute('INSERT OR REPLACE INTO swap VALUES (?,?,?,?,?,?,?)',(y,g,n,p,target,state,now))
                detail=json.dumps([n,slot,p,target,state,source])
        db.execute('INSERT INTO audit VALUES (?,?,?)',(y,now,f'Injury Insurance {g} {action} {detail}'))
        return dict(saved=True)


def notices(store, season, token):
    """Only the signed-in participant sees their own outstanding choices."""
    if not token or store.archived(season):
        return []
    entry=store.db.execute("""SELECT name,payload FROM invite JOIN entry USING(token_hash)
        WHERE season=? AND token_hash=?""",(season,digest(token))).fetchone()
    if not entry:
        return []
    name,payload=entry
    selected=set(json.loads(payload)['picks'].values())
    return [dict(player=player,kickoff=at) for player,at in store.db.execute("""
        SELECT a.player,k.at FROM absence a JOIN kickoff k USING(season,game)
        JOIN game_score gs USING(season,game)
        LEFT JOIN swap s ON s.season=a.season AND s.game=a.game AND s.player=a.player AND s.name=?
        WHERE a.season=? AND k.at>? AND gs.status='scheduled' AND (s.state IS NULL OR s.state='fallback')
        ORDER BY k.at""",(name,season,time.time())) if player in selected]
