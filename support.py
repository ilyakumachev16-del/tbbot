"""Authenticated reply links; no support message bodies are stored here."""
import hashlib
import hmac
import json
import re
import time

PREFIX = 'sr:'
LIFETIME = 7 * 86400
PROMPT = '✉️ Ответ на обращение'


def signature(key, owner, uid, expiry, scope):
    body = json.dumps(['support-reply-v1', owner, uid, expiry, scope], separators=(',', ':'))
    return hmac.new(key.encode(), body.encode(), hashlib.sha256).hexdigest()[:24]


def token(key, owner, uid, scope, now=None):
    expiry = int(time.time() if now is None else now) + LIFETIME
    return f'{PREFIX}{uid}:{expiry:x}:{signature(key, owner, uid, expiry, scope)}'


def recipient(data, key, owner, state, now=None):
    match = re.fullmatch(r'sr:([1-9][0-9]{0,15}):([0-9a-f]{1,10}):([0-9a-f]{24})', data or '')
    if not match or not key or not owner:
        return None
    uid, encoded, sig = match.groups()
    expiry = int(encoded, 16)
    if expiry <= (time.time() if now is None else now):
        return None
    if uid == owner:
        scope = (state['active'], 'owner', 'owner')
    else:
        member = state['staff'].get(uid, {})
        if member.get('role') not in ('admin', 'waiter'):
            return None
        scope = (member.get('venue'), member['role'], member.get('grant'))
    if scope[0] not in state['venues']:
        return None
    if not hmac.compare_digest(sig, signature(key, owner, uid, expiry, scope)):
        return None
    return uid, state['venues'][scope[0]]['name']
