"""Read-only draft from explicit season/week roster and Wild Card schedule.
Requires commissioner review; never modifies the database.
"""
import argparse,csv,json
from identity import canonical
from backend import AFC,OFF,DEF
from lifecycle import NFC
POSITIONS={p:p for p in (*OFF,*DEF)}
POSITIONS.update({p:'RB' for p in ('HB','FB')})
POSITIONS.update({p:'DL' for p in ('DE','DT','NT')})
POSITIONS.update({p:'LB' for p in ('OLB','MLB','ILB')})
POSITIONS.update({p:'DB' for p in ('CB','FS','SS','S','SAF')})
EXCLUDED={'K','P','LS','OL','OT','OG','C','G','T','OL','RT','LT','RG','LG'}
def rows(path,required):
    with open(path,encoding='utf-8-sig',newline='') as f:
        r=csv.DictReader(f)
        if not required<=set(r.fieldnames or []): raise ValueError('Missing columns: '+', '.join(sorted(required-set(r.fieldnames or []))))
        return list(r)
def draft(season,week,schedule,rosters,bye_teams=()):
    games=[r for r in rows(schedule,{'season','game_type','away_team','home_team'}) if r['season']==str(season) and r['game_type']=='WC']
    wc=[canonical(r[k]) for r in games for k in ('away_team','home_team')]
    # Bye teams cannot be inferred from Wild Card games alone. Use explicit DIV matchups only when both bye teams are identifiable.
    div=[r for r in rows(schedule,{'season','game_type','away_team','home_team'}) if r['season']==str(season) and r['game_type']=='DIV']
    teams=set(wc)|{canonical(r[k]) for r in div for k in ('away_team','home_team')}|{canonical(t) for t in bye_teams}
    if len(games)!=6 or len(set(wc))!=12 or len(teams)!=14 or len(teams&AFC)!=7 or len(teams&NFC)!=7: raise ValueError('Incomplete playoff field: need confirmed bye teams and six Wild Card games')
    players={}; conflicts=set(); warnings=[]
    for r in rows(rosters,{'season','week','team','gsis_id','full_name','position','status'}):
        if r['season']!=str(season) or r['week']!=str(week): continue
        t=canonical(r['team']); p=r['position'].strip().upper(); i=r['gsis_id'].strip(); n=r['full_name'].strip()
        if t not in teams or p in EXCLUDED: continue
        if not i or not n or p not in POSITIONS:
            warnings.append({'name':n,'team':t,'reason':'Missing identity or ambiguous position','position':p}); continue
        candidate=dict(id=i,name=n,team=t,pos=POSITIONS[p],status=r['status'].strip().upper())
        if i in players and players[i]!=candidate: conflicts.add(i)
        players[i]=candidate
        if r['status'].strip().upper() not in ('ACT','ACTIVE'):
            warnings.append({'id':i,'name':n,'team':t,'reason':'Review roster status','status':r['status']})
    for i in sorted(conflicts):
        players.pop(i); warnings.append({'id':i,'reason':'Conflicting identity; excluded pending review'})
    for t in sorted(teams):
        for group in (OFF,DEF):
            if not any(p['team']==t and p['pos'] in group for p in players.values()): warnings.append({'team':t,'reason':'Missing eligible offense or defense'})
    return dict(season=str(season),week=week,teams=sorted(teams),players=sorted(players.values(),key=lambda p:(p['team'],p['pos'],p['name'],p['id'])),warnings=warnings,approved=False)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('season');p.add_argument('week',type=int);p.add_argument('schedule');p.add_argument('rosters');p.add_argument('--bye',nargs=2,default=[]);a=p.parse_args();print(json.dumps(draft(a.season,a.week,a.schedule,a.rosters,a.bye),indent=2))


def download_draft(season, week, bye_teams=(), *, schedule_provider=None, roster_provider=None, stats_provider=None):
    """Fetch fixed upstream URLs; injectable providers for offline tests."""
    from updates import HTTPSProvider
    from pathlib import Path
    import tempfile
    if type(season) is not int or not 2002 <= season <= 2026 or type(week) is not int or not 1 <= week <= 22:
        raise ValueError('Invalid season or roster week')
    if not isinstance(bye_teams, (list, tuple)) or len(bye_teams) not in (0,2) or any(not isinstance(t,str) or canonical(t) not in AFC|NFC for t in bye_teams):
        raise ValueError('Supply zero or two confirmed bye teams')
    if bye_teams and (len(set(map(canonical,bye_teams)) & AFC)!=1 or len(set(map(canonical,bye_teams)) & NFC)!=1):
        raise ValueError('Supply one bye team per conference')
    schedule_provider = schedule_provider or HTTPSProvider('https://github.com/nflverse/nfldata/raw/master/data/games.csv')
    roster_provider = roster_provider or HTTPSProvider(f'https://github.com/nflverse/nflverse-data/releases/download/weekly_rosters/roster_weekly_{season}.csv')
    with tempfile.TemporaryDirectory() as tmp:
        s,r=Path(tmp)/'schedule.csv',Path(tmp)/'rosters.csv'
        schedule_provider.fetch(s); roster_provider.fetch(r)
        result=draft(season,week,s,r,bye_teams)
        if not result['players']: raise ValueError('No eligible players in selected roster snapshot')
        if stats_provider is not None:
            from pool_stats import enrich
            stats=Path(tmp)/"stats.csv"; stats_provider.fetch(stats); enrich(result,stats)
        return result

def validate_feasibility(d):
    """Check exact standard quotas and spare power players in each conference."""
    teams=d['teams']; players=d['players']; positions=list(OFF)
    for conference in (AFC,NFC):
        ts=set(teams)&conference
        for group in (OFF,DEF):
            eligible=[p for p in players if p['team'] in ts and p['pos'] in group]
            if len(eligible)<len(ts)+1 or any(not any(p['team']==t for p in eligible) for t in ts):
                raise ValueError('Each conference needs standard players and a spare power player in each group')
    states={(0,)*len(positions)}
    target=tuple(OFF[p] for p in positions)
    for t in teams:
        choices={p['pos'] for p in players if p['team']==t and p['pos'] in OFF}
        states={tuple(n+(j==i) for j,n in enumerate(state)) for state in states for i,p in enumerate(positions) if p in choices and state[i]<target[i]}
    if target not in states:
        raise ValueError('Player pool cannot satisfy standard offensive position quotas')

class DraftApproval:
    """One reviewed snapshot per process, expiring after 30 minutes."""
    def __init__(self):
        import threading
        self.lock=threading.Lock(); self.pending=None
    def preview(self, result):
        import secrets,time,copy
        with self.lock:
            token=secrets.token_urlsafe(32)
            d=copy.deepcopy(result)
            d['excluded_players']=[]
            for p in list(d['players']):
                if p.get('status') in ('RET','DEV'):
                    d['players'].remove(p)
                    d['excluded_players'].append(dict(p, exclusion_reason='Default roster status '+p['status']))
            self.pending=(token,time.monotonic()+1800,d)
            return dict(copy.deepcopy(d),draft_token=token)
    def exclude(self, token, ids):
        import time,hmac,copy,secrets
        with self.lock:
            if not isinstance(token,str) or not self.pending or time.monotonic()>self.pending[1] or not hmac.compare_digest(token,self.pending[0]):
                raise ValueError('Draft expired or replaced; generate a new preview')
            d=copy.deepcopy(self.pending[2])
            if not isinstance(ids,list) or any(not isinstance(i,str) for i in ids) or not set(ids)<={p['id'] for p in d['players']}:
                raise ValueError('Invalid player exclusions')
            removed=[p for p in d['players'] if p['id'] in ids]
            d['players']=[p for p in d['players'] if p['id'] not in ids]
            d.setdefault('excluded_players',[]).extend(dict(p,exclusion_reason='Excluded by commissioner') for p in removed)
            if any(not any(p['team']==t and p['pos'] in group for p in d['players']) for t in d['teams'] for group in (OFF,DEF)):
                raise ValueError('Every team needs offense and defense')
            d.setdefault('warnings',[]).extend(dict(id=p['id'],name=p['name'],team=p['team'],reason='Excluded by commissioner') for p in removed)
            new=secrets.token_urlsafe(32)
            self.pending=(new,self.pending[1],d)
            return dict(d,draft_token=new)
    def restore(self, token, ids):
        import time,hmac,copy,secrets
        with self.lock:
            if not isinstance(token,str) or not self.pending or time.monotonic()>self.pending[1] or not hmac.compare_digest(token,self.pending[0]):
                raise ValueError('Draft expired or replaced; generate a new preview')
            d=copy.deepcopy(self.pending[2])
            excluded=d.get('excluded_players',[])
            if not isinstance(ids,list) or any(not isinstance(i,str) for i in ids) or not set(ids)<={p['id'] for p in excluded if p.get('status')!='RET'}:
                raise ValueError('Invalid restoration; retired players cannot be restored')
            d['players'].extend({k:v for k,v in p.items() if k!='exclusion_reason'} for p in excluded if p['id'] in ids)
            d['players'].sort(key=lambda p:(p['team'],p['pos'],p['name'],p['id']))
            d['excluded_players']=[p for p in excluded if p['id'] not in ids]
            d['warnings']=[w for w in d.get('warnings',[]) if not (w.get('id') in ids and w.get('reason')=='Excluded by commissioner')]
            new=secrets.token_urlsafe(32)
            self.pending=(new,self.pending[1],d)
            return dict(copy.deepcopy(d),draft_token=new)
    def publish(self, store, token, deadline, confirmed):
        import time,hmac
        with self.lock:
            if confirmed is not True or not isinstance(token,str): raise ValueError('Explicit approval required')
            if not self.pending or time.monotonic()>self.pending[1] or not hmac.compare_digest(token,self.pending[0]): raise ValueError('Draft expired or replaced; generate a new preview')
            d=self.pending[2]; y=d['season']
            if store.archived(y) or any(r['season']==y for r in store.catalog()): raise ValueError('Season already exists; no replacement allowed')
            validate_feasibility(d)
            store.new_season(y,deadline,d['teams'],d['players'])
            self.pending=None
            return dict(season=y,players=len(d['players']),published=True)
