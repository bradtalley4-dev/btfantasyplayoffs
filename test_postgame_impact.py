from lifecycle import LifecycleStore
from official_publication import inspect, _impact
from reconciliation_store import ReviewStore
from scoreboard import save
from staging import populate


def seed_game(path):
    populate(path)
    s = LifecycleStore(path)
    review = ReviewStore(path)
    try:
        s.close('2099')
        s.reveal('2099')
        entry = s.public('2099')[0]
        player = entry['picks']['AFC-D']
        team = player.split('-')[0]
        save(s,'2099',dict(game='FinalTest',round='SB',home=team,away='SEA',
                           status='final',home_score=20,away_score=10))
        values = dict.fromkeys(s.rules('2099')['LB'],0)
        review.stage('2099','FinalTest',player,dict(values,def_tackles_solo=2),
                     dict(values,def_tackles_solo=1))
        return entry,player
    finally:
        review.close()
        s.db.close()


def test_disputed_game_preview(tmp_path):
    path = tmp_path/'db'
    entry,player = seed_game(path)
    s = LifecycleStore(path)
    try:
        report = inspect(s,'2099','FinalTest')
        assert not report['ready']
        assert report['blocked']==[player]
        dispute, = report['checks'][0]['disputes']
        assert dispute['field']=='def_tackles_solo'
        impact = next(i for i in dispute['impacts'] if i['name']==entry['name'])
        assert impact['power'] and float(impact['weekly'])==-1.25
        assert float(impact['overall'])==(-1.5625 if entry['pred']['AFC']==player.split('-')[0] else -1.25)
        assert not s.db.execute('SELECT 1 FROM stat').fetchone()
    finally:
        s.db.close()


def test_weekly_excludes_prediction_bonus():
    entries = [dict(power=True,bonus=True),dict(power=False,bonus=False)]
    power, standard = _impact(entries,dict(live='1',supplement='3'),4)
    assert float(power['weekly'])==10 and float(power['overall'])==12.5
    assert float(standard['weekly'])==float(standard['overall'])==8
