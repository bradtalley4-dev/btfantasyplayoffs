import os
from pathlib import Path
from staging import populate
from access_policy import invitation_mode
os.environ['BT_DEMO']='0'
if (not invitation_mode(os.environ) and len(os.environ.get('BT_STAGING_SECRET','')) < 24) or len(os.environ.get('BT_ADMIN','')) < 32:
    raise SystemExit('Staging and admin secrets required')
mode=os.environ.get('BT_MODE','staging')
if mode=='production':
    from production_storage import configure
    configure()
elif mode=='staging':
    path=Path(os.environ.setdefault('BT_DB','/tmp/bt-staging.db'))
    if not path.exists(): populate(path)
else: raise SystemExit('Invalid BT_MODE')
os.execvp('python',['python','server.py'])
