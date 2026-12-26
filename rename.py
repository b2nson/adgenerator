"""11-17 Benson: "this naming scheme sucks im getting confused ... rename them"

Concept-first names for every ad set the Concept Roadmap links to, and every ad inside them:
  ad set  C002 | Your Air Purifier Can't Reach The Couch | NATIVE | IDEA | AI | 1115
  ad      C002 | NATIVE | IDEA | AI | PDP | V2
Format / type / source / destination / version are read from each ad's old name
(<Batch>_<Concept>_<Dest>_<FORMAT>_<TYPE>_<SOURCE>_V<n>, parsed from the right). The date is the ad set's
creation day in Pacific time. Ads whose old name does not parse are left alone and listed.
POST /api/roadmap/rename          dry run: returns every old -> new name
POST /api/roadmap/rename?apply=1  renames in Meta (names only; no status, budget or creative change)
"""
import re, json, time, os, datetime, threading
from fastapi import APIRouter, Request

router = APIRouter()
_ctx = {}
_lock = threading.Lock()
FORMATS = {'NATIVE': 'NATIVE', 'VID': 'VID', 'IMG': 'IMG', 'PROMO': 'PROMO'}
TYPES = ('IDEA', 'ITER', 'IMIT')
DESTS = {'PDP': 'PDP', 'LP1': 'LP1', 'PEELST': 'PeeLst', 'DOGLST': 'DogLst', 'AUTHLST': 'AuthLst', 'PERSLST': 'PersLst',
         'NICHELST': 'NicheLst', 'HP': 'HP', 'PRE': 'Presell', 'PRESELL': 'Presell'}
NEW_AD = re.compile(r'^C\d{3} \| ')


def parse_old(name):
    """N02_YourAirPurifier_PDP_NATIVE_IDEA_AI_V2 -> dict(dest, fmt, type, source, v)"""
    t = (name or '').split('_')
    if len(t) < 6 or not re.match(r'^V\w+$', t[-1]):
        return None
    v, src, typ, fmt, dest = t[-1], t[-2].upper(), t[-3].upper(), t[-4].upper(), t[-5].upper()
    if typ not in TYPES or fmt not in FORMATS or dest not in DESTS:
        return None
    return dict(v=v, source=src, type=typ, fmt=FORMATS[fmt], dest=DESTS[dest])


def parse_alt(name):
    """C006_CandlesDontRemoveAnything_PDP_NATIVE_V1[_ANNA]: in-house concept ads with no type/source tokens -> IDEA, INHOUSE"""
    m = re.match(r'^C\d{3}_.+?_(PDP|LISTICLE|LP1|PRE|PRESELL)_(NATIVE|VID|IMG)_(V\d+)(?:_([A-Za-z]+))?$', name or '')
    if not m:
        return None
    dest = {'LISTICLE': 'Listicle'}.get(m.group(1), DESTS.get(m.group(1), m.group(1)))
    v = m.group(3) + (' ' + m.group(4).title() if m.group(4) else '')
    return dict(v=v, source='INHOUSE', type='IDEA', fmt=m.group(2), dest=dest)


def parse_new(name):
    t = [x.strip() for x in (name or '').split('|')]
    if len(t) == 6 and re.match(r'^C\d{3}$', t[0]):
        return dict(fmt=t[1], type=t[2], source=t[3], dest=t[4], v=t[5])
    return None


def _clean(s):
    return ' '.join(str(s or '').replace('|', '/').split())


def _pt_day(iso):
    try:
        d = datetime.datetime.strptime(iso[:19], '%Y-%m-%dT%H:%M:%S')
        off = iso[19:].replace(':', '')
        if off and off[0] in '+-':
            d -= datetime.timedelta(hours=int(off[1:3]), minutes=int(off[3:5])) * (1 if off[0] == '+' else -1)
        d -= datetime.timedelta(hours=8)        # Pacific (PST; good enough for a day stamp)
        return d.strftime('%m%d')
    except Exception:
        return ''


def adset_name(code, concept, parts, day):
    j = lambda k: '+'.join(sorted({p[k] for p in parts})) or '?'
    return ' | '.join([code, _clean(concept), j('fmt'), j('type'), j('source'), day or '?'])


def ad_name(code, p):
    return ' | '.join([code, p['fmt'], p['type'], p['source'], p['dest'], p['v']])


def plan(assign=None):
    import launch as L, roadmap as R
    br = L.BRANDS['celani']
    rows = R._load()['rows']
    sets, ads_by = {}, {}
    for camp in (br['campaign'], br.get('zombie')):          # 2 paged reads per campaign instead of 2 per ad set (rate limit)
        for a in L.graph_all(f'{camp}/adsets', dict(fields='id,name,created_time', limit=500)):
            sets[a['id']] = a
        for ad in L.graph_all(f'{camp}/ads', dict(fields='id,name,adset_id', limit=1000)):
            ads_by.setdefault(ad['adset_id'], []).append(ad)
    by_code = {r.get('batch'): r for r in rows if re.match(r'^C\d{3}$', r.get('batch') or '')}
    owner = {}                                              # adset id -> C### that should own it
    for r in by_code.values():
        for a in (r.get('meta') or {}).get('adsets') or []:
            owner[a['id']] = r['batch']
    owner.update({k: v for k, v in (assign or {}).items() if v in by_code})
    out, skipped, taken = [], [], set()
    for code in sorted(by_code):
        r = by_code[code]
        for aid in [k for k, v in owner.items() if v == code]:
            a = dict(id=aid)
            info = sets.get(a['id'])
            if not info:
                continue
            ads = ads_by.get(a['id'], [])
            parts, ad_moves = [], []
            for ad in ads:
                p = parse_old(ad['name']) or parse_alt(ad['name']) or parse_new(ad['name'])
                if not p:
                    skipped.append(dict(id=ad['id'], name=ad['name'], adset=info['name']))
                    continue
                parts.append(p)
                new = ad_name(code, p)
                if new != ad['name']:
                    ad_moves.append(dict(id=ad['id'], old=ad['name'], new=new))
            new_set = adset_name(code, r.get('concept'), parts, _pt_day(info.get('created_time') or ''))
            base, k = new_set, 2
            while new_set in taken:
                new_set = f'{base} #{k}'; k += 1
            taken.add(new_set)
            seen = {}
            for x in ad_moves:
                seen[x['new']] = seen.get(x['new'], 0) + 1
                if seen[x['new']] > 1:
                    x['new'] += f" #{seen[x['new']]}"
            out.append(dict(code=code, id=a['id'], old=info['name'], new=new_set, ads=ad_moves, n_ads=len(ads)))
    return dict(adsets=out, skipped=skipped)


@router.post('/api/roadmap/rename')
async def r_rename(req: Request, apply: int = 0):
    _ctx['need'](req)
    try:
        body = await req.json()
    except Exception:
        body = {}
    import asyncio
    return await asyncio.to_thread(_rename, apply, body.get('assign') or {})


def _rename(apply, assign):
    import launch as L
    if not _lock.acquire(blocking=False):
        return dict(busy=True)
    try:
        pf = os.environ.get('ADGEN_DATA', '/data') + '/rename_plan.json'
        p = None
        if apply and not assign:
            try:
                saved = json.load(open(pf))
                if time.time() - saved.get('t', 0) < 3600:
                    p = saved                       # apply exactly the dry run that was reviewed (and spare Meta's rate limit)
            except Exception:
                pass
        if p is None or assign:
            p = plan(assign)
            p['t'] = time.time()
            json.dump(p, open(pf, 'w'))
        if not apply:
            return p
        done, errors = 0, []
        for s in p['adsets']:
            jobs = ([(s['id'], s['old'], s['new'])] if s['new'] != s['old'] else []) + [(x['id'], x['old'], x['new']) for x in s['ads']]
            for oid, old, new in jobs:
                try:
                    L.graph('POST', oid, dict(name=new))
                    done += 1
                    time.sleep(0.4)
                except Exception as e:
                    errors.append(dict(id=oid, old=old, new=new, error=str(e)[:200]))
        try:
            import adsync
            adsync.sync()
        except Exception:
            pass
        return dict(renamed=done, errors=errors, skipped=p['skipped'], adsets=[dict(old=s['old'], new=s['new']) for s in p['adsets']])
    finally:
        _lock.release()
