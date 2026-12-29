import json,time,re,math
from scoring import ScoringStore,RULES,ROUNDS
from backend import player_positions,AFC,OFF,DEF,conf
from identity import canonical
NFC=set('ARI ATL CAR CHI DAL DET GB LA LAR MIN NO NYG PHI SEA SF TB WAS'.split())
class LifecycleStore(ScoringStore):
 def __init__(self,path):
  super().__init__(path); self.db.execute('CREATE TABLE IF NOT EXISTS archive(id TEXT PRIMARY KEY, source TEXT NOT NULL, snapshot TEXT NOT NULL, created REAL NOT NULL)')
  self.db.execute('CREATE TABLE IF NOT EXISTS game_score(season TEXT,game TEXT,status TEXT NOT NULL,home_score INTEGER,away_score INTEGER,updated REAL NOT NULL,PRIMARY KEY(season,game),FOREIGN KEY(season,game) REFERENCES game(season,id))')
 def new_season(self,y,deadline,teams,players):
  if not isinstance(y,str) or not re.fullmatch(r'\d{4}',y) or type(deadline) not in (int,float) or not time.time()<deadline<253402300799: raise ValueError('Invalid season or deadline')
  if len(teams)!=14 or len({canonical(t) for t in teams})!=14 or not set(teams)<=AFC|NFC: raise ValueError('Invalid NFL teams')
  if not players or any(not all(isinstance(p.get(k),str) and p[k].strip() for k in ('id','name','team','pos')) or p['team'] not in teams or p['pos'] not in set(OFF)|DEF for p in players): raise ValueError('Invalid player pool')
  if sum(len(player_positions(p['name'],p['pos']))>1 for p in players)>1:
   raise ValueError('Resolve duplicate Travis Hunter identities before creating the season')
  if any(not any(p['team']==t and any(pos in group for pos in player_positions(p["name"],p["pos"])) for p in players) for t in teams for group in (OFF,DEF)): raise ValueError('Every team needs offense and defense')
  self.create(y,deadline,teams,players)
 def catalog(self):
  return [dict(season=y,archived=bool(self.db.execute('SELECT 1 FROM archive WHERE id=?',(y,)).fetchone())) for y, in self.db.execute('SELECT id FROM season ORDER BY id DESC')]
 def pool(self,y):
  from league import summaries
  self.state(y)
  from backend import edge_ids, display_positions
  edges=edge_ids(self.db)
  extra=summaries(self,y)
  return [dict(dict(id=i,name=n,team=t,pos=p,positions=display_positions(i,n,p,edges),reference_games=g,reference_ppg=a),**extra.get(i,{})) for i,n,t,p,g,a in self.db.execute('SELECT p.id,p.name,p.team,p.pos,r.games,r.ppg FROM player p LEFT JOIN player_reference r ON p.season=r.season AND p.id=r.id WHERE p.season=?',(y,))]
 def archived(self,y): return bool(self.db.execute('SELECT 1 FROM archive WHERE id=?',(y,)).fetchone())
 def record(self,y,*args,**kwargs):
  return super().record(y,*args,**kwargs)
 def archive_season(self,y,confirmed):
  if confirmed is not True: raise ValueError('Confirm all results are final')
  with self.tx():
   if not self.state(y)[2]: raise ValueError('Reveal entries first')
   rows=self.standings(y)
   if not rows: raise ValueError('No entries')
   counts=dict(self.db.execute('SELECT round,count(*) FROM game WHERE season=? GROUP BY round',(y,)))
   if counts!=dict(zip(ROUNDS,(6,4,2,1))): raise ValueError('Expected all 13 playoff games')
   from integrity import review
   check=review(self,y)
   if not check['ready']: raise ValueError('; '.join(check['errors']))
   self.db.execute('INSERT INTO archive VALUES (?,?,?,?)',(y,'native',json.dumps(dict(rows=rows,rules=self.rules(y),integrity=check,recovery_scope='all')),time.time()))
 def history(self):
  return [dict(id=y,source=source,**json.loads(raw)) for y,source,raw in self.db.execute('SELECT id,source,snapshot FROM archive ORDER BY id DESC')]
 def import_legacy(self,label,rows):
  if not isinstance(label,str) or not label.strip() or len(label)>100 or not rows: raise ValueError('Invalid archive')
  names=set()
  for r in rows:
   n=r['name'].strip(); vals=[r['total'],*[r['rounds'][k] for k in ROUNDS]]
   if not n or n.casefold() in names or any(type(v) not in (int,float) or not math.isfinite(v) for v in vals): raise ValueError('Invalid legacy row')
   names.add(n.casefold())
  rows=sorted(rows,key=lambda r:-r['total'])
  for i,r in enumerate(rows): r['rank']=rows[i-1]['rank'] if i and r['total']==rows[i-1]['total'] else i+1
  self.db.execute('INSERT INTO archive VALUES (?,?,?,?)',(label,'legacy',json.dumps(dict(rows=rows)),time.time()))
