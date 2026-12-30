"""Opt-in production access. Return a season only for a verified invitation."""
import hmac
import re
from backend import digest


def invitation_mode(env):
    access = env.get('BT_ACCESS', 'private')
    if access == 'private':
        return False
    if access != 'invitation' or env.get('BT_MODE') != 'production':
        raise SystemExit('Invitation access requires production mode')
    key = env.get('BT_ADMIN', '')
    if len(key) < 32 or not key.isascii() or key == env.get('BT_STAGING_SECRET'):
        raise SystemExit('Separate production admin credential required')
    return True


def authorize(db, path, post, token, admin):
    denied = PermissionError('Private access required')
    if path.startswith('/practice/') or path in {
        '/api/admin/browser-test', '/api/admin/rehearsal', '/api/admin/snap-review',
        '/api/admin/research-preview', '/api/admin/entry-rehearsal',
        '/api/admin/commissioner-rehearsal', '/api/admin/postgame-rehearsal',
    }:
        raise denied
    if admin and hmac.compare_digest(token, admin):
        if path in ('/api/me', '/api/draft', '/api/submit'):
            raise denied
        return None
    if not token or path.startswith('/api/admin/') or db is None:
        raise denied
    row = db.execute('SELECT season FROM invite WHERE token_hash=?', (digest(token),)).fetchone()
    if not row:
        raise denied
    season = row[0]
    allowed = ('/api/draft', '/api/submit', '/api/league/chat') if post else (
        '/api/me', '/api/draft', '/api/seasons')
    if path in allowed or (post and path=='/api/insurance'):
        return season
    match = re.fullmatch(r'/api/(pool|research|rules|scoreboard|update-status|dashboard|standings|public|provisional-standings)/(\d{4})', path)
    if post or not match or match[2] != season:
        raise denied
    return season
