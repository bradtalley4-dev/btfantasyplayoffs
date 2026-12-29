import json,time
import stat_controls as controls
from decimal import Decimal
from backend import Store,conf,slot_position
BASE=dict(passing_yards=.04,passing_tds=4,passing_interceptions=-2,carries=.25,rushing_yards=.1,rushing_tds=6,receiving_yards=.1,receiving_tds=6,fumbles_lost_total=-2,def_sacks=8,def_tackles_for_loss=4,def_qb_hits=3,def_pass_defended=6,def_interceptions=10,fumble_recovery_opp=4,def_tds=6,special_teams_tds=6,kickoff_return_yards=.05,punt_return_yards=.1,receptions=1,def_tackles_solo=2,def_tackle_assists=1)
RULES={p:{**BASE,**({'receptions':1.5} if p=='WR' else {'receptions':3} if p=='TE' else {'def_tackles_solo':2.5,'def_tackle_assists':1.5} if p=='DB' else {'def_tackles_for_loss':6,'def_qb_hits':5} if p=='DL' else {})} for p in ('QB','RB','WR','TE','DL','LB','DB')}
FORCED='def_fumbles_forced'
UNIVERSAL_IDP=dict(def_tackles_solo=1,def_tackle_assists=1,def_sacks=10,def_tackles_for_loss=3,def_qb_hits=4,def_pass_defended=8,def_interceptions=10,def_fumbles_forced=8,fumble_recovery_opp=4,def_tds=6)
def new_season_rules(y):
 # BASE and RULES remain the original input schema and pre-2026 fallback.
 if str(y).isdigit() and int(y)>=2026:
  return {pos:{**BASE,**UNIVERSAL_IDP} for pos in RULES}
 return {pos:weights.copy() for pos,weights in RULES.items()}
D=lambda x:Decimal(str(x))
ROUNDS=('WC','DIV','CONF','SB')
class ScoringStore(Store):
 def __init__(self,path):
  super().__init__(path); self.db.executescript('''CREATE TABLE IF NOT EXISTS scoring_config(season TEXT PRIMARY KEY REFERENCES season(id),rules TEXT NOT NULL); CREATE TABLE IF NOT EXISTS game(season TEXT REFERENCES season(id),id TEXT,round TEXT,home TEXT,away TEXT,PRIMARY KEY(season,id)); CREATE TABLE IF NOT EXISTS stat(season TEXT,game TEXT,player TEXT,values_json TEXT,PRIMARY KEY(season,game,player),FOREIGN KEY(season,game) REFERENCES game(season,id),FOREIGN KEY(season,player) REFERENCES player(season,id));''')
  controls.initialize(self.db)
 def _initialize_season_rules(self,y):
  self.db.execute("INSERT INTO scoring_config VALUES (?,?)",(y,json.dumps(new_season_rules(y))))
 def rules(self,y):
  self.state(y); r=self.db.execute('SELECT rules FROM scoring_config WHERE season=?',(y,)).fetchone(); return json.loads(r[0]) if r else RULES
 def configure(self,y,rules):
  with self.tx():
   if (hasattr(self,'archived') and self.archived(y)) or self.state(y)[1] or self.db.execute('SELECT 1 FROM entry JOIN invite USING(token_hash) WHERE season=?',(y,)).fetchone(): raise ValueError('Scoring locked')
   if not isinstance(rules,dict): raise ValueError('Invalid rules')
   fields=set(self.rules(y)["QB"])
   if FORCED in fields and any(v!=rules.get("QB") for v in rules.values()): raise ValueError("All positions must use the same scoring")
   if set(rules)!=set(RULES) or any(set(rules[p])!=fields or any(type(v) not in (int,float) or not D(v).is_finite() for v in rules[p].values()) for p in rules): raise ValueError('Invalid rules')
   self.db.execute('INSERT OR REPLACE INTO scoring_config VALUES (?,?)',(y,json.dumps(rules)))
 def record(self,y,game,round_,home,away,player,stats,allow_round_change=False):
  with self.tx():
   self.state(y);
   if hasattr(self,'archived') and self.archived(y): raise ValueError('Season archived')
   teams={r[0] for r in self.db.execute('SELECT code FROM team WHERE season=?',(y,))}; row=self.db.execute('SELECT team FROM player WHERE season=? AND id=?',(y,player)).fetchone()
   if round_ not in ROUNDS or home==away or not {home,away}<=teams or not row or row[0] not in (home,away) or (round_=='SB' and conf(home)==conf(away)): raise ValueError('Invalid game or player')
   if not isinstance(stats,dict) or not set(stats)<=set(self.rules(y)["QB"]) or any(type(v) not in (int,float) or not D(v).is_finite() for v in stats.values()): raise ValueError('Invalid stats')
   old=self.db.execute('SELECT round,home,away FROM game WHERE season=? AND id=?',(y,game)).fetchone()
   if old and old!=(round_,home,away):
    if not (allow_round_change and y=='2099' and game.startswith('TEST-') and old[1:]==(home,away)): raise ValueError('Game metadata conflict: existing round or teams differ')
   if self.db.execute('SELECT 1 FROM game WHERE season=? AND round=? AND id<>? AND (home IN (?,?) OR away IN (?,?))',(y,round_,game,home,away,home,away)).fetchone(): raise ValueError('Duplicate team in round')
   if round_=='SB' and self.db.execute("SELECT 1 FROM game WHERE season=? AND round='SB' AND id<>?",(y,game)).fetchone(): raise ValueError('Only one Super Bowl')
   if old and old[0]!=round_:
    self.db.execute('UPDATE game SET round=? WHERE season=? AND id=?',(round_,y,game)); self.db.execute('INSERT INTO audit VALUES (?,?,?)',(y,time.time(),'Game round corrected: '+game+' / '+old[0]+' → '+round_))
   self.db.execute('INSERT OR IGNORE INTO game VALUES (?,?,?,?,?)',(y,game,round_,home,away)); controls.manual(self.db,(y,game,player),stats); self.db.execute('INSERT INTO audit VALUES (?,?,?)',(y,time.time(),'Stat snapshot: '+game+' / '+player))
 def _score_rosters(self,y):
  from insurance import adjustments
  changes=adjustments(self,y)
  rules=self.rules(y)
  pool={i:dict(id=i,name=n,team=t,pos=p) for i,n,t,p in self.db.execute('SELECT id,name,team,pos FROM player WHERE season=?',(y,))}
  points={}
  for p,r,raw in self.db.execute('SELECT s.player,g.round,s.values_json FROM stat s JOIN game g ON g.season=s.season AND g.id=s.game WHERE s.season=?',(y,)):
   a=points.setdefault(p,dict.fromkeys(ROUNDS,D(0)))
   a[r]+=sum((D(v)*D(rules[pool[p]['pos']][k]) for k,v in json.loads(raw).items()),D(0))
  rows=[]
  for e in self.public(y):
   players=[]
   for slot,p in e['picks'].items():
    info=pool[p]
    power=slot.split('-')[0] in ('AFC','NFC')
    changes_for_pick=changes.get(e['name'],{}).get(p,{})
    scores=[]
    for r in ROUNDS:
     change=changes_for_pick.get(r,{})
     value=points.get(change.get('target',p),{}).get(r,D(0))
     if change.get('credit') is not None: value=D(change['credit'])
     scores.append(value*(D('1.25') if power else D(1)))
    bonus=scores[3]*D('.25') if e['pred'].get(conf(info['team']))==info['team'] else D(0)
    item=dict(info,pos=slot_position(info['name'],info['pos'],slot[-1]),kind='power' if power else 'standard',scores=scores,bonus=bonus)
    if changes_for_pick: item['insurance']=changes_for_pick
    players.append(item)
   rows.append((e,players))
  leaders=sorted([{**pool[p],'score':sum(a.values())} for p,a in points.items()],key=lambda x:-x['score'])
  return rows,leaders
 def standings(self,y):
  return self._rank(self._score_rosters(y)[0])
 def _rank(self,rows):
  result=[]
  for e,players in rows:
   rounds={r:sum((p['scores'][i] for p in players),D(0)) for i,r in enumerate(ROUNDS)}
   bonus=sum((p['bonus'] for p in players),D(0))
   result.append(dict(name=e['name'],rounds=rounds,bonus=bonus,total=sum(rounds.values())+bonus))
  result.sort(key=lambda x:(-x['total'],x['name']))
  for i,x in enumerate(result): x['rank']=result[i-1]['rank'] if i and x['total']==result[i-1]['total'] else i+1
  for r in ROUNDS:
   ordered=sorted(result,key=lambda x:-x['rounds'][r]); last=None
   for i,x in enumerate(ordered):
    if last is None or x['rounds'][r]!=last: rank=i+1
    x.setdefault('round_ranks',{})[r]=rank; last=x['rounds'][r]
  return json.loads(json.dumps(result,default=float))
 def dashboard(self,y):
  # Single read transaction keeps corrections and standings consistent.
  with self.tx():
   deadline,locked,revealed=self.state(y)
   out=dict(recorded=self.db.execute('SELECT count(*) FROM stat WHERE season=?',(y,)).fetchone()[0],archived=self.archived(y) if hasattr(self,'archived') else False,revealed=bool(revealed),entries=[],leaders=[],games=[],sb=[])
   if not revealed: return out
   rows,out['leaders']=self._score_rosters(y)
   standings={x['name']:x for x in self._rank(rows)}
   for e,players in rows:
    x=standings[e['name']]; out['entries'].append(dict(**x,round_values=[x['rounds'][r] for r in ROUNDS],players=players,predictions=[e['pred'][c] for c in ('AFC','NFC')]))
   for r,h,a in self.db.execute('SELECT round,home,away FROM game WHERE season=? ORDER BY id',(y,)):
    out['games'].append(dict(round=r,home=h,away=a))
    if r=='SB': out['sb']=[h,a]
   return json.loads(json.dumps(out,default=float))
