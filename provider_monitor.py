"""Read-only bounded live statistics observation; no competition DB access."""
import argparse, json, time
from datetime import datetime, timezone
from bdl_adapter import Client

def observe(client, game, samples=10, interval=60, *, sleep=time.sleep, clock=time.monotonic):
    if not 2 <= samples <= 120 or not 60 <= interval <= 900:
        raise ValueError('Use 2–120 samples and 60–900 seconds between requests')
    previous=None; last_success=None
    for i in range(samples):
        start=clock()
        result={'sample':i+1,'observed_at':datetime.now(timezone.utc).isoformat()}
        try:
            rows=client.game_stats(game)
            current={r['player_id']:r['stats'] for r in rows}
            common=set(current)&set(previous or {})
            changes=[(p,k) for p in common for k in current[p] if current[p][k] != previous[p].get(k)]
            result.update(ok=True,records=len(current),new_records=len(set(current)-set(previous or {})),omitted_records=len(set(previous or {})-set(current)),changed_fields=len(changes),became_unavailable=sum(current[p][k] is None for p,k in changes),baseline=previous is None,seconds_since_success=None if last_success is None else round(clock()-last_success,2))
            previous=current; last_success=clock()
        except Exception:
            # Never emit raw exceptions which may contain credentials.
            result.update(ok=False,error='Provider observation failed',seconds_since_success=None if last_success is None else round(clock()-last_success,2))
        result['request_seconds']=round(clock()-start,2)
        yield result
        if i+1<samples: sleep(interval)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('game'); p.add_argument('--samples',type=int,default=10); p.add_argument('--interval',type=int,default=60); p.add_argument('--rpm',type=int,default=5); a=p.parse_args()
    for row in observe(Client(rpm=a.rpm),a.game,a.samples,a.interval): print(json.dumps(row),flush=True)
