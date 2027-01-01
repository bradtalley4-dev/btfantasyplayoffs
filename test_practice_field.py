import json
import pytest
from commissioner_rehearsal import write_rows
from practice_field import playoff_teams, current_roster
from test_entry_rehearsal import pool, TEAMS
from backend import AFC
from scoring import BASE, FORCED
from updates import FileProvider


def standings():
    def group(teams):
        return dict(standings=dict(season=2026,entries=[
            dict(team=dict(abbreviation=t),stats=[dict(name='playoffSeed',value=i)])
            for i,t in reversed(list(enumerate(teams,1)))]))
    return dict(children=[group([t for t in TEAMS if t in AFC]+['BAL']),
                          group([t for t in TEAMS if t not in AFC]+['DAL'])])


def test_standings():
    data=standings()
    assert playoff_teams(data)==sorted(TEAMS)
    conference=data['children'][0]['standings']
    conference['season']=2025
    with pytest.raises(ValueError):
        playoff_teams(data)
    conference['season']=2026
    conference['entries'][0]['stats'][0]['value']=1
    with pytest.raises(ValueError):
        playoff_teams(data)
    conference['entries'].pop()
    conference['entries'].pop()
    with pytest.raises(ValueError):
        playoff_teams(data)


def fixture(path):
    paths=[path/name for name in ('teams.json','rosters.csv','stats.csv')]
    paths[0].write_text(json.dumps(standings()))
    players=pool()['players']
    roster=[dict(season=2026,week=16,team=p['team'],gsis_id=p['id'],full_name=p['name'],
                 position=p['pos'],status=p['status']) for p in players]
    write_rows(paths[1],roster+[dict(roster[0],week=17)])
    stats=[dict(dict.fromkeys(BASE,0),season=2026,season_type='REG',week=17,team=p['team'],
                player_id=p['id'],game_id='example',receptions=2,def_fumbles_forced=0)
           for p in players]
    stats[1][FORCED]=1
    write_rows(paths[2],stats+[dict(stats[0],season=2025,receptions=99),dict(stats[0],season_type='POST',week=19)])
    return current_roster(*map(FileProvider,paths))


def test_current_scores(tmp_path):
    result=fixture(tmp_path)
    assert result['roster_week']==16 and result['stats_week']==17
    players={p['id']:p for p in result['players']}
    assert players['BUFQB']['reference_ppg']==2
    assert players['BUFRB']['reference_ppg']==10
