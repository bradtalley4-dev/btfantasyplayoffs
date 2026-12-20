"""Persistent, isolated review workspace. Never modifies official scoring tables."""
import sqlite3, json, time
from hybrid_preview import preview

class ReviewStore:
    def __init__(self, path):
        self.db=sqlite3.connect(path)
        self.db.executescript('''
        CREATE TABLE IF NOT EXISTS reviewed_identity(provider TEXT, external_id TEXT, reference_id TEXT NOT NULL, PRIMARY KEY(provider,external_id), UNIQUE(provider,reference_id));
        CREATE TABLE IF NOT EXISTS review_snapshot(season TEXT, game TEXT, player TEXT, revision INTEGER NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(season,game,player));
        CREATE TABLE IF NOT EXISTS review_decision(season TEXT, game TEXT, player TEXT, revision INTEGER, category TEXT, value TEXT NOT NULL, reason TEXT NOT NULL, at REAL NOT NULL, PRIMARY KEY(season,game,player,revision,category));
        ''')
    def close(self): self.db.close()
    def approve_mapping(self, provider, external, reference, *, confirmed=False):
        if confirmed is not True or not all(isinstance(v,str) and v.strip() for v in (provider,external,reference)):
            raise ValueError('Explicit identity approval required')
        with self.db:
            self.db.execute('INSERT INTO reviewed_identity VALUES (?,?,?) ON CONFLICT(provider,external_id) DO NOTHING',(provider,external,reference))
            if self.mapping(provider).get(external)!=reference: raise ValueError('Conflicting identity; no replacement allowed')
    def mapping(self,provider):
        return dict(self.db.execute('SELECT external_id,reference_id FROM reviewed_identity WHERE provider=?',(provider,)))
    def get(self,season,game,player):
        row=self.db.execute('SELECT revision,payload FROM review_snapshot WHERE season=? AND game=? AND player=?',(season,game,player)).fetchone()
        if not row: return None
        decisions={k:dict(value=v,reason=r) for k,v,r in self.db.execute('SELECT category,value,reason FROM review_decision WHERE season=? AND game=? AND player=? AND revision=?',(season,game,player,row[0]))}
        return dict(revision=row[0],**json.loads(row[1]),decisions=decisions)
    def stage(self,season,game,player,live,postgame=None):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            old=self.get(season,game,player)
            result=preview(live,postgame,old['values'] if old else None)
            payload=json.dumps(result,sort_keys=True)
            if old and all(old[k]==v for k,v in result.items()): return old
            rev=old['revision']+1 if old else 1
            self.db.execute('INSERT INTO review_snapshot VALUES (?,?,?,?,?) ON CONFLICT(season,game,player) DO UPDATE SET revision=excluded.revision,payload=excluded.payload',(season,game,player,rev,payload))
            return self.get(season,game,player)
    def decide(self,season,game,player,revision,category,source,reason):
        if not isinstance(reason,str) or not reason.strip() or len(reason)>1000: raise ValueError('Review reason required')
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            current=self.get(season,game,player)
            if not current or current['revision']!=revision: raise ValueError('Stale review')
            dispute=current['disputes'].get(category)
            if not dispute or source not in ('live','supplement'): raise ValueError('Select a disputed source')
            self.db.execute('INSERT INTO review_decision VALUES (?,?,?,?,?,?,?,?)',(season,game,player,revision,category,dispute[source],reason.strip(),time.time()))
            return self.get(season,game,player)
