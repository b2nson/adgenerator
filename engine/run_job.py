"""Render one storyboard with the nl2 engine.  python run_job.py <job_dir>
job.json: {name, voice, hook:{text, box, clips:[[id, ss], ...]}, lines:[{text, clips:[[id, ss], ...], spares:[...]}],
           gifts: bool, music: key, cta: bool, tts_budget: int, ai_ids: [...]}"""
import os, sys, json, re, traceback, time

JD = sys.argv[1]
J = json.load(open(JD + '/job.json'))
os.environ['ADGEN_OUT'] = os.path.dirname(JD)          # nl2 writes <LQ>/<folder>/<name>.mp4 -> folder = job id
os.environ['TTS_BUDGET'] = str(int(J.get('tts_budget', 0)))
import nl2, el                                           # noqa: E402

REEL = J.get('format') == 'reel'          # Benson's stitched b-roll + VO reel (style kit preset "reel")
_sh = nl2.sh
def _logged_sh(cmd):                       # keep the final mux command in the log for debugging
    if '-filter_complex' in cmd and any('overlay' in str(x) for x in cmd):
        if REEL:                           # reel mix: quieter music under the voice, final mix at the preset loudness
            cmd = [str(x).replace('loudnorm=I=-24:TP=-6', f'loudnorm=I={-16 + REEL_MUSIC_DB}:TP=-6')
                         .replace('loudnorm=I=-14:TP=-1.5:LRA=9', f'loudnorm=I={REEL_LUFS}:TP=-2:LRA=9') for x in cmd]
        open(JD + '/final_cmd.json', 'w').write(json.dumps(cmd))
    return _sh(cmd)
nl2.sh = _logged_sh
nl2.MAX_SHOT = 999                     # Benson 10-29: no random cut-zoom-ins; every shot holds its framing
nl2.LIGHT_FLASH = False                # no white flash accents
import stylekit                                        # noqa: E402
if J.get('style_kit', True):
    stylekit.apply(nl2, 'reel' if REEL else None)   # Benson's video style guide (/data/style-kit/kit.json)
if not J.get('cta', True):
    nl2.CTA_TEXT = None
REEL_MUSIC_DB, REEL_LUFS, SPRAY_DB = -15, -24, -14
SFX_AT = []
if REEL:
    _k, _f = stylekit.load(preset='reel')
    _e = (_f or {}).get('editing') or {}
    REEL_MUSIC_DB = (_e.get('music') or {}).get('levelUnderVoiceDb', -15)
    REEL_LUFS = _e.get('loudnessLufs', -24)
    SPRAY_DB = (_e.get('soundEffects') or {}).get('sprayGainDb', -14)
    nl2.CTA_TEXT = None                # reel: no end card
    _seg = nl2.seg
    _shots = []
    def _rec_seg(name, i, pre, ss, du, zoom=0):
        if i == 0:
            _shots.clear()
        _shots.append((pre, du))
        if pre in SLOW:
            return _slow_seg(pre, ss, du, SLOW[pre])
        return _seg(name, i, pre, ss, du, zoom)
    nl2.seg = _rec_seg

    # Benson's own clips first: when the clips he put on a line are a little short for its voiceover, play them
    # slightly slower (down to 74% speed) instead of slipping in a clip he didn't choose
    SLOW = {}
    _libclip = nl2.libclip
    def _scaled_libclip(pre):
        p, L = _libclip(pre)
        return (p, L / SLOW[pre]) if pre in SLOW else (p, L)
    nl2.libclip = _scaled_libclip

    def _slow_seg(pre, ss, du, f):
        import subprocess
        p, L = _libclip(pre)
        o = f'{nl2.TMP}/seg4slow_{pre}_{ss:.2f}_{du:.3f}_{f:.3f}.mp4'
        if os.path.exists(o) and os.path.getsize(o) > 1000:
            return o
        W, H = nl2.W, nl2.H
        vf = (f'setpts=PTS/{f:.4f},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},'
              f'framerate=fps=30,tpad=stop_mode=clone:stop_duration=1,setsar=1,format=yuv420p')
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', str(ss), '-t', str(du * f + 0.1), '-i', p, '-an', '-vf', vf,
                        '-t', str(du), '-c:v', 'libx264', '-crf', '17', '-preset', 'fast', '-bf', '0', o], check=True)
        print(f'  {pre}: played at {round(f * 100)}% speed so your clips cover the line', flush=True)
        return o

    def _is_spray(pre):
        r = next((v for k, v in el.LIB.items() if k.startswith(pre)), {}) or {}
        return r.get('shot') in ('spray', 'light-scan') or r.get('category') == 'product-in-use'

    _wh = nl2.whoosh_track
    def _sfx_track(cuts, total, path):
        """no whoosh in the reel; a soft spray 'pshh' on every spray shot instead"""
        import numpy as np, wave
        sr = 44100; out = np.zeros(int(total * sr) + sr, dtype=np.float32); L = int(0.42 * sr)
        rng = np.random.default_rng(11); t, g = 0.0, 10 ** (SPRAY_DB / 20)
        SFX_AT.clear()
        for pre, du in _shots:
            if J.get('spray_sfx') and _is_spray(pre):   # off by default (Benson 10-30: "random spray sound")
                n = rng.standard_normal(L).astype(np.float32)
                hi = n - np.convolve(n, np.ones(12) / 12, 'same')                  # airy hiss, ~3 kHz and up
                x = np.linspace(0, 1, L); env = np.minimum(1, x / 0.06) * (1 - x) ** 1.8
                a = int((t + 0.12) * sr); out[a:a + L] += g * 1.6 * hi * env; SFX_AT.append(round(t + 0.12, 3))
            t += du
        out = np.clip(out[:int(total * sr)], -1, 1); pcm = (out * 32767).astype(np.int16)
        with wave.open(path, 'wb') as w:
            w.setnchannels(2); w.setsampwidth(2); w.setframerate(sr); w.writeframes(np.repeat(pcm[:, None], 2, axis=1).tobytes())
        return path
    nl2.whoosh_track = _sfx_track
    nl2.FX_WHOOSH_GAIN = 1.0

    _assign = nl2.assign
    def _reel_assign(clips, span):
        """reel pacing (ref ad 1030: a new shot every ~1.2-1.4s): use only as many clips as the line has room for,
        each at least ~1.22s, so nl2's under-1.2s absorber never merges them into one long shot. Unused clips get 0s
        (a zero shot is dropped by the absorber without touching its neighbours)."""
        n = max(1, min(len(clips), int(span / 0.95)))   # 11-08 Benson: "i just want the clips i put": use them all
        if n == len(clips):
            return _assign(clips, span)
        avail = [min(nl2.libclip(c[0])[1] - c[1] - 0.05, c[2] if len(c) > 2 else 99) for c in clips]
        for k in range(n, len(clips) + 1):          # prefer the planned order; widen if footage runs short
            keep = sorted(sorted(range(len(clips)), key=lambda i: (avail[i] < span / k, i))[:k])
            try:
                d = _assign([clips[i] for i in keep], span)
            except AssertionError:
                continue
            out = [0.0] * len(clips)
            for i, v in zip(keep, d): out[i] = v
            return out
        return _assign(clips, span)
    nl2.assign = _reel_assign
# 11-08 Benson: "i just want the clips i put ok". Every format: each line plays exactly the clips he put on it, in his order.
# Short footage -> first let each clip run to the end of its cut-free window, then slow them down as far as needed.
try:
    SLOW
except NameError:
    SLOW = {}
    _libclip = nl2.libclip
    def _scaled_libclip(pre):
        p, L = _libclip(pre)
        return (p, L / SLOW[pre]) if pre in SLOW else (p, L)
    nl2.libclip = _scaled_libclip
    def _slow_seg(pre, ss, du, f):
        import subprocess
        p, L = _libclip(pre)
        o = f'{nl2.TMP}/seg4slow_{pre}_{ss:.2f}_{du:.3f}_{f:.3f}.mp4'
        if os.path.exists(o) and os.path.getsize(o) > 1000:
            return o
        W, H = nl2.W, nl2.H
        vf = (f'setpts=PTS/{f:.4f},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},'
              f'framerate=fps=30,tpad=stop_mode=clone:stop_duration=1,setsar=1,format=yuv420p')
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', str(ss), '-t', str(du * f + 0.1), '-i', p, '-an', '-vf', vf,
                        '-t', str(du), '-c:v', 'libx264', '-crf', '17', '-preset', 'fast', '-bf', '0', o], check=True)
        print(f'  {pre}: played at {round(f * 100)}% speed so your clips cover the line', flush=True)
        return o
    _seg0 = nl2.seg
    def _seg_slow(name, i, pre, ss, du, zoom=0):
        return _slow_seg(pre, ss, du, SLOW[pre]) if pre in SLOW else _seg0(name, i, pre, ss, du, zoom)
    nl2.seg = _seg_slow

_assign_inner = nl2.assign
def _own_clips(clips, span):
    try:
        cuts = json.load(open(os.environ.get('ADGEN_DATA', '/data') + '/cuts.json'))
    except (OSError, ValueError):
        cuts = {}
    pres = [c[0][:6] for c in clips]
    cap = lambda c: c[2] if len(c) > 2 and c[2] else 99
    have = [min(_libclip(p)[1] - float(c[1] or 0) - 0.05, cap(c)) for p, c in zip(pres, clips)]
    if sum(have) < span:                       # grow each clip to its own cut-free window first
        grown = []
        for p, c in zip(pres, clips):
            ss, L = float(c[1] or 0), _libclip(p)[1]
            nxt = [] if p in WHOLE else [x for x in cuts.get(p, []) if x > ss + 0.05]
            win = round((min(nxt) - 0.12 if nxt else L - 0.05) - ss, 2)
            grown.append([c[0], c[1], max(cap(c) if cap(c) < 99 else 0, win)] + list(c[3:]))
        clips = grown
        have = [min(_libclip(p)[1] - float(c[1] or 0) - 0.05, cap(c)) for p, c in zip(pres, clips)]
    if sum(have) < span:                       # still short: slow his clips (never add or swap in other clips)
        f = max(0.25, sum(have) / span * 0.97)
        for p in pres:
            SLOW[p] = f
        clips = [[c[0], c[1], cap(c) / f] + list(c[3:]) for c in clips]
    out = _assign_inner(clips, span)
    # multi-shot AI clips: end on one of its own cuts (never a sliver of the next shot = flash) and retime to fit
    for k, (p, c) in enumerate(zip(pres, clips)):
        du = out[k]
        inner = [x - float(c[1] or 0) for x in cuts.get(p, []) if x > float(c[1] or 0) + 0.05] if p in WHOLE and p not in TAIL else []
        if not inner or du <= 0:
            continue
        f0 = SLOW.get(p, 1.0)
        full = _libclip(p)[1] - float(c[1] or 0) - 0.05
        bounds = sorted(set([round(x, 3) for x in inner if x < full] + [round(full, 3)]))
        ok = lambda b: all((y - x) / (b / du) >= 0.9 for x, y in zip([0] + [i for i in bounds if i < b], [i for i in bounds if i < b] + [b]))
        cand = [b for b in bounds if 0.6 <= b / du <= 1.35 and ok(b)]
        b = min(cand, key=lambda b: abs(b / du - 1)) if cand else max([x for x in bounds if x <= du * f0] or [bounds[0]])
        SLOW[p] = b / du
    return out
nl2.assign = _own_clips

# seamless animation chains (10-31): a clip marked 'tail' is cut so it ENDS on its own last frame, because the next clip was
# generated from that exact frame
TAIL = {c[0][:6] for ln in [J['hook']] + J['lines'] for c in ln['clips'] if len(c) > 3 and c[3] == 'tail'}
if TAIL:
    _seg_t = nl2.seg
    def _tail_seg(name, i, pre, ss, du, zoom=0):
        if pre in TAIL:
            ss = max(0.0, round(el.clip(pre)[1] - du - 0.04, 3))
        return _seg_t(name, i, pre, ss, du, zoom)
    nl2.seg = _tail_seg
for k in J.get('ai_ids', []):
    nl2.AI_CLIPS.add(k[:6]); nl2.NOZOOM.add(k[:6])

MUSIC = json.load(open(os.path.dirname(os.path.abspath(__file__)) + '/music.json'))
try:                                                   # custom Suno songs made in the app (Music > Make a custom song)
    MUSIC.update(json.load(open(os.environ.get('ADGEN_DATA', '/data') + '/songs.json')))
except (OSError, ValueError):
    pass
m = MUSIC.get(J.get('music') or 'hinoki', MUSIC['hinoki'])
folder = os.path.basename(JD)
nl2.MUSIC[folder] = (m['path'] if m['path'].startswith('/') else nl2.ROOT + '/' + m['path'], m.get('ss', 0))
if J.get('music') == 'none':                   # Hook B / C pieces: no music, the main ad's music keeps running under them in CapCut
    _sil = JD + '/silence.mp3'
    if not os.path.exists(_sil):
        import subprocess as _sp0
        _sp0.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'anullsrc=r=44100:cl=stereo', '-t', '180', '-b:a', '64k', _sil], check=True)
    nl2.MUSIC[folder] = (_sil, 0)


def render_pieces():
    """11-08 Benson: every ad has Hook A/B/C. Render Hook B + Bridge B and Hook C + Bridge C as finished pieces
    (voice + captions, same look, no music) so they drop into CapCut in place of Hook A + Bridge A."""
    import subprocess as _sp1
    pieces, errs, spent = {}, {}, nl2._SPENT[0]
    for k, a in enumerate(J.get('alts') or []):
        L = 'BCDEF'[k]
        status(state='rendering', step=f'Hook {L} piece')
        sd = f'{JD}/piece_{L}'
        os.makedirs(sd, exist_ok=True)
        br = a.get('bridge')                   # 11-09: optional, a piece can be the hook alone
        sj = dict(J, hook=a['hook'], lines=[br] if br else [], music='none', cta=False, gifts=False, name=f"{J['name']}-HOOK-{L}",
                  tts_budget=max(0, int(J.get('tts_budget', 0)) - int(spent)) + 3 * len(a['hook']['text'] + ' ' + (br['text'] if br else '')), piece=L)   # room for up to 3 takes of this piece
        sj.pop('alts', None)
        json.dump(sj, open(sd + '/job.json', 'w'))
        r = _sp1.run([sys.executable, os.path.abspath(__file__), sd], cwd=os.path.dirname(os.path.abspath(__file__)),
                     capture_output=True, text=True, timeout=2400)
        print(f'  --- Hook {L} piece ---\n' + '\n'.join('  ' + x for x in (r.stdout or '').strip().splitlines()[-12:]), flush=True)
        try:
            ps = json.load(open(sd + '/status.json'))
        except (OSError, ValueError):
            ps = {}
        if ps.get('state') == 'done':
            pieces[L] = f'piece_{L}/' + ps['video']; spent += ps.get('tts_spent', 0) or 0
        else:
            errs[L] = ps.get('error') or (r.stderr or '')[-300:]
    return pieces, errs, spent

GIFTS = 'Every order comes with three free gifts, and a thirty day money back guarantee.'


def status(**kw):
    p = JD + '/status.json'
    s = json.load(open(p)) if os.path.exists(p) else {}
    s.update(kw, updated=time.time())
    json.dump(s, open(p + '.tmp', 'w')); os.replace(p + '.tmp', p)


def clips(lst):
    # [id, ss, max_len]: max_len keeps a segment inside the clip's cut-free window
    return [(c[0][:6], float(c[1] or 0)) + ((float(c[2]),) if len(c) > 2 and c[2] else ()) for c in lst]


def items():
    h = J['hook']
    box = '' if REEL else (h.get('box') or '').strip()   # reel: no hook text box (the comment bubble is added in CapCut)
    hook = (('[]' + box, h['text']) if box else (h['text'], None)) + (clips(h['clips']),)
    static = '' if REEL else ((box or h['text']).strip() if J.get('static_caption') else '')   # 11-10 DCT10 style: hook text up the whole ad
    if static:
        hook = ('[]' + static, h['text'], clips(h['clips']))
        body = [('[]' + static, ln['text'], clips(ln['clips'])) for ln in J['lines']]
    else:
        body = [(ln['text'], None, clips(ln['clips'])) for ln in J['lines']]
    said = ' '.join([h['text']] + [ln['text'] for ln in J['lines']]).lower()
    if J.get('gifts', True) and not REEL and 'free gift' not in said:   # never a second, contradicting offer line
        g = clips(J.get('gifts_clips') or [['34c81b', 6.5], ['7977f0', 0], ['2de613', 0]])
        body.append(('[]' + static, GIFTS, g) if static else (GIFTS, None, g))
    return [('vo', J['voice'], [hook])] + ([('vo', J['voice'], body)] if body else [])


TALK = J.get('format') == 'talk'        # UGC / Podcast tab: the A-roll's own voice, b-roll laid over chosen lines


def talk_items():
    """every storyboard row = ('real', A-roll, a, b, text, None, visuals, word_starts). The A-roll keeps playing in sync under
    any b-roll: wherever the A-roll shows, it starts at the exact second of the voice at that point of the line."""
    T = J['talk']; A = T['aroll']
    out = []
    for ln in [J['hook']] + J['lines']:
        a, b, ws = T['lines'][ln['lid']]
        du = round((b - a) * 30) / 30
        vis0 = clips(ln['clips']) or [(A, a)]
        shares = nl2.assign([(v[0], a if v[0] == A else v[1]) + tuple(v[2:]) for v in vis0], du)
        vis, off = [], 0.0
        for v, sh_ in zip(vis0, shares):
            if v[0] == A:
                vis.append((A, round(a + off, 3)))
            else:
                vis.append(v)
            off += sh_
        out.append(('real', A, a, b, ln['text'], None, vis, ws))
    return out


def uncap(msg):
    """a line ran short: before touching spares, let that line's own clips run to the end of their cut-free window
    (the planner caps reel clips at 2.6s). Keeps the clips Benson chose. Returns True if any clip got longer."""
    try:
        cuts = json.load(open(os.environ.get('ADGEN_DATA', '/data') + '/cuts.json'))
    except (OSError, ValueError):
        cuts = {}
    for ln in [J['hook']] + J['lines']:
        ids = [c[0][:6] for c in ln['clips']]
        if not all(i in msg for i in ids):
            continue
        grew = False
        for c in ln['clips']:
            ss, L = float(c[1] or 0), el.clip(c[0][:6])[1]
            nxt = [x for x in cuts.get(c[0][:6], []) if x > ss + 0.05]
            win = round((min(nxt) - 0.12 if nxt else L) - ss, 2)
            if len(c) < 3:
                continue
            if win > float(c[2] or 0) + 0.05:
                c[2] = win; grew = True
        return grew
    return False


def short_line(msg):
    """Benson 11-08 ("why does it add random clips"): never pull in clips he did not pick. Name the short line instead."""
    m = re.search(r'for ([0-9.]+)s', msg)
    for n, ln in enumerate([J['hook']] + J['lines']):
        ids = [c[0][:6] for c in ln['clips']]
        if ids and all(i in msg for i in ids):
            have = sum(max(0.0, el.clip(c[0][:6])[1] - float(c[1] or 0)) for c in ln['clips'])
            need = float(m.group(1)) if m else 0
            return (f'{"The hook" if n == 0 else "Line " + str(n)} ("{ln["text"][:60]}...") needs {need:.1f}s of footage but its clips only '
                    f'have {have:.1f}s, even slowed down. Add a clip (or a longer one) to that line and render again; the voiceover is cached.')
    return msg


def add_spare(msg):
    """disabled: spares were random library clips Benson never picked"""
    return False
    """'not enough footage: [clips] for X s' -> give that line its next spare clip. Returns True if one was added."""
    for ln in [J['hook']] + J['lines']:
        ids = [c[0][:6] for c in ln['clips']]
        if all(i in msg for i in ids) and ln.get('spares'):
            ln['clips'].append(ln['spares'].pop(0)); return True
    return False


# keep the stems + edit plan for the CapCut export (nl2 deletes its intermediates after the mix)
import shutil as _shutil
_rm = os.remove
def _keep(p, *a, **k):
    if str(p).endswith(('_vo.wav', '_whoosh.wav')) and os.path.basename(str(p)).startswith(J['name']):
        _shutil.move(p, JD + '/stem' + str(p)[str(p).rfind('_'):]); return
    return _rm(p, *a, **k)
os.remove = _keep

# preflight (10-31): map hidden cuts for any clip that has not been scanned yet and keep every clip inside its cut-free
# window, so a library clip with a cut inside it can't produce a flash shot (the flash check only catches it after the render)
WHOLE = {k[:6] for k in J.get('ai_ids', [])} | {c[0][:6] for ln in [J['hook']] + J['lines'] for c in ln['clips'] if c[0][:1] == 'u'}


def _preflight():
    import subprocess as _sp
    cp = os.environ.get('ADGEN_DATA', '/data') + '/cuts.json'
    try: cuts = json.load(open(cp))
    except (OSError, ValueError): cuts = {}
    changed = False
    for ln in [J['hook']] + J['lines']:
        for lst in (ln['clips'], ln.get('spares') or []):
            for c in lst:
                pre = c[0][:6]
                if pre not in cuts:
                    try:
                        p = el.clip(pre)[0]
                        o = _sp.run(['ffmpeg', '-hide_banner', '-i', p, '-vf', "select='gt(scene,0.18)',showinfo", '-an', '-f', 'null', '-'],
                                    capture_output=True, text=True, timeout=180).stderr
                        cuts[pre] = [round(float(x.split(':')[1]), 3) for x in re.findall(r'pts_time:[0-9.]+', o)]; changed = True
                    except Exception as e:
                        print('  preflight scan failed', pre, e, flush=True); continue
                ss = float(c[1] or 0); L = el.clip(pre)[1]
                if pre in WHOLE:                       # AI / uploaded clip: its cuts are planned shots, keep the whole clip
                    if len(c) < 3: c.append(round(L - ss, 2))
                    elif not c[2] or float(c[2]) < L - ss: c[2] = round(L - ss, 2)
                    continue
                nxt = [x for x in cuts[pre] if x > ss - 0.02]   # a cut AT the start (first frame differs) counts too
                if nxt and nxt[0] - ss < 0.6:          # starts right before a cut: jump past it
                    ss = round(nxt[0] + 0.12, 2); c[1] = ss; nxt = [x for x in cuts[pre] if x > ss + 0.05]
                win = round((nxt[0] - 0.12 if nxt else L) - ss, 2)
                if len(c) < 3: c.append(win)
                elif not c[2] or float(c[2]) > win: c[2] = win
    if changed:
        try:
            allc = json.load(open(cp)) if os.path.exists(cp) else {}
            allc.update(cuts); json.dump(allc, open(cp + '.tmp', 'w')); os.replace(cp + '.tmp', cp)
        except Exception: pass


_preflight()
status(state='rendering', step='voiceover + edit')
for attempt in range(6):
    try:
        out, total = nl2.build(J['name'], folder, talk_items() if TALK else items(), bed_ss=0)
        res = json.load(open(f'{nl2.TMP}/{J["name"]}.json'))
        if TAIL:                                       # record the tail-aligned in-points for the CapCut export
            res['vsegs'] = [[v[0], max(0.0, round(el.clip(v[0][:6])[1] - float(v[2]) - 0.04, 3)) if v[0][:6] in TAIL else v[1]] + list(v[2:])
                            for v in res['vsegs']]
        res['bed'], res['bed_ss'] = nl2.MUSIC.get(folder, (None, 0))
        res['music_key'] = J.get('music')
        res['format'] = J.get('format') or 'cna'
        res['sfx'] = SFX_AT
        json.dump(res, open(JD + '/plan.json', 'w'))
        pieces, perr, spent = render_pieces() if J.get('alts') else ({}, {}, nl2._SPENT[0])
        status(state='done', video=os.path.basename(out), seconds=round(total, 2), tts_spent=spent,
               shots=len(res['vsegs']), pieces=pieces, piece_errors=perr)
        json.dump(J, open(JD + '/job.json', 'w'))
        print('DONE', out, round(total, 2), flush=True)
        sys.exit(0)
    except AssertionError as e:
        if 'not enough footage' in str(e) and uncap(str(e)):
            print('  line ran short, letting its own clips play longer (voiceover is cached)', flush=True)
            continue
        if 'not enough footage' in str(e) and add_spare(str(e)):
            print('  line ran short of footage, added a spare clip and retrying (voiceover is cached)', flush=True)
            continue
        status(state='failed', error=short_line(str(e)) if 'not enough footage' in str(e) else str(e)); traceback.print_exc(); sys.exit(1)
    except Exception as e:
        msg = str(e)
        if msg.startswith('FLASH CHECK FAILED'):
            try:
                res = json.load(open(f'{nl2.TMP}/{J["name"]}.json'))
                t, where = 0.0, []
                bad = [float(x) for x in re.findall(r'\(([0-9.]+), [0-9.]+\)', msg)]
                for c, ss, du, *_ in res['vsegs']:
                    if any(t - 1.0 <= b < t + du + 1.0 for b in bad): where.append(c)   # neighbours too: the timeline can be off by a clip
                    t += du
                # 11-09: heal it with his own clips. The sliver is a hidden cut the cut list missed: record it on that clip,
                # end the clip just before it, and render again (the rest of his clips stretch or slow to cover the line).
                cpath = os.environ.get('ADGEN_DATA', '/data') + '/cuts.json'
                try:
                    cuts = json.load(open(cpath))
                except (OSError, ValueError):
                    cuts = {}
                healed = 0
                import subprocess as _spc
                for pre in sorted(set(where)):           # look at the clip itself: which real cuts did the stored list miss?
                    try:
                        r = _spc.run(['ffmpeg', '-hide_banner', '-i', el.clip(pre)[0], '-vf', "select='gt(scene,0.14)',showinfo",
                                      '-an', '-f', 'null', '-'], capture_output=True, text=True, timeout=180)
                        found = [round(float(x.split(':')[1]), 3) for x in re.findall(r'pts_time:[0-9.]+', r.stderr)]
                    except Exception:
                        found = []
                    lst = cuts.setdefault(pre, [])
                    for x in found:
                        if all(abs(x - y) > 0.05 for y in lst):
                            lst.append(x); healed += 1
                            print(f'  flash check: {pre} has a hidden cut at {x:.2f}s, keeping your clip before it and rendering again', flush=True)
                    lst.sort()
                if healed:
                    json.dump(cuts, open(cpath, 'w'))
                    WHOLE.difference_update(where)         # treat it like a library clip now: stay inside its cut-free window
                    for ln in [J['hook']] + J['lines']:
                        for cl in ln['clips']:
                            if cl[0][:6] in where and len(cl) > 2:
                                nxt = [x for x in cuts.get(cl[0][:6], []) if x > float(cl[1] or 0) + 0.05]
                                if nxt:
                                    cl[2] = round(max(0.3, min(nxt) - 0.12 - float(cl[1] or 0)), 2)
                    SLOW.clear()
                if healed and attempt < 5:
                    continue
                msg += f' (clips: {", ".join(sorted(set(where)))}; swap them and render again, the voiceover is cached)'
            except Exception:
                pass
        status(state='failed', error=msg); traceback.print_exc(); sys.exit(1)
status(state='failed', error='ran out of spare clips for a line; add a clip to the short line and render again')
sys.exit(1)
