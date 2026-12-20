"""Opt-in public summary, with no review records or unrevealed entries."""
from provisional_dashboard import dashboard

def public_preview(store,path,season,enabled=False):
    if not enabled or store.archived(season):
        return {'enabled':False}
    d=dashboard(store,path,season)
    return {'enabled':True,'revealed':d['revealed'],'official':False,'leaders':d.get('leaders',[]) if d['revealed'] else [],
            'entries':[{'name':x['name'],'rounds':x['rounds'],'bonus':x['bonus'],
                        'players':x.get('players',[]),'total':x['total'],'ranks':x['ranks'],'pending_count':len(x['pending'])} for x in d['entries']]}
