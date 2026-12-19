"""Provider-neutral scoreboard snapshots; scores are not inferred from fantasy stats."""
import time
from contextlib import nullcontext
from backend import conf
from scoring import ROUNDS

def save(store,y,d,*,in_transaction=False):
 g,r,h,a=(d[k] for k in ('game','round','home','away')); status=d['status']; hs=d.get('home_score'); aws=d.get('away_score')
 if not isinstance(g,str) or not g or len(g)>100 or r not in ROUNDS or status not in ('scheduled','live','halftime','final','postponed','reported'): raise ValueError('Invalid game or status')
 if status in ('live','halftime','final','reported') and any(type(x) is not int or x<0 for x in (hs,aws)): raise ValueError('Scores required')
 if status in ('scheduled','postponed') and (hs is not None or aws is not None): raise ValueError('Scores must be null')
 if status in ('final','reported') and hs==aws: raise ValueError('Playoff game cannot end tied')
 with (nullcontext() if in_transaction else store.tx()):
  store.state(y)
  if store.archived(y): raise ValueError('Season archived')
  teams={x[0] for x in store.db.execute('SELECT code FROM team WHERE season=?',(y,))}
  if h==a or not {h,a}<=teams or (conf(h)==conf(a))!=(r!='SB'): raise ValueError('Invalid matchup')
  old=store.db.execute('SELECT round,home,away FROM game WHERE season=? AND id=?',(y,g)).fetchone()
  if old and old!=(r,h,a): raise ValueError('Game metadata conflict')
  others=store.db.execute('SELECT home,away FROM game WHERE season=? AND round=? AND id<>?',(y,r,g)).fetchall()
  if len(others)>=dict(zip(ROUNDS,(6,4,2,1)))[r] or any({h,a}&set(x) for x in others): raise ValueError('Duplicate matchup or round limit')
  prev=store.db.execute('SELECT status FROM game_score WHERE season=? AND game=?',(y,g)).fetchone()
  if prev and prev[0]=='final' and status!='final': raise ValueError('Cannot reopen final game')
  store.db.execute('INSERT OR IGNORE INTO game VALUES (?,?,?,?,?)',(y,g,r,h,a))
  store.db.execute('INSERT OR REPLACE INTO game_score VALUES (?,?,?,?,?,?)',(y,g,status,hs,aws,time.time()))
  store.db.execute('INSERT INTO audit VALUES (?,?,?)',(y,time.time(),'Scoreboard snapshot: '+g))

def games(store,y):
 store.state(y)
 return [dict(zip(('game','round','home','away','status','home_score','away_score','updated'),x)) for x in store.db.execute("SELECT g.id,g.round,g.home,g.away,coalesce(s.status,'unknown'),s.home_score,s.away_score,s.updated FROM game g LEFT JOIN game_score s ON s.season=g.season AND s.game=g.id WHERE g.season=? ORDER BY CASE g.round WHEN 'WC' THEN 1 WHEN 'DIV' THEN 2 WHEN 'CONF' THEN 3 ELSE 4 END,g.id",(y,))]
