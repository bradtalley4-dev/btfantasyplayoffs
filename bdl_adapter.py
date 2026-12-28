"""Read-only experimental BALLDONTLIE adapter; never writes competition data."""
import os,json,time,urllib.request,urllib.parse,urllib.error
from decimal import Decimal
from provider_diagnostic import number
from scoring import BASE, FORCED

FIELDS=dict(fumble_recovery_opp='fumbles_recovered',passing_yards='passing_yards',passing_tds='passing_touchdowns',passing_interceptions='passing_interceptions',carries='rushing_attempts',rushing_yards='rushing_yards',rushing_tds='rushing_touchdowns',receptions='receptions',receiving_yards='receiving_yards',receiving_tds='receiving_touchdowns',fumbles_lost_total='fumbles_lost',def_tackles_solo='solo_tackles',def_sacks='defensive_sacks',def_tackles_for_loss='tackles_for_loss',def_qb_hits='qb_hits',def_pass_defended='passes_defended',def_interceptions='defensive_interceptions',kickoff_return_yards='kick_return_yards',punt_return_yards='punt_return_yards')

def normalize(row):
    stats=dict.fromkeys(BASE)
    for target,source in FIELDS.items():
        v=number(row.get(source)); stats[target]=str(v) if v is not None else None
    # Preserve provider field evidence separately from scoring aliases.
    force_fields={}
    for key, raw in row.items():
        if 'forc' in key.lower() or key.lower() in ('ff','fum_ff'):
            try:
                count=number(raw)
                state='null' if count is None else 'invalid' if count<0 or count!=count.to_integral_value() else 'positive' if count else 'zero'
            except (ArithmeticError,ValueError):
                state='invalid'
            force_fields[key]=state
    aliases=('forced_fumbles','fumbles_forced')
    forced={number(row[k]) for k in aliases if force_fields.get(k) in ('zero','positive')}
    if len(forced)==1 and all(force_fields.get(k)!='invalid' for k in aliases):
        value=forced.pop()
        if value>=0 and value==int(value): stats[FORCED]=str(value)
    # Candidate components are diagnostic only; never silently fill nulls.
    candidates={k: (str(v) if (v:=number(row.get(k))) is not None else None) for k in ("fumbles_recovered","fumbles_touchdowns","interception_touchdowns","kick_return_touchdowns","punt_return_touchdowns")}
    total=number(row.get('total_tackles')); solo=number(row.get('solo_tackles'))
    if total is not None and solo is not None and total>=solo>=0:
        stats['def_tackle_assists']=str(total-solo)
    return dict(player_id=str(row['player']['id']),game_id=str(row['game']['id']),team=row['team']['abbreviation'],position=row['player'].get('position'),candidate_components=candidates,force_fields=force_fields,raw_field_states={k:('null' if v is None else 'present') for k,v in row.items() if k not in ('player','game','team')},player_name=' '.join(str(row['player'].get(k) or '') for k in ('first_name','last_name')).strip(),stats=stats)

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

class Client:
    def __init__(self,key=None,rpm=5,opener=None,sleep=time.sleep,clock=time.monotonic):
        self.key=key or os.environ.get('BT_BDL_API_KEY')
        if not self.key: raise ValueError('Missing BT_BDL_API_KEY')
        if not 1<=rpm<=60: raise ValueError('Invalid request limit')
        self.interval=60/rpm; self.last=None; self.sleep=sleep; self.clock=clock
        self.opener=opener or urllib.request.build_opener(NoRedirect()).open
    def page(self,params,endpoint="stats"):
        if endpoint not in ('stats','games','players','teams','player_injuries','snap_counts'): raise ValueError('Invalid endpoint')
        url='https://api.balldontlie.io/nfl/v1/'+endpoint+'?'+urllib.parse.urlencode(params,doseq=True)
        for attempt in range(3):
            if self.last is not None: self.sleep(max(0,self.interval-(self.clock()-self.last)))
            self.last=self.clock()
            try:
                with self.opener(urllib.request.Request(url,headers={'Authorization':self.key,'Accept':'application/json'}),timeout=25) as response:
                    raw=response.read(8_000_001)
                    if len(raw)>8_000_000: raise ValueError('Response too large')
                    result=json.loads(raw)
                    if not isinstance(result.get('data'),list) or not isinstance(result.get('meta',{} if endpoint=='teams' else None),dict): raise ValueError('Unexpected response schema')
                    result.setdefault("meta",{})
                    return result
            except urllib.error.HTTPError as e:
                if e.code not in (429,500,502,503,504) or attempt==2: raise RuntimeError(f'Provider HTTP {e.code}') from None
                try: delay=float(e.headers.get('Retry-After',0))
                except (TypeError,ValueError): delay=0
                if delay>120: raise RuntimeError('Provider requested extended retry delay') from None
                self.sleep(max(2**attempt,delay))
            except (urllib.error.URLError,TimeoutError):
                if attempt==2: raise RuntimeError('Provider connection failed') from None
                self.sleep(2**attempt)
    def find_game_row(self, reference_game):
        from identity import canonical
        year,week,away,home=reference_game.split('_')
        params={'seasons[]':[year],'postseason':'true','per_page':100}
        seen=set(); matches=[]
        for _ in range(100):
            page=self.page(params,'games')
            for row in page['data']:
                if str(row.get('season'))!=year or row.get('postseason') is not True: continue
                if canonical(row['visitor_team']['abbreviation'])==canonical(away) and canonical(row['home_team']['abbreviation'])==canonical(home):
                    matches.append(row)
            cursor=page['meta'].get('next_cursor')
            if cursor is None: break
            if not isinstance(cursor,(int,str)) or cursor in seen: raise ValueError('Invalid game pagination cursor')
            seen.add(cursor); params['cursor']=cursor
        else: raise ValueError('Game pagination limit exceeded')
        if len(matches)!=1 or not str(matches[0]['id']).isdigit(): raise ValueError('No unique postseason game match; enter reviewed provider game ID')
        return matches[0]

    def find_game(self, reference_game):
        return str(self.find_game_row(reference_game)['id'])

    def team_ids(self, codes):
        from identity import canonical
        wanted={canonical(c) for c in codes}
        if not wanted or len(wanted)>32: raise ValueError('Invalid team set')
        found={}; ids=set(); cursors=set(); params={}
        for _ in range(32):
            page=self.page(params,'teams')
            for row in page['data']:
                code=canonical(row['abbreviation']); tid=str(row['id'])
                if code not in wanted: continue
                if not tid.isdigit() or code in found or tid in ids:
                    raise ValueError('Ambiguous provider team identity')
                found[code]=tid; ids.add(tid)
            cursor=page['meta'].get('next_cursor')
            if cursor is None: break
            if not isinstance(cursor,(int,str)) or cursor in cursors: raise ValueError('Invalid team pagination cursor')
            cursors.add(cursor); params['cursor']=cursor
        else: raise ValueError('Team pagination limit exceeded')
        if set(found)!=wanted: raise ValueError('Missing provider team identity')
        return found

    def players(self, team_ids, progress=None):
        """Retrieve a bounded roster candidate list; not a historical roster guarantee."""
        ids=list(dict.fromkeys(str(i) for i in team_ids))
        if not ids or len(ids)>32 or any(not i.isdigit() for i in ids):
            raise ValueError('Invalid provider team IDs')
        params={'team_ids[]':ids,'per_page':100}; seen=set(); players={}
        for page_index in range(100):
            page=self.page(params,'players')
            for raw in page['data']:
                team=raw.get('team') or {}
                pid=str(raw['id'])
                if str(team.get('id')) not in ids or not pid.isdigit() or pid in players:
                    raise ValueError('Unexpected team or duplicate player identity')
                name=' '.join(str(raw.get(k) or '') for k in ('first_name','last_name')).strip()
                if not name or not team.get('abbreviation'):
                    raise ValueError('Incomplete player identity')
                players[pid]=dict(player_id=pid,player_name=name,team=team['abbreviation'],position=raw.get('position'))
            cursor=page['meta'].get('next_cursor')
            if progress is not None: progress(directory_pages=page_index+1,directory_records=len(players))
            if cursor is None: return list(players.values())
            if not isinstance(cursor,(int,str)) or cursor in seen: raise ValueError('Invalid player pagination cursor')
            seen.add(cursor); params['cursor']=cursor
        raise ValueError('Player pagination limit exceeded')

    def game_stats(self,game_id):
        if not str(game_id).isdigit(): raise ValueError('Invalid provider game ID')
        params={'game_ids[]':[str(game_id)],'per_page':100}; seen=set(); rows=[]; keys=set()
        for _ in range(100):
            page=self.page(params)
            for raw in page['data']:
                row=normalize(raw); key=(row['game_id'],row['player_id'])
                if row['game_id']!=str(game_id) or key in keys: raise ValueError('Unexpected game or duplicate player record')
                keys.add(key); rows.append(row)
            cursor=page['meta'].get('next_cursor')
            if cursor is None: return rows
            if not isinstance(cursor,(int,str)) or cursor in seen: raise ValueError('Invalid pagination cursor')
            seen.add(cursor); params['cursor']=cursor
        raise ValueError('Pagination limit exceeded')

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('game_id'); p.add_argument('--rpm',type=int,default=5); a=p.parse_args()
    print(json.dumps(Client(rpm=a.rpm).game_stats(a.game_id),indent=2))


def game_scores(row):
    """Read NFLGame totals as a pair. Keep older fixtures compatible."""
    if 'home_team_score' in row or 'visitor_team_score' in row:
        return row.get('home_team_score'), row.get('visitor_team_score')
    return row.get('home_score'), row.get('visitor_score')
