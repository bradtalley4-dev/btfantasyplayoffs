"""Public, read-only roster exercise. Never connect to the competition database."""
import gzip
import json
import logging
from pathlib import Path
from threading import Lock, Thread
import time

ROOT = Path(__file__).parent
FIELDS = ('id','name','pos','positions','team','status','reference_ppg','partial')


def page():
    source = (ROOT/'production.html').read_text()
    style = source.split('<style>',1)[1].split('</style>',1)[0]
    source += (ROOT/'league.js').read_text()
    shared = []
    for block in source.split('/* ROSTER_START */')[1:]:
        code, end, _ = block.partition('/* ROSTER_END */')
        if not end:
            raise ValueError('Missing roster boundary')
        shared.append(code)
    return (ROOT/'tryout.html').read_text().replace('/* SHARED_STYLE */',style).replace(
        '/* SHARED_ROSTER */','\n'.join(shared)).encode()


class RosterCache:
    """One historical import per process. Back off after a failed import."""
    def __init__(self):
        self.lock = Lock()
        self.players = None
        self.weekly = None
        self.loading = False
        self.retry = 0

    def load(self):
        try:
            from league import historical_research
            rows = historical_research()['players']
            if len({row['team'] for row in rows}) != 14:
                raise ValueError('Incomplete playoff field')
            public = [{k:p[k] for k in FIELDS if k in p} for p in rows]
            # One compressed public file so requests never identify a visitor's picks.
            details = {}
            for row in rows:
                weeks = [{k:w[k] for k in ('week','team','opponent','points','values','missing') if k in w}
                         for w in row.get('weekly',[])]
                details[row['id']] = dict(weekly=weeks,weights=row.get('weights',{}),
                                          reference_games=row.get('reference_games',0))
            weekly = gzip.compress(json.dumps(details,separators=(',',':')).encode(),compresslevel=4)
        except Exception:
            logging.exception('Practice roster unavailable')
            with self.lock:
                self.retry = time.monotonic()+60
                self.loading = False
        else:
            with self.lock:
                self.weekly = weekly
                self.players = public
                self.loading = False

    def get(self):
        with self.lock:
            if self.players is not None:
                return 200,self.players
            if self.retry > time.monotonic():
                return 503,{'error':'Practice roster unavailable'}
            if not self.loading:
                self.loading = True
                Thread(target=self.load,daemon=True).start()
            return 202,{'loading':True}


roster = RosterCache()
