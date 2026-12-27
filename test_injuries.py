from datetime import datetime, timezone
import time
import pytest

import injuries
import league
from test_league import store
from updates import FileProvider


def row(number=1,status='Questionable',days=0):
    date=datetime.fromtimestamp(time.time()-days*86400,timezone.utc).isoformat()
    return dict(status=status,date=date,comment='Test <report>',player=dict(id=number,
        first_name='Fictional',last_name=f'BUF QB {number}',position_abbreviation='QB',
        team=dict(abbreviation='BUF')))


class Feed:
    def __init__(self,*reports):
        self.reports=reports

    def page(self,params,endpoint):
        assert endpoint=='player_injuries'
        index=params.get('cursor',0)
        item=self.reports[index]
        if item is None:
            raise RuntimeError('unavailable')
        return dict(data=[item],meta={'next_cursor':index+1} if index+1<len(self.reports) else {})


def test_preview(store,tmp_path):
    year=injuries.current_season(time.time())
    path=tmp_path/'weekly.csv'
    path.write_text('season,week,gsis_id,full_name,team,position,status\n'
                    f'{year},15,id,Fictional BUF QB 1,BUF,QB,RES\n')
    result=injuries.run(store,'2099','injury-preview',Feed(row(status='IR-R'),row(2)),roster_provider=FileProvider(path))
    assert result['week']==15 and result['matches']['id']['status']=='IR-R'
    assert len(result['outside'])==1 and not injuries.snapshot(store,'2099')


def test_apply(store,monkeypatch):
    def apply(*items):
        return league.refresh(store,'2099','bdl-injuries',Feed(*items),automatic=True)
    with pytest.raises(ValueError):
        apply(row())
    monkeypatch.setattr(injuries,'current_season',lambda now:'2099')
    before=store.standings('2099')
    pid='BUF-QB-1'
    def info():
        return league.summaries(store,'2099',True)[pid]
    result=apply(row(),row(2,'PUP-R'))
    assert info()['status']=='QUES' and info()['injury_comment']=='Test <report>'
    assert result['matches']['BUF-QB-2']['status']=='PUP'
    for items in [(row(),None),(row(),row()),(row(status='unknown'),),(row(days=8),)]:
        with pytest.raises(ValueError):
            apply(*items)
        assert injuries.snapshot(store,'2099')==result
    league.set_status(store,'2099',pid,'SUS')
    apply(row(status='Doubtful'))
    assert info()['status']=='SUS' and 'injury_comment' not in info()
    league.set_status(store,'2099',pid,None)
    assert info()['status']=='DOUB'
    assert store.standings('2099')==before
    now=time.time()
    monkeypatch.setattr(time,'time',lambda:now+8*86400)
    assert not info()['status']
    with pytest.raises(ValueError):
        apply(row())


def test_identity_and_freshness(store):
    pool=store.pool('2099')
    for record,approved in [(row(days=-1),{}),(row(status='IR',days=31),{}),(row(),{'1':'other'})]:
        result=injuries.evaluate(pool,[record],approved,time.time())
        assert not result['matches'] and result['review']


def test_injury_groups_and_conservative_matching():
    now=time.time()
    player=dict(name='Mario Edwards',positions=['DL'],team='HOU',id='p',roster='RES')
    def evaluate(*pool, suffix=' Jr.', status='IR', days=0, pos='LB'):
        report=row(status=status,days=days)
        report['player'].update(first_name='Mario',last_name='Edwards'+suffix,
                                position_abbreviation=pos,team=dict(abbreviation='HOU'))
        return injuries.evaluate(pool,[report],{},now+1)
    match=evaluate(player)['matches']['p']
    assert match['method']=='Suffix omitted · DL/LB position difference'
    for result in [evaluate(player,dict(player,id='q')),evaluate(player,pos='QB'),
                   evaluate(dict(player,name='Mario Edwards Sr.'))]:
        assert not result['matches'] and result['review'][0]['group']=='identity'
    assert evaluate(dict(player,name='Other Player'),status='Questionable',days=90)['expired']
    assert evaluate()['outside']
    old=evaluate(player,days=60)
    assert old['confirmed'] and not old['matches'] and not old['review']
    assert evaluate(player,status='Out')['review']
    assert evaluate(dict(player,roster='PUP'),days=60)['review']


def test_reserve_codes_are_evidence_only():
    pool=[dict(name='Fictional BUF QB 1',positions=['QB'],team='BUF',id='p',roster='RES',reserve_code='R01')]
    for age,group in [(1,'recent'),(50,'older')]:
        result=injuries.evaluate(pool,[row(status='IR',days=age)],{},time.time())
        assert result['reserve_codes']=={'R01':{'roster':1,group+' · IR':1}}
        assert bool(result['matches'])==(age==1)
        assert pool[0]['roster']=='RES'
