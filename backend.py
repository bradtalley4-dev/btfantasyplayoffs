"""Local reference backend; no public deployment or HTTP authentication yet."""
import sqlite3, json, hashlib, secrets, time
from contextlib import contextmanager
AFC=set('BAL BUF CIN CLE DEN HOU IND JAX KC LAC LV MIA NE NYJ PIT TEN'.split())
OFF={'QB':3,'RB':4,'WR':5,'TE':2}; DEF={'DL','LB','DB'}
def conf(t): return 'AFC' if t in AFC else 'NFC'
def digest(s): return hashlib.sha256(s.encode()).hexdigest()
class Store:
 def __init__(self,path):
  self.db=sqlite3.connect(path,isolation_level=None); self.db.execute('PRAGMA foreign_keys=ON'); self.db.executescript('''
 CREATE TABLE IF NOT EXISTS season(id TEXT PRIMARY KEY, deadline REAL NOT NULL, locked INTEGER DEFAULT 0, revealed INTEGER DEFAULT 0);
 CREATE TABLE IF NOT EXISTS team(season TEXT REFERENCES season(id), code TEXT, PRIMARY KEY(season,code));
 CREATE TABLE IF NOT EXISTS player(season TEXT, id TEXT, name TEXT, team TEXT, pos TEXT, PRIMARY KEY(season,id), FOREIGN KEY(season,team) REFERENCES team(season,code));
 CREATE TABLE IF NOT EXISTS player_reference(season TEXT, id TEXT, games INTEGER NOT NULL, ppg REAL, PRIMARY KEY(season,id), FOREIGN KEY(season,id) REFERENCES player(season,id));
 CREATE TABLE IF NOT EXISTS invite(season TEXT REFERENCES season(id), token_hash TEXT PRIMARY KEY, name TEXT NOT NULL, UNIQUE(season,name COLLATE NOCASE));
 CREATE TABLE IF NOT EXISTS entry(token_hash TEXT PRIMARY KEY REFERENCES invite(token_hash), payload TEXT NOT NULL, submitted REAL NOT NULL);
 CREATE TABLE IF NOT EXISTS audit(season TEXT REFERENCES season(id), at REAL, event TEXT);
 ''')
 @contextmanager
 def tx(self):
  self.db.execute('BEGIN IMMEDIATE')
  try: yield; self.db.execute('COMMIT')
  except BaseException: self.db.execute('ROLLBACK'); raise
 def create(self,y,deadline,teams,players):
  if len(set(teams))!=14 or sum(conf(t)=='AFC' for t in set(teams))!=7: raise ValueError('Need seven teams per conference')
  with self.tx():
   self.db.execute('INSERT INTO season(id,deadline) VALUES (?,?)',(y,deadline)); self.db.executemany('INSERT INTO team VALUES (?,?)',[(y,t) for t in set(teams)]); self.db.executemany('INSERT INTO player VALUES (?,?,?,?,?)',[(y,p['id'],p['name'],p['team'],p['pos']) for p in players])
   self.db.executemany("INSERT INTO player_reference VALUES (?,?,?,?)",[(y,p["id"],p["reference_games"],p.get("reference_ppg")) for p in players if p.get("reference_games") is not None])
 def invite(self,y,name):
  token=secrets.token_urlsafe(32); name=name.strip()
  if not name or len(name)>100: raise ValueError('Invalid name')
  self.db.execute('INSERT INTO invite VALUES (?,?,?)',(y,digest(token),name)); return token
 def state(self,y):
  row=self.db.execute('SELECT deadline,locked,revealed FROM season WHERE id=?',(y,)).fetchone()
  if row is None: raise ValueError('Unknown season')
  return row
 def submit(self,token,picks,pred,now=None):
  now=time.time() if now is None else now
  with self.tx():
   h=digest(token); row=self.db.execute('SELECT season FROM invite WHERE token_hash=?',(h,)).fetchone()
   if not row: raise PermissionError('Invalid invitation')
   y=row[0]; deadline,locked,revealed=self.state(y)
   if locked or revealed or now>=deadline: raise ValueError('Submissions closed')
   teams={r[0] for r in self.db.execute('SELECT code FROM team WHERE season=?',(y,))}; slots={t+'-'+s:(t,None,s) for t in teams for s in 'OD'}; slots.update({c+'-'+s:(None,c,s) for c in ('AFC','NFC') for s in 'OD'})
   if not isinstance(picks,dict) or set(picks)!=set(slots) or not all(isinstance(v,str) for v in picks.values()) or len(set(picks.values()))!=32: raise ValueError('Invalid slots or duplicate players')
   pool={r[0]:r[1:] for r in self.db.execute('SELECT id,team,pos FROM player WHERE season=?',(y,))}; counts=dict.fromkeys(OFF,0)
   for k,p in picks.items():
    t,c,s=slots[k]; team,pos=pool.get(p,('',''))
    if pos not in (OFF if s=='O' else DEF) or (t and team!=t) or (c and conf(team)!=c): raise ValueError('Ineligible player: '+k)
    if t and s=='O': counts[pos]+=1
   if counts!=OFF: raise ValueError('Incorrect offensive quotas')
   if not isinstance(pred,dict) or set(pred)!={'AFC','NFC'} or any(not isinstance(t,str) or t not in teams or conf(t)!=c for c,t in pred.items()): raise ValueError('Invalid predictions')
   self.db.execute('INSERT INTO entry VALUES (?,?,?)',(h,json.dumps({'picks':picks,'pred':pred}),now)); self.db.execute('INSERT INTO audit VALUES (?,?,?)',(y,now,'Entry submitted'))
 def reveal(self,y,now=None):
  now=time.time() if now is None else now
  with self.tx():
   deadline,locked,revealed=self.state(y)
   if not locked and now<deadline: raise ValueError('Close before reveal')
   self.db.execute('UPDATE season SET locked=1,revealed=1 WHERE id=?',(y,)); self.db.execute('INSERT INTO audit VALUES (?,?,?)',(y,now,'Revealed'))
 def close(self,y):
  with self.tx():
   self.state(y); self.db.execute('UPDATE season SET locked=1 WHERE id=?',(y,)); self.db.execute('INSERT INTO audit VALUES (?,?,?)',(y,time.time(),'Closed'))
 def public(self,y):
  if not self.state(y)[2]: return []
  return [{'name':n,**json.loads(p)} for n,p in self.db.execute('SELECT i.name,e.payload FROM entry e JOIN invite i USING(token_hash) WHERE i.season=? ORDER BY i.name',(y,))]
