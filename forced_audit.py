"""Read-only field discovery and player-level comparison. No candidate feeds scoring."""
import csv
import tempfile
from collections import Counter
from pathlib import Path

from identity import canonical
from provider_workflow import suffix_key
from provider_diagnostic import number
from scoring import FORCED
from updates import HTTPSProvider


def coverage(rows):
    keys = {'forced_fumbles','fumbles_forced'}
    for row in rows:
        keys.update(row.get('force_fields',{}))
    fields = {}
    for key in sorted(keys):
        counts = Counter()
        for row in rows:
            raw = row.get('force_fields',{})
            counts[raw.get(key,'absent')] += 1
        fields[key] = dict(counts)
    values = [r['stats'].get(FORCED) for r in rows]
    return dict(records=len(rows), fields=fields, missing=values.count(None),
                positive=sum(number(v)>0 for v in values if v is not None))


def check_game(session, client, provider=None):
    game, year = session['matchup'], session['year']
    teams = tuple(canonical(game[k]) for k in ('away','home'))
    rows = client.game_stats(game['id'])
    if not rows or any(canonical(r['team']) not in teams for r in rows):
        raise ValueError('No verified game data')
    result = coverage(rows)
    result.update(game=game['id'],teams=teams,reference=None)
    source = provider or HTTPSProvider(
        f'https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_week_{year}.csv')
    try:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'stats.csv'
            source.fetch(path)
            with path.open(encoding='utf-8-sig',newline='') as stream:
                ref = []
                for r in csv.DictReader(stream):
                    if (r['season'],r['season_type'],r['week']) != (str(year),'REG',str(session['week'])):
                        continue
                    if tuple(map(canonical,r['game_id'].split('_')[-2:])) == teams:
                        ref.append(r)
        if not ref or not any(r.get(FORCED) for r in ref):
            return result
        def key(r,name):
            return canonical(r['team']),suffix_key(r[name])
        names = Counter(key(r,'player_display_name') for r in ref)
        events = []
        missing = 0
        for r in ref:
            value = number(r[FORCED])
            if value is None:
                missing += 1
            if not value:
                continue
            k = key(r,'player_display_name')
            candidates = [p for p in rows if key(p,'player_name')==k]
            match = bool(k[1]) and names[k]==len(candidates)==1
            events.append(dict(name=r['player_display_name'],team=r['team'],total=str(value),
                               matched=match,provider=candidates[0]['stats'].get(FORCED) if match else None))
        result['reference'] = dict(records=len(ref),missing=missing,events=events)
    except (OSError,ValueError,KeyError,ArithmeticError,csv.Error,AttributeError):
        pass  # Keep provider coverage if the weekly file isn't available yet.
    return result
