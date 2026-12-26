"""Higgsfield API credentials, loaded at runtime on the server only (never logged, never sent to a browser).
Order: HF_KEY environment variable (e.g. a Railway variable) > /data/.env.local (HF_KEY=key-id:key-secret) >
the "Higgsfield API key" box in Settings (keys.json). The value is put in os.environ['HF_KEY'] for the official SDK."""
import os, json

DATA = os.environ.get('ADGEN_DATA', '/data')


def load_key():
    if os.environ.get('HF_KEY') or (os.environ.get('HF_API_KEY') and os.environ.get('HF_API_SECRET')):
        return True
    env = os.path.join(DATA, '.env.local')
    if os.path.exists(env):
        try:
            from dotenv import load_dotenv
            load_dotenv(env, override=False)
        except ImportError:
            for ln in open(env):
                if ln.strip().startswith('HF_KEY=') and not os.environ.get('HF_KEY'):
                    os.environ['HF_KEY'] = ln.split('=', 1)[1].strip().strip('"').strip("'")
        if os.environ.get('HF_KEY'):
            return True
    try:
        v = (json.load(open(os.path.join(DATA, 'keys.json'))).get('higgsfield') or '').strip()
    except Exception:
        v = ''
    if v:
        os.environ['HF_KEY'] = v
        return True
    return False
