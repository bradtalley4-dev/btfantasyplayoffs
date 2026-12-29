"""Pure reconciliation preview; never writes official statistics."""
from scoring import BASE, FORCED
from provider_diagnostic import number
from stat_controls import TOUCHDOWNS, RECOVERY

def preview(live, postgame=None, previous=None):
    """Inputs must already be identity-validated for the same player/game.
    Nulls stay unknown; postgame disagreements require explicit review.
    """
    postgame=postgame or {}; previous=previous or {}
    values={}; sources={}; disputes={}; pending=[]
    fields=list(BASE)
    if any(FORCED in row for row in (live,postgame,previous)): fields.append(FORCED)
    for k in fields:
        a=number(live.get(k)); b=number(postgame.get(k)); old=number(previous.get(k))
        if k == FORCED:
            # Only a postgame observation can supply this credit, including explicit zero.
            v=b
            source='supplement' if b is not None else 'unknown'
        elif k in TOUCHDOWNS:
            v=b if b is not None else old
            source='supplement' if b is not None else 'retained'
        else:
            v=a if a is not None else (b if b is not None else old)
            source='live' if a is not None else ('supplement' if b is not None else 'retained')
            if a is not None and b is not None and a!=b:
                if k==RECOVERY:
                    v,source=b,'supplement'
                disputes[k]={'live':str(a),'supplement':str(b)}
        if v is None or (k in TOUCHDOWNS and b is None): pending.append(k)
        values[k]=None if v is None else str(v)
        sources[k]='unknown' if v is None else source
    return dict(values=values,sources=sources,disputes=disputes,pending=pending,official=False,review_required=bool(disputes or pending))


def evidence(live, postgame, previous, components=None):
    """Keep one set of observations per touchdown category, never a component sum."""
    result = preview(live, postgame, previous['values'] if previous else None)
    # Preserve independent agreement too, so a later correction can create a dispute.
    agreed = {k:str(number(v)) for k,v in postgame.items() if k in result["values"]
              and number(v) is not None and number(v)==number(live.get(k))
              and result['sources'][k]=='live'}
    if agreed:
        result['agreed'] = agreed
    candidates = {}
    if components is None:
        components = (previous or {}).get('components', {})
    components = {k: str(number(components[k])) for fields in TOUCHDOWNS.values() for k in fields
                  if number(components.get(k)) is not None}
    # A later null/zero cannot silently clear a reported touchdown.
    for k,v in (previous or {}).get('components', {}).items():
        if number(v) and not number(components.get(k)):
            components[k]=v
    if components:
        result['components'] = components
    for category, fields in TOUCHDOWNS.items():
        signals = {k: components[k] for k in fields if number(components.get(k))}
        if number(postgame.get(category)):
            signals['postgame'] = str(postgame[category])
        if number(live.get(category)):
            signals['live'] = str(live[category])
        if not signals and (previous or {}).get('candidates',{}).get(category):
            signals=previous['candidates'][category]
        if signals:
            candidates[category] = signals
            if category not in result['pending']:
                result['pending'].append(category)
        elif all(k in components for k in fields) and number(postgame.get(category)) is None:
            result['values'][category] = '0'
            result['sources'][category] = 'live'
            result['pending'].remove(category)
    if candidates:
        result['candidates'] = candidates
    result['review_required'] = bool(result['pending'] or result['disputes'])
    return result
