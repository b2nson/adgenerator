/* 11-12 Benson: "everytime i highlight anywhere in the ad generator the icon and text box suggestion editor should pop up."
   Global highlight -> wand -> "tell AI what to change". Text boxes and editable areas get the change applied in place
   (Cmd+Z / Undo work); highlighted read-only text gets a rewrite you can copy. */
(function () {
  if (window.__fxg) return; window.__fxg = 1;
  const css = `#fxg-pin{position:fixed;z-index:9998;width:34px;height:34px;padding:0;border-radius:99px;background:#5b8cff;color:#fff;border:0;
box-shadow:0 4px 14px #0004;display:grid;place-items:center;font-size:17px;cursor:pointer;line-height:1}
#fxg-box{position:fixed;z-index:9999;width:min(420px,92vw);background:var(--card,#1b1d24);color:var(--ink,inherit);border:1px solid var(--line,#3335);
border-radius:14px;padding:12px;box-shadow:0 12px 40px #0006;display:grid;gap:8px;font:14px/1.4 Geist,system-ui,sans-serif}
#fxg-box{max-height:calc(100vh - 16px);overflow:auto}#fxg-pin.fxh,#fxg-box.fxh,#fxg-box .fxh{display:none}#fxg-sel{font-size:12px;opacity:.75;max-height:90px;overflow:auto;border-left:3px solid #5b8cff;padding-left:8px;white-space:pre-wrap}
#fxg-ask{min-height:64px;width:100%;box-sizing:border-box;font:inherit;padding:8px;border-radius:8px;border:1px solid var(--line,#3335);background:var(--bg,transparent);color:inherit;resize:vertical}
#fxg-opts{display:grid;gap:6px;max-height:300px;overflow:auto}#fxg-opts button.o{all:unset;cursor:pointer;white-space:pre-wrap;font-size:14px;line-height:1.45;border:1px solid var(--line,#3335);border-radius:10px;padding:8px 10px}#fxg-opts button.o:hover{border-color:#5b8cff;background:#5b8cff14}#fxg-opts button.o.on{border-color:#5b8cff;box-shadow:0 0 0 1px #5b8cff}#fxg-out{white-space:pre-wrap;font-size:13px;max-height:220px;overflow:auto;border:1px dashed #5b8cff88;border-radius:8px;padding:8px}
#fxg-box .fxr{display:flex;gap:8px;align-items:center;flex-wrap:wrap}#fxg-box button{font:inherit;font-size:13px;padding:6px 12px;border-radius:8px;border:0;
background:#5b8cff;color:#fff;cursor:pointer}#fxg-box button.g{background:transparent;color:inherit;border:1px solid var(--line,#3335)}
#fxg-box button:disabled{opacity:.6}#fxg-msg{font-size:12px;opacity:.8}#fxg-msg .bad{color:#ff6b6b;opacity:1}`;
  const st = document.createElement('style'); st.textContent = css; document.head.appendChild(st);
  const pin = document.createElement('button'); pin.id = 'fxg-pin'; pin.className = 'fxh'; pin.title = 'Change this with AI';
  pin.innerHTML = '<i class="ph ph-magic-wand"></i>'; if (!document.querySelector('link[href*="phosphor"],script[src*="phosphor"]')) pin.textContent = '✨';
  const box = document.createElement('div'); box.id = 'fxg-box'; box.className = 'fxh';
  box.innerHTML = `<div class="fxr"><b>Change this with AI</b><span style="margin-left:auto"></span><button class="g" data-x>✕</button></div>
<div id="fxg-sel"></div><textarea id="fxg-ask" placeholder="What should change? (optional) e.g. make it punchier, say it like a 63 year old would, cut it in half. Leave empty for 3 punchier takes."></textarea>
<div class="fxr"><button id="fxg-go">✨ Give me 3 options</button><button class="g fxh" id="fxg-undo">Undo</button><button class="g fxh" id="fxg-copy">Copy</button><span id="fxg-msg"></span></div>
<div id="fxg-opts" class="fxh"></div><div id="fxg-out" class="fxh"></div>`;
  const mount = () => { document.body.appendChild(pin); document.body.appendChild(box); };
  document.body ? mount() : document.addEventListener('DOMContentLoaded', mount);
  const q = id => box.querySelector(id);
  let S = null, lastPt = null, undo = null, busy = false;
  const esc = s => String(s).replace(/[&<>]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
  const isField = el => el && ((el.tagName === 'TEXTAREA') || (el.tagName === 'INPUT' && /^(text|search|url|)$/i.test(el.type || '')));
  const where = el => { try {
      const c = el.closest('section,.card,.sec,.slot,details,form') || el.parentElement;
      const h = c && c.querySelector('h1,h2,h3,.lbl,label'); const lb = el.id && document.querySelector(`label[for="${el.id}"]`);
      return [document.title, h && h.textContent.trim(), lb && lb.textContent.trim(), el.placeholder].filter(Boolean).join(' / ').slice(0, 200);
    } catch (e) { return document.title; } };
  function hide() { pin.classList.add('fxh'); }
  function place(r) {
    const x = Math.min(innerWidth - 46, (lastPt && Date.now() - lastPt.t < 1500 ? lastPt.x : r.right) + 10);
    const y = Math.max(8, Math.min(innerHeight - 44, (lastPt && Date.now() - lastPt.t < 1500 ? lastPt.y : r.top) - 42));
    pin.style.left = x + 'px'; pin.style.top = y + 'px'; pin.classList.remove('fxh');
  }
  function check() {
    if (busy || !box.isConnected) return;
    const el = document.activeElement;
    if (box.contains(el)) return;
    if (isField(el) && !el.readOnly && !el.disabled) {
      if (document.getElementById('fxpin') && el.matches('textarea.prompt')) return hide();
      if (document.getElementById('fixpin') && el.matches('#copy, .btx, #lines input')) return hide();   // Native copy and Yapper/Podcast lines have their own 3-version wand   // the Drama prompt has its own wand
      const a = el.selectionStart, z = el.selectionEnd;
      if (a == null || z - a < 3) return hide();
      S = { kind: 'field', el, a, z, text: el.value, sel: el.value.slice(a, z), where: where(el) };
      return place(el.getBoundingClientRect());
    }
    const s = window.getSelection();
    if (!s || s.isCollapsed || s.rangeCount === 0) return hide();
    const rg = s.getRangeAt(0), txt = s.toString();
    if (txt.trim().length < 3 || box.contains(rg.commonAncestorContainer) || pin.contains(rg.commonAncestorContainer)) return hide();
    const host = (rg.commonAncestorContainer.nodeType === 1 ? rg.commonAncestorContainer : rg.commonAncestorContainer.parentElement);
    const ce = host && host.closest('[contenteditable=""],[contenteditable="true"]');
    const ctxEl = ce || (host && host.closest('section,.card,article,.sec,main')) || document.body;
    const full = ctxEl.innerText || txt, i = full.indexOf(txt);
    S = { kind: ce ? 'ce' : 'read', range: rg.cloneRange(), ce, sel: txt, text: i >= 0 ? full : txt, a: i >= 0 ? i : 0, z: i >= 0 ? i + txt.length : txt.length,
      where: where(host || document.body) };
    place(rg.getBoundingClientRect());
  }
  let tm = null; const soon = () => { clearTimeout(tm); tm = setTimeout(check, 180); };
  document.addEventListener('mouseup', e => { if (!box.contains(e.target) && e.target !== pin) { lastPt = { x: e.clientX, y: e.clientY, t: Date.now() }; soon(); } });
  document.addEventListener('touchend', e => { const t = e.changedTouches[0]; if (t && !box.contains(e.target)) { lastPt = { x: t.clientX, y: t.clientY, t: Date.now() }; } soon(); });
  document.addEventListener('keyup', e => { if (e.shiftKey || ((e.metaKey || e.ctrlKey) && e.key === 'a')) soon(); });
  document.addEventListener('selectionchange', () => { if (!pin.classList.contains('fxh') || (lastPt && Date.now() - lastPt.t < 600)) soon(); });
  document.addEventListener('mousedown', e => { if (!box.contains(e.target) && e.target !== pin && !box.classList.contains('fxh') && !busy) box.classList.add('fxh'); });
  pin.addEventListener('mousedown', e => e.preventDefault());
  pin.addEventListener('click', () => {
    if (!S) return; hide();
    q('#fxg-sel').textContent = S.sel.length > 600 ? S.sel.slice(0, 600) + '…' : S.sel;
    undo = null; S.sel0 = S.sel; q('#fxg-ask').value = ''; q('#fxg-go').textContent = '✨ Give me 3 options'; q('#fxg-msg').textContent = S.kind === 'read' ? "This text isn't editable here, so you'll get a version to copy." : '';
    ['#fxg-out', '#fxg-undo', '#fxg-copy', '#fxg-opts'].forEach(k => q(k).classList.add('fxh'));
    box.style.left = Math.max(8, Math.min(innerWidth - 440, parseFloat(pin.style.left) - 200)) + 'px';
    box.style.top = Math.max(8, Math.min(innerHeight - 340, parseFloat(pin.style.top) + 42)) + 'px';
    box.classList.remove('fxh'); q('#fxg-ask').focus();
  });
  box.querySelector('[data-x]').onclick = () => box.classList.add('fxh');
  q('#fxg-ask').addEventListener('keydown', e => { if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) go(); if (e.key === 'Escape') box.classList.add('fxh'); });
  q('#fxg-go').onclick = go;
  q('#fxg-copy').onclick = () => { navigator.clipboard && navigator.clipboard.writeText(q('#fxg-out').textContent); q('#fxg-msg').textContent = 'Copied.'; };
  q('#fxg-undo').onclick = () => {
    if (!undo) return;
    if (undo.el) { undo.el.focus(); undo.el.value = undo.v; fire(undo.el); }
    else if (undo.ce) { undo.ce.innerHTML = undo.v; fire(undo.ce); }
    undo = null; q('#fxg-undo').classList.add('fxh'); q('#fxg-opts').querySelectorAll('.o').forEach(x => x.classList.remove('on')); q('#fxg-msg').textContent = 'Undone.';
  };
  function fire(el) { el.dispatchEvent(new Event('input', { bubbles: true })); el.dispatchEvent(new Event('change', { bubbles: true })); }
  async function go() {
    const ask = q('#fxg-ask').value.trim(); if (!S || busy) return; if (S.sel0 == null) S.sel0 = S.sel;
    const b = q('#fxg-go'); busy = true; b.disabled = true; b.textContent = 'Rewriting…'; q('#fxg-msg').textContent = '';
    try {
      const r = await fetch('/api/fx/edit', { method: 'POST', credentials: 'same-origin', headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ text: S.text, start: S.a, end: S.z, ask, where: S.where }) });
      const d = await r.json(); if (!r.ok) throw new Error(d.detail || ('Error ' + r.status));
      const note = d.note ? ' Also consider: ' + d.note : '';
      const o = q('#fxg-opts'); o.innerHTML = ''; o.classList.remove('fxh');
      (d.options || [d.text]).forEach((t, i) => { const bt = document.createElement('button'); bt.className = 'o'; bt.textContent = t;
        bt.onclick = () => { o.querySelectorAll('.o').forEach(x => x.classList.remove('on')); bt.classList.add('on'); apply(t, note); }; o.appendChild(bt); });
      fit();
      q('#fxg-msg').textContent = S.kind === 'read' ? 'Click one to copy it.' + note : 'Click one to use it.' + note;
    } catch (e) { q('#fxg-msg').innerHTML = '<span class="bad">' + esc(e.message || e) + '</span>'; }
    finally { busy = false; b.disabled = false; b.textContent = '✨ Give me 3 more'; }
  }
  try { new ResizeObserver(() => { if (!box.classList.contains('fxh')) fit(); }).observe(box); } catch (e) {}
  function fit() { const h = box.offsetHeight; const t = parseFloat(box.style.top) || 8; if (t + h > innerHeight - 8) box.style.top = Math.max(8, innerHeight - h - 8) + 'px'; }
  function apply(t, note) {
    try {
      if (S.kind === 'field') {
        const el = S.el;
        if (undo && undo.el === el && undo.applied) { el.value = undo.v; }            // switching options: start from the original again
        else undo = { el, v: el.value };
        if (el.value.slice(S.a, S.z) !== S.sel0) throw new Error('That text changed while I was rewriting. Highlight it again.');
        el.focus(); el.setSelectionRange(S.a, S.z);
        if (!document.execCommand('insertText', false, t)) { el.setRangeText(t, S.a, S.z, 'end'); }
        fire(el); el.setSelectionRange(S.a, S.a + t.length); undo.applied = true;
        q('#fxg-undo').classList.remove('fxh'); q('#fxg-msg').textContent = 'Using that one. Click another to swap.' + note;
      } else if (S.kind === 'ce') {
        if (!undo || !undo.ce) undo = { ce: S.ce, v: S.ce.innerHTML }; else S.ce.innerHTML = undo.v;
        const s = getSelection(); s.removeAllRanges(); s.addRange(S.range);
        if (!document.execCommand('insertText', false, t)) { S.range.deleteContents(); S.range.insertNode(document.createTextNode(t)); }
        fire(S.ce); q('#fxg-undo').classList.remove('fxh'); q('#fxg-msg').textContent = 'Using that one.' + note;
      } else { navigator.clipboard && navigator.clipboard.writeText(t); q('#fxg-msg').textContent = 'Copied.'; }
    } catch (e) { q('#fxg-msg').innerHTML = '<span class="bad">' + esc(e.message || e) + '</span>'; }
  }
})();
