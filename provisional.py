"""Isolated scoring preview: never writes competition statistics."""
from stat_controls import relevant
from scoring import D, BASE, RULES

def player_preview(snapshot, position, rules=None):
    weights=(rules or RULES)[position]
    values=dict(snapshot['values']); pending=set(snapshot['pending'])
    pending.update(k for k,v in snapshot['sources'].items() if v in ('retained','unknown'))
    unresolved=set(snapshot['disputes'])-set(snapshot['decisions'])
    for k,decision in snapshot['decisions'].items():
        if k not in snapshot['disputes'] or decision['value'] not in snapshot['disputes'][k].values():
            raise ValueError('Invalid review decision')
        values[k]=decision['value']
    missing={k for k in weights if values.get(k) is None}
    pending={k for k in pending|missing if k in weights and relevant(position,k,values)}
    pending.update(snapshot.get('candidates',{}))
    points=sum((D(values[k])*D(weights[k]) for k in weights if values.get(k) is not None and k not in snapshot.get("candidates",{})),D(0))
    return dict(points=str(points),power_points=str(points*D('1.25')),pending=sorted(pending),unresolved=sorted(unresolved),revision=snapshot['revision'],complete=not (pending or unresolved),official=False)
