import json
from scoring import ScoringStore, RULES, UNIVERSAL_IDP, new_season_rules
from backend import Store

def test_new_and_existing_season_rules(tmp_path):
    path=str(tmp_path/'test.db')
    teams='BUF MIA NE NYJ BAL CIN CLE DAL NYG PHI WAS CHI DET GB'.split()
    old=Store(path)
    old.create('2026',9999999999,teams,[])
    old.db.close()
    s=ScoringStore(path)
    assert s.rules('2026')==RULES
    s.create('2027',9999999999,teams,[])
    s.create('2025',9999999999,teams,[])
    assert s.rules('2025')==RULES
    for p in ('DL','LB','DB'):
        assert all(s.rules('2027')[p][k]==v for k,v in UNIVERSAL_IDP.items())
        assert sum(s.rules('2027')[p][k] for k in ('def_sacks','def_qb_hits','def_tackles_for_loss','def_tackles_solo'))==18
    for p in ('QB','RB','WR','TE'):
        assert s.rules('2027')[p]==s.rules('2027')['DL']
    s.db.close()
    assert ScoringStore(path).rules('2027')==new_season_rules('2027')
