import csv
import pytest

import league
from lifecycle import LifecycleStore
from pool_draft import DraftApproval
from scoring import BASE
from staging import populate
from updates import FileProvider


@pytest.fixture
def store(tmp_path):
    path=tmp_path/'fixture.db'
    populate(path,1)
    s=LifecycleStore(path)
    yield s
    s.db.close()


def test_eligibility():
    players=[dict(id=status,status=status) for status in ['ACT','DEV','PS','RET','PUP','SUS','IR','NFI']]
    preview=DraftApproval().preview(dict(players=players))
    assert {p['id'] for p in preview['players']}=={'ACT','PUP','SUS','IR','NFI'}


def test_reports(store,tmp_path):
    pid='BUF-QB-1'
    source=tmp_path/'reports.csv'
    source.write_text('season,week,gsis_id,team,report_status\n2099,15,BUF-QB-1,BUF,Out\n2099,16,BUF-QB-1,BUF,Questionable\n')
    def info():
        return league.summaries(store,'2099')[pid]
    def refresh():
        return league.refresh(store,'2099','injuries',FileProvider(source),automatic=True)
    assert refresh()['updated']==1
    assert info()['status']=='QUES'
    league.set_status(store,'2099',pid,'IR')
    before=info()
    refresh()
    assert before==info() and info()['status']=='IR'
    league.set_status(store,'2099',pid,'')
    assert info()['manual'] and not info()['status']
    league.set_status(store,'2099',pid,None)
    assert info()['status']=='QUES' and not info()['manual']
    store.close('2099')
    with pytest.raises(ValueError):
        refresh()


def test_weekly(store,tmp_path):
    original=store.standings('2099')
    path=tmp_path/'weekly.csv'
    with path.open('w') as f:
        writer=csv.DictWriter(f,fieldnames=['season','season_type','game_id','week','team','player_id','fumble_recovery_own',*BASE])
        writer.writeheader()
        for week in range(1,5):
            stats=dict.fromkeys(BASE,0)
            if week==3:
                stats=dict.fromkeys(BASE,'')
            writer.writerow(dict(stats,season=2099,season_type='POST' if week==4 else 'REG',game_id=str(week),
                                 team='DEN' if week==1 else 'BUF',player_id='BUF-DL-1',week=week,
                                 fumble_recovery_own=int(week==1),def_sacks=1 if week==1 else stats['def_sacks']))
    for _ in range(2):
        league.refresh(store,'2099','research',FileProvider(path))
    result=league.summaries(store,'2099',True)
    player=result['BUF-DL-1']
    assert [w['points'] for w in player['weekly']]==[14,0,None]
    assert player['reference_games']==2 and player['reference_ppg']==7
    assert player['weekly'][0]['team']=='DEN'
    assert not result['BUF-DL-2'].get('weekly')
    assert store.standings('2099')==original
    assert not store.db.execute('SELECT 1 FROM stat').fetchone()


def test_private_rooms(store):
    token=store.invite('2099','Tester')
    def chat(admin=False,**data):
        return league.chat(store,'2099',token,admin,data)['messages']
    with pytest.raises(PermissionError):
        league.chat(store,'2099','wrong',False,{})
    with pytest.raises(PermissionError):
        league.chat(store,'2025',token,False,{})
    with pytest.raises(PermissionError):
        chat(action='send',channel='announcements',body='fake')
    chat(True,action='send',channel='announcements',body='Notice')
    assert not chat()
    m=chat(action='send',body='One',name='Other')[0]
    assert m['name']=='Tester' and not m['admin']
    mid=m['id']
    for action in ['remove','pin']:
        with pytest.raises(PermissionError):
            chat(action=action,id=mid)
    with pytest.raises(ValueError):
        chat(True,action='remove',channel='announcements',id=mid)
    assert chat(action='react',id=mid,emoji='👍')[0]['reactions']=={'👍':1}
    assert chat(action='send',id=mid,body='Two')[0]['reply']=='One'
    assert chat(True,action='pin',id=mid)[0]['pinned']
    assert chat(True,action='remove',id=mid)[0]['reply'] is None
    store.db.execute("INSERT INTO archive VALUES('2099','test','{}',1)")
    assert len(chat())==1
    with pytest.raises(ValueError):
        chat(True,action='send',body='closed')


def test_busy_room(store):
    def room(**data):
        return league.chat(store,'2099','',True,data)
    msg=room(action='send',body='Important')['messages'][0]
    room(action='pin',id=msg['id'])
    for i in range(61):
        room(action='send',body=str(i))
    result=room()
    assert result['messages'][0]['body']=='Important'
    assert len(result['messages'])==61
    older=room(before=result['cursor'])
    assert [m['body'] for m in older['messages']]==['0']
    assert older['cursor'] is None


def test_pre_league_database(tmp_path):
    path=tmp_path/'old.db'
    populate(path,2)
    s=LifecycleStore(path)
    before=s.standings('2099')
    for name in ('league_reaction','league_message','league_player'):
        s.db.execute('DROP TABLE '+name)
    s.db.close()
    for _ in range(2):
        s=LifecycleStore(path)
        assert len(s.pool('2099'))==196
        assert s.standings('2099')==before
        assert not s.db.execute('PRAGMA foreign_key_check').fetchall()
        assert s.db.execute('PRAGMA integrity_check').fetchone()==('ok',)
        s.db.close()


def test_reply_identity_and_badges(store):
    token=store.invite('2099','Taylor')
    def send(admin=False,**data):
        return league.chat(store,'2099',token,admin,data)
    first=send(action='send',body='hello',name='Fake')['messages'][0]
    assert first['name']=='Taylor'
    reply=send(True,action='send',id=first['id'],body='Welcome')['messages'][0]
    assert reply['reply_name']=='Taylor' and reply['admin']
    status=send(action='latest')
    assert 'messages' not in status and status['latest']['general']==reply['id']
    assert status['reader']!=send(True,action='latest')['reader']
    assert send(True,action='remove',id=first['id'])['messages'][0]['reply_name'] is None
    with pytest.raises(PermissionError):
        league.chat(store,'2099','invalid',False,dict(action='latest'))


def test_isolated_preview(tmp_path,store):
    before=store.dashboard('2099')
    def fixture(name,rows):
        path=tmp_path/name
        with path.open('w') as f:
            csv.writer(f).writerows(rows)
        return FileProvider(path)
    teams='BUF NE JAX LAC HOU PIT GB CHI LAR CAR PHI SF DEN SEA'.split()
    schedule=fixture('schedule',[['season','game_type','away_team','home_team'],
        *[[2025,'WC',a,b] for a,b in zip(teams[:12:2],teams[1:12:2])],
        [2025,'DIV','BUF','DEN'],[2025,'DIV','SF','SEA']])
    roster=fixture('roster',[['season','week','team','gsis_id','full_name','position','status','status_description_abbr'],
        *[[2025,18,t,t+p,t+p,p,'RES' if t=='BUF' else 'ACT','PUP' if p=='DE' else ''] for t in teams for p in ('QB','DE')]])
    stats=fixture('weekly',[['season','season_type','game_id','week','player_id',*BASE],
        [2025,'REG','first',1,'BUFDE',*[int(k=='def_sacks') for k in BASE]]])
    data=league.historical_research(schedule_provider=schedule,roster_provider=roster,stats_provider=stats)
    assert data['forced_coverage']==dict(missing=1,zero=0,positive=0)
    assert len(data['players'])==28
    assert data['warning_counts']=={'Review · PUP':1,'Review · RES':1}
    assert {p['id']:p['status'] for p in data['players'] if p['status']}=={'BUFDE':'PUP','BUFQB':'RES'}
    assert next(p for p in data['players'] if p['id']=='BUFDE')['reference_ppg']==10
    assert store.dashboard('2099')==before
    assert len(store.catalog())==1


def test_roster_reasons():
    for detail,expected in [('Reserve/Injured','IR'),('Suspended','SUS'),
                            ('Physically unable to perform','PUP'),('Reserve/Non-Football Injury','NFI'),
                            ('Reserve','RES'),('Unknown','RES')]:
        assert league.roster_status(dict(status='RES',status_description=detail))==expected
    assert league.roster_status(dict(status='RES',status_description='Injured',status_description_abbr='SUS'))=='RES'
    assert league.designation('INA')=='INA'
    assert league.designation('RES')=='RES'


def test_inferred_reserve_codes():
    for raw,expected in [('R01','IR'),('R04','PUP'),('R48','IR-R'),('R05','RES'),('R49','RES')]:
        assert league.roster_status(dict(status='RES',status_description_abbr=raw))==expected
        assert league.roster_status(dict(status='ACT',status_description_abbr=raw))=='ACT'
    assert league.roster_status(dict(status='RES',status_description_abbr='R01',status_description='PUP'))=='RES'
