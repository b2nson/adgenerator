/* 11-13 Benson: click a tab in the header -> dropdown with History -> grid of past generations, for every ad format. */
(function () {
  if (window.__hist) return; window.__hist = 1;
  const F = { '/': ['voiceover', 'Voiceover'], '/drama': ['drama', 'Drama'], '/animation': ['animation', 'Animation'], '/native': ['native', 'Native'],
    '/advertorial': ['advertorial', 'Advertorial'], '/listicle': ['listicle', 'Listicle'], '/song': ['song', 'Song'], '/yapper': ['yapper', 'Yapper'],
    '/ugc': ['yapper', 'Yapper'], '/podcast': ['podcast', 'Podcast'] };
  const css = `.hx-menu{position:fixed;z-index:9990;min-width:190px;background:var(--card,#1b1d24);color:var(--ink,inherit);border:1px solid var(--line,#3335);
border-radius:12px;padding:6px;box-shadow:0 12px 36px #0006;display:grid;gap:2px;font:14px Geist,system-ui,sans-serif}
.hx-menu a,.hx-menu button{all:unset;cursor:pointer;display:flex;gap:10px;align-items:center;padding:9px 12px;border-radius:8px}
.hx-menu a:hover,.hx-menu button:hover{background:#5b8cff1f}
.hx-menu button{color:var(--ink,#fff)!important}html[data-theme=dark] .hx-menu button{color:#fff!important}
#hx{position:fixed;inset:0;z-index:9995;background:#0009;backdrop-filter:blur(3px);display:flex;justify-content:center;align-items:flex-start;padding:4vh 16px;overflow:auto}
#hx .pn{width:min(1400px,100%);background:var(--bg,#111317);color:var(--ink,inherit);border:1px solid var(--line,#3335);border-radius:18px;padding:22px 24px;
box-shadow:0 30px 90px #000a;font:15px/1.45 Geist,system-ui,sans-serif}
#hx .hd{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin-bottom:16px}#hx h2{margin:0;font-size:24px}
#hx input{flex:1;min-width:200px;max-width:420px;font:inherit;padding:10px 12px;border-radius:10px;border:1px solid var(--line,#3335);background:var(--card,transparent);color:inherit}
#hx .x{all:unset;cursor:pointer;margin-left:auto;font-size:22px;padding:4px 10px;border-radius:8px}#hx .x:hover{background:#ffffff14}
#hx .gr{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:16px}
#hx .c{all:unset;cursor:pointer;display:flex;flex-direction:column;border:1px solid var(--line,#3335);border-radius:14px;overflow:hidden;background:var(--card,#1b1d24);transition:transform .12s,border-color .12s}
#hx .c:hover{transform:translateY(-2px);border-color:#5b8cff}
#hx .th{aspect-ratio:16/10;background:linear-gradient(135deg,#5b8cff33,#a46bff33);display:grid;place-items:center;font-size:40px;opacity:.95;overflow:hidden}
#hx .th img{width:100%;height:100%;object-fit:cover}
#hx .bd{padding:12px 14px 14px;display:grid;gap:6px}#hx .bd b{font-size:15px;line-height:1.35}
#hx .sn{font-size:13px;opacity:.72;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
#hx .mt{font-size:12px;opacity:.6;display:flex;gap:8px;flex-wrap:wrap}#hx .em{opacity:.7;padding:40px;text-align:center}`;
  const st = document.createElement('style'); st.textContent = css; document.head.appendChild(st);
  const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const ago = t => { const s = Date.now() / 1000 - t; if (s < 3600) return Math.max(1, Math.round(s / 60)) + ' min ago'; if (s < 86400) return Math.round(s / 3600) + ' h ago';
    if (s < 86400 * 7) return Math.round(s / 86400) + ' d ago'; return new Date(t * 1000).toLocaleDateString(undefined, { month: 'short', day: 'numeric' }); };
  let menu = null;
  const close = () => { if (menu) { menu.remove(); menu = null; } };
  function openMenu(a, href, fmt, name) {
    close(); const r = a.getBoundingClientRect();
    menu = document.createElement('div'); menu.className = 'hx-menu';
    menu.innerHTML = `<a href="${href}"><i class="ph ph-arrow-square-out"></i>Open ${esc(name)}</a>` +
      (fmt === 'native' ? `<a href="/iterations"><i class="ph ph-copy-simple"></i>Iterations</a>` : '') +
      `<button type="button"><i class="ph ph-clock-counter-clockwise"></i>History</button>`;
    menu.style.left = Math.min(innerWidth - 210, r.left) + 'px'; menu.style.top = (r.bottom + 6) + 'px';
    menu.querySelector('button').onclick = e => { e.stopPropagation(); close(); show(fmt, name); };
    document.body.appendChild(menu);
  }
  async function show(fmt, name) {
    let o = document.getElementById('hx'); if (o) o.remove();
    o = document.createElement('div'); o.id = 'hx';
    o.innerHTML = `<div class="pn"><div class="hd"><h2>${esc(name)} history</h2><input placeholder="Search titles and copy"><button class="x" title="Close">✕</button></div><div class="gr"><div class="em">Loading…</div></div></div>`;
    document.body.appendChild(o); document.body.style.overflow = 'hidden';
    const shut = () => { o.remove(); document.body.style.overflow = ''; };
    o.querySelector('.x').onclick = shut; o.addEventListener('click', e => { if (e.target === o) shut(); });
    let L = [];
    try { const r = await fetch('/api/history/' + fmt, { credentials: 'same-origin' }); L = await r.json(); if (!r.ok) throw new Error(L.detail || r.status); }
    catch (e) { o.querySelector('.gr').innerHTML = `<div class="em">Couldn't load the history (${esc(e.message || e)}).</div>`; return; }
    const icon = { voiceover: 'ph-microphone', drama: 'ph-film-slate', animation: 'ph-magic-wand', native: 'ph-newspaper', advertorial: 'ph-article',
      listicle: 'ph-list-numbers', song: 'ph-music-notes', yapper: 'ph-user-focus', podcast: 'ph-microphone-stage' }[fmt] || 'ph-file';
    const draw = q => {
      const s = (q || '').toLowerCase().trim(), l = s ? L.filter(x => (x.title + ' ' + x.snippet).toLowerCase().includes(s)) : L;
      o.querySelector('.gr').innerHTML = l.length ? l.map(x => `<a class="c" href="${esc(x.url)}"><div class="th">${x.thumb ? `<img loading="lazy" src="${esc(x.thumb)}" alt="" onerror="this.replaceWith(Object.assign(document.createElement('i'),{className:'ph ${icon}'}))">` : `<i class="ph ${icon}"></i>`}</div>
        <div class="bd"><b>${esc(x.title)}</b><div class="sn">${esc(x.snippet)}</div><div class="mt"><span>${ago(x.updated || x.t)}</span>${x.stat ? '<span>· ' + esc(x.stat) + '</span>' : ''}</div></div></a>`).join('')
        : `<div class="em">${s ? 'Nothing matches.' : 'Nothing made in ' + esc(name) + ' yet.'}</div>`;
      o.querySelectorAll('.c').forEach(c => c.addEventListener('click', e => {
        const u = new URL(c.href); if (u.pathname === location.pathname && u.hash && u.search === location.search) { e.preventDefault(); location.href = c.href; location.reload(); }
      }));
    };
    draw(); const inp = o.querySelector('input'); inp.oninput = () => draw(inp.value); inp.focus();
  }
  function wire() {
    const nav = document.querySelector('header.nav nav'); if (!nav) return;
    nav.querySelectorAll('a').forEach(a => {
      const href = a.getAttribute('href'), f = F[href]; if (!f || a.dataset.hx) return; a.dataset.hx = 1;
      a.addEventListener('click', e => { if (e.metaKey || e.ctrlKey || e.shiftKey) return; e.preventDefault(); e.stopPropagation();
        if (menu && menu.dataset.for === href) return close(); openMenu(a, href, f[0], f[1]); menu.dataset.for = href; });
    });
  }
  document.addEventListener('click', e => { if (menu && !menu.contains(e.target)) close(); });
  document.addEventListener('keydown', e => { if (e.key === 'Escape') { close(); const o = document.getElementById('hx'); if (o) { o.remove(); document.body.style.overflow = ''; } } });
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', () => setTimeout(wire, 50)); else setTimeout(wire, 50);
  window.addEventListener('load', wire);
})();
