"""Local reference backend; no public deployment or HTTP authentication yet."""
import sqlite3, json, hashlib, secrets, time
from contextlib import contextmanager
AFC=set('BAL BUF CIN CLE DEN HOU IND JAX KC LAC LV MIA NE NYJ PIT TEN'.split())
OFF={'QB':3,'RB':4,'WR':5,'TE':2}; DEF={'DL','LB','DB'}
def conf(t): return 'AFC' if t in AFC else 'NFC'
def digest(s): return hashlib.sha256(s.encode()).hexdigest()
def player_positions(name,pos):
 if pos in ('WR','DB','ATH') and name.strip().casefold().replace(',','').rstrip('.') in ('travis hunter','travis hunter jr'):
  return ['WR','DB']
 return [pos]

def slot_position(name,pos,side):
 group=OFF if side=='O' else DEF
 return next((p for p in player_positions(name,pos) if p in group),pos)

class Store:
 def __init__(self,path):
  self.db=sqlite3.connect(path,isolation_level=None); self.db.execute('PRAGMA foreign_keys=ON'); self.db.executescript('''
 CREATE TABLE IF NOT EXISTS season(id TEXT PRIMARY KEY, deadline REAL NOT NULL, locked INTEGER DEFAULT 0, revealed INTEGER DEFAULT 0);
 CREATE TABLE IF NOT EXISTS team(season TEXT REFERENCES season(id), code TEXT, PRIMARY KEY(season,code));
 CREATE TABLE IF NOT EXISTS player(season TEXT, id TEXT, name TEXT, team TEXT, pos TEXT, PRIMARY KEY(season,id), FOREIGN KEY(season,team) REFERENCES team(season,code));
 CREATE TABLE IF NOT EXISTS player_reference(season TEXT, id TEXT, games INTEGER NOT NULL, ppg REAL, PRIMARY KEY(season,id), FOREIGN KEY(season,id) REFERENCES player(season,id));
 CREATE TABLE IF NOT EXISTS invite(season TEXT REFERENCES season(id), token_hash TEXT PRIMARY KEY, name TEXT NOT NULL, UNIQUE(season,name COLLATE NOCASE));
 CREATE TABLE IF NOT EXISTS entry(token_hash TEXT PRIMARY KEY REFERENCES invite(token_hash), payload TEXT NOT NULL, submitted REAL NOT NULL);
 CREATE TABLE IF NOT EXISTS participant_draft(token_hash TEXT PRIMARY KEY REFERENCES invite(token_hash), payload TEXT NOT NULL, revision INTEGER NOT NULL);
 CREATE TABLE IF NOT EXISTS audit(season TEXT REFERENCES season(id), at REAL, event TEXT);
 ''')
  import league, insurance
  self.db.executescript(league.SCHEMA + insurance.SCHEMA)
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
   import league
   league.seed(self.db,y,players)
   self._initialize_season_rules(y)
 def _initialize_season_rules(self,y):
  pass
 def invite(self,y,name):
  token=secrets.token_urlsafe(32); name=name.strip()
  if not name or len(name)>100: raise ValueError('Invalid name')
  with self.tx():
   self.check_invitation_open(y)
   self.db.execute('INSERT INTO invite VALUES (?,?,?)',(y,digest(token),name))
   self.db.execute('INSERT INTO audit VALUES (?,?,?)',(y,time.time(),'Invitation created'))
  return token
 def check_invitation_open(self,y):
  deadline,locked,revealed=self.state(y)
  if locked or revealed or time.time()>=deadline: raise ValueError('Competition closed')
 def rotate_invitation(self,y,name):
  token=secrets.token_urlsafe(32); new=digest(token)
  with self.tx():
   self.check_invitation_open(y)
   row=self.db.execute('SELECT token_hash,name FROM invite WHERE season=? AND name=? COLLATE NOCASE',(y,name)).fetchone()
   if not row: raise ValueError('Unknown participant')
   old,original=row
   if self.db.execute('SELECT 1 FROM entry WHERE token_hash=?',(old,)).fetchone(): raise ValueError('Submitted entry cannot be changed')
   draft=self.db.execute('SELECT payload,revision FROM participant_draft WHERE token_hash=?',(old,)).fetchone()
   self.db.execute('DELETE FROM participant_draft WHERE token_hash=?',(old,))
   self.db.execute('DELETE FROM invite WHERE token_hash=?',(old,))
   self.db.execute('INSERT INTO invite VALUES (?,?,?)',(y,new,original))
   if draft: self.db.execute('INSERT INTO participant_draft VALUES (?,?,?)',(new,*draft))
   self.db.execute('INSERT INTO audit VALUES (?,?,?)',(y,time.time(),'Invitation replaced'))
  return token
 def state(self,y):
  row=self.db.execute('SELECT deadline,locked,revealed FROM season WHERE id=?',(y,)).fetchone()
  if row is None: raise ValueError('Unknown season')
  return row
 def receipt(self,token):
  h=digest(token)
  if not self.db.execute("SELECT 1 FROM invite WHERE token_hash=?",(h,)).fetchone(): raise PermissionError("Invalid invitation")
  row=self.db.execute("SELECT payload,submitted FROM entry WHERE token_hash=?",(h,)).fetchone()
  return dict(**json.loads(row[0]),submitted_at=row[1]) if row else None
 def read_draft(self,token):
  h=digest(token)
  if not self.db.execute('SELECT 1 FROM invite WHERE token_hash=?',(h,)).fetchone(): raise PermissionError('Invalid invitation')
  row=self.db.execute('SELECT payload,revision FROM participant_draft WHERE token_hash=?',(h,)).fetchone()
  return dict(**json.loads(row[0]),revision=row[1]) if row else dict(picks={},pred={},revision=0)
 def save_draft(self,token,picks,pred,revision,now=None):
  now=time.time() if now is None else now
  with self.tx():
   h=digest(token); row=self.db.execute('SELECT season FROM invite WHERE token_hash=?',(h,)).fetchone()
   if not row: raise PermissionError('Invalid invitation')
   y=row[0]; deadline,locked,revealed=self.state(y)
   if locked or revealed or now>=deadline or self.db.execute('SELECT 1 FROM entry WHERE token_hash=?',(h,)).fetchone(): raise ValueError('Draft closed')
   if type(revision) is not int or revision!=self.read_draft(token)['revision']: raise ValueError('Draft changed on another device. Reload before saving.')
   teams={r[0] for r in self.db.execute('SELECT code FROM team WHERE season=?',(y,))}; slots={t+'-'+side for t in teams|{'AFC','NFC'} for side in 'OD'}
   pool={r[0] for r in self.db.execute('SELECT id FROM player WHERE season=?',(y,))}
   if not isinstance(picks,dict) or not set(picks)<=slots or any(not isinstance(v,str) or (v and v not in pool) for v in picks.values()): raise ValueError('Invalid draft picks')
   if len(set(filter(None,picks.values())))!=sum(bool(v) for v in picks.values()): raise ValueError('Duplicate draft player')
   if not isinstance(pred,dict) or not set(pred)<={'AFC','NFC'} or any(not isinstance(v,str) or (v and (v not in teams or conf(v)!=k)) for k,v in pred.items()): raise ValueError('Invalid draft predictions')
   self.db.execute('INSERT INTO participant_draft VALUES (?,?,?) ON CONFLICT(token_hash) DO UPDATE SET payload=excluded.payload,revision=excluded.revision',(h,json.dumps(dict(picks=picks,pred=pred)),revision+1))
   return dict(revision=revision+1)
 def submit(self,token,picks,pred,now=None):
  now=time.time() if now is None else now
  with self.tx():
   h=digest(token); row=self.db.execute('SELECT season FROM invite WHERE token_hash=?',(h,)).fetchone()
   if not row: raise PermissionError('Invalid invitation')
   y=row[0]; deadline,locked,revealed=self.state(y)
   if locked or revealed or now>=deadline: raise ValueError('Submissions closed')
   teams={r[0] for r in self.db.execute('SELECT code FROM team WHERE season=?',(y,))}; slots={t+'-'+s:(t,None,s) for t in teams for s in 'OD'}; slots.update({c+'-'+s:(None,c,s) for c in ('AFC','NFC') for s in 'OD'})
   if not isinstance(picks,dict) or set(picks)!=set(slots) or not all(isinstance(v,str) for v in picks.values()) or len(set(picks.values()))!=32: raise ValueError('Invalid slots or duplicate players')
   pool={r[0]:r[1:] for r in self.db.execute('SELECT id,team,pos,name FROM player WHERE season=?',(y,))}; counts=dict.fromkeys(OFF,0)
   for k,p in picks.items():
    t,c,s=slots[k]; team,pos,name=pool.get(p,('','','')); pos=slot_position(name,pos,s)
    if pos not in (OFF if s=='O' else DEF) or (t and team!=t) or (c and conf(team)!=c): raise ValueError('Ineligible player: '+k)
    if t and s=='O': counts[pos]+=1
   if counts!=OFF: raise ValueError('Incorrect offensive quotas')
   if not isinstance(pred,dict) or set(pred)!={'AFC','NFC'} or any(not isinstance(t,str) or t not in teams or conf(t)!=c for c,t in pred.items()): raise ValueError('Invalid predictions')
   self.db.execute('INSERT INTO entry VALUES (?,?,?)',(h,json.dumps({'picks':picks,'pred':pred}),now)); self.db.execute('INSERT INTO audit VALUES (?,?,?)',(y,now,'Entry submitted')); self.db.execute('DELETE FROM participant_draft WHERE token_hash=?',(h,))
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


# Display-only DL/LB differences in the 2025 postseason audit, keyed by nflverse ID.
AUDITED_EDGE_IDS = frozenset({'00-0036192', '00-0036335', '00-0039061', '00-0039112'})


def edge_ids(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='edge_identity'").fetchone():
        return AUDITED_EDGE_IDS
    return AUDITED_EDGE_IDS.union(row[0] for row in db.execute(
        "SELECT reference_id FROM edge_identity JOIN reviewed_identity USING(reference_id,external_id) WHERE provider='bdl'"))


def display_positions(pid, name, pos, edges=AUDITED_EDGE_IDS):
    if pos in ('DL','LB') and pid in edges:
        return ['DL','LB']
    return player_positions(name,pos)
