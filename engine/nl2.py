import re
"""Next Launch v2: VO-driven MOF explainers + BOF promos from real library footage.
python3 nl2.py [names...]
Timeline items:
  ('real', clip, ss, ee, caption)          real creator clip with its own audio, caption = her exact words
  ('vo', voice, [(caption, tts_text_or_None, [(clip, ss), ...]), ...])   one ElevenLabs request per block
Captions are whole sentences, on screen for the whole time the sentence is spoken, changing only on cuts.
"""
import sys, os, json, subprocess, base64, hashlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from el import post_json, clip as libclip
from PIL import Image, ImageDraw, ImageFont
ROOT = os.environ.get('ADGEN_LIB', '/data/lib'); S = ROOT + '/Studio'
LQ = os.environ.get('ADGEN_OUT', '/data/jobs')
BED = ROOT + '/Brands/Celani/Creative/Blind Sniff Test 2026-10-13/audio/bed.mp3'
MU = ROOT + '/Brands/Celani/Creative/Music Beds/'   # trending tracks found in Brandsearch ads (Shazam-identified), 2026-10-23
MUSIC = {'19 VID - MOF Two Mistakes Erin': (MU + 'hinoki.m4a', 27),          # Gia Margaret - Hinoki Wood (feetyfirst)
         '20 VID - MOF Helps Isnt Good Enough': (MU + 'thislove.m4a', 46),   # Eptu - This Love (katkouture, pet store)
         '21 VID - MOF The Light Finds It': (MU + 'nokia.m4a', 0),           # Drake - NOKIA instrumental (invirox, pet)
         '22 VID - BOF Promos': (MU + 'yamore.m4a', 24),                     # MoBlack - Yamore (David Mackay Remix) (colorescience)
         '23 VID - MOF Cat Pee Two Mistakes': (MU + 'hinoki.m4a', 27),
         '25 VID - MOF Static Reits': (MU + 'yamore.m4a', 60),
         '26 VID - MOF CNA Room Smell': (MU + 'hinoki.m4a', 27)}
SAFE = bool(os.environ.get('SAFE'))
TMP = os.environ.get('ADGEN_TMP', '/data/tmp'); os.makedirs(TMP, exist_ok=True)
VOC = os.environ.get('ADGEN_VOC', '/data/vo_cache'); os.makedirs(VOC, exist_ok=True)
W, H, OW, OH = 1080, 1920, 1080, 1920
DEDUP = set()   # mpdecimate tested 10-23: unsafe on tripod shots (drops still frames), not used
AI_CLIPS = {'e59d17', 'db2d66', '13fc40', '3af15f', '79504b', '102cb8', 'fe1c01', 'aec149', '6396d5', 'a17418', '5cfce3', '6d5559', 'abf093', '9875cf',
            '47941b', '78cda8', 'c3e951', '7646a4', '793ec2', '9d769c', 'a66d5f', '297ca2', 'eeaa8b', '9e1bfc', '7ad60a', '75466f', '1a8b7f', '2fbccf', '966622', '81c985', '934a52', 'a2d16a', 'b524ff', 'b3477b', '9afcdd', 'ae19a4'}
ERIN = 'BhoHMI4tnDVLZK6G6dDY'; NARR = 'X03mvPuTfprif8QBAVeJ'
SETTINGS = {ERIN: dict(stability=0.5, similarity_boost=0.85, style=0.15, use_speaker_boost=True),
            NARR: dict(stability=0.45, similarity_boost=0.8, style=0.2, use_speaker_boost=True)}
DEFAULT_SET = dict(stability=0.5, similarity_boost=0.8, style=0.15, use_speaker_boost=True)   # library voices and instant clones

def sh(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode: raise RuntimeError(r.stderr[-2500:])
def dur(p): return float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', p], capture_output=True, text=True).stdout)
def adur(p):
    """11-09: real decoded audio length. ffprobe over-reports each MP3 by ~0.03s (encoder delay), and summing those made
    captions drift late by ~0.4s over a 70s ad (Benson: CapCut captions don't line up with the voice)."""
    n = len(subprocess.run(['ffmpeg', '-v', 'error', '-i', p, '-ac', '1', '-ar', '44100', '-f', 's16le', '-'], capture_output=True).stdout)
    return n / 2 / 44100 if n else dur(p)

PRON = [('Celani', 'Selani')]   # Febreze keeps its real spelling: the voice already says it like Febreze's own TV ads
# phoneme targets checked on every render (wav2vec2 espeak phonemes)
PCHECK = {'Selani': r's (ə |ʌ |ɐ |ɪ |ʉ )?l (ɑː|aː|a) n', 'Febreze': r'f (ɚ|ə|ɐ|ʌ|ɜː|ɪ) b ɹ iː? z(?! iː?( |$))'}   # refs: B-B take Benson approved = s l aː n i; Febreze TV ads = f ɚ b ɹ iː z
PLOOSE = PCHECK   # no fallback: retry until it matches
def pron(t):
    for a, b in PRON: t = t.replace(a, b)
    return t

_PH = {}
def phonemes(wav):
    if not _PH:
        import torch, soundfile
        from transformers import Wav2Vec2FeatureExtractor, Wav2Vec2ForCTC
        from huggingface_hub import hf_hub_download
        M = 'facebook/wav2vec2-lv-60-espeak-cv-ft'
        _PH.update(fe=Wav2Vec2FeatureExtractor.from_pretrained(M), m=Wav2Vec2ForCTC.from_pretrained(M).eval(), torch=torch, sf=soundfile,
                   V={v: k for k, v in json.load(open(hf_hub_download(M, 'vocab.json'))).items()})
    a, sr = _PH['sf'].read(wav); a = a if a.ndim == 1 else a.mean(1)
    with _PH['torch'].no_grad():
        ids = _PH['m'](_PH['fe'](a, sampling_rate=16000, return_tensors='pt').input_values).logits.argmax(-1)[0].tolist()
    out, prev = [], None
    for i in ids:
        if i != prev and _PH['V'].get(i) not in ('<pad>', '<s>', '</s>', '<unk>'): out.append(_PH['V'][i])
        prev = i
    return ' '.join(out)

def pron_check(mp3, text, al, pats=None, skip=None):
    """every aliased word must match its phoneme target; returns list of failures"""
    import re as _re
    st, en, bad = al['character_start_times_seconds'], al['character_end_times_seconds'], []
    for word, pat in (pats or PCHECK).items():
        if word == skip: continue
        for m in _re.finditer(_re.escape(word), text):
            i, j = m.start(), m.end() - 1
            w = f'{TMP}/pc.wav'
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', str(max(0, st[i] - 0.04)), '-t', str(en[j] - st[i] + 0.12), '-i', mp3, '-ac', '1', '-ar', '16000', w])
            ph = phonemes(w)
            if not _re.search(pat, ph): bad.append(f'{word}=[{ph}]')
    return bad

CEL_ALTS = ['Selani', 'Salani', 'Suhlahni']   # rotated per take; all tested closest to the approved B-B take
MAX_TAKES = int(os.environ.get('MAX_TAKES', 3)); TTS_BUDGET = int(os.environ.get('TTS_BUDGET', 3000)); _SPENT = [0]
# ---- TTS (rebuilt 10-25 for credit savings, Benson: "save on credits ... even while using elevenlabs v4") ----
# 1) every SENTENCE is its own cached take, so a hook variant, a cut-down or a one-line edit only pays for the
#    sentences that are actually new; a shared body is voiced once and reused across every video that uses it.
# 2) a mispronounced "Celani" retakes only that sentence (~60-100 chars) instead of the whole block (~650).
# 3) previous_text/next_text are sent so each sentence keeps the flow of the paragraph.
# 4) DRAFT=1 voices with eleven_v4_turbo at half the credits; finals use eleven_v4. Cache is keyed by model.
# 5) every billed request is written to tts_ledger.csv; the run prints credits left before it starts.
# Old block takes (eleven_multilingual_v2, made before 10-25) are still reused as-is and never re-voiced.
TTS_MODEL = os.environ.get('TTS_MODEL') or ('eleven_v4_turbo' if os.environ.get('DRAFT') else 'eleven_v4')
LEDGER = os.environ.get('ADGEN_TTS_LEDGER', '/data/tts_ledger.csv')
_CREDITS_SHOWN = [False]

def _credits():
    if _CREDITS_SHOWN[0]: return
    _CREDITS_SHOWN[0] = True
    try:
        from el import get
        x = get('/v1/user/subscription')
        print(f"  elevenlabs: {x['character_limit'] - x['character_count']:,} of {x['character_limit']:,} credits left, model {TTS_MODEL}", flush=True)
    except Exception as e: print('  elevenlabs credit check failed:', e, flush=True)

def _charge(voice, text, why):
    _credits()
    cost = len(text) * (0.5 if 'turbo' in TTS_MODEL or 'flash' in TTS_MODEL else 1.0)
    if _SPENT[0] + cost > TTS_BUDGET:
        raise RuntimeError(f'TTS budget stop: this run already spent {_SPENT[0]:.0f} credits, next request is {cost:.0f}, budget {TTS_BUDGET}. Raise TTS_BUDGET only with Benson OK.')
    _SPENT[0] += cost
    import datetime
    with open(LEDGER, 'a') as f:
        f.write(f'{datetime.datetime.now().isoformat(timespec="seconds")},{TTS_MODEL},{voice},{cost:.0f},{why},"{text[:70].replace(chr(34), "")}"\n')
    print(f'  tts {why}: {cost:.0f} credits (run total {_SPENT[0]:.0f}/{TTS_BUDGET})', flush=True)

def tts_sentence(voice, base, prev, nxt):
    key = hashlib.md5(f'{voice}|{TTS_MODEL}|{base}'.encode()).hexdigest()[:16]
    mp3, js, sj = f'{VOC}/s_{key}.mp3', f'{VOC}/s_{key}.json', f'{VOC}/s_{key}.sent.json'
    if not os.path.exists(js):
        for attempt in range(MAX_TAKES):
            alt = CEL_ALTS[attempt % len(CEL_ALTS)]; text = base.replace('Selani', alt)
            _charge(voice, text, 'new' if attempt == 0 else f'retake{attempt}')
            body = dict(text=text, model_id=TTS_MODEL, voice_settings=SETTINGS.get(voice, DEFAULT_SET))
            if prev: body['previous_text'] = prev
            if nxt: body['next_text'] = nxt
            r = post_json(f'/v1/text-to-speech/{voice}/with-timestamps?output_format=mp3_44100_128', body)
            open(mp3, 'wb').write(base64.b64decode(r['audio_base64']))
            bad = pron_check(mp3, text, r['alignment'], {**PCHECK, alt: PCHECK['Selani']} if alt != 'Selani' else None, skip='Selani' if alt != 'Selani' else None)
            if not bad: break
            print(f'    retake needed: {bad}', flush=True)
        else:
            raise RuntimeError(f'pronunciation never matched: {bad}')
        json.dump(r['alignment'], open(js, 'w')); json.dump(text, open(sj, 'w'))
    return mp3, json.load(open(js)), json.load(open(sj))

def tts(voice, sentences):
    base = [pron(x) for x in sentences]          # 'Selani' version (cache key)
    key = hashlib.md5((voice + '|' + ' '.join(base)).encode()).hexdigest()[:16]
    mp3, js, sj = f'{VOC}/{key}.mp3', f'{VOC}/{key}.json', f'{VOC}/{key}.sent.json'
    if not os.path.exists(js):                   # no legacy block take: build from per-sentence takes
        bkey = hashlib.md5((voice + '|' + TTS_MODEL + '|v2|' + ' '.join(base)).encode()).hexdigest()[:16]   # v2: decoded-length offsets
        mp3, js, sj = f'{VOC}/b_{bkey}.mp3', f'{VOC}/b_{bkey}.json', f'{VOC}/b_{bkey}.sent.json'
        if not os.path.exists(js):
            parts = [tts_sentence(voice, x, ' '.join(base[max(0, i - 2):i]), base[i + 1] if i + 1 < len(base) else '')
                     for i, x in enumerate(base)]
            chars, st, en, said, off = [], [], [], [], 0.0
            for k, (p, al, txt) in enumerate(parts):
                if k: chars.append(' '); st.append(off); en.append(off)
                chars += al['characters']; st += [t + off for t in al['character_start_times_seconds']]
                en += [t + off for t in al['character_end_times_seconds']]; said.append(txt); off += adur(p)
            fc = ''.join(f'[{k}:a]aresample=44100,aformat=channel_layouts=mono[p{k}];' for k in range(len(parts)))
            fc += ''.join(f'[p{k}]' for k in range(len(parts))) + f'concat=n={len(parts)}:v=0:a=1[o]'
            ins = sum((['-i', p] for p, _, _ in parts), [])
            sh(['ffmpeg', '-v', 'error', '-y'] + ins + ['-filter_complex', fc, '-map', '[o]', '-b:a', '128k', mp3])
            json.dump(dict(characters=chars, character_start_times_seconds=st, character_end_times_seconds=en), open(js, 'w'))
            json.dump(said, open(sj, 'w'))
    sents = json.load(open(sj)) if os.path.exists(sj) else base
    al = json.load(open(js)); st, en = al['character_start_times_seconds'], al['character_end_times_seconds']
    spans, pos = [], 0
    for s in sents:
        a, b = pos, pos + len(s) - 1
        spans.append((st[a], en[b])); pos += len(s) + 1
    tts.last = (al, sents)
    return mp3, spans, adur(mp3)

def font(sz):
    f = ImageFont.truetype(S + '/fonts/TikTokSans-VF.ttf', sz)
    try:
        f.set_variation_by_axes([700 if a.get('name') in (b'Weight', 'Weight') else a['default'] for a in f.get_variation_axes()])
    except Exception: pass
    return f

def wrap(d, text, f, maxw):
    """balanced wrap: fewest lines that fit, then the split with the most even line widths (no orphan words)"""
    words = text.split(' ')
    def greedy(limit):
        lines, cur = [], ''
        for w in words:
            t = (cur + ' ' + w).strip()
            if d.textlength(t, font=f) <= limit or not cur: cur = t
            else: lines.append(cur); cur = w
        return lines + [cur]
    best = greedy(maxw); n = len(best)
    lo, hi = maxw * 0.4, maxw
    for _ in range(18):                      # shrink the limit while the line count stays the same
        mid = (lo + hi) / 2; g = greedy(mid)
        if len(g) == n and max(d.textlength(l, font=f) for l in g) <= maxw: best, hi = g, mid
        else: lo = mid
    return best

FX, FX_PUSH, FX_PUNCH, FX_PUNCH_F = False, 0.04, 0.07, 7   # slow 4% push per shot; 7% punch-in that settles over 7 frames at each cut
CAP_Y, CAP_MAXB = 0.62, 0.80   # 4:5 crop spans 0.148..0.852 of the height; keep clear of the bottom UI too
CTA_TEXT, CTA_SECS = 'Tap below: 3 FREE gifts with every order', 3.2
JUMP_Z, MAX_SHOT = 1.14, 2.6
NOZOOM = set()   # clip keys that must never get a mid-shot jump-zoom split (AI / swapped footage)     # winners cut about every 2s; long shots get a jump-zoom every ~2s
WEAK = {'the', 'a', 'an', 'and', 'or', 'of', 'to', 'in', 'on', 'with', 'for', 'at', 'so', 'is', 'your', 'my', 'his', 'her', 'that', 'this', 'into', 'but', 'than', 'every', 'one', 'two', 'three'}
def chunk_words(words, maxw=4, maxc=24):
    """3-5 word phrase captions: break at punctuation, never end a phrase on a filler word"""
    out, cur = [], []
    for w in words:
        if cur and (len(cur) >= maxw or len(' '.join(cur + [w])) > maxc):
            carry = []
            while len(cur) > 1 and cur[-1].lower().strip('.,?!:;') in WEAK and cur[-1][-1] not in '.,?!:;':
                carry.insert(0, cur.pop())
            out.append(cur); cur = carry
        cur.append(w)
        if w[-1] in '.,?!:;':
            if len(cur) == 1 and out and len(' '.join(out[-1] + cur)) <= maxc + 6: out[-1] += cur
            else: out.append(cur)
            cur = []
    if cur:
        if out and len(cur) == 1 and len(' '.join(out[-1] + cur)) <= maxc + 6: out[-1] += cur
        else: out.append(cur)
    return [' '.join(c) for c in out]

def caption_png(text, top, path):
    """TikTok-native captions.
    '[]text' = TikTok 'background' style: black text on white rounded boxes, one box per line, boxes touching.
    plain    = TikTok 'classic': white text with a black outline.
    Vertical spacing comes from the font's real cap-height and descender, so g/p/y never clip."""
    img = Image.new('RGBA', (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
    cta = text.startswith('[c]'); text = text[3:] if cta else text
    small = text.startswith('[s]'); text = text[3:] if small else text
    boxed = cta or small or text.startswith('[]'); text = text[2:] if (boxed and not small and not cta) else text
    sizes = (54, 52, 50) if small else ((68, 64, 60, 56, 52) if boxed else (58, 54, 50, 46, 44))
    for size in sizes:
        f = font(size); lines = wrap(d, text, f, W * (0.70 if small else (0.78 if boxed else 0.84)))
        if len(lines) <= 3: break
    cap_top = d.textbbox((0, 0), 'H', font=f, anchor='ls')[1]          # negative: cap height above baseline
    desc = d.textbbox((0, 0), 'gjpqy', font=f, anchor='ls')[3]         # descender below baseline
    glyph_h = desc - cap_top
    if boxed:
        # TikTok "background" text: each line gets its own white pill that hugs the line width, the lines touch,
        # and where widths change the joins are filled with smooth concave curves so it reads as ONE shape.
        # Built as hard rectangles -> gaussian blur -> threshold (rounds outer corners, fills inner corners).
        import numpy as np
        from PIL import ImageFilter
        lh = round(size * 1.30); pad_x = round(size * 0.36); r = max(6, round(size * 0.20))
        y0 = int(H * (CAP_Y - 0.16 if cta else CAP_Y))                  # lower-middle, inside the 4:5 safe area (CTA sits just above)
        if y0 + lh * len(lines) > H * CAP_MAXB: y0 = int(H * CAP_MAXB - lh * len(lines))
        m = Image.new('L', (W, H), 0); md = ImageDraw.Draw(m)
        for i, ln in enumerate(lines):
            tw = d.textlength(ln, font=f); x = (W - tw) / 2
            md.rectangle([round(x - pad_x), y0 + i * lh, round(x + tw + pad_x), y0 + (i + 1) * lh], fill=255)
        a = np.asarray(m.filter(ImageFilter.GaussianBlur(r)), dtype=np.float32) / 255.0
        a = np.clip((a - 0.5) * 6 + 0.5, 0, 1)                            # threshold at the original edge with a ~1px soft ramp
        white = Image.new('RGBA', (W, H), (255, 255, 255, 255)); white.putalpha(Image.fromarray((a * 255).astype('uint8')))
        img.alpha_composite(white)
        for i, ln in enumerate(lines):                                  # optical centering: cap-height block centered, nudged down a hair
            base = y0 + i * lh + lh / 2 - cap_top / 2 + round(size * 0.02)
            d.text((W / 2, base), ln, font=f, fill='black', anchor='ms')
    else:
        st = max(2, round(size / 17)); step = round(glyph_h * 1.22)
        y0 = int(H * CAP_Y)
        if y0 + step * len(lines) > H * CAP_MAXB: y0 = int(H * CAP_MAXB - step * len(lines))
        for i, ln in enumerate(lines):
            d.text((W / 2, y0 + i * step - cap_top), ln, font=f, fill='white', stroke_width=st, stroke_fill='black', anchor='ms')
    img.save(path); return path

def seg(name, i, pre, ss, du, zoom=0):
    p, L = libclip(pre)
    assert ss + du <= L + 0.03, f'{name} seg{i} {pre}: needs {ss}+{du:.2f} of {L:.2f}s'
    o = f'{TMP}/seg4_{pre}_{ss:.2f}_{du:.3f}{"_z" if zoom else ""}.mp4'
    if os.path.exists(o) and os.path.getsize(o) > 1000: return o
    if pre in AI_CLIPS:   # phone look for AI shots: slight handheld drift, softer, grain
        vf = (f"scale={int(W*1.08)}:{int(H*1.08)}:force_original_aspect_ratio=increase,"
              f"crop={W}:{H}:x='(in_w-{W})/2+10*sin(t*1.3)':y='(in_h-{H})/2+8*sin(t*0.9+1)',"
              "eq=contrast=0.94:saturation=0.9,gblur=sigma=0.6,noise=alls=7:allf=t")
    else:
        vf = f'scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}'
    if pre in DEDUP: vf = 'mpdecimate,setpts=N/(30*TB),' + vf
    src_fps = float(subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=avg_frame_rate', '-of', 'csv=p=0', p], capture_output=True, text=True).stdout.strip().split(',')[0].split('/')[0] or 30) / float((subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=avg_frame_rate', '-of', 'csv=p=0', p], capture_output=True, text=True).stdout.strip().split(',')[0].split('/') + ['1'])[1] or 1)
    # 24/25fps sources: blend-interpolate to 30 instead of duplicating every 4th frame (that duplication reads as stutter)
    vf += (',framerate=fps=30' if (src_fps < 28 or src_fps > 50) else ',fps=30') + ',setsar=1,format=yuv420p'
    if zoom: vf += f',scale={int(W*JUMP_Z)}:{int(H*JUMP_Z)},crop={W}:{H}'   # jump-zoom (CapCut-style punch-in on the same shot)
    if FX:
        N = max(1, int(round(du * 30)))
        z = f"1+{FX_PUSH}*on/{N}+{FX_PUNCH}*max(0,1-on/{FX_PUNCH_F})"
        vf += f",zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps=30"

    sh(['ffmpeg', '-v', 'error', '-y', '-ss', str(ss)] + ([] if pre in DEDUP else ['-t', str(du + 0.1)]) + ['-i', p, '-an', '-vf', vf, '-t', str(du),
        '-c:v', 'libx264', '-crf', '17', '-preset', 'fast', '-bf', '0', o + '.part.mp4'])
    os.replace(o + '.part.mp4', o)   # atomic: a killed render never leaves a truncated cached segment
    return o

def assign(clips, span):
    """split span across clips; a clip gets at most what it has left after ss."""
    avail = [min(libclip(c[0])[1] - c[1] - 0.05, c[2] if len(c) > 2 else 99) for c in clips]
    out = [0.0] * len(clips); left = span; idx = list(range(len(clips)))
    while idx:
        share = left / len(idx); short = [i for i in idx if avail[i] < share]
        if not short:
            for i in idx: out[i] = share
            break
        for i in short: out[i] = avail[i]; left -= avail[i]; idx.remove(i)
    assert abs(sum(out) - span) < 0.05, f'not enough footage: {clips} for {span:.2f}s'
    return out

FX_WHOOSH_GAIN = 0.35 if True else 0
def whoosh_track(cuts, total, path):
    """soft band-limited noise swish peaking on each cut (0.32s), written as a stereo wav the length of the video"""
    import numpy as np, wave
    sr = 44100; out = np.zeros(int(total * sr) + sr, dtype=np.float32); L = int(0.32 * sr)
    rng = np.random.default_rng(7)
    for c in cuts:
        n = rng.standard_normal(L).astype(np.float32)
        lo = np.convolve(n, np.ones(6) / 6, 'same'); band = lo - np.convolve(lo, np.ones(60) / 60, 'same')   # ~150Hz-7kHz band
        t = np.linspace(0, 1, L); env = np.where(t < 0.7, (t / 0.7) ** 2, ((1 - t) / 0.3) ** 1.5)          # swell into the cut, quick tail
        a = int((c - 0.7 * 0.32) * sr)
        if a < 0: continue
        out[a:a + L] += 0.22 * band * env
    out = np.clip(out[:int(total * sr)], -1, 1); pcm = (out * 32767).astype(np.int16)
    st = np.repeat(pcm[:, None], 2, axis=1)
    with wave.open(path, 'wb') as w: w.setnchannels(2); w.setsampwidth(2); w.setframerate(sr); w.writeframes(st.tobytes())
    return path

def vo_subset(mp3, spans, D, al, tsents, pick):
    """slice whole sentences out of a cached VO take (cut at the mid-point of the gaps) and rebuild its alignment"""
    n = len(spans); b = [0.0] + [(spans[i][1] + spans[i + 1][0]) / 2 for i in range(n - 1)] + [D]
    key = hashlib.md5((mp3 + str(pick)).encode()).hexdigest()[:12]; out = f'{VOC}/sub_{key}.mp3'
    fc = ''.join(f'[0:a]atrim={b[i]}:{b[i+1]},asetpts=PTS-STARTPTS[p{k}];' for k, i in enumerate(pick))
    fc += ''.join(f'[p{k}]' for k in range(len(pick))) + f'concat=n={len(pick)}:v=0:a=1[o]'
    if not os.path.exists(out):
        sh(['ffmpeg', '-v', 'error', '-y', '-i', mp3, '-filter_complex', fc, '-map', '[o]', '-b:a', '128k', out])
    st, en = al['character_start_times_seconds'], al['character_end_times_seconds']
    starts, p = [], 0
    for x in tsents: starts.append(p); p += len(x) + 1
    nst, nen, nts, nsp, t0 = [], [], [], [], 0.0
    for k, i in enumerate(pick):
        a = starts[i]; L = len(tsents[i]); sh_ = t0 - b[i]
        if k: nst.append(t0); nen.append(t0)            # the joining space
        nst += [x + sh_ for x in st[a:a + L]]; nen += [x + sh_ for x in en[a:a + L]]
        nts.append(tsents[i]); nsp.append((spans[i][0] + sh_, spans[i][1] + sh_)); t0 += b[i + 1] - b[i]
    al2 = dict(al, character_start_times_seconds=nst, character_end_times_seconds=nen)
    tts.last = (al2, nts)
    return out, nsp, t0, al2, nts

# Benson 10-25: "no empty space between lines from the elevenlabs voiceovers". Every pause inside a VO take
# (between sentences, or a comma breath) longer than GAP_MAX is cut down to GAP_KEEP, and lead/tail silence
# is trimmed. Works on the cached mp3 only, so it never spends ElevenLabs credits.
GAP_MAX, GAP_AFTER, GAP_BEFORE, EDGE_IN, EDGE_OUT = 0.16, 0.06, 0.04, 0.02, 0.10
def tighten(mp3, spans, D, al, tsents):
    # 10-25: cut on the AUDIO, not the alignment. eleven_v4 timestamps stretch letters across pauses, so measuring
    # word gaps from the alignment missed most of the dead air. silencedetect finds the real silences.
    st, en = al['character_start_times_seconds'], al['character_end_times_seconds']
    import re as _re
    r = subprocess.run(['ffmpeg', '-hide_banner', '-i', mp3, '-af', f'silencedetect=n=-40dB:d={GAP_MAX}', '-f', 'null', '-'], capture_output=True, text=True).stderr
    sil = list(zip([float(x) for x in _re.findall(r'silence_start: (-?[0-9.]+)', r)], [float(x) for x in _re.findall(r'silence_end: ([0-9.]+)', r)]))
    if len(_re.findall(r'silence_start', r)) > len(sil): sil.append((float(_re.findall(r'silence_start: (-?[0-9.]+)', r)[-1]), D))   # runs to the end
    keep, a = [], 0.0
    for x, y in sil:
        x = max(0.0, x)
        if x <= 0.01: a = max(0.0, y - EDGE_IN); continue              # lead-in silence
        if y >= D - 0.01: keep.append((a, min(D, x + EDGE_OUT))); a = None; break   # tail silence
        keep.append((a, x + GAP_AFTER)); a = y - GAP_BEFORE
    if a is not None: keep.append((a, D))
    keep = [(x, y) for x, y in keep if y - x > 0.02]
    if not keep: return mp3, spans, D, al, tsents
    def m(t):                                       # old time -> new time
        acc = 0.0
        for x, y in keep:
            if t < x: return acc
            if t <= y: return acc + t - x
            acc += y - x
        return acc
    key = hashlib.md5((mp3 + repr(keep)).encode()).hexdigest()[:12]; out = f'{VOC}/tight_{key}.mp3'
    if not os.path.exists(out):
        fc = ''.join(f'[0:a]atrim={x:.4f}:{y:.4f},asetpts=PTS-STARTPTS,afade=t=in:d=0.008,afade=t=out:st={max(0, y - x - 0.008):.4f}:d=0.008[p{k}];'
                     for k, (x, y) in enumerate(keep))
        fc += ''.join(f'[p{k}]' for k in range(len(keep))) + f'concat=n={len(keep)}:v=0:a=1[o]'
        sh(['ffmpeg', '-v', 'error', '-y', '-i', mp3, '-filter_complex', fc, '-map', '[o]', '-b:a', '128k', out])
    al2 = dict(al, character_start_times_seconds=[m(t) for t in st], character_end_times_seconds=[m(t) for t in en])
    D2 = sum(y - x for x, y in keep)
    tts.last = (al2, tsents)
    return out, [(m(x), m(y)) for x, y in spans], D2, al2, tsents

LIGHT_FLASH = False   # white light-flash accent on the product reveal: OFF (Benson 10-29)
WHIP_BLUR = False   # 11-11 Benson: "i dont like that weird shake transition"

FLASH_MIN = 0.9   # 10-29 Benson: "flashes of frames ... make sure those never happen again"
def flash_check(path, min_shot=FLASH_MIN):
    """Scene-detect the finished video; fail if any shot is shorter than min_shot (a flash from an
    internal cut inside a source clip, or a too-short segment)."""
    r = subprocess.run(['ffmpeg', '-hide_banner', '-i', path, '-vf', "select='gt(scene,0.18)',showinfo",
                        '-an', '-f', 'null', '-'], capture_output=True, text=True)
    cuts = [float(x.split(':')[1]) for x in re.findall(r'pts_time:[0-9.]+', r.stderr)]
    t = [0.0] + cuts + [dur(path)]
    bad = [(round(a, 2), round(b - a, 2)) for a, b in zip(t, t[1:]) if b - a < min_shot]
    if bad: raise RuntimeError(f'FLASH CHECK FAILED {os.path.basename(path)}: shots under {min_shot}s at {bad}')
    print(f'  flash check ok: {len(t)-1} shots, shortest {min(b-a for a,b in zip(t,t[1:])):.2f}s', flush=True)

def build(name, folder, items, cap_top=0.17, bed_ss=0):
    os.makedirs(f'{LQ}/{folder}', exist_ok=True)
    sent_marks = []
    vsegs, caps, auds, t = [], [], [], 0.0     # vsegs: (clip, ss, dur); caps: (t0,t1,text,top); auds: (path, at, ss, du)
    for it in items:
        if it[0] == 'sil':                       # caption-only opener, music bed only (viral reel format)
            _, c, a, du, text = it
            du = round(du * 30) / 30; vsegs.append((c, a, du)); caps.append((t, t + du, text, cap_top)); t += du
            continue
        if it[0] == 'real':
            _, c, a, b, text = it[:5]; top = it[5] if len(it) > 5 and it[5] is not None else (cap_top if len(it) > 7 else 0.165)
            du = round((b - a) * 30) / 30
            vis = it[6] if len(it) > 6 else [(c, a)]
            for v, vd in zip(vis, assign(vis, du)): vsegs.append((v[0], v[1], round(vd * 30) / 30))
            du = sum(v[2] for v in vsegs) - t
            if text.startswith('[]'): caps.append((t, t + du, text, top))
            elif len(it) > 7 and it[7] and len(it[7]) == len(text.split()):   # talking-head A-roll: phrase chunks on the real word times
                ws = it[7]; ch = chunk_words(text.split()); wi = 0; cs = []
                for x in ch: cs.append(t + max(0.0, ws[wi])); wi += len(x.split())
                for k, x in enumerate(ch):
                    a0 = t if k == 0 else cs[k] - 0.05
                    a1 = t + du if k == len(ch) - 1 else cs[k + 1] - 0.05
                    caps.append((a0, a1, '[s]' + x, top))
            else:                                    # creator audio: phrase chunks spread by character count
                ch = chunk_words(text.split()); tot = sum(len(x) for x in ch); c0 = t
                for k, x in enumerate(ch):
                    c1 = t + du if k == len(ch) - 1 else c0 + du * len(x) / tot
                    caps.append((c0, c1, '[s]' + x, top)); c0 = c1
            auds.append((libclip(c)[0], t, a, du, 'real'))
            t += du
        else:
            voice, sents = it[1], it[2]; pick = it[3] if len(it) > 3 else None
            mp3, spans, D = tts(voice, [s[1] or s[0] for s in sents])
            al, tsents = tts.last
            if pick:                                 # cut-down: reuse the cached take, keep only the picked sentences
                mp3, spans, D, al, tsents = vo_subset(mp3, spans, D, al, tsents, pick)
                sents = [sents[i] for i in pick]
            mp3, spans, D, al, tsents = tighten(mp3, spans, D, al, tsents)
            ast_, aen = al['character_start_times_seconds'], al['character_end_times_seconds']
            lead = 0.0; T0 = t + lead; auds.append((mp3, T0, 0, D, 'vo'))   # tighten() already leaves a 20ms lead-in
            bounds = [t] + [T0 + (spans[i][1] + spans[i + 1][0]) / 2 for i in range(len(spans) - 1)] + [T0 + spans[-1][1] + EDGE_OUT]
            sent_marks.append((bounds, tsents))
            pos = 0
            for i, (capt, _, clips) in enumerate(sents):
                span = round((bounds[i + 1] - bounds[i]) * 30) / 30
                for cl, du in zip(clips, assign(clips, span)):
                    vsegs.append((cl[0], cl[1], round(du * 30) / 30))
                c0 = sum(v[2] for v in vsegs[:len(vsegs) - len(clips)]); c1 = c0 + sum(v[2] for v in vsegs[-len(clips):])
                ts = tsents[i]; cw = capt.split(); tw = ts.split()
                if capt.startswith('[]') or len(cw) != len(tw):
                    caps.append((c0, c1, capt, cap_top))
                else:                                # phrase chunks timed to the voice (word-level alignment)
                    starts, p = [], pos
                    for w in tw:
                        k = ts.index(w, p - pos) + pos; starts.append(T0 + ast_[k]); p = k + len(w)
                    ch = chunk_words(cw); wi = 0; cs = []
                    for x in ch: cs.append(starts[wi]); wi += len(x.split())
                    for k, x in enumerate(ch):
                        a0 = c0 if k == 0 else cs[k] - 0.05
                        a1 = c1 if k == len(ch) - 1 else cs[k + 1] - 0.05
                        caps.append((a0, a1, '[s]' + x, cap_top))
                pos += len(ts) + 1
            t = sum(v[2] for v in vsegs)
    # pacing: winners change picture about every 2s; split long shots into jump-zoom sub-shots
    paced = []
    # no flash shots: any shot under MIN_SHOT is absorbed by a neighbour that has footage to spare (Benson 10-24: "clip too short")
    MIN_SHOT = 0.95   # 11-08: just above the 0.9s flash limit, so Benson's own clips are only merged when they'd flash
    changed = True
    while changed:
        changed = False
        for i, v in enumerate(vsegs):
            if v[2] >= MIN_SHOT or len(vsegs) == 1: continue
            for j in ([i - 1, i + 1] if i > 0 else [i + 1]):
                if 0 <= j < len(vsegs):
                    c, ss, du = vsegs[j]
                    if libclip(c)[1] - ss - 0.05 >= du + v[2]:
                        vsegs[j] = (c, ss, round((du + v[2]) * 30) / 30); vsegs.pop(i); changed = True; break
            if changed: break
    for v in vsegs:
        n = max(1, int(-(-v[2] // 2.1))) if (v[2] > MAX_SHOT and v[0] not in NOZOOM) else 1
        if n == 1: paced.append((v[0], v[1], v[2], 0)); continue
        part = round(v[2] / n * 30) / 30
        for k in range(n):
            du_k = part if k < n - 1 else round((v[2] - part * (n - 1)) * 30) / 30
            paced.append((v[0], v[1] + part * k, du_k, k % 2))
    vsegs = paced
    if CTA_TEXT and caps and any(it[0] == 'vo' for it in items):   # end card like PetMizer/SmellSlayer: offer + tap-below over the last line
        tend = sum(v[2] for v in vsegs); caps.append((max(0, tend - CTA_SECS), tend, '[c]' + CTA_TEXT, cap_top))
    total = sum(v[2] for v in vsegs)
    if os.environ.get("DBG"): print(vsegs, flush=True)
    parts = [seg(name, i, *v) for i, v in enumerate(vsegs)]
    open(f'{TMP}/{name}.txt', 'w').write(''.join(f"file '{p}'\n" for p in parts))
    cat = f'{TMP}/{name}_cat.mp4'
    sh(['ffmpeg', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', f'{TMP}/{name}.txt', '-c', 'copy', cat])
    bed, bss = MUSIC.get(folder, (BED, 0)) if bed_ss is not None else (BED, 0)
    if SAFE: bed, bss = BED, 0   # SAFE versions: our own non-copyrighted bed instead of the trending track
    # pass 1: voice bus (VO + real creator audio) to a wav, padded to full length
    vins, vfc, mix = [], '', []
    for j, (p, at, ss, du, kind) in enumerate(auds):
        vins += ['-ss', str(ss), '-t', str(du), '-i', p]
        proc = ('highpass=f=80,lowpass=f=12000,aecho=0.8:0.4:14:0.06,' if kind == 'vo' else 'highpass=f=90,')
        vfc += f'[{j}:a]asetpts=PTS-STARTPTS,aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,{proc}loudnorm=I=-16:TP=-2:LRA=7,aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,adelay={int(at*1000)}|{int(at*1000)}[a{j}];'
        mix.append(f'[a{j}]')
    vfc += ''.join(mix) + f'amix=inputs={len(mix)}:duration=longest:normalize=0,apad=whole_dur={total},atrim=0:{total}[v]'
    vwav = f'{TMP}/{name}_vo.wav'
    sh(['ffmpeg', '-v', 'error', '-y'] + vins + ['-filter_complex', vfc, '-map', '[v]', '-ar', '44100', vwav])
    # pass 2: trending music bed ~10 dB under the voice, ducked further while someone talks
    cuts = []; acc = 0.0
    for v in vsegs[:-1]: acc += v[2]; cuts.append(acc)
    snap = lambda x: min(cuts, key=lambda c: abs(c - x)) if cuts and min(abs(c - x) for c in cuts) < 0.5 else None
    # the two accent moments winners use: whip-blur out of the hook, light-flash on the product reveal
    whip_t = snap(caps[0][1]) if caps and caps[0][2].startswith('[]') else None
    flash_t = None
    for bnds, ts in sent_marks:
        for i, x in enumerate(ts):
            if any(w in x for w in ('Selani', 'Salani', 'Suhlahni', 'Celani')):
                flash_t = snap(bnds[i]); break
        if flash_t: break
    if flash_t is not None and whip_t is not None and abs(flash_t - whip_t) < 1.0: flash_t = None
    if not LIGHT_FLASH: flash_t = None   # 10-29 Benson: no flashes of frames, ever
    if not WHIP_BLUR: whip_t = None      # 11-11 Benson: no shake/whip-blur transition out of the hook
    accents = [x for x in (whip_t, flash_t) if x is not None]
    wh = whoosh_track(accents, total, f'{TMP}/{name}_whoosh.wav')
    ins = ['-i', cat, '-stream_loop', '-1', '-ss', str(bss), '-i', bed, '-i', vwav, '-i', wh]; n = 4
    fc = '[2:a]aformat=sample_fmts=fltp:channel_layouts=stereo,asplit=2[vo][key];'
    fc += f'[1:a]atrim=0:{total},asetpts=PTS-STARTPTS,aresample=44100,aformat=channel_layouts=stereo,afade=t=in:d=0.3,loudnorm=I=-24:TP=-6,aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo[bd0];'
    fc += '[bd0][key]sidechaincompress=threshold=0.03:ratio=3:attack=20:release=350:makeup=1[bd];'
    fc += '[3:a]aformat=sample_fmts=fltp:channel_layouts=stereo,volume=' + str(FX_WHOOSH_GAIN) + '[wh];'
    fc += f'[vo][bd][wh]amix=inputs=3:duration=first:normalize=0,afade=t=out:st={total-0.4}:d=0.4,loudnorm=I=-14:TP=-1.5:LRA=9,aresample=44100[a];'
    last = '0:v'
    if whip_t is not None:      # horizontal motion-blur whip, 4 frames either side of the cut
        fc += f"[{last}]avgblur=sizeX=55:sizeY=1:enable='between(t,{whip_t-0.13:.3f},{whip_t+0.13:.3f})'[vw];"; last = 'vw'
    if flash_t is not None:     # white light-flash: quick up, slower fade, peaking on the cut
        fc += f"color=c=white:s={W}x{H}:r=30:d=0.45,format=rgba,fade=t=in:st=0:d=0.12:alpha=1,fade=t=out:st=0.12:d=0.33:alpha=1,setpts=PTS+{max(0,flash_t-0.12):.3f}/TB[fl];"
        fc += f"[{last}][fl]overlay=0:0:eof_action=pass[vf];"; last = 'vf'
    if caps:   # Railway/ffmpeg 7: one composited caption track (see captrack.py)
        import captrack
        capmov = captrack.build(caps, total, name, TMP, W, H, caption_png)
        ins += ['-i', capmov]
        fc += f"[{last}][{n}:v]overlay=0:0:eof_action=pass[vcap];"; last = 'vcap'; n += 1
    fc += f'[{last}]scale={OW}:{OH},noise=alls=4:allf=t,format=yuv420p[vout]'
    out = f'{LQ}/{folder}/{name}{"-SAFE" if SAFE else ""}.mp4'
    sh(['ffmpeg', '-v', 'error', '-y', '-filter_complex_threads', '1'] + ins + ['-filter_complex', fc, '-map', '[vout]', '-map', '[a]', '-t', f'{total:.3f}',
        '-threads', '4', '-c:v', 'libx264', '-b:v', '6000k', '-maxrate', '7500k', '-bufsize', '12000k', '-preset', 'faster',
        '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', out])
    json.dump(dict(whip=whip_t, flash=flash_t, caps=caps, vsegs=vsegs, auds=[(os.path.basename(a[0]), a[1], a[2], a[3], a[4]) for a in auds], total=total),
              open(f'{TMP}/{name}.json', 'w'))
    for x in (cat, vwav, wh):   # intermediates are big; disk on this VM is small
        try: os.remove(x)
        except OSError: pass
    flash_check(out)
    return out, total

# ---------------- scripts ----------------
def hk(hook):
    """hook may be 'spoken' or ('spoken', 'BOX CAPTION'); returns (caption, tts_text)"""
    if isinstance(hook, tuple): return ('[]' + hook[1], hook[0])
    return (hook, None)

G30 = 'It comes with a thirty day money back guarantee.'
CEL = lambda s: None   # pronunciation now handled in tts() via PRON

# MOF 1: Erin, dog smell, two mistakes (her cloned voice, first person). Never over her talking face.
def erin(hook, pick=None, op=None):
    return [('vo', ERIN, [
        (*hk(hook), ([op] if op else []) + [('87b3fc', 0)]),
        ('I made two mistakes for years.', None, [('ff97d8', 0)]),
        ('Mistake number one. I was treating the air.', None, [('918a9c', 0)]),
        ('Candles, plug-ins, Febreze. It smelled fine for a day, and then it was back.', None, [('cbed38', 0), ('0ec6e4', 0)]),
        ("Because the smell isn't in the air. It's down in the couch cushions, the rug and his bed.", None, [('d06e8b', 0), ('a195b5', 0)]),
        ('Mistake number two. Only cleaning the spots I could see.', None, [('2de613', 0)]),
        ('He lies down everywhere, so everything soft in this house was holding onto it.', None, [('9764f1', 0), ('9e19f8', 0)]),
        ('What finally worked was doing two things at once.', None, [('a195b5', 9.0)]),
        ("Step one, an enzyme breaks it down. Step two, probiotics eat what's left.", None, [('e9077a', 0), ('d06e8b', 4.5)]),
        ('It comes out as a mist so fine it gets into the padding without soaking anything.', None, [('87b3fc', 3.5), ('9e19f8', 5.5)]),
        ("And the blue light shows me exactly where I've already sprayed, so I don't miss a spot.", None, [('a195b5', 6), ('918a9c', 4)]),
        ('The couch, the rug, his bed, the stairs.', None, [('ff97d8', 3.5), ('0ec6e4', 3.5)]),
        ('And now it actually stays gone.', None, [('e9077a', 3.5)]),
        ("There's a thirty day money back guarantee, so try it on your worst spot.", None, [('cbed38', 3.5), ('918a9c', 6.0)]),
    ], pick)]

# MOF 2: cat pee, PetMizer "two mistakes" structure, narrator. Footage is the AI cat set (phone-look treated).
def cat(hook, opener=None, pick=None, op=None):
    lead = [op] if op else ([('2fbccf', 0)] if not opener else [])
    return (opener or []) + [('vo', NARR, [
        (*hk(hook), lead + [('2fa7ab', 0)] + ([] if lead else [('bb356e', 0)])),
        ('Mistake number one. Thinking the smell is coming from the litter box.', None, [('65ce63', 0), ('3600d1', 0)]),
        ('You can scoop twice a day and still smell it the second you walk in.', None, [('0d697f', 0)]),
        ("Because it isn't on the surface. It soaks down into the carpet padding and the couch cushions.", None, [('102cb8', 1.0), ('766794', 0)]),
        ('Mistake number two. Scrubbing and spraying the top.', None, [('a14f69', 0), ('bb356e', 0)]),
        ('It smells fine for a day, and then it comes right back.', None, [('5f713f', 0), ('7977f0', 2.5)]),
        ('To actually fix it, you have to do two things at the same time.', None, [('0d697f', 4.0)]),
        ("An enzyme breaks down what your cat left in the fibers, and probiotics eat what's left.", None, [('0e15e5', 0), ('110604', 0)]),
        ('The Celani odor gun mists it so fine it sinks in without soaking anything.', CEL('The Celani odor gun mists it so fine it sinks in without soaking anything.'), [('34c81b', 0), ('c295a2', 4.5)]),
        ("And the blue light shows you every spot you've already covered.", None, [('066adc', 0)]),
        ('No scrubbing, no soaked carpet. Just a house that smells like nothing again.', None, [('759111', 0.3), ('1bd380', 0)]),
        ('Try it on the worst spot in your house. ' + G30, None, [('09aec9', 0), ('7977f0', 0)]),
    ], pick)]

# MOF 3: the light shows your coverage, narrator. Real footage: AmyW POV + Erin wide + phone couch.
def light(hook, pick=None, op=None):
    # v3 2026-10-23: no inpainted AmyW clips, no judder clips, max 2 cuts per sentence
    return [('vo', NARR, [
        (*hk(hook), [op, ('09aec9', 0)] if op else [('09aec9', 0), ('0ec6e4', 4.5)]),
        ("Pet smell doesn't live in the air. It lives in the soft stuff.", None, [('5f713f', 0)]),
        ('The couch, the carpet, the bed and the crate.', None, [('1bd380', 0), ('0ec6e4', 2.0)]),
        ('Most of us spray where we think the smell is, and miss the rest.', None, [('766794', 0)]),
        ('This is the Celani odor gun, and the blue light shows exactly where the mist lands.', None, [('2fa7ab', 0), ('34c81b', 2.2)]),
        ("So you can see every inch you've covered, and every spot you haven't yet.", None, [('65ce63', 0), ('0d697f', 0)]),
        ('The mist is so fine it gets into the fibers without soaking anything.', None, [('c295a2', 0), ('759111', 0.3)]),
        ("Then the formula does two things. An enzyme breaks it down, and probiotics eat what's left.", None, [('0e15e5', 0), ('a14f69', 0)]),
        ('Cover it all once, and the smell stays gone.', None, [('bb356e', 0)]),
        (G30, None, [('7977f0', 0)]),
    ], pick)]

# MOF 4: Brandie (Trybe creator) real lines bookend a narrated explainer over her own spray footage.
def brandie(opener):
    return opener + [
        ('real', '3716e7', 0.0, 3.98, 'Because my pets are like my kids. They go on my sofa, they go on my bed.', 0.165, [('34c81b', 8.5)]),
        ('vo', NARR, [
            ('Most odor sprays only say they help. Help tackle odors. Help neutralize odors.', None, [('34c81b', 0), ('759111', 0.3)]),
            ("Celani does two things. An enzyme breaks it down, and probiotics eat what's left.", CEL("Celani does two things. An enzyme breaks it down, and probiotics eat what's left."), [('c295a2', 4.5), ('09aec9', 0)]),
            ('And the mist is so fine it gets into the couch without soaking it.', None, [('bb356e', 0)]),
        ]),
        ('real', 'abe2b3', 0.0, 3.3, "That is why I'm so happy I grabbed this. I didn't wanna mask the smell.", 0.165, [('2fa7ab', 0)]),
        ('real', 'abe2b3', 5.75, 9.05, "So if you're a pet owner, I would totally grab this today and try it out.", 0.165, [('c295a2', 7.0)]),
    ]

# BOF promos: offer-led, AmyW POV. 3 free gifts per order + 30-day guarantee (current live headline).
GIFTS = 'Every order comes with three free gifts, and a thirty day money back guarantee.'
PROMOS = {   # v3 2026-10-23: AmyW audio kept, her inpainted video only where clean (6c31c9 0.35-2.3s)
 'P1-HOLIDAYS': [('real', '6c31c9', 0.35, 4.5, '[]Holiday guests are coming. Can you still smell your house?', 0.165, [('2fa7ab', 0), ('759111', 0.3)]),
                 ('vo', NARR, [('Do the couch, the rug and the dog bed the night before.', None, [('3600d1', 0), ('110604', 0)]),
                               (GIFTS, None, [('09aec9', 0), ('0e15e5', 1.5)])])],
 'P2-TRUE-FRIEND': [('real', 'e03614', 0.8, 8.85, '[]Would your friends tell you your house smells like pets?', 0.165, [('34c81b', 0), ('066adc', 0), ('7977f0', 0)]),
                    ('vo', NARR, [("Don't wait for someone to tell you.", None, [('09aec9', 0)]), (GIFTS, None, [('34c81b', 6.5), ('1bd380', 0)])])],
 'P3-ON-THE-FENCE': [('vo', NARR, [('[]Still on the fence? 3 free gifts + 30 days to try it', "If you've been on the fence about the Celani odor gun, now is the time.", [('2fa7ab', 0), ('34c81b', 0)]),
                                   ('Every order comes with three free gifts.', None, [('759111', 0)]),
                                   ("And if you don't love it, there's a thirty day money back guarantee.", None, [('5f713f', 0)]),
                                   ('Try it on your worst spot.', None, [('7977f0', 0)])])],
 'P4-IT-ADDS-UP': [('vo', NARR, [('[]Febreze. Candles. Plug-ins. Add it up.', 'Candles, plug-ins. It adds up, and the smell keeps coming back.', [('766794', 0), ('1e0152', 2.0)]),
                                 ('The Celani odor gun goes after it in the couch, the carpet and the dog bed, so it stays gone.', None, [('65ce63', 0), ('0ec6e4', 2.0)]),
                                 (GIFTS, None, [('34c81b', 6.5), ('7977f0', 0)])])],
 'P5-HEAT-ON': [('vo', NARR, [('[]Heat on. Windows shut. The dog smell has nowhere to go.', "The heat's on and the windows are shut, so the dog smell has nowhere to go.", [('87b3fc', 0), ('0e15e5', 0)]),
                              ('Mist the couch, the carpet and the dog bed, and the smell stays gone.', None, [('1bd380', 0), ('bb356e', 0)]),
                              (GIFTS, None, [('34c81b', 6.5), ('7977f0', 0)])])],
}

# STATIC REITS (2026-10-23): video versions of the statics that got sales.
# Ad 3 dark premium "Kill Pet Odor For Good" (14 sales) + NEWS04 "science explains why" (1 sale): mechanism, foam.
def foam(hook, op=None):
    return [('vo', NARR, [
        (*hk(hook), [op, ('c295a2', 0)] if op else [('c295a2', 0), ('87b3fc', 0)]),
        ("That's why sprays wear off by the next day. They never get down to where it lives.", None, [('766794', 0), ('65ce63', 0)]),
        ('The Celani odor gun turns a two-step formula into a mist fine enough to reach the foam.', None, [('2fa7ab', 0), ('0e15e5', 0)]),
        ("Step one, an enzyme breaks it down. Step two, probiotics eat what's left.", None, [('09aec9', 0), ('c295a2', 5.0)]),
        ("Nothing gets soaked, and the blue light shows every spot you've covered.", None, [('0d697f', 0), ('1bd380', 0)]),
        ('Kill pet odor for good. ' + G30, None, [('759111', 0.3), ('7977f0', 0)]),
    ])]

# Statics #6 N03 couch split (6 sales, 2.05 ROAS): "still there by Tuesday", re-cleaning the same couch.
def couch(hook):
    # hook is its own TTS block so the shared body is generated (and paid for) once
    return [('vo', NARR, [(*hk(hook), [('d06e8b', 0), ('bb356e', 0)])]), ('vo', NARR, [
        ("That's because it isn't sitting on top of the fabric. It's soaked into it.", None, [('a195b5', 0), ('c295a2', 2.5)]),
        ('The Celani odor gun puts a fine enzyme mist down into the cushions, the rugs and the dog bed.', None, [('759111', 0.3), ('0ec6e4', 2.0)]),
        ('It breaks the odor down where it actually lives, instead of covering it for a few hours.', None, [('2fa7ab', 0), ('5f713f', 0)]),
        ("And the blue light shows you the spots you've already covered.", None, [('09aec9', 0), ('066adc', 0)]),
        ('Stop re-cleaning the same couch. ' + G30, None, [('0d697f', 0), ('7977f0', 0)]),
    ])]

F_REIT = '25 VID - MOF Static Reits'
F_ERIN, F_CAT, F_LIGHT, F_BR, F_PROMO = ('19 VID - MOF Two Mistakes Erin', '23 VID - MOF Cat Pee Two Mistakes',
                                         '21 VID - MOF The Light Finds It', '20 VID - MOF Helps Isnt Good Enough', '22 VID - BOF Promos')
VIDEOS = {
 'E-A-BIGGEST-MISTAKE': (F_ERIN, erin(('This is the biggest mistake dog owners make when the house smells like the dog.', 'The biggest mistake dog owners make with that dog smell'), op=('3af15f', 1.2, 2.6)), 0),
 'E-B-FINE-FOR-A-DAY':  (F_ERIN, erin(('If your house smells fine for a day and then the dog smell is back, this is why.', 'It smelled fine for a day. Then the dog smell was back.'), op=('a17418', 1.0, 2.6)), 9),
 'E-C-TOOK-TOO-LONG':   (F_ERIN, erin(("My house doesn't smell like the dog anymore, and it took me way too long to figure out why.", 'New fear unlocked: being nose blind to my own house'), op=('e59d17', 0.9, 2.6)), 18),
 'C-A-BIGGEST-MISTAKE': (F_CAT, cat(('This is the biggest mistake cat owners make when they try to get the pee smell out of the house.', 'The biggest mistake cat owners make with pee smell'), op=('db2d66', 0.8, 2.8)), 3),
 'C-B-STILL-SMELL-IT':  (F_CAT, cat(("If you can still smell cat pee after you've cleaned the spot, you're making one of these two mistakes.", 'Every cat mom needs to see this'), op=('79504b', 1.0, 2.6)), 12),
 'C-C-SNIFFED-IT':     (F_CAT, cat("If you can still smell cat pee after you've cleaned the spot, you're making one of these two mistakes.",
                                         opener=[('sil', '2fbccf', 0, 3.0, "[]I sniffed where my cat peed so you don't have to")]), 21),
 'L-A-MISSED-A-SPOT':   (F_LIGHT, light(("If your house smells fine for a day and then it's back, you missed a spot.", "You're nose blind to it. Your guests aren't."), op=('5cfce3', 0.5, 2.6)), 6),
 'L-B-LIGHTS-OFF':      (F_LIGHT, light(('Lights off. Now watch where the mist actually lands.', 'I thought I sprayed everything. Then I turned the lights off.')), 15),
 'B-A-BIGGEST-FEAR':    (F_BR, brandie([('real', '9b14ad', 0.0, 4.25, '[]Biggest fear: a guest telling me my house smells like dog', 0.165, [('c295a2', 0)])]), 4),
 'B-B-MASKING':         (F_BR, brandie([('real', '4edf79', 4.6, 6.87, '[]Candles, plug-ins, Febreze... I was just masking it', 0.165, [('c295a2', 0)])]), 20),
}
VIDEOS.update({
 'SR-A3-FOAM':      (F_REIT, foam(("Pet odor doesn't sit on your couch. It bonds to the foam inside it.", 'Why your couch still smells after you clean it'), op=('fe1c01', 0.5, 2.8)), 2),
 'SR-A3-FOR-GOOD':  (F_REIT, foam(("If your couch smells fine for a few hours and then it's back, this is why.", 'Kill pet odor for good. Not for a few hours.'), op=('6d5559', 0.5, 2.6)), 11),
 'SR-NEWS-SCIENCE': (F_REIT, foam(("Science explains why your couch still smells like the dog. The odor bonds to the foam inside it.", 'Science explains why your couch still smells like the dog'), op=('102cb8', 1.0, 2.8)), 16),
 'SR-N03-TUESDAY':  (F_REIT, couch(('You can vacuum the couch, wash the blanket, open every window, and the dog smell is still there by Tuesday.', 'Still smells like dog by Tuesday?')), 5),
 'SR-N03-RECLEAN':  (F_REIT, couch(("If you're washing the couch covers every week and it still smells like the dog, stop.", 'Stop re-cleaning the same couch')), 13),
})
# CUT-DOWNS (2026-10-23): account avg watch time is 4-7s and our winners run 16-29s, so each long MOF also gets a ~20-25s cut
CUTS = {
 'E-A-BIGGEST-MISTAKE-CUT': (F_ERIN, erin(('This is the biggest mistake dog owners make when the house smells like the dog.', 'The biggest mistake dog owners make with that dog smell'), op=('3af15f', 1.2, 2.6), pick=[0, 3, 4, 8, 10, 12, 13]), 0),
 'E-C-TOOK-TOO-LONG-CUT':   (F_ERIN, erin(("My house doesn't smell like the dog anymore, and it took me way too long to figure out why.", 'New fear unlocked: being nose blind to my own house'), op=('e59d17', 0.9, 2.6), pick=[0, 3, 4, 8, 10, 12, 13]), 18),
 'L-A-MISSED-A-SPOT-CUT':   (F_LIGHT, light(("If your house smells fine for a day and then it's back, you missed a spot.", "You're nose blind to it. Your guests aren't."), op=('5cfce3', 0.5, 2.6), pick=[0, 1, 4, 7, 8, 9]), 6),
 'C-A-BIGGEST-MISTAKE-CUT': (F_CAT, cat(('This is the biggest mistake cat owners make when they try to get the pee smell out of the house.', 'The biggest mistake cat owners make with pee smell'), op=('db2d66', 0.8, 2.8), pick=[0, 3, 7, 8, 10, 11]), 3),
 'C-C-SNIFFED-IT-CUT':      (F_CAT, cat("If you can still smell cat pee after you've cleaned the spot, you're making one of these two mistakes.",
                                         opener=[('sil', '2fbccf', 0, 3.0, "[]I sniffed where my cat peed so you don't have to")], pick=[0, 3, 7, 8, 10, 11]), 21),
}
VIDEOS.update(CUTS)
for k, v in PROMOS.items(): VIDEOS[k] = (F_PROMO, v, 7)

# CNA ROOM SMELL (2026-10-25): Benson's "I gagged in front of a resident" script, retold by the narrator in third person
# (no invented CNA testimonial). Quotes are real r/cna + r/nursing lines (claude/CNA-VOC-QUOTES-2026-10-22.md).
# Hook is its own TTS block so the shared body is paid for once.
F_CNA = '26 VID - MOF CNA Room Smell'
def cna(hook, op):
    # 10-27 recut (Benson: "not enough clip variety ... a ton of clips of just a room"): no empty-room shots,
    # 2-3 clips per line, a person using the real gun in every product line. ~28 unique clips.
    return [('vo', NARR, [(*hk(hook), op)]), ('vo', NARR, [
        ("On day one, they all hear the same thing. You'll get used to it. It's just part of the job.", None, [('79504b', 0), ('c63949', 0)]),
        ('One CNA put it this way. You can spray whatever you want, mop ten times a day, install air fresheners. None of it helps.', None, [('0d697f', 0), ('759111', 0), ('3600d1', 0)]),
        ("Because the smell isn't coming from the residents. It's coming from the room.", None, [('db2d66', 0), ('24e5f4', 0)]),
        ("Old urine soaks into the carpet, the mattress and the chair. You can wash the sheets. You can't wash a mattress.", None, [('102cb8', 0), ('5f713f', 0), ('a14f69', 0)]),
        ('And the same thing happens at home, just slower. The couch, the rug, the recliner.', None, [('fd23ef', 0), ('766794', 0), ('110604', 0)]),
        ('The Celani odor gun turns an enzyme formula into a mist fine enough to reach where it soaked in.', None, [('09aec9', 0), ('2fa7ab', 0)]),
        ("First, an enzyme breaks down the urine in the fibers. Then probiotics eat what's left, so the smell has nothing to come back from.", None, [('0e15e5', 0), ('c295a2', 4.5), ('066adc', 0)]),
        ("No scrubbing, no soaking, and the chair doesn't stay wet.", None, [('5b54d0', 5.5), ('65ce63', 0)]),
        ('Do it for a few weeks, and you can finally breathe through your nose again.', None, [('1bd380', 0), ('bb356e', 0), ('0ec6e4', 0)]),
        (GIFTS, None, [('34c81b', 6.5), ('7977f0', 0), ('2de613', 0)]),
    ])]
VIDEOS.update({
 'CNA-A-GAGGED':    (F_CNA, cna(("A lot of CNAs say they've gagged in front of a resident, and felt awful about it.", 'Why CNAs gag in front of residents'), [('e59d17', 0.9, 2.6), ('2fbccf', 0)]), 1),
 'CNA-B-HOSPITALS': (F_CNA, cna(("Ever notice nursing homes smell like pee, but hospitals don't? CNAs know why.", "Nursing homes smell like pee. Hospitals don't. Here's why."), [('2fbccf', 0), ('3af15f', 0)]), 10),
})

if False:  # CLI disabled in the web app
    for nm in (sys.argv[1:] or list(VIDEOS)):
        folder, items, bss = VIDEOS[nm]
        o, d = build('CELANI-' + nm, folder, items, bed_ss=bss)
        print('OK', os.path.basename(o), round(d, 2), flush=True)
