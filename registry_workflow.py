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
