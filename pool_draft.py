"""Read-only draft from explicit season/week roster and Wild Card schedule.
Requires commissioner review; never modifies the database.
"""
import argparse,csv,json
from datetime import datetime, timezone
from identity import canonical
from league import PRACTICE, roster_status
from backend import player_positions,AFC,OFF,DEF
from lifecycle import NFC
POSITIONS={p:p for p in (*OFF,*DEF)}
POSITIONS.update({p:'RB' for p in ('HB','FB')})
POSITIONS.update({p:'DL' for p in ('DE','DT','NT','EDGE')})
POSITIONS.update({p:'LB' for p in ('OLB','MLB','ILB')})
POSITIONS.update({p:'DB' for p in ('CB','FS','SS','S','SAF')})
EXCLUDED={'K','P','LS','OL','OT','OG','C','G','T','OL','RT','LT','RG','LG'}

def nfl_season(today=None):
    today = today or datetime.now(timezone.utc)
    return today.year - int(today.month <= 2)


def review_pool(d):
    missing = []
    for team in d['teams']:
        positions = {p['pos'] for p in d['players'] if p['team'] == team}
        for label, group in [('offense', OFF), ('defense', DEF)]:
            if positions.isdisjoint(group):
                missing.append(f'{team} {label}')
    unresolved = sum('identity' in w['reason'].lower() for w in d.get('warnings', []))
    issue = ''
    try:
        validate_feasibility(d)
    except ValueError as error:
        issue = str(error)
    return dict(d, missing=missing, unresolved=unresolved, issue=issue)


def rows(path,required):
    with open(path,encoding='utf-8-sig',newline='') as f:
        r=csv.DictReader(f)
        if not required<=set(r.fieldnames or []): raise ValueError('Missing columns: '+', '.join(sorted(required-set(r.fieldnames or []))))
        return list(r)
def confirmed_seeds(season, path):
    """Explicit confirmed playoff seed snapshot, not projected standings."""
    result={}
    for r in rows(path, {'season','conference','seed','team'}):
        if r['season']!=str(season): continue
        c=r['conference'].strip().upper(); t=canonical(r['team'])
        if c not in ('AFC','NFC') or t not in (AFC if c=='AFC' else NFC):
            raise ValueError('Invalid seed conference or team')
        n=int(r['seed']); key=(c,n)
        if not 1<=n<=7 or key in result or t in result.values():
            raise ValueError('Duplicate or invalid playoff seed')
        result[key]=t
    if len(result)!=14: raise ValueError('Need all 14 confirmed playoff seeds')
    return result

def playoff_field(season,schedule,bye_teams=(), *, seeds_path=None):
    games=rows(schedule,{'season','game_type','away_team','home_team'})
    def matchups(kind):
        return [(canonical(r['away_team']),canonical(r['home_team'])) for r in games if r['season']==str(season) and r['game_type']==kind]
    wc=matchups('WC'); div=matchups('DIV')
    def valid_pair(pair):
        a,b=pair
        return a!=b and any(a in c and b in c for c in (AFC,NFC))
    wild={t for pair in wc for t in pair}
    if len(wc)!=6 or len(wild)!=12 or not all(map(valid_pair,wc)) or len(wild&AFC)!=6 or len(wild&NFC)!=6:
        raise ValueError(f'Need six confirmed Wild Card games, three per conference. Valid matchups found: {sum(map(valid_pair,wc))}.')
    manual=set(map(canonical,bye_teams))
    if bye_teams and (len(bye_teams)!=2 or len(manual&AFC)!=1 or len(manual&NFC)!=1 or manual&wild):
        raise ValueError('Bye teams must be one non-Wild Card team per conference')
    unknown = {'', 'TBD', 'TBA', 'NA'}
    complete = [pair for pair in div if unknown.isdisjoint(pair)]
    if any(t not in AFC | NFC | unknown for pair in div for t in pair) or any(not valid_pair(pair) for pair in complete):
        raise ValueError('Invalid divisional matchup; check schedule source')
    inferred={t for pair in div for t in pair}-wild-unknown
    if len(inferred&AFC)>1 or len(inferred&NFC)>1 or (manual and not inferred<=manual):
        raise ValueError('Conflicting bye teams in schedule and commissioner input')
    seeded=set()
    if seeds_path is not None:
        seeds=confirmed_seeds(season,seeds_path)
        seeded={seeds[c,1] for c in ('AFC','NFC')}
        expected={(seeds[c,a],seeds[c,h]) for c in ('AFC','NFC') for a,h in ((7,2),(6,3),(5,4))}
        if set(wc)!=expected or not inferred<=seeded or (manual and manual!=seeded):
            raise ValueError('Confirmed seeds conflict with schedule or manual byes')
    bye=manual or seeded or inferred
    if len(bye&AFC)!=1 or len(bye&NFC)!=1:
        raise ValueError('Bye teams not yet identifiable from schedule; supply both confirmed bye teams')
    return dict(teams=sorted(wild|bye),bye_teams={'AFC':next(iter(bye&AFC)),'NFC':next(iter(bye&NFC))},bye_source='commissioner' if manual else 'confirmed seeds' if seeded else 'divisional schedule')

def draft(season,week,schedule,rosters,bye_teams=(), *, seeds_path=None):
    field=playoff_field(season,schedule,bye_teams,seeds_path=seeds_path)
    return roster_draft(season, week, field, rosters)


def roster_draft(season, week, field, rosters):
    teams=set(field['teams'])
    players={}; conflicts=set(); warnings=[]
    for r in rows(rosters,{'season','week','team','gsis_id','full_name','position','status'}):
        if r['season']!=str(season) or r['week']!=str(week): continue
        t=canonical(r['team']); p=r['position'].strip().upper(); i=r['gsis_id'].strip(); n=r['full_name'].strip()
        if t not in teams or p in EXCLUDED: continue
        if p=='ATH' and len(player_positions(n,p))==2: p='WR'
        if not i or not n or p not in POSITIONS:
            warnings.append({'name':n,'team':t,'reason':'Missing identity or ambiguous position','position':p}); continue
        candidate=dict(id=i,name=n,team=t,pos=POSITIONS[p],status=roster_status(r))
        if len(player_positions(n,candidate['pos']))>1:
            candidate['pos']='WR'
        if i in players and players[i]!=candidate: conflicts.add(i)
        players[i]=candidate
        if r['status'].strip().upper() not in ('ACT','ACTIVE'):
            warnings.append({'id':i,'name':n,'team':t,'reason':'Review roster status','status':candidate['status']})
    for i in sorted(conflicts):
        players.pop(i); warnings.append({'id':i,'reason':'Conflicting identity; excluded pending review'})
    for t in sorted(teams):
        for group in (OFF,DEF):
            if not any(p['team']==t and p['pos'] in group for p in players.values()): warnings.append({'team':t,'reason':'Missing eligible offense or defense'})
    return dict(season=str(season),week=week,teams=sorted(teams),players=sorted(players.values(),key=lambda p:(p['team'],p['pos'],p['name'],p['id'])),warnings=warnings,approved=False,bye_teams=field["bye_teams"],bye_source=field["bye_source"])
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('season');p.add_argument('week',type=int);p.add_argument('schedule');p.add_argument('rosters');p.add_argument('--bye',nargs=2,default=[]);a=p.parse_args();print(json.dumps(draft(a.season,a.week,a.schedule,a.rosters,a.bye),indent=2))


def download_draft(season, week, bye_teams=(), *, schedule_provider=None, roster_provider=None, stats_provider=None, seeds_provider=None, scoring_year=None):
    """Fetch fixed upstream URLs; injectable providers for offline tests."""
    from updates import HTTPSProvider
    from pathlib import Path
    import tempfile
    if type(season) is not int or not 2002 <= season <= nfl_season() or type(week) is not int or not 1 <= week <= 22:
        raise ValueError('Invalid season or roster week')
    if not isinstance(bye_teams, (list, tuple)) or len(bye_teams) not in (0,2) or any(not isinstance(t,str) or canonical(t) not in AFC|NFC for t in bye_teams):
        raise ValueError('Supply zero or two confirmed bye teams')
    if bye_teams and (len(set(map(canonical,bye_teams)) & AFC)!=1 or len(set(map(canonical,bye_teams)) & NFC)!=1):
        raise ValueError('Supply one bye team per conference')
    schedule_provider = schedule_provider or HTTPSProvider('https://github.com/nflverse/nfldata/raw/master/data/games.csv')
    roster_provider = roster_provider or HTTPSProvider(f'https://github.com/nflverse/nflverse-data/releases/download/weekly_rosters/roster_weekly_{season}.csv')
    with tempfile.TemporaryDirectory() as tmp:
        s,r=Path(tmp)/'schedule.csv',Path(tmp)/'rosters.csv'
        schedule_provider.fetch(s)
        seeds=None
        if seeds_provider is not None:
            seeds=Path(tmp)/"seeds.csv"; seeds_provider.fetch(seeds)
        field=playoff_field(season,s,bye_teams,seeds_path=seeds)
        roster_provider.fetch(r)
        result=roster_draft(season,week,field,r)
        from season_identity import discover_games
        # A matchup-only schedule can build a roster, but cannot verify completed games.
        with s.open(encoding='utf-8-sig', newline='') as f:
            fields=set(csv.DictReader(f).fieldnames or [])
        if {'game_id','away_score','home_score'} <= fields:
            result['historical_games']=discover_games(season,s)
        else:
            result['historical_games']=[]
            result['historical_games_warning']='Schedule lacks completed-game fields; automatic historical discovery unavailable.'
        if not result['players']: raise ValueError('Missing roster data or no eligible players for this season and week')
        if stats_provider is not None:
            from pool_stats import enrich
            stats=Path(tmp)/"stats.csv"; stats_provider.fetch(stats)
            from scoring import new_season_rules
            enrich(result,stats,scoring_rules=new_season_rules(scoring_year or season))
        return result

def validate_feasibility(d):
    """Check exact standard quotas and spare power players in each conference."""
    teams=d['teams']; players=d['players']; positions=list(OFF)
    # A two-way player can fill only one vacancy, including spare power slots.
    if sum(len(player_positions(p.get('name',''),p['pos']))>1 for p in players)>1:
        raise ValueError('Resolve duplicate Travis Hunter identities')
    for i,player in enumerate(players):
        options=player.get('_fixed') or player_positions(player.get('name',''),player['pos'])
        if len(options)>1:
            for pos in options:
                try:
                    validate_feasibility(dict(d,players=players[:i]+[dict(player,pos=pos,_fixed=[pos])]+players[i+1:]))
                    return
                except ValueError:
                    pass
            raise ValueError('Player pool cannot satisfy quotas without duplicate players')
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
        self.lock=threading.Lock(); self.pending=None; self.review_token=None
    def preview(self, result):
        import secrets,time,copy
        with self.lock:
            token=secrets.token_urlsafe(32)
            d=copy.deepcopy(result)
            d['excluded_players']=[]
            for p in list(d['players']):
                if p.get('status') in PRACTICE | {'RET','RETIRED','CUT','REL','RELEASED','WAIVED','UFA','FA'}:
                    d['players'].remove(p)
                    d['excluded_players'].append(dict(p, exclusion_reason='Default roster status '+p['status']))
            self.review_token=None
            self.pending=(token,time.monotonic()+1800,d)
            return dict(copy.deepcopy(d),draft_token=token)
    def snapshot(self, token):
        import time,hmac,copy
        with self.lock:
            if not isinstance(token,str) or not self.pending or time.monotonic()>self.pending[1] or not hmac.compare_digest(token,self.pending[0]):
                raise ValueError('Draft expired or replaced; generate a new preview')
            return copy.deepcopy(self.pending[2])
    def with_current(self, token, action):
        """Recover only unchanged completed reviews within a bounded grace period."""
        import time,hmac
        with self.lock:
            grace=86400 if token==self.review_token else 0
            if not isinstance(token,str) or not self.pending or time.monotonic()>self.pending[1]+grace or not hmac.compare_digest(token,self.pending[0]):
                raise ValueError('Draft expired or replaced; generate a new preview')
            result=action()
            self.review_token=token
            self.pending=(self.pending[0],time.monotonic()+86400,self.pending[2])
            return result

    def renew(self, token, *, review=False):
        """Extend only the still-valid, unchanged draft; never revive a stale token."""
        import time,hmac
        with self.lock:
            now=time.monotonic()
            if not isinstance(token,str) or not self.pending or now>self.pending[1] or not hmac.compare_digest(token,self.pending[0]):
                raise ValueError('Draft expired or replaced; generate a new preview')
            self.pending=(self.pending[0],max(self.pending[1],now+(86400 if review else 1800)),self.pending[2])
            if review: self.review_token=token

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
            if not isinstance(ids,list) or any(not isinstance(i,str) for i in ids) or not set(ids)<={p['id'] for p in excluded if p.get('status') not in {'RET','RETIRED'}}:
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
