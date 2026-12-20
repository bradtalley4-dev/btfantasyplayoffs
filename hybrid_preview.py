"""Pure reconciliation preview; never writes official statistics."""
from scoring import BASE
from provider_diagnostic import number

SUPPLEMENT={'fumble_recovery_opp','def_tds','special_teams_tds'}

def preview(live, postgame=None, previous=None):
    """Inputs must already be identity-validated for the same player/game.
    Nulls stay unknown; postgame disagreements require explicit review.
    """
    postgame=postgame or {}; previous=previous or {}
    values={}; sources={}; disputes={}; pending=[]
    for k in BASE:
        a=number(live.get(k)); b=number(postgame.get(k)); old=number(previous.get(k))
        if k in SUPPLEMENT:
            v=b if b is not None else old
            source='supplement' if b is not None else 'retained'
        else:
            v=a if a is not None else (b if b is not None else old)
            source='live' if a is not None else ('supplement' if b is not None else 'retained')
            if a is not None and b is not None and a!=b:
                disputes[k]={'live':str(a),'supplement':str(b)}
        if v is None or (k in SUPPLEMENT and b is None): pending.append(k)
        values[k]=None if v is None else str(v)
        sources[k]='unknown' if v is None else source
    return dict(values=values,sources=sources,disputes=disputes,pending=pending,official=False,review_required=bool(disputes or pending))
