import pytest
from snap_review import counts, review

GAME = '2025_19_GB_CHI'
PLAYER = dict(team='CHI',name='Daniel Hardy',position='DL')
ROW = dict(game={'id':12}, team={'abbreviation':'CHI'},
           player=dict(id=45,first_name='Daniel',last_name='Hardy',position_abbreviation='DE'),
           offense_snaps=0, defense_snaps=0, special_teams_snaps=0)


class Feed:
    def find_game(self, game):
        assert game == GAME
        return '12'

    def page(self, params, endpoint):
        assert endpoint=='snap_counts' and params['game_ids[]']==['12']
        if 'cursor' not in params:
            return dict(data=[],meta=dict(next_cursor=2))
        return dict(data=self.rows,meta={})

    def game_stats(self, gid):
        assert gid=='12'
        return [dict(player_id='45',team='CHI',stats=dict(def_sacks=1),candidate_components={})]


def test_participation():
    feed=Feed()
    feed.rows=[ROW]
    report=review(GAME,[PLAYER],feed)
    assert report['results']==[[0,0,0]]
    assert 'nonzero' in report['notes'][0]
    feed.rows=[dict(ROW,special_teams_snaps=8)]
    feed.game_stats=lambda gid: []
    report=review(GAME,[PLAYER],feed)
    assert report['results']==[[0,0,8]]
    assert report['notes']==['No matching stats row']
    assert review(GAME,[PLAYER,PLAYER],feed)['results']==[None,None]
    for rows in ([ROW,ROW],[dict(ROW,defense_snaps=None)],[dict(ROW,team={'abbreviation':'GB'})]):
        feed.rows=rows
        assert review(GAME,[PLAYER],feed)['results']==[None]
    feed.rows=[dict(ROW,game={'id':13})]
    with pytest.raises(ValueError,match='game'):
        review(GAME,[PLAYER],feed)


def test_incomplete_or_conflicting_counts():
    for value in (False,-1,0.1,'',None):
        assert counts(dict(ROW,offense_snaps=value)) is None
    assert counts(dict(ROW,offense_count=1)) is None
    assert counts(dict(offense_snaps=0,defense_snaps=0)) is None


def test_empty_feed_uses_game_specific_fallback(monkeypatch,tmp_path):
    from updates import FileProvider
    path=tmp_path/'snaps.csv'
    monkeypatch.setattr('snap_review.HTTPSProvider',lambda url: FileProvider(path))
    feed=Feed()
    feed.rows=[]
    assert review(GAME,[PLAYER],feed)['results']==[None]
    path.write_text('game_id,player,team,position,offense_snaps,defense_snaps,st_snaps\n'
                    '2025_20_GB_CHI,Daniel Hardy,CHI,DE,0,0,0\n'
                    '2025_19_GB_CHI,Daniel Hardy,CHI,DE,0,4,10\n')
    report=review(GAME,[PLAYER,dict(PLAYER,name='Someone Else')],feed)
    assert report['source']=='nflverse' and report['records']==1
    assert report['results']==[[0,4,10],None]


def test_batch_primary_once_and_fallback(tmp_path,monkeypatch):
    from snap_review import participation
    from updates import FileProvider
    monkeypatch.delenv('BT_BDL_API_KEY',raising=False)
    path=tmp_path/'counts.csv'
    path.write_text('game_id,player,team,position,offense_snaps,defense_snaps,st_snaps\n'
                    '2025_19_GB_CHI,Daniel Hardy,CHI,DE,0,0,21\n'
                    '2025_20_GB_CHI,Daniel Hardy,CHI,DE,0,0,0\n')
    roster=tmp_path/'roster.csv'
    roster.write_text('season,week,team,gsis_id,status\n2025,19,CHI,a,INA\n')
    class Once(FileProvider):
        calls=0
        def fetch(self,destination):
            self.calls+=1
            super().fetch(destination)
    source=Once(path)
    def game(week,status):
        return dict(game=f'2025_{week}_GB_CHI',status=status,missing=[
            dict(PLAYER,id='a',entries_affected=2)])
    games=[game(19,'final'),game(20,'reported'),game(21,'live')]
    participation(dict(games=games),'2025',source,FileProvider(roster))
    assert source.calls==1
    first,second,live=[g['missing'][0] for g in games]
    assert first['inactive'] and first['snaps']==[0,0,21]
    assert not second['inactive'] and second['snaps']==[0,0,0]
    assert 'snaps' not in live
    feed=Feed()
    feed.rows=[ROW]
    missing=FileProvider(tmp_path/'missing')
    data=participation(dict(games=[game(19,'final')]),'2025',missing,missing,feed)
    assert data['games'][0]['missing'][0]['source']=='BALLDONTLIE'
    data=participation(dict(games=[game(19,'final')]),'2025',missing,missing)
    assert data['issues'] and 'snaps' not in data['games'][0]['missing'][0]
