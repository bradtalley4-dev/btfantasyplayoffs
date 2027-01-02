import participant_admin as pa
from access_policy import invitation_mode, authorize
import base64,os,json,re,time,sqlite3,hmac,threading,secrets
from collections import OrderedDict
from pathlib import Path
from contextlib import closing
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from backend import digest
from updates import status
from scoreboard import save as save_score, games as scoreboard_games
from lifecycle import LifecycleStore as Store
ROOT=Path(__file__).parent
DEMO=os.environ.get('BT_DEMO','1')=='1'
INVITATION=invitation_mode(os.environ)
if INVITATION and DEMO: raise SystemExit('Disable demo data for invitation access')
STAGING='' if INVITATION else os.environ.get('BT_STAGING_SECRET','')
HTML=(ROOT/('index.html' if DEMO else 'production.html')).read_text()
HTML=HTML.replace('/*LEAGUE_UI*/',(ROOT/'league.js').read_text())
if os.environ.get('BT_MODE','staging')!='staging':
 HTML=HTML.replace('/*REHEARSAL_ENABLED*/true','false')
if INVITATION: HTML=HTML.replace('/*INVITATION_MODE*/false','true')
POOLS=json.JSONDecoder().raw_decode(HTML.split('const POOLS=',1)[1].lstrip())[0] if DEMO else {}
DB=os.environ.get('BT_DB',str(ROOT/'competition.db'))
ADMIN=os.environ.get('BT_ADMIN','')
class RateLimiter:
 def __init__(self,limit=60,window=60,capacity=4096):
  self.limit,self.window,self.capacity=limit,window,capacity
  self.buckets=OrderedDict(); self.lock=threading.Lock()
 def allow(self,key):
  now=time.monotonic()
  with self.lock:
   start,count=self.buckets.get(key,(now,0))
   if now-start>=self.window: start,count=now,0
   if count>=self.limit: return False
   self.buckets[key]=(start,count+1); self.buckets.move_to_end(key)
   if len(self.buckets)>self.capacity: self.buckets.popitem(last=False)
   return True
LIMITER=RateLimiter()
DIAGNOSTIC_LOCK=threading.Lock()
from pool_draft import DraftApproval, nfl_season, review_pool

def check_publication(year, data):
 if os.environ.get('BT_MODE') == 'production':
  current = str(nfl_season())
  if year != current:
   raise ValueError(f'Production accepts only NFL season {current}. Other seasons are preview only.')
  if data.get('reviewed_season') != current:
   raise ValueError('Complete the commissioner review and confirm the NFL season.')


POOL_APPROVAL=DraftApproval()
POOL_IDENTITY_REVIEW={}
from diagnostic_jobs import DiagnosticJobs
IDENTITY_JOBS=DiagnosticJobs()
AUDIT_JOBS=DiagnosticJobs()
def seed():
 s=Store(DB)
 for y,pool in POOLS.items():
  if not s.db.execute('SELECT 1 FROM season WHERE id=?',(y,)).fetchone(): s.create(y,time.time()+86400*7,sorted({p['team'] for p in pool}),pool)
 s.db.close()
def rules_payload(rules, archived, opponent_only):
    from scoring import FORCED, new_season_rules
    payload = dict(rules=rules, opponent_only=opponent_only)
    if (os.getenv('BT_MODE','staging') == 'staging' and not INVITATION
            and not archived and FORCED not in rules['QB']):
        payload['preview_2026'] = new_season_rules('2026')['QB']
    return payload


def display_pool(draft):
    from backend import edge_ids, display_positions
    with closing(sqlite3.connect(DB)) as db:
        edges=edge_ids(db)
    for p in draft['players']+draft.get('excluded_players',[]):
        p['positions']=display_positions(p['id'],p['name'],p['pos'],edges)
    return review_pool(draft)


class Handler(BaseHTTPRequestHandler):
 def setup(self):
  super().setup(); self.connection.settimeout(15)
 def end_headers(self):
  self.send_header('X-Content-Type-Options','nosniff')
  self.send_header('X-Frame-Options','DENY')
  self.send_header('Referrer-Policy','no-referrer')
  super().end_headers()
 def log_message(self,*args): pass
 def reply(self,status,data):
  b=json.dumps(data).encode(); self.send_response(status); self.send_header('Content-Type','application/json'); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(b))); self.end_headers(); self.wfile.write(b)
 def do_GET(self): self.handle_api(False)
 def do_POST(self): self.handle_api(True)
 def handle_api(self,post):
  if not post and self.path=='/healthz':
   try:
    with closing(sqlite3.connect(Path(DB).resolve().as_uri()+"?mode=ro",uri=True,timeout=2)) as db: db.execute('SELECT 1 FROM season LIMIT 1').fetchone()
    self.reply(200,{'status':'ok'})
   except sqlite3.Error: self.reply(503,{'status':'unavailable'})
   return
  # Only these read-only staging resources are public. Private routes still require auth.
  if (not post and not DEMO and os.getenv('BT_MODE','staging')=='staging'
      and self.path.partition('?')[0] in ('/rules','/winnings','/signup','/try','/try/','/try/players','/try/weekly')):
   import public_tryout
   if self.path.partition('?')[0]=='/try/weekly' or self.path=='/try/players?full=1':
    code,data=public_tryout.roster.get('snapshot' if self.path=='/try/players?full=1' else 'weekly')
    if code!=200:
     self.reply(code,data)
     return
    b=data
    self.send_response(200)
    self.send_header('Cache-Control','no-store')
    self.send_header('Content-Type','application/json')
    self.send_header('Content-Encoding','gzip')
    self.send_header('Content-Length',str(len(b)))
    self.end_headers()
    self.wfile.write(b)
    return
   if self.path.partition('?')[0]=='/try/players':
    self.reply(*public_tryout.roster.get())
    return
   b=public_tryout.page()
   self.send_response(200)
   self.send_header('Content-Type','text/html; charset=utf-8')
   self.send_header('Content-Security-Policy', "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; frame-src https://btforms.fillout.com; form-action 'none'; base-uri 'none'")
   self.send_header('Content-Length',str(len(b)))
   self.end_headers()
   self.wfile.write(b)
   return
  if STAGING:
   expected='Basic '+base64.b64encode(('tester:'+STAGING).encode()).decode()
   if not hmac.compare_digest(self.headers.get('Authorization','').encode(),expected.encode()):
    if not LIMITER.allow(('staging',self.client_address[0])):
     self.reply(429,{'error':'Too many requests; retry later'}); return
    self.send_response(401); self.send_header('WWW-Authenticate','Basic realm="Private staging"'); self.send_header('Cache-Control','no-store'); self.end_headers(); return
  if not post and self.path=='/':
   b=HTML.replace('__NFL_SEASON__',str(nfl_season())).replace('__POOL_MODE__','production' if os.getenv('BT_MODE')=='production' else 'staging').encode(); self.send_response(200); self.send_header('Content-Type','text/html; charset=utf-8'); self.send_header('Cache-Control','no-store'); self.end_headers(); self.wfile.write(b); return
  practice=self.path.startswith('/practice/api/')
  if practice:
   self.path=self.path[len('/practice'):]
  if self.path!='/api/league/chat' and (post or self.path.startswith('/api/admin/') or self.path in ('/api/me','/api/draft')) and not LIMITER.allow(self.client_address[0]):
   self.reply(429,{'error':'Too many requests; retry later'}); return
  audit_request=post and self.path=='/api/admin/postseason-audit'
  rehearsal_request=post and self.path=='/api/admin/rehearsal'
  preview_request=post and self.path in ('/api/admin/injury-rehearsal','/api/admin/research-preview','/api/admin/entry-rehearsal','/api/admin/commissioner-rehearsal','/api/admin/postgame-rehearsal')
  snap_request=post and self.path=='/api/admin/snap-review'
  s=None if snap_request or practice or audit_request or rehearsal_request or preview_request else Store(DB)
  try:
   auth=self.headers.get('X-BT-Authorization',self.headers.get('Authorization','')); token=auth[7:] if auth.startswith('Bearer ') else ''
   if len(token)>512 or not token.isascii(): raise PermissionError('Invalid credential')
   scope=None
   if INVITATION:
    try:
     scope=authorize(s.db if s else None,self.path,post,token,ADMIN)
    except PermissionError:
     if not LIMITER.allow(('private',self.client_address[0])):
      self.reply(429,{'error':'Retry later'}); return
     raise
   if practice:
    if os.environ.get('BT_MODE','staging')!='staging' or DEMO:
     raise PermissionError('Staging only')
    import entry_rehearsal
    s=entry_rehearsal.connect(self.path,post,token)
   if post:
    if self.headers.get_content_type()!='application/json': raise ValueError('JSON required')
    if self.headers.get('Transfer-Encoding'): raise ValueError('Transfer encoding unsupported')
    n=int(self.headers.get('Content-Length','0'))
    if not 0<n<=65536: raise ValueError('Invalid body size')
    d=json.loads(self.rfile.read(n));
    if not isinstance(d,dict): raise ValueError('Invalid body')
   else: d={}
   if scope is not None and self.path=='/api/league/chat' and d.get('season')!=scope:
    raise PermissionError('Private access required')
   if INVITATION and self.path=='/api/admin/session' and not post:
    self.reply(200,{'authenticated':True}); return
   if snap_request:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    import snap_review
    if not DIAGNOSTIC_LOCK.acquire(blocking=False): raise ValueError('Another refresh is running')
    try:
     if 'games' in d:
      if os.environ.get('BT_MODE','staging')!='staging' or DEMO:
       raise PermissionError('Practice only')
      self.reply(200,snap_review.participation(dict(games=d['games']),'2025'))
     else:
      self.reply(200,snap_review.review(d.get('game'),d.get('players')))
    except (RuntimeError,OSError) as e:
     self.reply(503,{'error':str(e) if str(e).startswith('Provider HTTP ') else 'Snap feed unavailable'})
    finally: DIAGNOSTIC_LOCK.release()
   elif self.path=='/api/admin/injury-rehearsal' and post:
    if DEMO or os.getenv('BT_MODE','staging')!='staging' or not ADMIN or not hmac.compare_digest(token,ADMIN):
     raise PermissionError('Staging commissioner required')
    import insurance_demo
    self.reply(200,insurance_demo.run(d))
   elif preview_request:
    if os.environ.get('BT_MODE','staging')!='staging' or not ADMIN or not hmac.compare_digest(token,ADMIN):
     raise PermissionError('Staging commissioner required')
    from league import historical_research
    if not DIAGNOSTIC_LOCK.acquire(blocking=False): raise ValueError('Another refresh is running')
    try:
     try:
      if self.path=='/api/admin/postgame-rehearsal':
       if DEMO: raise PermissionError('Staging website required')
       import postgame_demo
       report=postgame_demo.request(d)
      elif self.path=='/api/admin/commissioner-rehearsal':
       if DEMO: raise PermissionError('Staging website required')
       import commissioner_rehearsal
       report=commissioner_rehearsal.start(injuries=True) if d.get('injuries') is True else commissioner_rehearsal.start()
      elif self.path=='/api/admin/entry-rehearsal':
       if DEMO: raise PermissionError('Staging website required')
       import entry_rehearsal
       report=entry_rehearsal.start()
      else:
       report=historical_research()
     except OSError: raise ValueError('Historical data unavailable. Try again later.') from None
     self.reply(200,report)
    finally: DIAGNOSTIC_LOCK.release()
   elif self.path=='/api/league/chat' and post:
    import league
    if not LIMITER.allow(('chat',digest(token))):
     self.reply(429,{'error':'Too many requests. Retry later.'}); return
    self.reply(200,league.chat(s,d['season'],token,bool(ADMIN and hmac.compare_digest(token,ADMIN)),d))
   elif (m:=re.fullmatch(r'/api/research/(\d{4})',self.path)) and not post:
    import league
    self.reply(200,{'players':league.summaries(s,m[1],True)})
   elif self.path=='/api/admin/player-info' and post:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    import league
    y=d['season']
    if d['action']=='status':
     league.set_status(s,y,d['player'],d['code'])
     self.reply(200,{'updated':1})
    else:
     if not DIAGNOSTIC_LOCK.acquire(blocking=False): raise ValueError('Another refresh is running')
     try:
      try: result=league.refresh(s,y,d['action'])
      except OSError: raise ValueError('Source unavailable. Existing information retained.') from None
      self.reply(200,result)
     finally: DIAGNOSTIC_LOCK.release()
   elif rehearsal_request:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    if os.environ.get('BT_MODE','staging')!='staging': raise PermissionError('Staging only')
    from rehearsal import Recorder
    from live_sample import discover
    recorder=Recorder(DB)
    action=d.get('action')
    if action=='recheck' and type(d.get('id')) is int:
     from rehearsal_verify import recheck
     if not DIAGNOSTIC_LOCK.acquire(blocking=False): raise ValueError('Another diagnostic is running')
     try: self.reply(200,recheck(recorder,d['id']))
     finally: DIAGNOSTIC_LOCK.release()
     return
    if action=='forced' and type(d.get('id')) is int:
     from forced_audit import check_game
     from bdl_adapter import Client as StatsClient
     session=next((r for r in recorder.status() if r['id']==d['id'] and r['state']=='complete' and r['final_at']),None)
     if not session: raise ValueError('Choose a completed rehearsal with a final score status')
     if not DIAGNOSTIC_LOCK.acquire(blocking=False): raise ValueError('Another diagnostic is running')
     try:
      try: result=check_game(session,StatsClient(rpm=30))
      except Exception: raise ValueError('Could not retrieve statistics for this game') from None
      self.reply(200,result)
     finally: DIAGNOSTIC_LOCK.release()
     return
    if action=='games':
     try: result=discover(d.get('year'),d.get('week'))
     except Exception: raise ValueError('Check season, week and provider availability') from None
     self.reply(200,result)
     return
    if action=='start' and d.get('confirmed') is True:
     recorder.start(d.get('year'),d.get('week'),d.get('game'))
    elif action=='stop' and d.get('confirmed') is True and type(d.get('id')) is int:
     recorder.stop(d['id'])
    elif action=='download' and type(d.get('id')) is int:
     recorder.download(d['id'],self)
     return
    elif action!='status': raise ValueError('Invalid rehearsal action or missing confirmation')
    self.reply(200,{'sessions':recorder.status()})
   elif audit_request:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    from postseason_audit import start
    if d.get('action')=='start':
     self.reply(202,{'id':start(d.get('season'),DB,AUDIT_JOBS,DIAGNOSTIC_LOCK)})
    elif d.get('action')=='status': self.reply(200,{'job':AUDIT_JOBS.status()})
    elif d.get('action')=='cancel': self.reply(200,{'state':AUDIT_JOBS.cancel(d.get('id'))})
    else: raise ValueError('Invalid audit action')
   elif self.path=='/api/admin/backup-status' and not post:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    from backup_admin import backup_status
    self.reply(200,backup_status(DB))
   elif self.path=='/api/admin/identity-restore' and post:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    from identity_restore import preview,restore,validate_mapping
    mapping=validate_mapping(d.get('mapping'))
    if d.get('confirmed') is True:
     result=restore(DB,mapping,True)
     verified=preview(DB,mapping)
     if verified['existing']!=len(mapping): raise ValueError('Restoration could not be verified; retain backup')
     self.reply(200,dict(result,verified_existing=verified['existing']))
    else: self.reply(200,preview(DB,mapping))
   elif self.path=='/api/admin/backup-download' and post:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    if d.get('confirmed') is not True: raise ValueError('Backup confirmation required')
    from backup_admin import snapshot
    if not DIAGNOSTIC_LOCK.acquire(blocking=False): self.reply(429,{'error':'Diagnostic already running'}); return
    try:
     with snapshot(DB) as path:
      self.send_response(200); self.send_header('Content-Type','application/octet-stream'); self.send_header('Content-Disposition','attachment; filename="bt-competition-backup.db"'); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(path.stat().st_size)); self.end_headers()
      import shutil
      with path.open('rb') as f: shutil.copyfileobj(f,self.wfile)
    except OSError: self.close_connection=True
    finally: DIAGNOSTIC_LOCK.release()
   elif self.path in ('/api/admin/insurance','/api/insurance') and post:
    from insurance import handle
    commissioner=self.path=='/api/admin/insurance'
    if commissioner and (not ADMIN or not hmac.compare_digest(token,ADMIN)): raise PermissionError('Administrator credential required')
    self.reply(200,handle(s,d,admin=commissioner,token=token))
   elif self.path=='/api/me' and not post:
    row=s.db.execute('SELECT season,name FROM invite WHERE token_hash=?',(digest(token),)).fetchone()
    if not row: raise PermissionError('Invalid invitation')
    y,name=row; deadline,locked,revealed=s.state(y); self.reply(200,dict(season=y,name=name,closed=bool(locked or revealed or time.time()>=deadline),submitted=bool(s.receipt(token)),receipt=s.receipt(token),revealed=bool(revealed)))
   elif (m:=re.fullmatch(r'/api/update-status/(\d{4})',self.path)) and not post: self.reply(200,status(s,m[1]))
   elif (m:=re.fullmatch(r'/api/scoreboard/(\d{4})',self.path)) and not post: self.reply(200,scoreboard_games(s,m[1]))
   elif (m:=re.fullmatch(r'/api/admin/integrity/(\d{4})',self.path)) and not post:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    from integrity import review
    y=m[1]; check=review(s,y); check['archived']=s.archived(y); check['revealed']=bool(s.state(y)[2]); check['has_entries']=bool(s.db.execute('SELECT 1 FROM entry JOIN invite USING(token_hash) WHERE invite.season=?',(y,)).fetchone())
    self.reply(200,check)
   elif self.path=='/api/admin/pool-draft' and post:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    from pool_draft import download_draft
    if not DIAGNOSTIC_LOCK.acquire(blocking=False): self.reply(429,{'error':'Diagnostic already running'}); return
    try:
     from updates import HTTPSProvider
     year=d.get('year')
     provider=HTTPSProvider(f'https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_week_{year}.csv') if type(year) is int else None
     seed_url=os.environ.get('BT_CONFIRMED_SEEDS_URL','')
     seed_provider=HTTPSProvider(seed_url) if seed_url and not d.get('bye') else None
     self.reply(200,display_pool(POOL_APPROVAL.preview(download_draft(year,d.get('week'),d.get('bye',[]),stats_provider=provider,seeds_provider=seed_provider))))
    except OSError: self.reply(503,{'error':'Roster or schedule download unavailable; no data changed'})
    finally: DIAGNOSTIC_LOCK.release()
   elif self.path in ('/api/admin/identity-job-start','/api/admin/identity-job-status','/api/admin/identity-job-cancel') and post:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    if self.path.endswith('-status'):
     from registry_workflow import merged
     job=IDENTITY_JOBS.status(d.get('job_id'))
     self.reply(200,{'job':job,'approved_identities':merged(DB,{}) if job and job.get('result') else {}})
    elif self.path.endswith('-cancel'):
     self.reply(200,{'state':IDENTITY_JOBS.cancel(d.get('job_id'))})
    else:
     from pool_identity import retrieve_preview
     from registry_workflow import merged
     from season_identity import retrieve_game_supplement, merge_supplement
     ids=d.get('team_ids',[]); games=d.get('reference_games',[]); draft_token=d.get('draft_token')
     if not isinstance(ids,list) or len(ids)>32 or any(not isinstance(i,str) or not i.isdigit() for i in ids): raise ValueError('Enter valid provider team IDs')
     draft=POOL_APPROVAL.snapshot(draft_token)
     if d.get('auto_games') is True and games==[]: games=draft.get('historical_games',[])
     if not isinstance(games,list) or len(games)>13 or any(not isinstance(g,str) or not g.startswith(str(draft['season'])+'_') for g in games): raise ValueError('Select games from the draft season')
     if not DIAGNOSTIC_LOCK.acquire(blocking=False): self.reply(429,{'error':'Diagnostic already running'}); return
     def work(progress):
      try:
       def tracked_progress(**fields):
        progress(**fields)
        POOL_APPROVAL.renew(draft_token)
       tracked_progress(phase='directory',completed=0,total=len(games))
       reviewed=merged(DB,{})
       from historical_identity_cache import DIRECTORY_CACHE
       result=retrieve_preview(draft['players'],ids,reviewed,cache=DIRECTORY_CACHE,progress=tracked_progress)
       if games:
        from historical_identity_cache import CACHE
        extra=retrieve_game_supplement(draft['players'],result,games,reviewed,progress=tracked_progress,cache=CACHE)
        result=merge_supplement(draft['players'],result,extra)
       tracked_progress(phase='complete',completed=len(games),total=len(games))
       POOL_APPROVAL.renew(draft_token,review=True)
       return dict(result,draft_token=draft_token)
      finally: DIAGNOSTIC_LOCK.release()
     try: job_id=IDENTITY_JOBS.start(work)
     except Exception:
      DIAGNOSTIC_LOCK.release(); raise
     self.reply(202,{'job_id':job_id})
   elif self.path=='/api/admin/historical-identity-coverage' and post:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    from historical_coverage import audit
    from registry_workflow import merged
    from updates import HTTPSProvider
    from tempfile import TemporaryDirectory
    draft_token=d.get('draft_token')
    draft=POOL_APPROVAL.snapshot(draft_token)
    initial_mapping=merged(DB,{})
    if not initial_mapping: raise ValueError('No approved identities in database; restore saved mappings first')
    year=int(draft['season'])
    if not 1999<=year<=time.gmtime().tm_year: raise ValueError('Invalid historical season')
    if not DIAGNOSTIC_LOCK.acquire(blocking=False): self.reply(429,{'error':'Diagnostic already running'}); return
    try:
     with TemporaryDirectory() as tmp:
      path=Path(tmp)/'stats.csv'
      HTTPSProvider(f'https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_week_{year}.csv').fetch(path)
      POOL_APPROVAL.snapshot(draft_token)
      mapping=merged(DB,{})
      if mapping!=initial_mapping: raise ValueError('Identity registry changed during audit; retry')
      result=audit(path,year,draft['players'],mapping)
      self.reply(200,dict(result,season=year,registry_count=len(mapping)))
    except OSError: self.reply(503,{'error':'Reference download unavailable; no scores changed'})
    finally: DIAGNOSTIC_LOCK.release()
   elif self.path=='/api/admin/identity-manual-approve' and post:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    from recovered_identity import approve_manual
    if not DIAGNOSTIC_LOCK.acquire(blocking=False): self.reply(429,{'error':'Diagnostic already running'}); return
    try: self.reply(200,approve_manual(IDENTITY_JOBS,POOL_APPROVAL,DB,d.get('job_id'),d.get('confirmed'),d.get('provider_id'),d.get('reference_id')))
    finally: DIAGNOSTIC_LOCK.release()
   elif self.path=='/api/admin/identity-position-approve' and post:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    from recovered_identity import approve_position
    if not DIAGNOSTIC_LOCK.acquire(blocking=False): self.reply(429,{'error':'Diagnostic already running'}); return
    try: self.reply(200,approve_position(IDENTITY_JOBS,POOL_APPROVAL,DB,d.get('job_id'),d.get('confirmed'),d.get('provider_id'),d.get('reference_id')))
    finally: DIAGNOSTIC_LOCK.release()
   elif self.path=='/api/admin/identity-job-approve' and post:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    from recovered_identity import approve_recovered
    if not DIAGNOSTIC_LOCK.acquire(blocking=False): self.reply(429,{'error':'Diagnostic already running'}); return
    try: self.reply(200,approve_recovered(IDENTITY_JOBS,POOL_APPROVAL,DB,d.get('job_id'),d.get('confirmed')))
    finally: DIAGNOSTIC_LOCK.release()
   elif self.path=='/api/admin/pool-identity-preview' and post:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    from pool_identity import retrieve_preview
    from registry_workflow import merged
    ids=d.get('team_ids',[])
    if not isinstance(ids,list) or len(ids)>32 or any(not isinstance(i,str) or not i.isdigit() for i in ids): raise ValueError('Enter valid provider team IDs')
    if not DIAGNOSTIC_LOCK.acquire(blocking=False): self.reply(429,{'error':'Diagnostic already running'}); return
    try:
     draft=POOL_APPROVAL.snapshot(d.get('draft_token'))
     games=d.get('reference_games',[])
     if not isinstance(games,list) or len(games)>13 or any(not isinstance(g,str) or not g.startswith(str(draft['season'])+'_') for g in games): raise ValueError('Select games from the draft season')
     reviewed=merged(DB,{})
     result=retrieve_preview(draft['players'],ids,reviewed)
     if games:
      from season_identity import retrieve_game_supplement, merge_supplement
      extra=retrieve_game_supplement(draft['players'],result,games,reviewed)
      result=merge_supplement(draft['players'],result,extra)
     POOL_APPROVAL.snapshot(d.get('draft_token'))
     POOL_IDENTITY_REVIEW.clear()
     review_token=secrets.token_urlsafe(32)
     POOL_IDENTITY_REVIEW[review_token]=(d.get('draft_token'),result['suggestions'])
     self.reply(200,dict(result,review_token=review_token))
    finally: DIAGNOSTIC_LOCK.release()
   elif self.path=='/api/admin/pool-identity-approve' and post:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    from registry_workflow import approve_bulk
    with DIAGNOSTIC_LOCK:
     review=POOL_IDENTITY_REVIEW.get(d.get('review_token'))
     if not review or review[0]!=d.get('draft_token'): raise ValueError('Identity review expired or replaced')
     POOL_APPROVAL.snapshot(review[0])
     result=approve_bulk(DB,review[1],d.get('confirmed'))
     POOL_IDENTITY_REVIEW.clear()
     self.reply(200,result)
   elif self.path=='/api/admin/pool-exclude' and post:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    self.reply(200,display_pool(POOL_APPROVAL.exclude(d.get('draft_token'),d.get('ids'))))
   elif self.path=='/api/admin/pool-restore' and post:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    self.reply(200,display_pool(POOL_APPROVAL.restore(d.get('draft_token'),d.get('ids'))))
   elif self.path=='/api/admin/browser-test' and post:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    from browser_test import create_invitation, create_completed
    self.reply(201,(create_completed if d.get("completed") is True else create_invitation)(s,STAGING))
   elif self.path=='/api/admin/publication-check' and post:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    from publication_check import run
    self.reply(200,run())
   elif self.path=='/api/admin/pool-publish' and post:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    check_publication(POOL_APPROVAL.snapshot(d.get('draft_token'))['season'],d)
    self.reply(201,POOL_APPROVAL.publish(s,d.get('draft_token'),d.get('deadline'),d.get('confirmed')))
   elif self.path=='/api/admin/audit-alias' and post:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    from registry_workflow import approve_bulk
    job=AUDIT_JOBS.status(d.get('job'))
    comparison=((job or {}).get('result') or {}).get('comparison') or {}
    alias=d.get('alias')
    if not d.get('job') or alias not in comparison.get('aliases',[]): raise ValueError('Reload the current audit')
    self.reply(200,approve_bulk(DB,[alias],d.get('confirmed')))
   elif self.path=='/api/admin/provider-identities' and post:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    from registry_workflow import approve
    self.reply(200,approve(DB,d.get('external'),d.get('reference'),d.get('confirmed')))
   elif (m:=re.fullmatch(r'/api/admin/provisional-standings/(\d{4})',self.path)) and not post:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    from provisional_dashboard import dashboard
    self.reply(200,dashboard(s,DB,m[1]))
   elif self.path in ('/api/admin/game-publication-preview','/api/admin/game-publication') and post:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    from official_publication import inspect,publish
    y=d.get('season'); g=d.get('game')
    if not isinstance(y,str) or not re.fullmatch(r'\d{4}',y) or not isinstance(g,str) or not 0<len(g)<=100: raise ValueError('Invalid season or game')
    if self.path.endswith('-preview'): self.reply(200,inspect(s,y,g))
    else: self.reply(200,publish(s,y,g,d.get('token'),confirmed=d.get('confirmed'),coverage_reviewed=d.get('coverage_reviewed'),reason=d.get('reason')))
   elif self.path=='/api/admin/stat-review' and post:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    from stat_controls import review_queue
    self.reply(200,review_queue(s,d['season'],d if 'action' in d else None))
   elif self.path=='/api/admin/provider-review' and post:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    if d.get('confirmed') is not True: raise ValueError('Explicit review confirmation required')
    from reconciliation_store import ReviewStore
    with closing(ReviewStore(DB)) as review:
     self.reply(200,review.decide(str(d.get('year')),d.get('game'),d.get('player'),d.get('revision'),d.get('category'),d.get('source'),d.get('reason')))
   elif self.path in ('/api/admin/live-sample','/api/admin/live-sample-games') and post:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    if not DIAGNOSTIC_LOCK.acquire(blocking=False): self.reply(429,{'error':'Diagnostic already running'}); return
    try:
     from live_sample import run,discover
     self.reply(200,discover(d.get('year'),d.get('week')) if self.path.endswith('-games') else run(d.get('game_id')))
    except (RuntimeError,OSError): self.reply(503,{'error':'Provider retrieval failed; no standings changed'})
    finally: DIAGNOSTIC_LOCK.release()
   elif self.path=='/api/admin/isolated-live-test' and post:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    year=d.get('year'); game=d.get('game'); mapping=d.get('player_map',{})
    if type(year) is not int or not 2023<=year<=2026 or not isinstance(game,str) or not re.fullmatch(str(year)+r'_(19|20|21|22)_[A-Z]{2,3}_[A-Z]{2,3}',game) or not isinstance(mapping,dict) or len(mapping)>1000 or any(not isinstance(k,str) or not k.isdigit() or not isinstance(v,str) for k,v in mapping.items()): raise ValueError('Invalid diagnostic inputs')
    if not DIAGNOSTIC_LOCK.acquire(blocking=False): self.reply(429,{'error':'Diagnostic already running'}); return
    try:
     from isolated_live_test import run
     from updates import HTTPSProvider
     self.reply(200,run(year,game,HTTPSProvider(f'https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_week_{year}.csv'),reviewed=mapping))
    except (RuntimeError,OSError): self.reply(503,{'error':'Provider or reference retrieval failed; no standings changed'})
    finally: DIAGNOSTIC_LOCK.release()
   elif self.path=='/api/admin/provider-compare' and post:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    if not DIAGNOSTIC_LOCK.acquire(blocking=False): self.reply(429,{'error':'Diagnostic already running'}); return
    try:
     from provider_workflow import run
     mapping=d.get('player_map')
     if d.get('reuse_approved') is True:
      from registry_workflow import merged
      mapping=merged(DB,mapping)
     self.reply(200,run(d.get('year'),d.get('game'),d.get('provider_game'),mapping,**({'review_path':DB} if d.get('stage_review') is True else {})))
    except (RuntimeError,OSError): self.reply(503,{'error':'Provider or reference retrieval failed; no standings changed'})
    finally: DIAGNOSTIC_LOCK.release()
   elif self.path=='/api/admin/feed-diagnostic' and post:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    from maintenance import inspect_coverage
    from updates import HTTPSProvider
    from urllib.error import URLError
    kind=d.get('kind'); year=d.get('year')
    if kind not in ('schedule','stats','replay','refresh-replay','hybrid-replay') or type(year) is not int or not 1999<=year<=2026: raise ValueError('Invalid feed or NFL season')
    url=('https://github.com/nflverse/nfldata/raw/master/data/games.csv' if kind=='schedule' else f'https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_week_{year}.csv')
    if not DIAGNOSTIC_LOCK.acquire(blocking=False): self.reply(429,{'error':'Diagnostic already running'}); return
    try:
     if kind in ('replay','refresh-replay','hybrid-replay'):
      from cloud_replay import replay
      result=replay(HTTPSProvider('https://github.com/nflverse/nfldata/raw/master/data/games.csv'),HTTPSProvider(url),year,exercise_refresh=kind=='refresh-replay',exercise_hybrid=kind=='hybrid-replay')
     else: result=inspect_coverage(HTTPSProvider(url),kind,year)
     self.reply(200,dict(result,download_ok=True,year=year))
    except (URLError,OSError,ValueError) as e: self.reply(200,{'download_ok':False,'error':type(e).__name__,'detail':str(e)[:300]})
    finally: DIAGNOSTIC_LOCK.release()
   elif (m:=re.fullmatch(r'/api/admin/coverage/(\d{4})',self.path)) and not post:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    from coverage_review import coverage
    from snap_review import participation
    if not DIAGNOSTIC_LOCK.acquire(blocking=False): raise ValueError('Another refresh is running')
    try: self.reply(200,participation(coverage(s,m[1]),m[1]))
    finally: DIAGNOSTIC_LOCK.release()
   elif (m:=re.fullmatch(r'/api/admin/live-status/(\d{4})',self.path)) and not post:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    from live_scheduler import status as live_status
    self.reply(200,live_status(DB,m[1]))
   elif self.path=='/api/admin/refresh-live' and post:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    from live_scheduler import run
    try: self.reply(200,run(DB,d.get('season')))
    except OSError: self.reply(503,{'error':'Live feed unavailable'})
   elif self.path=='/api/admin/refresh-stats' and post:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    from active_updates import refresh
    y=d.get('season')
    if not isinstance(y,str) or not re.fullmatch(r'20[0-9]{2}',y) or not 1999<=int(y)<=time.gmtime().tm_year: raise ValueError('Select a real NFL season')
    s.state(y)
    try: self.reply(200,refresh(DB,y))
    except OSError: self.reply(503,{'error':'Statistics feed unavailable; existing scores retained'})
   elif self.path=='/api/admin/scoreboard' and post:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    save_score(s,d['season'],d); self.reply(200,{'message':'Updated'})
   elif self.path=='/api/history' and not post: self.reply(200,s.history())
   elif self.path=='/api/seasons' and not post: self.reply(200,s.catalog() if scope is None else [dict(season=scope,archived=s.archived(scope))])
   elif (m:=re.fullmatch(r'/api/pool/(\d{4})',self.path)) and not post: self.reply(200,s.pool(m[1]))
   elif self.path in ('/api/admin/create','/api/admin/archive','/api/admin/legacy') and post:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    if self.path.endswith('/create'):
     check_publication(d['season'],d)
     s.new_season(d['season'],d['deadline'],d['teams'],d['players'])
    elif self.path.endswith('/archive'): s.archive_season(d['season'],d.get('confirmed'))
    else: s.import_legacy(d['label'],d['rows'])
    self.reply(201,{'message':'Saved'})
   elif self.path=='/api/draft':
    self.reply(200,s.save_draft(token,d.get('picks'),d.get('pred'),d.get('revision')) if post else s.read_draft(token))
   elif self.path=='/api/submit' and post:
    s.submit(token,d.get('picks'),d.get('pred')); self.reply(201,{'message':'Entry received and locked','receipt':s.receipt(token)})
   elif (m:=re.fullmatch(r'/api/provisional-standings/(\d{4})',self.path)) and not post:
    from public_preview import public_preview
    self.reply(200,public_preview(s,DB,m[1],os.getenv('BT_PUBLIC_PREVIEW')=='1'))
   elif (m:=re.fullmatch(r"/api/rules/(\d{4})",self.path)) and not post:
    y=m[1]
    archive=s.db.execute('SELECT snapshot FROM archive WHERE id=?',(y,)).fetchone()
    saved=json.loads(archive[0]) if archive else {}
    self.reply(200,rules_payload(saved.get('rules') or s.rules(y),bool(archive),bool(archive and saved.get('recovery_scope')!='all')))
   elif (m:=re.fullmatch(r"/api/dashboard/(\d{4})",self.path)) and not post:
    from insurance import notices
    result=s.dashboard(m[1])
    pending=notices(s,m[1],token)
    if pending: result['insurance_due']=pending
    self.reply(200,result)
   elif (m:=re.fullmatch(r"/api/standings/(\d{4})",self.path)) and not post: self.reply(200,s.standings(m[1]))
   elif (m:=re.fullmatch(r'/api/public/(\d{4})',self.path)) and not post: self.reply(200,s.public(m[1]))
   elif self.path=='/api/admin/stat-context' and post:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    y=d['season']; s.state(y)
    games=[dict(id=i,round=r,home=h,away=a) for i,r,h,a in s.db.execute('SELECT id,round,home,away FROM game WHERE season=? ORDER BY id',(y,))]
    row=s.db.execute('SELECT values_json FROM stat WHERE season=? AND game=? AND player=?',(y,d.get('game'),d.get('player'))).fetchone()
    self.reply(200,dict(games=games,stats=json.loads(row[0]) if row else {},exists=bool(row)))
   elif (m:=re.fullmatch(r'/api/admin/status/(\d{4})',self.path)) and not post:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    y=m[1]; deadline,locked,revealed=s.state(y)
    self.reply(200,dict(deadline=deadline,locked=bool(locked),revealed=bool(revealed),closed=bool(locked or time.time()>=deadline),rules=s.rules(y),participants=pa.participants(s,y),audit=[dict(at=a,event=e) for a,e in s.db.execute('SELECT at,event FROM audit WHERE season=? ORDER BY at DESC LIMIT 100',(y,))]))
   elif self.path in ('/api/admin/bulk-invite','/api/admin/recover-entry','/api/admin/rename-participant') and post:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    y=d['season']; s.state(y)
    if d.get('confirmed') is not True: raise ValueError('Confirmation required')
    if self.path.endswith('bulk-invite'): self.reply(201,{'invitations':pa.bulk(s,y,d['names'])})
    elif self.path.endswith('recover-entry'): self.reply(200,{'token':pa.recover(s,y,d['name'])})
    else: pa.rename(s,y,d['name'],d['new_name']); self.reply(200,{'message':'Updated'})
   elif self.path in ('/api/admin/deadline','/api/admin/invite','/api/admin/rotate-invite','/api/admin/close','/api/admin/reveal','/api/admin/stat','/api/admin/rules') and post:
    if not ADMIN or not hmac.compare_digest(token,ADMIN): raise PermissionError('Administrator credential required')
    y=d.get('season'); s.state(y)
    if self.path.endswith('/deadline'):
     deadline=d['deadline'];
     with s.tx():
      old,locked,revealed=s.state(y)
      if locked or revealed or time.time()>=old or type(deadline) not in (int,float) or not time.time()<deadline<253402300799: raise ValueError('Deadline must be future; competition must be open')
      s.db.execute('UPDATE season SET deadline=? WHERE id=?',(deadline,y)); s.db.execute('INSERT INTO audit VALUES (?,?,?)',(y,time.time(),'Deadline changed'))
     self.reply(200,{'message':'Updated'})
    elif self.path.endswith('/rotate-invite'):
     if d.get('confirmed') is not True: raise ValueError('Confirm invitation replacement')
     self.reply(200,{'token':s.rotate_invitation(y,d['name'])})
    elif self.path.endswith('invite'): self.reply(201,{'token':s.invite(y,d.get('name',''))})
    elif self.path.endswith('/stat'): s.record(y,d['game'],d['round'],d['home'],d['away'],d['player'],d['stats'],allow_round_change=os.getenv('BT_MODE')=='staging' and d.get('confirm_round_change') is True); self.reply(200,{'message':'Updated'})
    elif self.path.endswith('/rules'): s.configure(y,d['rules']); self.reply(200,{'message':'Updated'})
    else: (s.close if self.path.endswith('close') else s.reveal)(y); self.reply(200,{'message':'Updated'})
   else: self.reply(404,{'error':'Not found'})
  except PermissionError as e: self.reply(403,{'error':str(e)})
  except sqlite3.IntegrityError: self.reply(409,{'error':'Duplicate entry or invitation'})
  except (ValueError,TypeError,AttributeError,KeyError) as e: self.reply(400,{'error':str(e)})
  except sqlite3.Error: self.reply(503,{'error':'Database temporarily unavailable'})
  finally:
   if s is not None: s.db.close()
if __name__=='__main__':
 if os.environ.get('BT_MODE')=='production':
  if not INVITATION and not STAGING: raise SystemExit('Private login required')
  from production_storage import configure
  configure()
  DB=os.environ['BT_DB']
 if STAGING and (len(STAGING)<24 or not STAGING.isascii()): raise SystemExit('Set BT_STAGING_SECRET to a random ASCII secret of at least 24 characters')
 if len(ADMIN)<32 or not ADMIN.isascii(): raise SystemExit('Set BT_ADMIN to a random ASCII secret of at least 32 characters')
 if os.environ.get('BT_DEMO','1')=='1': seed()
 else:
  s=Store(DB); s.db.close()
 if os.environ.get('BT_BACKUP_DIR'):
  from maintenance import start
  import logging
  logging.basicConfig(level=logging.INFO)
  start(DB,os.environ['BT_BACKUP_DIR'],int(os.environ.get('BT_BACKUP_INTERVAL','3600')))
 if os.environ.get('BT_OFFSITE_BUCKET'):
  from offsite_backup import start as start_offsite
  start_offsite(DB)
 if os.environ.get('BT_BDL_INJURY_SEASON'):
  from league import injury_loop
  year=os.environ['BT_BDL_INJURY_SEASON']
  if not re.fullmatch(r'20[0-9]{2}',year): raise SystemExit('Invalid BDL injury season')
  threading.Thread(target=injury_loop,args=(DB,year,DIAGNOSTIC_LOCK,'bdl-injuries'),daemon=True).start()
 if os.environ.get('BT_INJURY_SEASON'):
  from league import injury_loop
  injury_year=os.environ['BT_INJURY_SEASON']
  if not re.fullmatch(r'20[0-9]{2}',injury_year): raise SystemExit('Invalid injury season')
  threading.Thread(target=injury_loop,args=(DB,injury_year,DIAGNOSTIC_LOCK),daemon=True).start()
 if os.environ.get('BT_AUTO_STATS_SEASON'):
  from active_updates import loop
  y=os.environ['BT_AUTO_STATS_SEASON']; interval=int(os.environ.get('BT_AUTO_STATS_INTERVAL','900'))
  if not re.fullmatch(r'20[0-9]{2}',y) or int(y)>time.gmtime().tm_year or interval<300: raise SystemExit('Invalid automatic statistics configuration')
  s=Store(DB)
  try: s.state(y)
  finally: s.db.close()
  threading.Thread(target=loop,args=(DB,y,interval,threading.Event()),kwargs={"include_schedule":True},daemon=True).start()
 if os.environ.get('BT_AUTO_LIVE_SEASON'):
  from live_scheduler import loop as live_loop
  y=os.environ['BT_AUTO_LIVE_SEASON']; interval=int(os.environ.get('BT_AUTO_LIVE_INTERVAL','900'))
  if not re.fullmatch(r'20[0-9]{2}',y) or int(y)>time.gmtime().tm_year or interval<300: raise SystemExit('Invalid live refresh configuration')
  s=Store(DB)
  try: s.state(y)
  finally: s.db.close()
  threading.Thread(target=live_loop,args=(DB,y,interval,threading.Event()),daemon=True).start()
 if os.environ.get('BT_MODE','staging')=='staging':
  from rehearsal import loop as rehearsal_loop
  threading.Thread(target=rehearsal_loop,args=(DB,threading.Event()),daemon=True).start()
 ThreadingHTTPServer((os.environ.get('BT_HOST','127.0.0.1'),int(os.environ.get('PORT','8000'))),Handler).serve_forever()
