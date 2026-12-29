"""Persistent, isolated review workspace. Never modifies official scoring tables."""
import sqlite3, json, time
from hybrid_preview import evidence
import stat_controls as controls

class ReviewStore:
    def __init__(self, path):
        self.db=sqlite3.connect(path)
        controls.initialize(self.db)
        self.db.executescript('''
        CREATE TABLE IF NOT EXISTS review_coverage(season TEXT, game TEXT, payload TEXT NOT NULL, PRIMARY KEY(season,game));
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
    def get(self,season,game,player,*,raw=False):
        if not self.db.execute("SELECT 1 FROM sqlite_master WHERE name='review_snapshot'").fetchone(): return None
        row=self.db.execute('SELECT revision,payload FROM review_snapshot WHERE season=? AND game=? AND player=?',(season,game,player)).fetchone()
        if not row: return None
        decisions={k:dict(value=v,reason=r) for k,v,r in self.db.execute('SELECT category,value,reason FROM review_decision WHERE season=? AND game=? AND player=? AND revision=?',(season,game,player,row[0]))}
        snap=dict(revision=row[0],**json.loads(row[1]),decisions=decisions)
        if not raw:
            # Older staging payloads predate the candidate list.
            for field in controls.TOUCHDOWNS:
                value=snap['values'].get(field)
                if value is not None and float(value) and field not in snap.get('candidates',{}):
                    snap.setdefault('candidates',{})[field]={'previous report':value}
                    if field not in snap['pending']: snap['pending'].append(field)
            for k, item in controls.overrides(self.db,(season,game,player)).items():
                snap['values'][k]=item['value']
                snap['sources'][k]='commissioner'
                if k not in decisions or item['source'] not in ('commissioner:live','commissioner:supplement'):
                    snap['disputes'].pop(k,None)
                    decisions.pop(k,None)
                snap.get('candidates',{}).pop(k,None)
                if k in snap['pending']: snap['pending'].remove(k)
            snap['review_required']=bool(snap['pending'] or set(snap['disputes'])-set(decisions))
        return snap
    def stage(self,season,game,player,live,postgame=None,components=None):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            old=self.get(season,game,player,raw=True)
            # A historical competition may predate forced-fumble scoring.
            from scoring import FORCED
            postgame=postgame or {}
            if self.db.execute("SELECT 1 FROM sqlite_master WHERE name='season'").fetchone() and self.db.execute(
                    'SELECT 1 FROM season WHERE id=?',(season,)).fetchone():
                config=self.db.execute("SELECT 1 FROM sqlite_master WHERE name='scoring_config'").fetchone()
                row=config and self.db.execute('SELECT rules FROM scoring_config WHERE season=?',(season,)).fetchone()
                if not row or FORCED not in json.loads(row[0])['QB']:
                    live={k:v for k,v in live.items() if k!=FORCED}
                    postgame={k:v for k,v in postgame.items() if k!=FORCED}
                else:
                    live={**live,FORCED:None}
            result=evidence(live,postgame,old,components)
            self.save_snapshot((season,game,player),old,result)
            return self.get(season,game,player)

    def save_snapshot(self,key,old,result):
        """Compare raw observations only, never the effective commissioner values."""
        if old and {k:v for k,v in old.items() if k not in ('revision','decisions')}==result:
            return False
        revision=old['revision']+1 if old else 1
        self.db.execute("""INSERT INTO review_snapshot VALUES (?,?,?,?,?)
                           ON CONFLICT(season,game,player) DO UPDATE SET
                           revision=excluded.revision,payload=excluded.payload""",
                        (*key,revision,json.dumps(result,sort_keys=True)))
        return True

    def decide(self,season,game,player,revision,category,source,reason):
        if not isinstance(reason,str) or not reason.strip() or len(reason)>1000: raise ValueError('Review reason required')
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            current=self.get(season,game,player)
            if not current or current['revision']!=revision: raise ValueError('Stale review')
            dispute=current['disputes'].get(category)
            if not dispute or source not in ('live','supplement'): raise ValueError('Select a disputed source')
            # Workspace-only diagnostics keep revision-bound source choices.
            # In a competition an approved source also pins the chosen value.
            if self.db.execute("SELECT 1 FROM sqlite_master WHERE name='archive'").fetchone():
                if self.db.execute('SELECT 1 FROM archive WHERE id=?',(season,)).fetchone():
                    raise ValueError('Season archived')
                if self.db.execute('SELECT 1 FROM game WHERE season=? AND id=?',(season,game)).fetchone():
                    controls.correct(self.db,(season,game,player),category,float(dispute[source]),
                                     dispute['live'],'commissioner:'+source,False)
            self.db.execute('INSERT INTO review_decision VALUES (?,?,?,?,?,?,?,?)',(season,game,player,revision,category,dispute[source],reason.strip(),time.time()))
            return self.get(season,game,player)
