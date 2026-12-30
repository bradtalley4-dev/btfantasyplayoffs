"""Compute an isolated walkthrough. The browser steps through immutable results."""
import csv
import json
from snap_review import annotate_inactive, participation

from lifecycle import LifecycleStore
from scoring import new_season_rules, ROUNDS
from scoreboard import games
from updates import HTTPSProvider
from nflverse import schedule
from ingest import ingest
from stat_controls import manual, TOUCHDOWNS


class PracticeStore(LifecycleStore):
    def _initialize_season_rules(self, y):
        self.db.execute('INSERT INTO scoring_config VALUES (?,?)',
                        (y, json.dumps(new_season_rules('2026'))))


def start(*, injuries=False):
    from cloud_replay import replay
    report = replay(
        HTTPSProvider('https://github.com/nflverse/nfldata/raw/master/data/games.csv'),
        HTTPSProvider('https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_week_2025.csv'),
        2025, commissioner=True, injuries=injuries)
    participation(report['coverage'],'2025')
    return report


def write_rows(path, rows):
    with path.open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def stages(store, year, schedule_path, rows, folder, plan=None, tokens=None):
    if not isinstance(store, PracticeStore):
        raise ValueError('Practice store required')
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
        if plan:
            from playoff_practice import apply
            apply(store, year, fixtures, rnd, plan, tokens)
        path = folder / (rnd + '.csv')
        write_rows(path, [r for r in rows if int(r['week'])==week])
        ingest(store, year, path, partial=True)
        # Simulate review of historical returns only in this disposable store.
        with store.tx():
            for game, player, payload in store.db.execute(
                    'SELECT p.game,p.player,p.payload FROM stat_provider p JOIN game g '
                    'ON g.season=p.season AND g.id=p.game WHERE p.season=? AND g.round=?',
                    (year, rnd)):
                counts = {k:v for k,v in json.loads(payload).items() if k in TOUCHDOWNS and v}
                if counts:
                    manual(store.db, (year,game,player), counts)
        write_rows(path, [r for r in fixtures if int(r['week'])==week])
        schedule(store, year, path, trust_results=True)
        steps.append(snapshot())
    return steps
