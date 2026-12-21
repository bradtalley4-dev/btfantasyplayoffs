"""Local selective restore from a trusted commissioner SQLite backup."""
from contextlib import closing
from pathlib import Path
import sqlite3
from registry_workflow import approve_bulk

def read_backup(path):
    source=Path(path).resolve(strict=True)
    with closing(sqlite3.connect(source.as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('PRAGMA trusted_schema=OFF')
        db.execute('PRAGMA query_only=ON')
        if db.execute('PRAGMA quick_check').fetchall()!=[('ok',)]:
            raise ValueError('Backup integrity check failed')
        rows=db.execute('SELECT external_id, reference_id FROM reviewed_identity WHERE provider=?',('bdl',)).fetchall()
    if not rows or len(rows)>20000: raise ValueError('Invalid backup identity count')
    if any(not isinstance(a,str) or not a.isdigit() or not isinstance(b,str) or not b.startswith('00-') for a,b in rows): raise ValueError('Invalid backup identity')
    if len(set(a for a,b in rows))!=len(rows) or len(set(b for a,b in rows))!=len(rows): raise ValueError('Duplicate backup identity')
    return dict(rows)

def preview(destination, mapping):
    validate_mapping(mapping)
    with closing(sqlite3.connect(Path(destination).resolve(strict=True).as_uri()+'?mode=ro',uri=True)) as db:
        exists=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='reviewed_identity'").fetchone()
        old=dict(db.execute('SELECT external_id,reference_id FROM reviewed_identity WHERE provider=?',('bdl',))) if exists else {}
    reverse={b:a for a,b in old.items()}
    conflicts=[a for a,b in mapping.items() if (a in old and old[a]!=b) or (b in reverse and reverse[b]!=a)]
    return dict(total=len(mapping),existing=sum(old.get(a)==b for a,b in mapping.items()),new=sum(a not in old and a not in conflicts for a in mapping),conflicts=conflicts)

def restore(destination, mapping, confirmed=False):
    if confirmed is not True: raise ValueError('Explicit approval required')
    if preview(destination,mapping)['conflicts']: raise ValueError('Conflicting identities')
    return approve_bulk(destination,[dict(provider_id=a,reference_id=b) for a,b in mapping.items()],True)


def validate_mapping(mapping):
    if not isinstance(mapping,dict) or not 0<len(mapping)<=20000: raise ValueError('Invalid mapping count')
    if any(not isinstance(a,str) or not a.isascii() or not a.isdigit() or not isinstance(b,str) or not b.startswith('00-') or len(a)>32 or len(b)>32 for a,b in mapping.items()): raise ValueError('Invalid player IDs')
    if len(set(mapping.values()))!=len(mapping): raise ValueError('Duplicate reference identity')
    return mapping

if __name__=='__main__':
    import argparse,json
    parser=argparse.ArgumentParser(description='Extract only approved identities from a local backup')
    parser.add_argument('backup'); parser.add_argument('output')
    args=parser.parse_args()
    with open(args.output,'x',encoding='utf-8') as f: json.dump(validate_mapping(read_backup(args.backup)),f)
