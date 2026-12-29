"""Explicitly approved identity reuse for read-only provider diagnostics."""
from contextlib import closing
import sqlite3
from reconciliation_store import ReviewStore

def merged(path, supplied):
    if not isinstance(supplied,dict): raise ValueError('Invalid mapping')
    with closing(ReviewStore(path)) as store:
        result=store.mapping('bdl')
    for external,reference in supplied.items():
        if external in result and result[external]!=reference:
            raise ValueError('Mapping conflicts with approved identity')
        result[external]=reference
    if len(set(result.values()))!=len(result): raise ValueError('Duplicate reference identity')
    return result

def approve(path, external, reference, confirmed):
    if not isinstance(external,str) or not external.isdigit() or not isinstance(reference,str) or not reference.startswith('00-'):
        raise ValueError('Invalid player IDs')
    with closing(ReviewStore(path)) as store:
        try: store.approve_mapping('bdl',external,reference,confirmed=confirmed)
        except sqlite3.IntegrityError as exc: raise ValueError('Reference identity already approved for another provider ID') from exc
        return {'approved':True,'mapping':store.mapping('bdl')}

def approve_bulk(path, suggestions, confirmed):
    """Atomically approve a server-generated set; never replace existing identities."""
    if confirmed is not True or not suggestions: raise ValueError('Explicit approval of nonempty suggestions required')
    pairs=[(r['provider_id'],r['reference_id']) for r in suggestions]
    if any(not isinstance(a,str) or not a.isdigit() or not isinstance(b,str) or not b.startswith('00-') for a,b in pairs): raise ValueError('Invalid player IDs')
    if len({a for a,b in pairs})!=len(pairs) or len({b for a,b in pairs})!=len(pairs): raise ValueError('Duplicate identity')
    with closing(ReviewStore(path)) as store:
        with store.db:
            store.db.execute('BEGIN IMMEDIATE')
            old=store.mapping('bdl'); combined=dict(old)
            for a,b in pairs:
                if a in old and old[a]!=b: raise ValueError('Conflicting identity')
                combined[a]=b
            if len(set(combined.values()))!=len(combined): raise ValueError('Conflicting reference identity')
            store.db.executemany('INSERT INTO reviewed_identity VALUES (?,?,?) ON CONFLICT(provider,external_id) DO NOTHING',[('bdl',a,b) for a,b in pairs])
            edges=[(r['provider_id'],r['reference_id']) for r in suggestions
                   if {r.get('provider_position'),r.get('position')}=={'DL','LB'}]
            if edges:
                store.db.execute('CREATE TABLE IF NOT EXISTS edge_identity(external_id TEXT, reference_id TEXT, PRIMARY KEY(external_id,reference_id))')
                store.db.executemany('INSERT OR IGNORE INTO edge_identity VALUES (?,?)',edges)
            return {'approved':True,'new':sum(a not in old for a,b in pairs),'reviewed':len(pairs)}
