"""Create an isolated fictional competition; never use a production database."""
import argparse, json, random, time, os
from pathlib import Path
from lifecycle import LifecycleStore
from backend import OFF, conf

def populate(path, count=12):
    if not 1 <= count <= 100: raise ValueError('Count must be 1–100')
    fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600); os.close(fd)
    s=LifecycleStore(path)
    teams='BAL BUF CIN DEN HOU KC PIT ATL CHI DAL DET GB PHI SEA'.split()
    players=[dict(id=f'{t}-{p}-{i}',name=f'Fictional {t} {p} {i}',team=t,pos=p) for t in teams for p in (*OFF,'DL','LB','DB') for i in range(1,3)]
    rng=random.Random(27)
    try:
        s.new_season('2099',time.time()+86400,teams,players)
        for n in range(count):
            positions=[p for p,k in OFF.items() for _ in range(k)]; rng.shuffle(positions)
            picks={}
            for t,p in zip(teams,positions):
                picks[t+'-O']=f'{t}-{p}-{rng.randint(1,2)}'; picks[t+'-D']=f'{t}-{rng.choice(["DL","LB","DB"])}-{rng.randint(1,2)}'
            for c in ('AFC','NFC'):
                for side,group in [('O',OFF),('D',('DL','LB','DB'))]:
                    picks[c+'-'+side]=rng.choice([p['id'] for p in players if conf(p['team'])==c and p['pos'] in group and p['id'] not in picks.values()])
            token=s.invite('2099',f'Fictional Participant {n+1:02}'); s.submit(token,picks,{c:rng.choice([t for t in teams if conf(t)==c]) for c in ('AFC','NFC')})
        return {'season':'2099','participants':count,'players':len(players),'selections':count*32,'revealed':False}
    finally:s.db.close()

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('new_database',type=Path);p.add_argument('--count',type=int,default=12);a=p.parse_args();print(json.dumps(populate(a.new_database,a.count)))
