"""11-16 Benson: "i wanna make sure this is synced with my ads manager. some ads got some sales which is good signal"

Links every Concept Roadmap row to its ad sets in the main campaign (and Zombie) and pulls their results from Meta:
spend, purchases, revenue, ROAS, CTR (link) and CPC (link), lifetime since launch plus today.
- Links come from the launcher's own record (which concept each launched ad set belongs to); anything launched another way is
  matched by name (ad set "N06_ItWasNeverTheLitter" -> concept "It Was Never The Litter").
- A launched concept gets its launch date and status Testing filled in (review = launch + 5 days, as always).
- The verdict (Winning / Losing / No Spend) stays Benson's call; this only shows the numbers next to it.
Runs every 2 hours in the background and on demand (Sync now)."""
import os, re, json, glob, time, datetime, threading
from fastapi import APIRouter, Request

router = APIRouter()
_ctx = {}
DATA = os.environ.get('ADGEN_DATA', '/data')
STATE = DATA + '/adsync.json'
_run_lock = threading.Lock()
PURCHASE = ('offsite_conversion.fb_pixel_purchase', 'purchase', 'omni_purchase')


def _pascal(t):
    return ''.join(w[:1].upper() + w[1:] for w in re.findall(r'[A-Za-z0-9]+', t or '')).lower()


def _act(lst, kinds=PURCHASE):
    for k in kinds:
        for a in lst or []:
            if a.get('action_type') == k:
                return float(a.get('value') or 0)
    return 0.0


def _launch_links():
    """adset_id -> roadmap row id, from every launch the app made"""
    out = {}
    for p in glob.glob(DATA + '/launch/*/job.json'):
        try:
            j = json.load(open(p))
        except Exception:
            continue
        req = j.get('request') or {}
        cid = {str(g.get('gid')): g.get('concept_id') for g in (req.get('groups_n') or req.get('groups') or []) if g.get('concept_id')}
        for s in j.get('sets') or []:
            if s.get('adset_id') and cid.get(str(s.get('gid'))):
                out[s['adset_id']] = cid[str(s['gid'])]
    return out


def _insights(L, campaign, preset):
    rows = L.graph_all(f'{campaign}/insights', dict(level='adset', date_preset=preset, limit=500,
                                                       fields='adset_id,spend,impressions,inline_link_clicks,inline_link_click_ctr,'
                                                              'cost_per_inline_link_click,actions,action_values'))
    out = {}
    for r in rows:
        out[r['adset_id']] = dict(spend=float(r.get('spend') or 0), impressions=int(r.get('impressions') or 0),
                                  link_clicks=int(r.get('inline_link_clicks') or 0), purchases=_act(r.get('actions')),
                                  revenue=_act(r.get('action_values')))
    return out


def _sum(xs):
    t = dict(spend=0.0, impressions=0, link_clicks=0, purchases=0.0, revenue=0.0)
    for x in xs:
        for k in t:
            t[k] += x.get(k) or 0
    t['purchases'] = int(round(t['purchases']))
    t['roas'] = round(t['revenue'] / t['spend'], 2) if t['spend'] else None
    t['cpa'] = round(t['spend'] / t['purchases'], 2) if t['purchases'] else None
    t['ctr_link'] = round(t['link_clicks'] / t['impressions'] * 100, 2) if t['impressions'] else None
    t['cpc_link'] = round(t['spend'] / t['link_clicks'], 2) if t['link_clicks'] else None
    t['spend'], t['revenue'] = round(t['spend'], 2), round(t['revenue'], 2)
    return t


def sync():
    import launch as L, roadmap as R
    if not _run_lock.acquire(blocking=False):
        return dict(busy=True)
    try:
        br = L.BRANDS['celani']
        camps = [(br['campaign'], 'main'), (br.get('zombie'), 'zombie')]
        adsets, ads_n, life, today = {}, {}, {}, {}
        for camp, where in camps:
            if not camp:
                continue
            for a in L.graph_all(f'{camp}/adsets', dict(fields='id,name,effective_status,status,start_time,created_time', limit=500)):
                a['where'] = where
                adsets[a['id']] = a
            for ad in L.graph_all(f'{camp}/ads', dict(fields='adset_id,effective_status', limit=1000)):
                ads_n[ad['adset_id']] = ads_n.get(ad['adset_id'], 0) + 1
            life.update(_insights(L, camp, 'maximum'))
            today.update(_insights(L, camp, 'today'))
        links = _launch_links()
        linked = done = 0
        with R._lock:
            d = R._load()
            by_name, by_code = {}, {}
            for r in d['rows']:
                if re.match(r'^C\d{3}$', r.get('batch') or ''):
                    by_code[r['batch'].lower()] = r['id']
                k = _pascal(r.get('concept'))
                if k:
                    by_name.setdefault(k, r['id'])
            per_row = {}
            for aid, a in adsets.items():
                m = re.match(r'^(C\d{3})\s*\|', a['name'])              # 11-17 concept-first names: "C002 | ..." win
                rid = by_code.get(m.group(1).lower()) if m else None
                rid = rid or links.get(aid)
                if not rid:
                    m = re.match(r'^([A-Z]{1,3}\d{1,3})_(.+)$', a['name'])
                    if m:                                         # "C008_..." is that roadmap code; "N06_ItWas..." matches by concept name
                        rid = by_code.get(m.group(1).lower()) or by_name.get(re.sub(r'[^a-z0-9]', '', m.group(2).lower()))
                if rid:
                    per_row.setdefault(rid, []).append(aid)
            now = datetime.datetime.utcnow().isoformat(timespec='seconds') + 'Z'
            for r in d['rows']:
                ids = per_row.get(r['id'])
                if not ids:
                    r.pop('meta', None)                       # its ad sets moved to another batch (or were never launched)
                    continue
                linked += 1
                sets = sorted((adsets[i] for i in ids), key=lambda a: a.get('start_time') or a.get('created_time') or '')
                first = (sets[0].get('start_time') or sets[0].get('created_time') or '')[:10]
                live = [a for a in sets if a.get('effective_status') == 'ACTIVE']
                r['meta'] = dict(adsets=[dict(id=a['id'], name=a['name'], status=a.get('effective_status'), where=a['where'],
                                              ads=ads_n.get(a['id'], 0)) for a in sets],
                                 ads=sum(ads_n.get(i, 0) for i in ids), live=bool(live),
                                 life=_sum([life.get(i, {}) for i in ids]), today=_sum([today.get(i, {}) for i in ids]), synced=now)
                # 11-17 Benson: "this needs to be filled out" -> Ad Format from the ad set names when blank
                fm = {'NATIVE': 'Native', 'IMG': 'Static'}
                got = []
                for a in sets:
                    t = [x.strip() for x in a['name'].split('|')]
                    for f in (t[2].split('+') if len(t) >= 6 else []):
                        if fm.get(f) and fm[f] not in got:
                            got.append(fm[f])
                cur = [x.strip() for x in str(r.get('format') or '').split(',') if x.strip()]
                if got and all(x in ('Native', 'Static') for x in cur):   # blank or auto-filled: keep it in step with the ad sets
                    r['format'] = ', '.join(got)
                if first and not r.get('launch'):
                    r['launch'] = first
                if r.get('status') in ('', 'Working') and first:
                    r['status'] = 'Testing'
                R._derive(r, relaunch=not str(r.get('week') or '').strip())
                done += 1
            R._save(d)
        unlinked = [dict(id=a['id'], name=a['name'], status=a.get('effective_status'))
                    for aid, a in adsets.items() if not any(aid in v for v in per_row.values()) and a['where'] == 'main'
                    and a.get('effective_status') in ('ACTIVE', 'PAUSED') and (life.get(aid) or {}).get('spend')]
        st = dict(t=time.time(), linked=linked, adsets=len(adsets), unlinked=unlinked[:60], error=None)
        json.dump(st, open(STATE, 'w'))
        return st
    except Exception as e:
        st = dict(t=time.time(), error=str(e)[:300])
        try:
            old = json.load(open(STATE))
            old.update(error=st['error'], t_error=st['t'])
            json.dump(old, open(STATE, 'w'))
        except Exception:
            json.dump(st, open(STATE, 'w'))
        return st
    finally:
        _run_lock.release()


def _loop():
    time.sleep(90)
    while True:
        try:
            sync()
        except Exception as e:
            print('[adsync]', e, flush=True)
        time.sleep(2 * 3600)


def start():
    threading.Thread(target=_loop, daemon=True).start()


@router.post('/api/roadmap/sync')
def r_sync(req: Request):
    _ctx['need'](req)
    return sync()


@router.get('/api/roadmap/sync')
def r_state(req: Request):
    _ctx['need'](req)
    try:
        return json.load(open(STATE))
    except Exception:
        return dict(t=None)
