"""Resolve known team aliases to the season's stored code; never guess player IDs."""
ALIASES={'LA':'LAR','STL':'LAR','OAK':'LV','SD':'LAC','WSH':'WAS','JAC':'JAX'}
def canonical(code):
    code=code.strip().upper()
    return ALIASES.get(code,code)
def resolve(code, eligible):
    matches=[t for t in eligible if canonical(t)==canonical(code)]
    if len(matches)!=1: raise ValueError('Unknown or ambiguous team: '+code)
    return matches[0]
def player_id(raw, pool, mapping=None):
    return (mapping or {}).get(raw,raw) if (mapping or {}).get(raw,raw) in pool else None
