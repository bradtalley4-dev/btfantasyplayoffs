import tempfile
import time
import unittest
from unittest.mock import patch
from pathlib import Path

import participant_admin
import provisional_dashboard
import scoreboard
from insurance import handle, base_credit
from lifecycle import LifecycleStore

YEAR='2026'

def fixture(s):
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
        s.submit(token,picks,dict(AFC='BUF',NFC='PHI'))
    s.close(YEAR)
    s.reveal(YEAR)
    return tokens

class InsuranceTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'test.db'
        self.s=LifecycleStore(self.path)
        self.addCleanup(self.s.db.close)
        self.jo,self.lee=fixture(self.s)
        self.at=int(time.time())+900
        self.game('WC')

    def game(self,r):
        self.r=r
        scoreboard.save(self.s,YEAR,dict(game=r,round=r,home='BUF',away='PHI' if r=='SB' else 'BAL',status='scheduled'))
        self.act('kickoff',True)

    def act(self,action,admin=False,**kw):
        d=dict(season=YEAR,game=self.r,action=action,kickoff=self.at,confirmed=True,
               name='Jo',player='BUFDL',target='BUFDB',active=True,inactive=True,
               announced=self.at-5400,source='website',injury_out=True,eligible_at_lock=True)
        return handle(self.s,{**d,**kw},admin=admin,token=self.jo)

    def test_exact_request_and_late_processing(self):
        self.act('request',name='Lee')
        stamp=self.s.db.execute('SELECT at FROM swap').fetchone()[0]
        self.assertNotIn('requested',str(handle(self.s,dict(season=YEAR),token=self.lee)))
        self.assertEqual(self.s.receipt(self.jo)['picks']['BUF-D'],'BUFDL')
        with patch('insurance.time.time',return_value=self.at):
            with self.assertRaises(ValueError): self.act('request',previous=stamp)
            for wrong in [dict(target='BUFLB'),dict(announced=self.at-5399),dict(inactive=False),dict(active=False)]:
                with self.assertRaises(ValueError): self.act('approve',True,previous=stamp,**wrong)
            self.act('approve',True,previous=stamp)
        self.assertEqual(self.s.receipt(self.jo)['picks']['BUF-D'],'BUFDB')
        self.assertEqual(self.s.receipt(self.lee)['picks']['BUF-D'],'BUFDL')
        self.game('DIV')
        self.s.record(YEAR,'DIV','DIV','BUF','BAL','BUFDB',dict(def_sacks=1))
        self.assertEqual(self.s.standings(YEAR)[0]['total'],10)

    def test_manual_and_deadlines(self):
        with patch('insurance.time.time',return_value=self.at+7200):
            for source in ['text','call']:
                with self.assertRaises(ValueError):
                    self.act('approve',True,source=source,verified_request=True,received=self.at)
            self.act('approve',True,source='call',verified_request=True,received=self.at-1,
                     player='BUFQB',target='backup')
        self.assertEqual(self.s.receipt(self.jo)['picks']['BUF-O'],'backup')
        self.assertIn('call received',self.s.db.execute("SELECT event FROM audit ORDER BY rowid DESC LIMIT 1").fetchone()[0])

    def test_invalid(self):
        for p,t in [('BUFQB','BUFWR'),('BUFDL','BUFLB'),('BUFDL','BALDB'),('BUFDL','BUFTE')]:
            with self.assertRaises(ValueError): self.act('request',player=p,target=t)
        for action in ['approve','cover','kickoff','choose']:
            with self.assertRaises(ValueError): self.act(action)
        with self.assertRaises(ValueError): self.act('cover',True)
        with self.assertRaises(PermissionError): handle(self.s,dict(season=YEAR),token='bad')
        self.act('request')
        with self.assertRaises(ValueError): self.act('kickoff',True,kickoff=self.at+100)

    def test_insurance_round_scoring(self):
        self.game('SB')
        with self.assertRaises(ValueError): self.act('choose')
        with self.assertRaises(ValueError): self.act('cover',True,eligible_at_lock=False)
        self.act('cover',True,player='BUFLB')
        self.act('choose',player='BUFLB')
        self.assertEqual(self.s.standings(YEAR)[0]['total'],0)
        self.s.record(YEAR,'SB','SB','BUF','PHI','BUFDB',dict(def_sacks=2))
        self.s.record(YEAR,'WC','WC','BUF','BAL','BUFLB',dict(def_sacks=1))
        with patch('insurance.time.time',return_value=self.at):
            with self.assertRaises(ValueError): self.act('choose',player='BUFLB',target=None)
            rows=self.s.dashboard(YEAR)['entries']
            self.assertEqual([(x['name'],x['total']) for x in rows],[('Jo',43.75),('Lee',28.125)])
            live=provisional_dashboard.dashboard(self.s,self.path,YEAR)['entries']
            self.assertEqual([float(x['total']) for x in live],[43.75,28.125])
            self.assertEqual(self.s.receipt(self.jo)['picks']['AFC-D'],'BUFLB')
            self.assertEqual(sum(sum(x['scores'])+x['bonus'] for x in rows[0]['players']),43.75)

    def test_recovery_and_rename(self):
        self.act('request')
        participant_admin.rename(self.s,YEAR,'Jo','Joseph')
        token=participant_admin.recover(self.s,YEAR,'Joseph')
        self.assertIn('requested',str(handle(self.s,dict(season=YEAR),token=token)))
        with self.assertRaises(PermissionError): handle(self.s,dict(season=YEAR),token=self.jo)

    def test_credit_fallback(self):
        pool={p['id']:p for p in self.s.pool(YEAR)}
        self.assertEqual(base_credit(pool,pool['backup']),('10.00','playoff pool QB average'))

    def test_first_game_before_global_close(self):
        self.s.db.execute('UPDATE season SET locked=0,revealed=0')
        self.act('request')
        self.assertEqual(self.s.public(YEAR),[])
        self.assertEqual(self.s.receipt(self.jo)['picks']['BUF-D'],'BUFDL')
        self.game('DIV')
        with self.assertRaises(ValueError): self.act('cover',True)

    def test_credit_selection_notification_and_privacy(self):
        from insurance import notices
        self.game('DIV')
        self.act('cover',True)
        self.assertEqual(notices(self.s,YEAR,'other'),[])
        self.assertEqual(len(notices(self.s,YEAR,self.jo)),1)
        self.act('choose',target=None)
        self.assertFalse(notices(self.s,YEAR,self.jo))
        self.assertEqual(len(notices(self.s,YEAR,self.lee)),1)
        with patch('insurance.time.time',return_value=self.at):
            self.assertFalse(notices(self.s,YEAR,self.lee))
            self.assertEqual(self.s.standings(YEAR)[0]['rounds']['DIV'],10)

    def test_schedule_import_eastern_and_repeat(self):
        from nflverse import schedule
        import datetime
        file=self.path.with_suffix('.csv')
        file.write_text('season,game_type,week,away_team,home_team,away_score,home_score,game_id,result,gameday,gametime\n'
                        '2026,DIV,20,BAL,BUF,,,2026_20_BAL_BUF,,2027-01-23,16:30\n')
        schedule(self.s,YEAR,file)
        stamp=self.s.db.execute("SELECT at FROM kickoff WHERE game='2026_20_BAL_BUF'").fetchone()[0]
        self.assertEqual(stamp,datetime.datetime.fromisoformat('2027-01-23T21:30:00+00:00').timestamp())
        self.assertEqual(schedule(self.s,YEAR,file)['applied'],0)

    def test_decline_and_stale_request(self):
        self.act('request')
        stamp=self.s.db.execute('SELECT at FROM swap').fetchone()[0]
        self.act('decline',True,previous=stamp)
        with self.assertRaises(ValueError): self.act('approve',True,previous=stamp)
        self.assertEqual(self.s.receipt(self.jo)['picks']['BUF-D'],'BUFDL')
