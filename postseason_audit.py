"""Commissioner-only historical diagnostics. No scoring or import operations."""
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from bdl_adapter import Client
from diagnostic_jobs import Cancelled
from identity import canonical
from provider_diagnostic import number, reference
from provider_identity import translate
from scoring import BASE
from stat_controls import RECOVERY, TOUCHDOWNS
from updates import HTTPSProvider


def approved(path):
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro', uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='reviewed_identity'").fetchone():
            return {}
        return dict(db.execute("SELECT external_id,reference_id FROM reviewed_identity WHERE provider='bdl'"))


def schedule(client, year):
    params = {'seasons[]':[year], 'postseason':'true', 'per_page':100}
    games, pairs, cursors = {}, set(), set()
    for _ in range(13):
        page = client.page(params, 'games')
        for g in page['data']:
            if str(g['season']) != str(year) or g['postseason'] is not True:
                raise ValueError('Unexpected season')
            pair = tuple(canonical(g[k]['abbreviation']) for k in ('visitor_team','home_team'))
            gid = str(g['id'])
            if not gid.isdigit() or gid in games or pair in pairs or pair[0]==pair[1] or len(games)>=13:
                raise ValueError('Invalid postseason schedule')
            pairs.add(pair)
            games[gid] = dict(id=gid, teams=pair, status=str(g.get('status') or 'Unknown'), records=0)
        cursor = page['meta'].get('next_cursor')
        if cursor is None:
            return games
        if str(cursor) in cursors or not str(cursor).isdigit():
            break
        cursors.add(str(cursor))
        params['cursor'] = cursor
    raise ValueError('Invalid pagination')


def compare_reference(rows, games, ref, identities):
    # Provider playoff week numbers differ from nflverse, including the Super Bowl.
    pairs = {}
    for game in {g for g,p in ref}:
        year, week, away, home = game.split('_')
        pair = canonical(away), canonical(home)
        if pair in pairs:
            raise ValueError('Ambiguous matchup')
        pairs[pair] = game
    mapping = {gid:pairs[g['teams']] for gid,g in games.items() if g['teams'] in pairs}
    matched, unresolved = translate(rows, identities, mapping, ref)
    seen, differences, events = set(), [], []
    counts = {k:Counter() for k in BASE if k not in TOUCHDOWNS}
    for row in matched:
        key = row['game_id'], row['player_id']
        seen.add(key)
        for k, count in counts.items():
            a, b = number(ref[key].get(k)), number(row['stats'][k])
            if a is None or b is None:
                count['unavailable'] += 1
            elif a == b:
                count['equal'] += 1
                continue
            else:
                count['different'] += 1
            if a != b and (None not in (a,b) or a or b):
                differences.append(dict(game=key[0], player=row['player_name'], category=k,
                                        provider=row['stats'][k], reference=ref[key].get(k)))
    for key, record in ref.items():
        for k in (*TOUCHDOWNS, RECOVERY):
            value = number(record.get(k))
            if value:
                events.append(dict(game=key[0], player=record.get('player_display_name') or key[1],
                                   category=k, value=str(value), matched=key in seen))
    return dict(records=len(ref), games=len(pairs), matched=len(seen), unresolved=unresolved,
                unmatched_reference=sorted(set(ref)-seen), categories=counts,
                differences=differences, events=events)


def audit(year, path, progress, client=None, source=None):
    progress(phase='Schedule', season=year)
    client = client or Client()
    games = schedule(client, year)
    rows, events = [], []
    fields = [k for k in BASE if k not in TOUCHDOWNS] + [k for group in TOUCHDOWNS.values() for k in group]
    coverage = {k:dict(missing=0, zero=0, nonzero=0) for k in fields}
    for i, game in enumerate(games.values()):
        progress(phase='Player statistics', completed=i, total=len(games))
        if game['status'].strip().lower() not in ('final','final/ot'):
            game['result'] = 'Not final'
            continue
        try:
            batch = client.game_stats(game['id'])
            if len({r['player_id'] for r in batch}) != len(batch) or any(
                r['game_id'] != game['id'] or not r['player_id'].isdigit()
                or canonical(r['team']) not in game['teams'] for r in batch
            ):
                raise ValueError('Invalid player records')
        except Cancelled:
            raise
        except Exception:
            game['result'] = 'Request or validation failed'
            continue
        game['records'] = len(batch)
        game['result'] = 'Fetched' if batch else 'No records'
        rows.extend(batch)
        for row in batch:
            values = {**row['stats'], **row['candidate_components']}
            for k in fields:
                v = number(values.get(k))
                coverage[k]['missing' if v is None else 'nonzero' if v else 'zero'] += 1
            for category, keys in [(RECOVERY, (RECOVERY,)), *TOUCHDOWNS.items()]:
                signals = {k:values[k] for k in keys if number(values.get(k))}
                if signals:
                    events.append(dict(game=game['id'], player=row['player_name'], id=row['player_id'],
                                       team=row['team'], category=category, signals=signals, overlap=len(signals)>1))
    progress(phase='nflverse comparison', completed=len(games))
    comparison = None
    try:
        source = source or HTTPSProvider(f'https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_week_{year}.csv')
        with TemporaryDirectory() as tmp:
            csv = Path(tmp)/'reference.csv'
            source.fetch(csv)
            comparison = compare_reference(rows, games, reference(csv, year), approved(path))
    except Cancelled:
        raise
    except Exception:
        pass  # Keep provider evidence available even if independent verification fails.
    return dict(season=year, games=list(games.values()), records=len(rows), coverage=coverage,
                events=events, comparison=comparison, provider_accuracy_verified=False)


def start(year, path, jobs, lock):
    if type(year) is not int or not 2021 <= year <= datetime.now(timezone.utc).year:
        raise ValueError('Choose a season from 2021 through the current year')
    if not lock.acquire(blocking=False):
        raise ValueError('Diagnostic already running')

    def work(progress):
        try:
            return audit(year, path, progress)
        except Cancelled:
            raise
        except Exception:
            raise RuntimeError('Postseason audit failed') from None
        finally:
            lock.release()
    try:
        return jobs.start(work)
    except Exception:
        lock.release()
        raise
