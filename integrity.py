"""Finalization checks; coverage is not a certification of provider accuracy."""
from scoreboard import games
from scoring import ROUNDS
from backend import conf

def review(store,y):
    rows=games(store,y); errors=[]; warnings=[]; previous=None
    eligible={t for t, in store.db.execute('SELECT code FROM team WHERE season=?',(y,))}
    for rnd,n in zip(ROUNDS,(6,4,2,1)):
        group=[g for g in rows if g['round']==rnd]; teams=[g[k] for g in group for k in ('home','away')]
        if len(group)!=n: errors.append(f'{rnd}: expected {n} games')
        if len(set(teams))!=len(teams): errors.append(f'{rnd}: repeated team')
        if rnd=='DIV' and previous is not None and set(teams)!=previous|(eligible-wc_teams): errors.append('DIV: incorrect advancing teams')
        if rnd in ('CONF','SB') and previous is not None and set(teams)!=previous: errors.append(f'{rnd}: incorrect advancing teams')
        if rnd=='WC': wc_teams=set(teams)
        winners=set()
        for g in group:
            if (conf(g['home'])==conf(g['away']))!=(rnd!='SB'): errors.append(f"{g['game']}: conference mismatch")
            if g['status']!='final' or g['home_score'] is None or g['away_score'] is None or g['home_score']==g['away_score']:
                errors.append(f"{g['game']}: final score required")
            else: winners.add(g['home'] if g['home_score']>g['away_score'] else g['away'])
            count=store.db.execute('SELECT count(*) FROM stat WHERE season=? AND game=?',(y,g['game'])).fetchone()[0]
            if not count: errors.append(f"{g['game']}: no player statistics")
            for team in (g['home'],g['away']):
                missing=store.db.execute('SELECT count(*) FROM player p WHERE p.season=? AND p.team=? AND NOT EXISTS (SELECT 1 FROM stat s WHERE s.season=p.season AND s.player=p.id AND s.game=?)',(y,team,g['game'])).fetchone()[0]
                if missing: warnings.append(f"{g['game']}: {team} has {missing} eligible players without records")
        previous=winners if len(winners)==n else None
    return dict(ready=not errors,errors=errors,warnings=warnings,provider_verified=False)
