"""Opt-in encrypted S3-compatible backups; no remote deletion."""
import os, tempfile, uuid, datetime, threading, logging, hashlib
from pathlib import Path
from encrypted_backup import encrypt, cipher

def upload(database, client, bucket, prefix='bt-backups', milestone='daily'):
    if milestone not in {'daily','deadline','round','final','manual'}: raise ValueError('Invalid milestone')
    stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    key=f'{prefix.strip("/")}/{milestone}/{stamp}-{uuid.uuid4().hex}.enc'
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'backup.enc'; encrypt(database,path)
        data=path.read_bytes(); digest=hashlib.sha256(data).hexdigest()
        client.put_object(Bucket=bucket,Key=key,Body=data,ContentType='application/octet-stream')
        body=client.get_object(Bucket=bucket,Key=key)['Body']
        try: actual=body.read(len(data)+1)
        finally: body.close()
        if hashlib.sha256(actual).hexdigest()!=digest: raise ValueError('Remote readback mismatch')
    return key

def start(database, env=os.environ):
    bucket=env.get('BT_OFFSITE_BUCKET')
    if not bucket: return None
    cipher() # fail early on missing/invalid key
    import boto3
    from botocore.config import Config
    endpoint=env.get('BT_OFFSITE_ENDPOINT') or None
    if endpoint and not endpoint.startswith('https://'): raise ValueError('HTTPS endpoint required')
    client=boto3.client('s3',endpoint_url=endpoint,config=Config(connect_timeout=10,read_timeout=60,retries={'max_attempts':2}))
    interval=int(env.get('BT_OFFSITE_INTERVAL','86400'))
    if interval<3600: raise ValueError('Offsite interval must be at least one hour')
    stop=threading.Event()
    def loop():
        import time
        from milestone_backup import run
        next_daily=0
        while not stop.is_set():
            try:
                if time.monotonic() >= next_daily:
                    upload(database,client,bucket); logging.info('Encrypted offsite backup readback verified')
                    next_daily=time.monotonic()+interval
            except Exception:
                logging.error('Offsite backup failed; local backups unaffected')
            try: run(database,client,bucket,upload)
            except Exception: logging.error('Milestone scan failed; will retry')
            stop.wait(300)
    threading.Thread(target=loop,daemon=True,name='offsite-backup').start()
    return stop
