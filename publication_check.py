"""Isolated synthetic publication and entry lifecycle diagnostic."""
import time
from lifecycle import LifecycleStore
from pool_draft import DraftApproval

def run():
    s=LifecycleStore(':memory:')
    try:
        teams='BUF BAL CIN CLE DEN HOU KC PHI DAL NYG SEA SF LAR DET'.split()
        players=[dict(id=t+p,name=t+' '+p,team=t,pos=p,reference_games=10,reference_ppg=12.5) for t in teams for p in ('QB','RB','WR','TE','DL','LB')]
        a=DraftApproval(); d=a.preview(dict(season='2098',teams=teams,players=players)); token=d['draft_token']; deadline=time.time()+3600
        def rejected(fn):
            try: fn()
            except ValueError: return True
            return False
        checks={}
        checks['invalid_deadline_rejected']=rejected(lambda:a.publish(s,token,0,True))
        checks['confirmation_required']=rejected(lambda:a.publish(s,token,deadline,False))
        checks['no_season_before_approval']=not s.catalog()
        result=a.publish(s,token,deadline,True)
        checks['published']=result['published'] and len(s.pool('2098'))==84
        checks['reference_stats_preserved']=all(p['reference_ppg']==12.5 for p in s.pool('2098'))
        checks['duplicate_publication_rejected']=rejected(lambda:a.publish(s,token,deadline,True))
        invite=s.invite('2098','Synthetic participant')
        picks={t+'-O':t+p for t,p in zip(teams,['QB']*3+['RB']*4+['WR']*5+['TE']*2)}
        picks.update({t+'-D':t+'DL' for t in teams}); picks.update({'AFC-O':'BUFRB','NFC-O':'PHIQB','AFC-D':'BUFLB','NFC-D':'PHILB'})
        pred={'AFC':'BUF','NFC':'PHI'}
        s.save_draft(invite,picks,pred,0)
        checks['draft_recovered']=s.read_draft(invite)['picks']==picks
        checks['draft_private']=s.public('2098')==[]
        s.submit(invite,picks,pred)
        checks['draft_removed']=s.read_draft(invite)['revision']==0
        checks['entry_hidden_until_reveal']=s.public('2098')==[]
        s.close('2098'); s.reveal('2098')
        checks['entry_revealed']=len(s.public('2098'))==1 and s.public('2098')[0]['picks']==picks
        checks['closed_draft_rejected']=rejected(lambda:s.save_draft(invite,{}, {},0))
        return dict(passed=all(checks.values()),checks=checks,synthetic=True,isolated=True,official_database_changed=False)
    finally: s.db.close()
