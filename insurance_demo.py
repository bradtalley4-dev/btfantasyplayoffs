"""Fictional entries for temporary staging sessions and regression tests."""
import time
from contextlib import contextmanager

import scoreboard
from insurance import handle


@contextmanager
def closing_store(store):
    try:
        yield store
    finally:
        store.db.close()


YEAR='2026'

def fixture(s, *, alternate_defense=False):
    teams='BUF BAL CIN CLE DEN HOU KC PHI DAL NYG SEA SF LAR DET'.split()
    players=[dict(id=t+p,name=t+' '+p,team=t,pos=p,reference_games=10,reference_ppg=20)
             for t in teams for p in ('QB','RB','WR','TE','DL','LB','DB')]
    players.append(dict(id='backup',name='Backup QB',team='BUF',pos='QB'))
    s.new_season(YEAR,time.time()+3600,teams,players)
    picks={t+'-O':t+p for t,p in zip(teams,['QB']*3+['RB']*4+['WR']*5+['TE']*2)}
    picks.update({t+'-D':t+'DL' for t in teams})
    picks.update({'AFC-O':'BUFRB','NFC-O':'PHIQB','AFC-D':'BUFLB','NFC-D':'PHILB'})
    tokens=[]
    for name in ('Jo','Lee'):
        token=s.invite(YEAR,name)
        tokens.append(token)
        if alternate_defense and name=='Lee':
            picks={**picks,'BUF-D':'BUFLB','AFC-D':'BUFDL'}
        s.submit(token,picks,dict(AFC='BUF',NFC='PHI'))
    s.close(YEAR)
    s.reveal(YEAR)
    return tokens


def run(data):
    import tempfile
    import entry_rehearsal as practice
    if data.get('action')=='start':
        folder=tempfile.TemporaryDirectory(prefix='bt-injury-')
        folder.insurance_demo=True
        now=int(time.time())
        with closing_store(practice.open_store(folder)) as s:
            jo,lee=fixture(s)
            for rnd,away,delay in [('WC','BAL',1800),('DIV','KC',5400)]:
                scoreboard.save(s,YEAR,dict(game=rnd,round=rnd,home='BUF',away=away,status='scheduled'))
                handle(s,dict(season=YEAR,action='kickoff',game=rnd,kickoff=now+delay,confirmed=True),admin=True)
            count=len(s.pool(YEAR))
        return practice.register(folder,[dict(name='Jo',token=jo),dict(name='Lee',token=lee)],now+practice.TTL,count)

    if not isinstance(data.get('session'),str):
        raise PermissionError('Injury rehearsal required')
    with closing_store(practice.connect('/api/insurance',True,data.get('session',''))) as s:
        if not getattr(s.rehearsal_folder,'insurance_demo',False):
            raise PermissionError('Injury rehearsal required')
        if data.get('action')=='finish':
            # This route has access only to a disposable practice DB.
            if data.get('confirmed') is not True:
                raise ValueError('Confirm end of rehearsal')
            with s.tx():
                s.db.execute("UPDATE kickoff SET at=min(at,?) WHERE season=?",(int(time.time()),YEAR))
            for rnd,away in [("WC","BAL"),("DIV","KC")]:
                scoreboard.save(s,YEAR,dict(game=rnd,round=rnd,home='BUF',away=away,status='final',
                                             home_score=24,away_score=10))
                s.record(YEAR,rnd,rnd,'BUF',away,'BUFDB',dict(def_sacks=2))
                if rnd=='WC': s.record(YEAR,rnd,rnd,'BUF',away,'backup',dict(passing_yards=200))
            return s.dashboard(YEAR)
        return handle(s,dict(data,season=YEAR),admin=True)
