"""Script fictional absences without altering the historical NFL stat lines."""
import time
from decimal import Decimal, ROUND_HALF_UP

from backend import DEF, conf
from identity import canonical
from insurance import handle
from pool_stats import enrich
from scoring import new_season_rules
from scoreboard import save


def prepare(players, rows, stats_path):
    # Exercise a permanent swap on a Wild Card winner and both insurance
    # options on a different team that reaches the conference championship.
    seen = {}
    for row in rows:
        seen.setdefault(row['player_id'], set()).add(int(row['week']))
    defenders = [p for p in players if p['pos'] in DEF]
    candidates = [p.copy() for p in defenders if {20,21} <= seen[p['id']]]
    enrich(dict(players=candidates, season='2025', week=18), stats_path,
           scoring_rules=new_season_rules('2026'))

    def partner(player, weeks):
        return next((p for p in defenders if p['team']==player['team']
                     and p['pos']!=player['pos'] and weeks <= seen[p['id']]), None)

    for original in candidates:
        avg = original.get('reference_ppg')
        sub = partner(original, {20})
        if not sub or not avg or avg < 0:
            continue
        for scratch in defenders:
            if scratch['team']==original['team'] or 19 not in seen[scratch['id']]:
                continue
            swap = partner(scratch, {19,20})
            if swap:
                next(p for p in players if p['id']==original['id']).update(original)
                return dict(wc=scratch, swap=swap, div=original, sub=sub,
                            credit=(Decimal(str(avg))/2).quantize(Decimal('.01'),rounding=ROUND_HALF_UP))
    raise ValueError('Need matching defensive teammates and a recorded regular-season average for practice')


def arrange(plan, index, picks, players):
    for key, target, affected in [('wc','swap',(2,)),('div','sub',(0,1))]:
        p=plan[key]
        slot=p['team']+'-D'
        power=conf(p['team'])+'-D'
        if index in affected:
            picks[slot]=p['id']
        elif picks[slot]==p['id']:
            picks[slot]=plan[target]['id']
        if picks[power] in (p['id'],plan[target]['id']):
            picks[power]=next(q['id'] for q in players if q['pos'] in DEF and
                              conf(q['team'])==conf(p['team']) and q['team'] not in
                              (plan['wc']['team'],plan['div']['team']) and q['id'] not in picks.values())


def apply(store, year, fixtures, rnd, plan, tokens):
    if rnd not in ('WC','DIV'):
        return
    p=plan[rnd.lower()]
    row=next(r for r in fixtures if r['game_type']==rnd and
             p['team'] in (canonical(r['away_team']),canonical(r['home_team'])))
    away,home=canonical(row['away_team']),canonical(row['home_team'])
    game=f"{year}_{row['week']}_{away}_{home}"
    save(store,year,dict(game=game,round=rnd,away=away,home=home,status='scheduled'))
    now=int(time.time())
    data=dict(season=year,game=game,player=p['id'],confirmed=True,kickoff=now+300)
    handle(store,dict(data,action='kickoff'),admin=True)
    if rnd=='WC':
        handle(store,dict(data,action='approve',source='email',received=now-1,verified_request=True,
                          active=True,inactive=True,announced=now-2,name='Replay 03',
                          target=plan['swap']['id']),admin=True)
    else:
        handle(store,dict(data,action='cover',injury_out=True,eligible_at_lock=True),admin=True)
        handle(store,dict(data,action='choose',target=plan['sub']['id']),token=tokens[1])


def verify(steps, expected, rounds):
    eliminated=set()
    for i,step in enumerate(steps):
        played=rounds[:i]
        current=[g for g in step['games'] if g['round'] in played[-1:]]
        if any(eliminated.intersection((g['away'],g['home'])) for g in current):
            raise ValueError('Eliminated team returned')
        eliminated.update(g['away'] if g['home_score']>g['away_score'] else g['home'] for g in current)
        step['eliminated']=sorted(eliminated)
        totals={n:sum(v[:i])+(v[4] if i==4 else 0) for n,v in expected.items()}
        for row in step['standings']:
            name=row['name']
            if Decimal(str(row['total']))!=totals[name] or row['rank']!=1+sum(t>totals[name] for t in totals.values()):
                raise ValueError('Cumulative rank mismatch')
            for j,rnd in enumerate(played):
                value=expected[name][j]
                if Decimal(str(row['rounds'][rnd]))!=value or row['round_ranks'][rnd]!=1+sum(v[j]>value for v in expected.values()):
                    raise ValueError('Weekly score or rank mismatch')
