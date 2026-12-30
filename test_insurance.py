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

from insurance_demo import YEAR, fixture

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
               announced=self.at-600,source='website',injury_out=True,eligible_at_lock=True)
        return handle(self.s,{**d,**kw},admin=admin,token=self.jo)

    def test_exact_request_and_late_processing(self):
        with patch('insurance.time.time',return_value=self.at-1):
            self.act('request',name='Lee')
        stamp=self.s.db.execute('SELECT at FROM swap').fetchone()[0]
        self.assertNotIn('requested',str(handle(self.s,dict(season=YEAR),token=self.lee)))
        self.assertEqual(self.s.receipt(self.jo)['picks']['BUF-D'],'BUFDL')
        with patch('insurance.time.time',return_value=self.at):
            with self.assertRaises(ValueError): self.act('request',previous=stamp)
            for wrong in [dict(target='BUFLB'),dict(announced=self.at),dict(announced=self.at+1),dict(inactive=False),dict(active=False)]:
                with self.assertRaises(ValueError): self.act('approve',True,previous=stamp,**wrong)
            self.act('approve',True,previous=stamp)
        self.assertEqual(self.s.receipt(self.jo)['picks']['BUF-D'],'BUFDB')
        self.assertEqual(self.s.receipt(self.lee)['picks']['BUF-D'],'BUFDL')
        self.game('DIV')
        self.s.record(YEAR,'DIV','DIV','BUF','BAL','BUFDB',dict(def_sacks=1))
        self.assertEqual(self.s.standings(YEAR)[0]['total'],10)

    def test_manual_and_deadlines(self):
        with patch('insurance.time.time',return_value=self.at+7200):
            for source in ['text','email','call']:
                with self.assertRaises(ValueError):
                    self.act('approve',True,source=source,verified_request=True,received=self.at)
            self.act('approve',True,source='call',verified_request=True,received=self.at-1,announced=self.at-2,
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

    def test_email_after_kickoff(self):
        with patch('insurance.time.time',return_value=self.at+300):
            self.act('approve',True,source='email',verified_request=True,received=self.at-1)
        self.assertEqual(self.s.receipt(self.jo)['picks']['BUF-D'],'BUFDB')
        self.assertIn('email received',self.s.db.execute('SELECT event FROM audit ORDER BY rowid DESC LIMIT 1').fetchone()[0])

    def test_own_average_for_short_season(self):
        pool={p['id']:p for p in self.s.pool(YEAR)}
        for games,avg,partial,expected in [(1,7,False,'3.50'),(3,0,False,'0.00'),(5,13.51,True,'6.76')]:
            player=dict(pool['backup'],reference_games=games,reference_ppg=avg,partial=partial)
            self.assertEqual(base_credit(pool,player)[0],expected)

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
