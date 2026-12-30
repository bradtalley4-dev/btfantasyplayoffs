import pytest
from cloud_replay import replay
from commissioner_rehearsal import write_rows
from scoring import BASE, FORCED
from updates import FileProvider


def test_walkthrough(tmp_path):
    schedule, stats = [], []
    for week, (rnd, pairs) in enumerate([
        ('WC','BUF-NE CIN-PIT HOU-JAX SF-LAR GB-CHI TB-CAR'),
        ('DIV','BUF-KC CIN-HOU SF-SEA GB-TB'),
        ('CON','BUF-CIN SF-GB'), ('SB','BUF-SF')],19):
        for pair in pairs.split():
            away, home = pair.split('-')
            row = dict(season=2025, week=week, game_id=f'2025_{week}_{away}_{home}')
            schedule.append(dict(**row, game_type=rnd, away_team=away, home_team=home,
                                 away_score=21, home_score=10, result=-11))
            for team, opponent in [(away,home),(home,away)]:
                for i,pos in enumerate(['QB','RB','WR','TE','DB','DL']):
                    values = dict.fromkeys(BASE,0)
                    if week == 19 and pos == "WR": values["special_teams_tds"] = 1
                    values.update(receptions=1,def_sacks=1,def_fumbles_forced=1,
                                  fumble_recovery_own=1)
                    stats.append(dict(**row, **values, team=team, opponent_team=opponent,
                                      season_type='POST', position=pos, player_id=f'{team}{i}'))
    sp,pp = tmp_path/'s.csv',tmp_path/'p.csv'
    write_rows(sp,schedule)
    write_rows(pp,stats)
    def run():
        return replay(FileProvider(sp),FileProvider(pp),2025,commissioner=True)
    steps=run()['stages']
    assert [len(s['games']) for s in steps]==[0,6,10,12,13]
    assert all(len(s['entries'])==12 for s in steps)
    assert not any(r['total'] for r in steps[0]['standings'])
    assert not any(r['bonus'] for s in steps[:-1] for r in s['standings'])
    alex=next(e for e in steps[-1]['entries'] if e['name']=='Replay 01')
    assert len(alex['players'])==32
    assert alex['bonus']==alex['rounds']['SB']/4>0
    assert {p['scores'][3] for p in alex['players'] if p['kind']=='standard'}=={0,23}
    regular=[dict(r,season_type='REG',week=18,game_id='2025_18_'+r['team']) for r in stats if r['week']==20]
    write_rows(pp,stats+regular)
    dress=replay(FileProvider(sp),FileProvider(pp),2025,commissioner=True,injuries=True)
    assert dress['practice']['credit']=='11.50'
    assert [len(t['eliminated']) for t in dress['stages']]==[0,6,10,12,13]
    final=dress['stages'][-1]['entries']
    def pick(name,player):
        return next(p for e in final if e['name']==name for p in e['players'] if p['name']==player)
    assert pick('Replay 01',dress['practice']['original'])['scores'][1:3]==[11.5,23]
    assert pick('Replay 02',dress['practice']['original'])['scores'][1:3]==[23,23]
    assert pick('Replay 03',dress['practice']['swap'])['scores'][:2]==[23,23]
    stats[0][FORCED]=''
    write_rows(pp,stats)
    with pytest.raises(ValueError,match='reconciliation'):
        run()


def test_inactive_requires_matching_week_team_id_and_no_conflict(tmp_path):
    from commissioner_rehearsal import annotate_inactive
    path = tmp_path/'roster.csv'
    row = dict(season=2025,week=19,team='LA',gsis_id='a',status='INA')
    write_rows(path,[row,dict(row,week=20,status='ACT'),dict(row,week=20)])
    data = dict(games=[dict(game=f'2025_{week}_LAR_CAR',
                           missing=[dict(id='a',team='LAR'),dict(id='b',team='LAR'),
                                    dict(id='a',team='CAR')]) for week in (19,20,21)])
    annotate_inactive(data,path)
    assert [[p['inactive'] for p in g['missing']] for g in data['games']] == [
        [True,False,False],[False]*3,[False]*3]
