"""Compute an isolated walkthrough. The browser steps through immutable results."""
import csv
import json
import tempfile
from pathlib import Path
from identity import canonical

from lifecycle import LifecycleStore
from scoring import new_season_rules, ROUNDS
from scoreboard import games
from updates import HTTPSProvider
from nflverse import schedule
from ingest import ingest


class PracticeStore(LifecycleStore):
    def _initialize_season_rules(self, y):
        self.db.execute('INSERT INTO scoring_config VALUES (?,?)',
                        (y, json.dumps(new_season_rules('2026'))))


def start():
    from cloud_replay import replay
    report = replay(
        HTTPSProvider('https://github.com/nflverse/nfldata/raw/master/data/games.csv'),
        HTTPSProvider('https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_week_2025.csv'),
        2025, commissioner=True)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / 'rosters.csv'
        try:
            HTTPSProvider('https://github.com/nflverse/nflverse-data/releases/download/weekly_rosters/roster_weekly_2025.csv').fetch(path)
            annotate_inactive(report['coverage'], path)
        except (OSError, csv.Error, UnicodeError, ValueError):
            report['coverage']['roster_checked'] = False
    return report


def annotate_inactive(coverage, path):
    """Only accept an unambiguous, game-week inactive designation."""
    statuses = {}
    with path.open(encoding='utf-8-sig', newline='') as f:
        for row in csv.DictReader(f):
            if row.get('season') != '2025' or row.get('week') not in ('19','20','21','22'):
                continue
            if not row.get('gsis_id') or not row.get('team'):
                continue
            key = row['week'], canonical(row['team']), row['gsis_id']
            statuses.setdefault(key, set()).add(row.get('status'))
    coverage['roster_checked'] = bool(statuses)
    for game in coverage['games']:
        week = game['game'].split('_')[1]
        for player in game['missing']:
            key = week, canonical(player['team']), player['id']
            player['inactive'] = statuses.get(key) == {'INA'}


def write_rows(path, rows):
    with path.open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def stages(store, year, schedule_path, rows, folder):
    with schedule_path.open(encoding='utf-8-sig') as f:
        fixtures = [r for r in csv.DictReader(f) if r['season']==year
                    and r['game_type'] in ('WC','DIV','CON','SB')]
    store.close(year)
    if store.public(year) or not store.state(year)[1]:
        raise ValueError('Entry lock or privacy check failed')
    store.reveal(year)

    def snapshot():
        return dict(standings=store.standings(year), games=games(store, year),
                    entries=store.dashboard(year)['entries'])

    steps = [snapshot()]
    for week, rnd in enumerate(ROUNDS, 19):
        path = folder / (rnd + '.csv')
        write_rows(path, [r for r in rows if int(r['week'])==week])
        ingest(store, year, path, partial=True)
        write_rows(path, [r for r in fixtures if int(r['week'])==week])
        schedule(store, year, path, trust_results=True)
        steps.append(snapshot())
    return steps
