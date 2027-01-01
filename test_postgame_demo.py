import pytest
from postgame_demo import run


def test_rehearsal_blocks_and_isolates():
    r=run()
    assert r['blocked'] and not r['official'] and 'after' not in r
    assert r['changed']==1 and r['repeated']==0
    assert r['forced']=='1' and r['dispute']=={'live':'4','supplement':'3'}
    with pytest.raises(ValueError):
        run('other')


@pytest.mark.parametrize('choice,expected',[('supplement',[13.75,11]),('live',[15,12])])
def test_review_to_standings(choice,expected):
    r=run(choice)
    assert r['published']==1 and r['repeat_publication']==0
    assert all(p['total']==0 for p in r['before'])
    assert [p['name'] for p in r['after']]==['Jo','Lee']
    assert [p['total'] for p in r['after']]==expected
    assert [p['rounds']['WC'] for p in r['after']]==expected
    assert [p['rank'] for p in r['after']]==[1,2]


def test_correction_after_publication_replaces_points(tmp_path):
    from postgame_demo import replay, YEAR, TACKLES, closing_store, LifecycleStore, review_queue
    path=tmp_path/'test.db'
    with closing_store(LifecycleStore(path)) as store:
        report=replay(store,path,'live')
        assert [p['total'] for p in report['after']]==[15,12]
        queue=review_queue(store,YEAR)
        item=next(i for i in queue['items'] if i['category']==TACKLES)
        assert item['published']
        decision=dict(item=item,action='supplement',confirmed=True)
        review_queue(store,YEAR,decision)
        with pytest.raises(ValueError,match='Stale'):
            review_queue(store,YEAR,decision)
        assert [p['total'] for p in store.standings(YEAR)]==[13.75,11]


def test_practice_preview_and_explicit_publication():
    from postgame_demo import request
    initial = request({})['plan']
    assert not initial['ready']
    impacts = initial['checks'][0]['disputes'][0]['impacts']
    assert [(i['name'],float(i['weekly'])) for i in impacts] == [('Jo',-1.25),('Lee',-1)]
    preview = request(dict(action='preview',choice='supplement'))
    assert preview['plan']['ready'] and 'after' not in preview
    data = dict(action='publish',choice='supplement',coverage=True,confirmed=True,reason='Gamebook')
    for k in data:
        if k != 'action':
            with pytest.raises(ValueError):
                request({field:v for field,v in data.items() if field!=k})
    assert [p['total'] for p in request(data)['after']]==[13.75,11]
