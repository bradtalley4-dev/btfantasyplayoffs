import json
from contextlib import closing

import pytest

from backend import OFF
from bdl_adapter import normalize
from lifecycle import LifecycleStore
from scoring import new_season_rules, FORCED
from staging import populate


def test_uniform_examples_and_legacy(tmp_path):
    path=tmp_path/'db'
    populate(path,1)
    s=LifecycleStore(path)
    with closing(s.db):
        rules=s.rules('2099')
        for weights in rules.values():
            assert weights['receptions']==weights['def_tackles_solo']==weights['def_tackle_assists']==1
            assert weights['def_sacks']==weights['def_interceptions']==10
            assert weights['def_pass_defended']==weights[FORCED]==8
            assert weights['passing_interceptions']==-2
            assert weights==rules['QB']
            assert 4*weights['def_sacks']+5*weights['def_tackles_for_loss']+5*weights['def_qb_hits']+10==85
        old=new_season_rules('2025')
        assert old['TE']['receptions']==3 and old['WR']['receptions']==1.5
        s.db.execute("UPDATE scoring_config SET rules=? WHERE season='2099'",(json.dumps(old),))
    s=LifecycleStore(path)
    with closing(s.db):
        assert s.rules('2099')==old
        with pytest.raises(ValueError):
            s.record('2099','game','WC','BUF','DEN','BUF-QB-1',{FORCED:1})


def test_two_way_slots():
    s=LifecycleStore(':memory:')
    teams='JAX BUF MIA NE NYJ BAL CIN DAL NYG PHI WAS CHI DET GB'.split()
    positions=[pos for pos,n in OFF.items() for _ in range(n)]
    positions[0],positions[7]=positions[7],positions[0]
    players=[dict(team=t,name=t+p,pos=p,id=t+p) for t,p in zip(teams,positions)]
    players.extend(dict(team=t,name=t+'DB',pos='DB',id=t+'DB') for t in teams)
    players.extend(dict(team=t,name=t+p+'2',pos=p,id=t+p+'2') for t in ['BUF','DAL'] for p in ['WR','DB'])
    players.append(dict(team='JAX',name='Travis Hunter',pos='WR',id='hunter'))
    with pytest.raises(ValueError,match='duplicate Travis'):
        s.new_season('2026',9999999999,teams,players+[dict(players[-1],id='second',pos='DB')])
    s.new_season('2026',9999999999,teams,players)
    assert next(p for p in s.pool('2026') if p['id']=='hunter')['positions']==['WR','DB']
    picks={t+'-O':t+p for t,p in zip(teams,positions)}
    picks.update({t+'-D':t+'DB' for t in teams})
    picks.update({'AFC-O':'BUFWR2','AFC-D':'BUFDB2','NFC-O':'DALWR2','NFC-D':'DALDB2'})
    pred=dict(AFC='JAX',NFC='DAL')
    token=s.invite('2026','Duplicate')
    dup={**picks,'JAX-D':'hunter','AFC-O':'hunter'}
    with pytest.raises(ValueError,match='uplicate'):
        s.submit(token,dup,pred)
    with pytest.raises(ValueError,match='uplicate'):
        s.save_draft(token,dup,pred,0)
    for role in ['JAX-O','JAX-D','AFC-O','AFC-D']:
        s.submit(s.invite('2026',role),{**picks,role:'hunter'},pred)
    s.close('2026')
    s.reveal('2026')
    s.record('2026','game','SB','DAL','JAX','hunter',dict(receptions=2,def_interceptions=1,def_fumbles_forced=1))
    for entry in s.dashboard('2026')['entries']:
        player,=[p for p in entry['players'] if p['id']=='hunter']
        assert player['pos']==('WR' if entry['name'].endswith('-O') else 'DB')
        assert entry['total']==(31.25 if entry['name'].startswith('AFC') else 25)
    s.db.close()


def test_forced_reports_are_not_added():
    row=dict(player=dict(id=1),game=dict(id=2),team=dict(abbreviation='BUF'))
    def value(**stats):
        return normalize(dict(row,**stats))['stats'].get(FORCED)
    assert value() is None
    assert value(forced_fumbles='unknown',fumbles_forced=1) is None
    assert value(forced_fumbles=0)=='0'
    assert value(forced_fumbles=1,fumbles_forced=1)=='1'
    assert value(forced_fumbles=1,fumbles_forced=0) is None


def test_postgame_only_force_and_correction():
    from hybrid_preview import evidence
    from stat_controls import missing_observations
    from provisional import player_preview
    rules=new_season_rules('2026')
    live=dict.fromkeys(rules['DL'],0)
    live[FORCED]=3
    first=evidence(live,{},None)
    assert first['values'][FORCED] is None and FORCED in first['pending']
    for count in (2,1,0):
        snap=evidence(live,{FORCED:count},first)
        assert snap['sources'][FORCED]=='supplement'
        assert FORCED not in snap['disputes'] and not missing_observations(snap)
        result=player_preview(dict(snap,revision=1,decisions={}),'DL',rules)
        assert float(result['points'])==count*8
        assert float(result['power_points'])==count*10
        first=snap


def test_edge_labels_do_not_change_primary_position(tmp_path):
    from registry_workflow import approve_bulk
    from backend import display_positions
    assert display_positions('00-0036192','A.J. Epenesa','LB')==['DL','LB']
    path=tmp_path/'db'
    populate(path,1)
    s=LifecycleStore(path)
    with closing(s.db):
        s.db.execute("INSERT INTO player SELECT season,'00-1234567','Test Edge',team,pos FROM player WHERE pos='DL' LIMIT 1")
        approve_bulk(path,[dict(provider_id='123',reference_id='00-1234567',position='DL',provider_position='LB')],True)
        rows=[p for p in s.pool('2099') if p['id']=='00-1234567']
        assert len(rows)==1 and rows[0]['positions']==['DL','LB'] and rows[0]['pos']=='DL'


def test_rules_preview_is_separate_and_staging_only(monkeypatch):
    import server
    monkeypatch.setattr(server,'INVITATION',False)
    monkeypatch.setenv('BT_MODE','staging')
    legacy=new_season_rules('2025')
    current=new_season_rules('2026')
    payload=server.rules_payload(legacy,False,False)
    assert payload['preview_2026']==current['QB']
    assert FORCED not in payload['rules']['QB']
    assert 'preview_2026' not in server.rules_payload(current,False,False)
    assert 'preview_2026' not in server.rules_payload(legacy,True,False)
    monkeypatch.setenv('BT_MODE','production')
    assert 'preview_2026' not in server.rules_payload(legacy,False,False)
