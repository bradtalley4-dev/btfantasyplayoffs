import time,secrets
from backend import digest

def participants(s,y):
 s.state(y)
 return [dict(name=n,submitted=at,status='Submitted' if at is not None else 'In progress' if rev is not None else 'Invited') for n,at,rev in s.db.execute('SELECT i.name,e.submitted,d.revision FROM invite i LEFT JOIN entry e USING(token_hash) LEFT JOIN participant_draft d USING(token_hash) WHERE i.season=? ORDER BY i.name COLLATE NOCASE',(y,))]

def bulk(s,y,names):
 if not isinstance(names,list) or not 1<=len(names)<=100 or any(not isinstance(n,str) or not n.strip() or len(n.strip())>100 for n in names): raise ValueError('Enter 1–100 valid names')
 rows=[dict(name=n.strip(),token=secrets.token_urlsafe(32)) for n in names]
 with s.tx():
  s.check_invitation_open(y)
  s.db.executemany('INSERT INTO invite VALUES (?,?,?)',[(y,digest(r['token']),r['name']) for r in rows])
  s.db.execute('INSERT INTO audit VALUES (?,?,?)',(y,time.time(),f'Bulk invitations created: {len(rows)}'))
 return rows

def recover(s,y,name):
 token=secrets.token_urlsafe(32); new=digest(token)
 with s.tx():
  row=s.db.execute('SELECT i.token_hash,i.name,e.payload,e.submitted FROM invite i JOIN entry e USING(token_hash) WHERE i.season=? AND i.name=? COLLATE NOCASE',(y,name)).fetchone()
  if not row: raise ValueError('Submitted participant not found')
  old,n,p,at=row
  s.db.execute('DELETE FROM entry WHERE token_hash=?',(old,))
  s.db.execute('DELETE FROM invite WHERE token_hash=?',(old,))
  s.db.execute('INSERT INTO invite VALUES (?,?,?)',(y,new,n))
  s.db.execute('INSERT INTO entry VALUES (?,?,?)',(new,p,at))
  s.db.execute('INSERT INTO audit VALUES (?,?,?)',(y,time.time(),'Submitted invitation recovered'))
 return token

def rename(s,y,name,new):
 if not isinstance(new,str) or not new.strip() or len(new.strip())>100: raise ValueError('Invalid name')
 with s.tx():
  if s.archived(y): raise ValueError('Archived season cannot be renamed')
  if not s.db.execute('UPDATE invite SET name=? WHERE season=? AND name=? COLLATE NOCASE',(new.strip(),y,name)).rowcount: raise ValueError('Unknown participant')
  s.db.execute('UPDATE swap SET name=? WHERE season=? AND name=? COLLATE NOCASE',(new.strip(),y,name))
  s.db.execute('INSERT INTO audit VALUES (?,?,?)',(y,time.time(),'Participant name corrected'))
