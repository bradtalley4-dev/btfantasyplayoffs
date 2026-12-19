import os
from pathlib import Path
from staging import populate
os.environ['BT_DEMO']='0'
if len(os.environ.get('BT_STAGING_SECRET','')) < 24 or len(os.environ.get('BT_ADMIN','')) < 32:
    raise SystemExit('Staging and admin secrets required')
path=Path(os.environ.setdefault('BT_DB','/tmp/bt-staging.db'))
if not path.exists(): populate(path)
os.execvp('python',['python','server.py'])
