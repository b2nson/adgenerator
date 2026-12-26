"""Push a finished Song tab v2 ad to CapCut desktop (same Mac helper and queue as the Voiceover tab).
python pixsong_capcut.py <song_id>  ->  /data/capcut_out/<id>.zip
Tracks: video_main = every beat's clip trimmed to its sung slot (exactly what the render showed), audio = the song,
captions = one editable text per sung lyric line in Benson's CapCut style (only when captions were on)."""
import os, sys, json, re, subprocess, shutil, time, uuid, math, zipfile, socket, secrets
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
DATA = os.environ.get('ADGEN_DATA', '/data')
SID = os.path.basename(sys.argv[1])
SD = f'{DATA}/songads/{SID}'
D = json.load(open(SD + '/song.json')); P = json.load(open(SD + '/render_plan.json'))
KEYS = json.load(open(DATA + '/keys.json')) if os.path.exists(DATA + '/keys.json') else {}
USER = re.sub(r'[^A-Za-z0-9._-]', '', KEYS.get('capcut_user') or 'bensonnguyen')
HOME = f'/Users/{USER}'
DRAFTS = f'{HOME}/Movies/CapCut/User Data/Projects/com.lveditor.draft'
NAME = 'Celani Song - ' + (re.sub(r'[^A-Za-z0-9 ._-]', '', D.get('title') or SID)[:50].strip() or SID)
CAPKIT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'capkit')
WORK = f'{SD}/capcut'; shutil.rmtree(WORK, ignore_errors=True); os.makedirs(WORK)
W, H, FPS = 1080, 1920, 30


def sh(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode: raise RuntimeError(' '.join(map(str, cmd[:5])) + ' ' + r.stderr[-400:])


def dur(p):
    return float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', p],
                                capture_output=True, text=True).stdout or 0)


# ---------- the kit's backend needs flask/json5/psutil/imageio ----------
try:
    import flask, json5, psutil, imageio  # noqa: F401
except ImportError:
    sh([sys.executable, '-m', 'pip', 'install', '-q', 'flask==3.0.3', 'json5', 'psutil', 'imageio', 'requests'])
import requests  # noqa: E402

s = socket.socket(); s.bind(('127.0.0.1', 0)); PORT = s.getsockname()[1]; s.close()
TOK = secrets.token_urlsafe(24)
os.makedirs(DRAFTS, exist_ok=True)
shutil.rmtree(f'{DRAFTS}/{NAME}', ignore_errors=True)   # leftovers from an earlier failed export (server-side scratch only)
env = dict(os.environ, HOME=HOME, CAPCUT_MCP_TOKEN=TOK, CAPCUT_PORT=str(PORT), PYTHONPATH=CAPKIT)
srv = subprocess.Popen([sys.executable, 'capcut_server.py'], cwd=CAPKIT, env=env, stdout=open(WORK + '/kit.log', 'w'), stderr=subprocess.STDOUT)
API = f'http://127.0.0.1:{PORT}'; HD = {'Content-Type': 'application/json', 'X-CapCut-Kit-Token': TOK}
for _ in range(60):
    try:
        if requests.get(API + '/health', timeout=1).ok: break
    except Exception: time.sleep(0.5)


def call(ep, **d):
    r = requests.post(f'{API}/{ep}', headers=HD, data=json.dumps(d), timeout=600).json()
    if not r.get('success'): raise RuntimeError(f'{ep}: {r.get("error")}')
    return r['output']


def conform(src, i):
    """Seedance clips are already 9:16 H.264: linked as they are; anything else is conformed once to 1080x1920 30 fps"""
    pr = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height,codec_name',
                                    '-of', 'json', src], capture_output=True, text=True).stdout or '{}').get('streams', [{}])[0]
    out = f'{WORK}/beat {i + 1:02d}.mp4'
    w, h = pr.get('width', 0), pr.get('height', 1)
    if pr.get('codec_name') == 'h264' and abs(w / h - 9 / 16) < 0.01 and src.lower().endswith('.mp4'):
        try: os.link(src, out)
        except OSError: shutil.copy(src, out)
    else:
        sh(['ffmpeg', '-v', 'error', '-y', '-i', src, '-vf', f'scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={FPS},setsar=1,format=yuv420p',
            '-c:v', 'libx264', '-crf', '17', '-preset', 'fast', '-an', out])
    return out


try:
    out = call('create_draft', width=W, height=H, fps=FPS); did = out['draft_id'] if isinstance(out, dict) else out
    t_fr = 0
    for i, p in enumerate(P['plan']):
        fr = int(round(p['du'] * FPS))
        if p.get('src'):
            src = conform(p['src'], i)
            L = dur(src); a0 = float(p.get('ss') or 0)
            a1 = min(a0 + fr / FPS, L - 0.01)
            if a1 - a0 >= 2 / FPS:
                call('add_video', draft_id=did, video_url=src, start=round(a0, 6), end=math.floor(a1 * 1e6 - 2) / 1e6,
                     target_start=math.ceil(t_fr / FPS * 1e6 + 1) / 1e6, track_name='video_main', volume=0.0, width=W, height=H)
        t_fr += fr                                     # the next beat always starts on its sung slot
    total = t_fr / FPS
    mus = f'{WORK}/song.wav'
    T0 = float(P.get('start') or 0)
    sh(['ffmpeg', '-v', 'error', '-y', '-ss', f'{T0:.3f}', '-i', P['song'], '-t', f'{total:.3f}', '-af', f'afade=t=out:st={max(0, total - 1.5):.3f}:d=1.5,loudnorm=I=-14:TP=-1.5',
        '-ar', '48000', '-ac', '2', mus])
    call('add_audio', draft_id=did, audio_url=mus, start=0, end=dur(mus), target_start=0, volume=1.0, track_name='song')
    # Benson's CapCut text style (10-31): Poppins Bold 15, black on a white rounded box
    CC_TEXT = dict(font='Poppins_Bold', font_size=15, bold=True, font_color='#000000', letter_spacing=0, line_spacing=5,
                   background_color='#FFFFFF', background_alpha=1.0, background_style=2, background_round_radius=0.4,
                   background_height=0.0)
    if P.get('captions'):
        for l in D['lines']:
            if not l['text'].strip() or l.get('s') is None:
                continue
            a, b = float(l['s']) - T0, min(float(l['e']) - T0 + 0.25, total)
            if a < 0: continue
            if b - a < 0.2: continue
            call('add_text', draft_id=did, text=l['text'].strip(), start=round(a, 3), end=round(b, 3), transform_y=-0.12,
                 track_name='captions', **CC_TEXT)
    call('save_draft', draft_id=did, project_name=NAME, overwrite=True)
finally:
    srv.terminate()

# ---------- list the media in CapCut's Media panel ----------
PROJ = f'{DRAFTS}/{NAME}'
ren = {}                                                                     # assets/video/video_<hash> -> readable name
try:
    di = json.load(open(f'{PROJ}/draft_info.json'))
    for m in di['materials'].get('videos', []):
        old, srcp = m.get('path') or '', m.get('remote_url') or ''
        if old.startswith(PROJ) and srcp.startswith(WORK) and old not in ren:
            new = os.path.join(os.path.dirname(old), os.path.basename(srcp))
            if not os.path.exists(new) and os.path.exists(old): os.rename(old, new); ren[old] = new
except Exception as e:
    print('rename skipped', e, file=sys.stderr)
for f in ('draft_info.json', 'template-2.tmp', 'draft_info.json.bak', 'draft_meta_info.json'):
    fp = f'{PROJ}/{f}'
    if ren and os.path.exists(fp):
        txt = open(fp).read()
        for o, n in ren.items(): txt = txt.replace(json.dumps(o)[1:-1], json.dumps(n)[1:-1])
        open(fp, 'w').write(txt)
for f in ('draft_info.json', 'template-2.tmp', 'draft_info.json.bak'):     # drop server-side source paths
    fp = f'{PROJ}/{f}'
    try: d = json.load(open(fp))
    except Exception: continue
    for k in ('audios', 'videos'):
        for m in d.get('materials', {}).get(k, []):
            if (m.get('remote_url') or '').startswith('/'): m['remote_url'] = ''
    json.dump(d, open(fp, 'w'), ensure_ascii=False)

subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'capcut_bin.py'), PROJ, PROJ], check=True)
os.makedirs(DATA + '/capcut_out', exist_ok=True)
qid = uuid.uuid4().hex[:12]
zp = f'{DATA}/capcut_out/{qid}.zip'
with zipfile.ZipFile(zp, 'w', zipfile.ZIP_STORED, strict_timestamps=False) as z:   # library clips can carry 1970 mtimes
    for root, _, files in os.walk(PROJ):
        for fn in files:
            full = os.path.join(root, fn); z.write(full, os.path.relpath(full, DRAFTS))
shutil.rmtree(PROJ, ignore_errors=True); shutil.rmtree(WORK, ignore_errors=True)
qp = DATA + '/capcut_queue.json'
q = json.load(open(qp)) if os.path.exists(qp) else []
q.append(dict(id=qid, name=NAME, job='song:' + SID, created=time.time(), done=False))
json.dump(q, open(qp, 'w'))
json.dump(dict(id=qid, name=NAME, zip=os.path.basename(zp), t=time.time()), open(SD + '/capcut.json', 'w'))
print(json.dumps(dict(ok=True, id=qid, name=NAME)))
