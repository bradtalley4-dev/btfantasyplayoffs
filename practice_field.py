"""Provisional 2026 field for the public exercise only. No season publication."""
import csv
import json
from pathlib import Path
import tempfile
import time

from backend import AFC, display_positions
from identity import canonical
from lifecycle import LifecycleStore, NFC
from league import summaries
from pool_draft import DraftApproval, roster_draft, validate_feasibility
from pool_stats import enrich
from updates import HTTPSProvider

YEAR = '2026'
STANDINGS = f'https://site.api.espn.com/apis/v2/sports/football/nfl/standings?season={YEAR}&seasontype=2'
BASE = 'https://github.com/nflverse/nflverse-data/releases/download'


def playoff_teams(data):
    # Use conference playoff seeds, never overall record or alphabetical tiebreaks.
    seeds = {'AFC': {}, 'NFC': {}}
    for group in data['children']:
        standings = group['standings']
        season = standings.get('season', YEAR)
        if isinstance(season, dict):
            season = season.get('year')
        if str(season) != YEAR:
            raise ValueError('Unexpected standings season')
        for entry in standings['entries']:
            team = canonical(entry['team']['abbreviation'])
            if team not in AFC | NFC:
                raise ValueError('Unknown standings team')
            conference = seeds['AFC' if team in AFC else 'NFC']
            for stat in entry['stats']:
                if str(stat.get('name','')).lower() != 'playoffseed':
                    continue
                seed = float(stat['value'])
                if seed in range(1,8):
                    if seed in conference:
                        raise ValueError('Ambiguous conference seeds')
                    conference[int(seed)] = team
    teams = [team for group in seeds.values() for team in group.values()]
    if len(set(teams)) != 14:
        raise ValueError('Need seven unique playoff seeds per conference')
    return sorted(teams)


def current_roster(standings=None, rosters=None, stats=None):
    standings = standings or HTTPSProvider(STANDINGS)
    rosters = rosters or HTTPSProvider(f'{BASE}/weekly_rosters/roster_weekly_{YEAR}.csv')
    stats = stats or HTTPSProvider(f'{BASE}/stats_player/stats_player_week_{YEAR}.csv')
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)
        path = directory/'standings.json'
        standings.fetch(path)
        teams = playoff_teams(json.loads(path.read_bytes()))
        checked = int(time.time())
        roster = directory/'roster.csv'
        rosters.fetch(roster)
        weeks = {}
        with roster.open(encoding='utf-8-sig', newline='') as f:
            for row in csv.DictReader(f):
                if row['season']==YEAR and row['week'].isdigit() and 1<=int(row['week'])<=18:
                    weeks.setdefault(int(row['week']),set()).add(canonical(row['team']))
        field = dict(teams=teams,bye_teams={},bye_source='practice only')
        for week in sorted(weeks,reverse=True):
            if not set(teams)<=weeks[week]:
                continue
            draft = DraftApproval().preview(roster_draft(YEAR,week,field,roster))
            try:
                validate_feasibility(draft)
            except ValueError:
                continue
            break
        else:
            raise ValueError('No complete roster week available')
        weekly = directory/'stats.csv'
        stats.fetch(weekly)
        # The latest scores can arrive before the weekly roster update.
        enrich(dict(draft,week=18), weekly)
    store = LifecycleStore(':memory:')
    try:
        store.new_season(YEAR,time.time()+3600,teams,draft['players'])
        detail = summaries(store,YEAR,True)
        players = [dict(id=p['id'],name=p['name'],team=p['team'],pos=p['pos'],
                        positions=display_positions(p['id'],p['name'],p['pos']),**detail[p['id']])
                   for p in draft['players']]
    finally:
        store.db.close()
    if {p['team'] for p in players if p.get('reference_games')} != set(teams):
        raise ValueError('Missing regular-season scoring data')
    latest = max(w['week'] for p in players for w in p.get('weekly',[]) if w['points'] is not None)
    return dict(players=players,checked=checked,roster_week=week,stats_week=latest)
