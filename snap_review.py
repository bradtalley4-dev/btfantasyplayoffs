"""Read-only participation evidence for a single postseason matchup."""
import csv
import re
import tempfile
from pathlib import Path
from updates import HTTPSProvider
from collections import Counter, defaultdict

from bdl_adapter import Client
from identity import canonical
from provider_diagnostic import normalize_position
from provider_workflow import name_key


def counts(row):
    result = []
    for unit in ('offense', 'defense', 'special_teams'):
        fields = [unit+'_snaps', unit+'_snap_count', unit+'_count', unit]
        values = [row[k] for k in fields if k in row]
        if not values or any(not re.fullmatch(r'[0-9]{1,3}', str(v)) for v in values):
            return None
        if len(set(map(int, values))) != 1:
            return None
        result.append(int(values[0]))
    return result


def game_rows(client, gid):
    params = {'game_ids[]':[gid], 'per_page':100}
    seen, rows = set(), []
    for _ in range(5):
        page = client.page(params, 'snap_counts')
        for row in page['data']:
            game = row.get('game') or {}
            if str(game.get('id', row.get('game_id'))) != gid:
                raise ValueError('Cannot confirm game in snap feed')
            rows.append(row)
        cursor = page['meta'].get('next_cursor')
        if cursor is None:
            return rows
        if not str(cursor).isdigit() or str(cursor) in seen:
            raise ValueError('Invalid snap pagination')
        seen.add(str(cursor))
        params['cursor'] = cursor
    raise ValueError('Incomplete snap feed')


def historical_snaps(game, players, provider=None):
    year, week, away, home = game.split('_')
    provider = provider or HTTPSProvider(
        f'https://github.com/nflverse/nflverse-data/releases/download/snap_counts/snap_counts_{year}.csv')
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder)/'snaps.csv'
        provider.fetch(path)
        index = season_index(path, year).get(game_key(game), {})
    return match_snaps(index, players)


def game_key(game):
    year, week, away, home = game.split('_')
    return year, week, canonical(away), canonical(home)


def season_index(path, year):
    games = defaultdict(lambda: defaultdict(list))
    with path.open(encoding='utf-8-sig', newline='') as f:
        for row in csv.DictReader(f):
            game = row['game_id']
            if not re.fullmatch(year+r'_(19|20|21|22)_[A-Z]{2,3}_[A-Z]{2,3}',game):
                continue
            team = canonical(row['team'])
            games[game_key(game)][team,name_key(row['player'])].append(row)
    return games


def match_snaps(index, players):
    keys = [(canonical(p['team']),name_key(p['name'])) for p in players]
    frequencies = Counter(keys)
    results = []
    for p,key in zip(players,keys):
        matches = index.get(key,[])
        value = None
        if frequencies[key]==len(matches)==1:
            row = matches[0]
            pos = normalize_position(row['position'])
            if pos and pos==p['position']:
                value = counts(dict(offense_snaps=row.get('offense_snaps'),
                                    defense_snaps=row.get('defense_snaps'),
                                    special_teams_snaps=row.get('st_snaps',row.get('special_teams_snaps'))))
        results.append(value)
    return dict(source='nflverse',records=sum(map(len,index.values())),results=results,
                fields=[],notes=['nflverse · Verify stats']*len(players))


def review(game, players, client=None, *, allow_fallback=True):
    if not isinstance(game,str) or not re.fullmatch(r'\d{4}_(19|20|21|22)_[A-Z]{2,3}_[A-Z]{2,3}',game):
        raise ValueError('Expected a postseason game ID')
    if not isinstance(players,list) or not 1 <= len(players) <= 200:
        raise ValueError('Expected missing player list')
    teams = set(map(canonical,game.split('_')[2:]))
    keys = [(canonical(p['team']), name_key(p['name'])) for p in players]
    if any(t not in teams or not n for t,n in keys):
        raise ValueError('Player outside matchup')
    client = client or Client(rpm=50)
    gid = client.find_game(game)
    rows = game_rows(client, gid)
    if not rows and allow_fallback:
        try:
            return historical_snaps(game, players)
        except (OSError, csv.Error, ValueError, KeyError, AttributeError, TypeError):
            return dict(source='unavailable', records=0, results=[None]*len(players),
                        notes=['']*len(players), fields=[])
    index = defaultdict(list)
    for row in rows:
        player = row.get('player') or {}
        team = canonical((row.get('team') or player.get('team') or {}).get('abbreviation',''))
        name = name_key(player.get('first_name','')+' '+player.get('last_name',''))
        if team in teams and name:
            index[team,name].append((player,row))
    frequency = Counter(keys)
    results, ids = [], []
    for p,key in zip(players,keys):
        matches = index[key]
        evidence = None
        if len(matches)==frequency[key]==1:
            player,row = matches[0]
            pos = normalize_position(player.get('position_abbreviation') or player.get('position'))
            if pos and pos==p['position']:
                evidence = counts(row)
        results.append(evidence)
        ids.append(str(player.get('id')) if evidence is not None else None)
    notes = [''] * len(players)
    if any(results):
        try:
            stats = {r['player_id']:r for r in client.game_stats(gid)}
            for i,pid in enumerate(ids):
                if pid is None:
                    continue
                notes[i] = 'No matching stats row'
                stat = stats.get(pid)
                if not stat or canonical(stat['team']) != keys[i][0]:
                    continue
                fields = {**stat['stats'], **stat['candidate_components']}
                observed = {k:v for k,v in fields.items() if v is not None}
                flagged = [k for k,v in observed.items() if float(v)!=0]
                if flagged:
                    notes[i] = 'Check nonzero stats · '+', '.join(flagged)
                elif observed:
                    notes[i] = 'Reported stats zero · Check missing fields' if len(observed)<len(fields) else 'Reported stats zero'
                else:
                    notes[i] = 'Stats unavailable'
        except (OSError,RuntimeError,ValueError,KeyError,TypeError,ArithmeticError,AttributeError):
            notes = ['Stats check unavailable'] * len(players)
    return dict(results=results, notes=notes, records=len(rows),
                fields=sorted(rows[0]) if rows and not any(results) else [])


def annotate_inactive(coverage, path, year="2025"):
    """Only accept an unambiguous, game-week inactive designation."""
    statuses = {}
    with path.open(encoding='utf-8-sig', newline='') as f:
        for row in csv.DictReader(f):
            if row.get('season') != year or row.get('week') not in ('19','20','21','22'):
                continue
            if not row.get('gsis_id') or not row.get('team'):
                continue
            key = row['week'], canonical(row['team']), row['gsis_id']
            statuses.setdefault(key, set()).add(row.get('status'))
    coverage['roster_checked'] = bool(statuses)
    for game in coverage['games']:
        if len(game['game'].split('_'))!=4:
            continue
        week = game['game'].split('_')[1]
        for player in game['missing']:
            key = week, canonical(player['team']), player['id']
            player['inactive'] = statuses.get(key) == {'INA'}


def participation(data, year, provider=None, roster=None, client=None):
    """Enrich a coverage snapshot only. Never write statistics or change eligibility."""
    import os
    if not re.fullmatch(r'20[0-9]{2}', year):
        raise ValueError('Invalid season')
    games = [g for g in data['games'] if g['status'] in ('reported','final') and
             g['missing'] and re.fullmatch(year+r'_(19|20|21|22)_[A-Z]{2,3}_[A-Z]{2,3}',g['game'])]
    if not games:
        return data
    if len(games)>13:
        raise ValueError('Invalid playoff schedule')
    base='https://github.com/nflverse/nflverse-data/releases/download/'
    provider=provider or HTTPSProvider(base+f'snap_counts/snap_counts_{year}.csv')
    roster=roster or HTTPSProvider(base+f'weekly_rosters/roster_weekly_{year}.csv')
    errors=(OSError, csv.Error, ValueError, KeyError, AttributeError, TypeError, RuntimeError)
    data['issues']=[]
    with tempfile.TemporaryDirectory() as folder:
        path=Path(folder)/'rosters.csv'
        try:
            roster.fetch(path)
            annotate_inactive(data,path,year)
        except errors:
            data['roster_checked']=False
        if not data['roster_checked']:
            data['issues'].append('Weekly roster unavailable')
        try:
            provider.fetch(path)
            snapshots=season_index(path,year)
        except errors:
            snapshots=None
            data['issues'].append('nflverse snaps unavailable')
        for game in games:
            players=game['missing']
            if not any(p['entries_affected'] for p in players):
                continue
            result=None
            if snapshots:
                try:
                    result=match_snaps(snapshots.get(game_key(game['game']),{}),players)
                except errors:
                    pass
            source='nflverse'
            if not result or not result['records']:
                source='BALLDONTLIE'
                result=None
                if client or os.getenv('BT_BDL_API_KEY'):
                    try:
                        client=client or Client(rpm=50)
                        result=review(game['game'],players,client,allow_fallback=False)
                    except errors:
                        pass
            if not result or not result['records']:
                data['issues'].append(game['game']+' · No snap data')
                continue
            for i,p in enumerate(players):
                if result['results'][i] is not None:
                    p['snaps']=result['results'][i]
                    p['source']=source
                    if source=='BALLDONTLIE':
                        p['note']=result['notes'][i]
    return data
