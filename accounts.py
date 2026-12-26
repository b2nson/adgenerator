"""User accounts.

11-11: one login each instead of the shared passcode (password set through a one-time link, PBKDF2-SHA256).
11-16 Benson: "theres no usernames setup. can u implement sign in with google" + roles + who made what.
- People live in /data/users.json: {id: {name, email, role, disabled}}. Sign-in is Google: the Google account's email must
  match a person on the list. Passwords from 11-11 still work for anyone who set one.
- Roles: owner (everything) and creator (makes ads; cannot launch to Meta, see costs, change settings or people).
- Sessions are signed cookies (user.expiry.hmac) with a server secret on the volume, HttpOnly, Secure, SameSite=Lax, 30 days.
  Disabling someone or changing their email signs them out everywhere ('since').
- The shared passcode keeps working only until the first person signs in with Google (or has a password)."""
import os, re, json, time, hmac, hashlib, secrets, threading
from urllib.parse import unquote_plus

DATA = os.environ.get('ADGEN_DATA', '/data')
PATH = DATA + '/users.json'
KEYF = DATA + '/session.key'
ITERS = 310_000
SESSION_DAYS = 30
ROLES = {'owner': 'Owner: everything, including launching to Meta, costs, settings and people',
         'creator': 'Creator: makes ads in every tab; cannot launch to Meta, see costs, change settings or people'}
SEED = {'benson': dict(name='Benson', email='nguyenbenson7@gmail.com', role='owner'),
        'milo': dict(name='Milo', email='', role='owner')}
_lock = threading.Lock()
_fails = {}   # ip or user -> [timestamps]


def _load():
    try:
        d = json.load(open(PATH))
    except (OSError, ValueError):
        d = {}
    d.setdefault('users', {})
    d.setdefault('setup', {})
    for k, v in SEED.items():                       # the two founders always exist; their saved fields win
        u = d['users'].setdefault(k, {})
        for f, x in v.items():
            u.setdefault(f, x)
        if not u.get('email') and v['email'] and not u.get('email_set'):
            u['email'] = v['email']
    return d


def _save(d):
    tmp = PATH + '.tmp'
    json.dump(d, open(tmp, 'w'), indent=1)
    os.replace(tmp, PATH)
    os.chmod(PATH, 0o600)


def _secret():
    if not os.path.exists(KEYF):
        with open(KEYF, 'w') as f:
            f.write(secrets.token_hex(32))
        os.chmod(KEYF, 0o600)
    return open(KEYF).read().strip().encode()


class _Names(dict):
    """accounts.NAMES stays a dict-like {id: name} for older callers, but reads the live list"""
    def _d(self):
        return {k: v.get('name') or k.title() for k, v in _load()['users'].items()}

    def __contains__(self, k):
        return k in self._d()

    def __getitem__(self, k):
        return self._d()[k]

    def get(self, k, default=None):
        return self._d().get(k, default)

    def items(self):
        return self._d().items()

    def keys(self):
        return self._d().keys()

    def __iter__(self):
        return iter(self._d())


NAMES = _Names()


def people():
    return {k: v.get('name') or k.title() for k, v in _load()['users'].items()}


def user(uid):
    return _load()['users'].get(uid)


def role(uid):
    if uid in ('admin', 'team'):
        return 'owner'                               # server key; shared passcode before anyone has signed in
    u = user(uid) or {}
    return u.get('role') or 'creator'


def active():
    """True once someone has signed in with Google or set a password: the shared passcode stops working"""
    return any(u.get('hash') or u.get('google_at') for u in _load()['users'].values())


def _hash(pw, salt):
    return hashlib.pbkdf2_hmac('sha256', pw.encode(), bytes.fromhex(salt), ITERS).hex()


def make_cookie(uid):
    exp = int(time.time()) + SESSION_DAYS * 86400
    msg = f'{uid}.{exp}'
    return msg + '.' + hmac.new(_secret(), msg.encode(), hashlib.sha256).hexdigest()


def user_from_cookie(v):
    try:
        uid, exp, sig = (v or '').split('.')
    except ValueError:
        return None
    msg = f'{uid}.{exp}'
    if not hmac.compare_digest(sig, hmac.new(_secret(), msg.encode(), hashlib.sha256).hexdigest()):
        return None
    if int(exp) < time.time():
        return None
    u = _load()['users'].get(uid)
    if not u or u.get('disabled') or not (u.get('hash') or u.get('google_at')):
        return None
    if int(u.get('since', 0)) > int(exp) - SESSION_DAYS * 86400:     # signed out everywhere after this cookie was made
        return None
    return uid


# ---------------- Google ----------------
def by_email(email):
    e = (email or '').strip().lower()
    if not e:
        return None
    for k, u in _load()['users'].items():
        if (u.get('email') or '').strip().lower() == e and not u.get('disabled'):
            return k
    return None


def google_signed_in(uid, email, name=''):
    with _lock:
        d = _load()
        u = d['users'][uid]
        u['google_at'] = u.get('google_at') or int(time.time())
        u['last_login'] = int(time.time())
        if name and not u.get('google_name'):
            u['google_name'] = name
        _save(d)


# ---------------- people list (owners only) ----------------
def list_people():
    d = _load()
    return [dict(id=k, name=u.get('name') or k.title(), email=u.get('email') or '', role=u.get('role') or 'creator',
                 disabled=bool(u.get('disabled')), last_login=u.get('last_login'), signed_in_once=bool(u.get('google_at') or u.get('hash')))
            for k, u in d['users'].items()]


def save_person(b, by):
    name = re.sub(r'\s+', ' ', str(b.get('name') or '')).strip()[:40]
    email = str(b.get('email') or '').strip().lower()[:120]
    rl = b.get('role') if b.get('role') in ROLES else None
    if email and not re.match(r'^[^@\s]+@[^@\s]+\.[^@\s]+$', email):
        raise ValueError('That email does not look right.')
    with _lock:
        d = _load()
        uid = b.get('id')
        if not uid:
            if not name:
                raise ValueError('Add a name.')
            uid = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')[:24] or 'person'
            base, n = uid, 2
            while uid in d['users']:
                uid, n = f'{base}-{n}', n + 1
            d['users'][uid] = dict(name=name, email='', role=rl or 'creator', created=int(time.time()), added_by=by)
        u = d['users'].get(uid)
        if u is None:
            raise ValueError('No such person.')
        if email and any((x.get('email') or '').lower() == email for k, x in d['users'].items() if k != uid):
            raise ValueError('Someone else already has that email.')
        if name:
            u['name'] = name
        if 'email' in b and email != (u.get('email') or ''):
            u['email'], u['email_set'] = email, True
            u['since'] = int(time.time())                 # new email: old sessions end
        if rl:
            u['role'] = rl
        if 'disabled' in b:
            u['disabled'] = bool(b['disabled'])
            if u['disabled']:
                u['since'] = int(time.time())
        owners = [k for k, x in d['users'].items() if x.get('role') == 'owner' and not x.get('disabled') and x.get('email')]
        if not owners:
            raise ValueError('Keep at least one owner with an email, or nobody can manage the app.')
        _save(d)
    return uid


def remove_person(uid):
    if uid in SEED:
        raise ValueError('Benson and Milo can be turned off but not removed.')
    with _lock:
        d = _load()
        d['users'].pop(uid, None)
        _save(d)


# ---------------- 11-11 passwords (still honoured for anyone who set one) ----------------
def _limited(k):
    now = time.time()
    _fails[k] = [t for t in _fails.get(k, []) if now - t < 900]
    return len(_fails[k]) >= 8


def check_login(uid, pw, ip):
    uid = (uid or '').strip().lower()
    if _limited('ip:' + ip) or _limited('u:' + uid):
        return None, 'Too many tries. Wait 15 minutes.'
    u = _load()['users'].get(uid)
    ok = bool(u and u.get('hash') and not u.get('disabled')) and hmac.compare_digest(_hash(pw, u['salt']), u['hash'])
    if not ok:
        _fails.setdefault('ip:' + ip, []).append(time.time())
        _fails.setdefault('u:' + uid, []).append(time.time())
        return None, 'Wrong name or password'
    _fails.pop('u:' + uid, None)
    return uid, ''


def any_password():
    return any(u.get('hash') for u in _load()['users'].values())


def new_setup_link(uid):
    uid = uid.lower()
    if uid not in _load()['users']:
        raise ValueError('unknown user')
    with _lock:
        d = _load()
        d['setup'] = {t: s for t, s in d.get('setup', {}).items() if s['exp'] > time.time() and s['user'] != uid}
        tok = secrets.token_urlsafe(32)
        d['setup'][tok] = dict(user=uid, exp=time.time() + 48 * 3600)
        _save(d)
    return tok


def setup_user(tok):
    s = _load().get('setup', {}).get(tok)
    return s['user'] if s and s['exp'] > time.time() else None


def set_password(tok, pw):
    if len(pw) < 10:
        return None, 'Use at least 10 characters.'
    with _lock:
        d = _load()
        s = d.get('setup', {}).get(tok)
        if not s or s['exp'] < time.time():
            return None, 'This setup link has expired. Ask for a new one.'
        salt = secrets.token_hex(16)
        d['users'][s['user']].update(salt=salt, hash=_hash(pw, salt), since=int(time.time()))
        d['setup'].pop(tok, None)
        _save(d)
    return s['user'], ''


def status():
    return {p['id']: dict(name=p['name'], role=p['role'], has_password=p['signed_in_once']) for p in list_people()}


def form(d):
    from_body = dict(x.split('=', 1) for x in d.decode().split('&') if '=' in x)
    return {k: unquote_plus(v) for k, v in from_body.items()}
