// Celani Studio agent: chat button bottom-right on every page (11-11). Ask for anything; it works in the background.
(function(){
  if(window.__agent)return;window.__agent=1;
  if(location.pathname.startsWith('/login')||location.pathname.startsWith('/setup'))return;
  var css=`#ag-btn{position:fixed;right:18px;bottom:18px;z-index:9998;width:52px;height:52px;border-radius:50%;border:0;cursor:pointer;
  background:linear-gradient(135deg,#5b8cff,#f39a6b);color:#fff;font-size:24px;box-shadow:0 6px 20px #0004;display:grid;place-items:center}
  #ag-btn .dot{position:absolute;top:4px;right:4px;width:12px;height:12px;border-radius:50%;background:#2fbf71;border:2px solid #fff;display:none}
  #ag-btn.busy .dot{display:block;animation:agp 1s infinite alternate}@keyframes agp{to{opacity:.3}}
  #ag-box{position:fixed;right:18px;bottom:80px;z-index:9999;width:min(420px,calc(100vw - 24px));height:min(600px,calc(100vh - 110px));
  background:var(--card,#fff);color:var(--ink,#111);border:1px solid var(--line,#ddd);border-radius:16px;box-shadow:0 12px 40px #0005;display:none;flex-direction:column;overflow:hidden;font-size:14px}
  #ag-box.on{display:flex}#ag-hd{display:flex;align-items:center;gap:8px;padding:10px 12px;border-bottom:1px solid var(--line,#ddd)}
  #ag-hd b{margin-right:auto}#ag-hd button{font-size:12px;padding:3px 8px}
  #ag-log{flex:1;overflow:auto;padding:12px;display:flex;flex-direction:column;gap:8px}
  .ag-m{max-width:88%;padding:8px 11px;border-radius:12px;white-space:pre-wrap;line-height:1.45;word-wrap:break-word}
  .ag-user{align-self:flex-end;background:#5b8cff;color:#fff}.ag-agent{align-self:flex-start;background:var(--bg,#f3f3f3)}
  .ag-step{align-self:flex-start;color:var(--mute,#777);font-size:12px}.ag-m a{color:inherit;text-decoration:underline}
  #ag-ap{margin:0 12px 8px;padding:10px;border:1px solid #f39a6b;border-radius:10px;display:none}#ag-ap .bar{display:flex;gap:8px;margin-top:8px}
  #ag-in{display:flex;gap:8px;padding:10px;border-top:1px solid var(--line,#ddd)}#ag-in textarea{flex:1;min-height:42px;max-height:140px;resize:vertical;font:inherit}
  #ag-st{font-size:12px;color:var(--mute,#777);padding:0 12px 6px}`;
  var st=document.createElement('style');st.textContent=css;document.head.appendChild(st);
  var b=document.createElement('button');b.id='ag-btn';b.title='Studio agent';b.innerHTML='<i class="ph ph-sparkle"></i><span class=dot></span>';
  var box=document.createElement('div');box.id='ag-box';
  box.innerHTML='<div id=ag-hd><b>Studio agent</b><button class=ghost id=ag-new title="Start a fresh conversation">New chat</button><button class=ghost id=ag-stop>Stop</button><button class=ghost id=ag-x>✕</button></div>'+
    '<div id=ag-log></div><div id=ag-ap></div><div id=ag-st></div><div id=ag-in><textarea id=ag-t placeholder="e.g. Write native ads for C001 to C004"></textarea><button id=ag-go>Send</button></div>';
  document.body.appendChild(b);document.body.appendChild(box);
  var $=function(id){return document.getElementById(id)},T=null,last='';
  function esc(s){return String(s==null?'':s).replace(/[&<>"]/g,function(c){return{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]})}
  function link(s){return esc(s).replace(/(^|\s)(\/[a-z][\w\-\/]*(?:[?#][\w=\-#&.]+)?)/g,'$1<a href="$2">$2</a>')}
  async function api(u,body){var r=await fetch(u,body!==undefined?{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(body)}:{});
    if(!r.ok){var t=await r.text();try{t=JSON.parse(t).detail||t}catch(e){}throw new Error(t)}return r.json()}
  function draw(d){var sig=JSON.stringify([d.msgs.length,d.state,d.pending,(d.msgs[d.msgs.length-1]||{}).text]);
    b.classList.toggle('busy',d.state=='running');
    $('ag-st').textContent=d.state=='running'?'Working… you can close this and come back.':d.state=='waiting'?'Waiting for your approval.':(d.spent?'Spent this chat: $'+d.spent.toFixed(2):'');
    if(d.pending){$('ag-ap').style.display='block';$('ag-ap').innerHTML='<b>Approve $'+d.pending.usd.toFixed(2)+'?</b><div class=mute>'+esc(d.pending.what)+'</div><div class=bar><button id=ag-yes>Approve</button><button class=ghost id=ag-no>No</button></div>';
      $('ag-yes').onclick=function(){ap(true)};$('ag-no').onclick=function(){ap(false)}}else $('ag-ap').style.display='none';
    if(sig==last)return;last=sig;
    $('ag-log').innerHTML=d.msgs.length?d.msgs.map(function(m){return '<div class="ag-m ag-'+m.role+'">'+link(m.text)+'</div>'}).join(''):
      '<div class=ag-step>Ask me to make anything in the studio while you do something else: "write native ads for C001 to C004", "outline a 4 minute drama for C002", "make the hook on this ad punchier". Anything that costs money waits for your Approve.</div>';
    $('ag-log').scrollTop=1e9}
  async function poll(){clearTimeout(T);try{var d=await api('/api/agent');draw(d);
      if(d.state=='running'||box.classList.contains('on'))T=setTimeout(poll,d.state=='running'?2500:8000)}catch(e){if(String(e.message).indexOf('login')>=0){b.style.display='none'}}}
  async function send(){var t=$('ag-t').value.trim();if(!t)return;$('ag-t').value='';
    try{draw(await api('/api/agent/send',{text:t,page:location.pathname+location.search+location.hash}));poll()}catch(e){$('ag-st').textContent=e.message}}
  async function ap(ok){try{draw(await api('/api/agent/approve',{ok:ok}));poll()}catch(e){$('ag-st').textContent=e.message}}
  b.onclick=function(){box.classList.toggle('on');if(box.classList.contains('on')){poll();$('ag-t').focus()}};
  $('ag-x').onclick=function(){box.classList.remove('on')};
  $('ag-go').onclick=send;$('ag-t').addEventListener('keydown',function(e){if(e.key=='Enter'&&!e.shiftKey){e.preventDefault();send()}});
  $('ag-stop').onclick=async function(){try{draw(await api('/api/agent/stop',{}))}catch(e){}};
  $('ag-new').onclick=async function(){try{last='';draw(await api('/api/agent/new',{}))}catch(e){$('ag-st').textContent=e.message}};
  poll();
  fetch('/api/me').then(function(r){return r.ok?r.json():null}).then(function(m){var nr=document.querySelector('header.nav .nav-r');if(!m||!nr||document.getElementById('ag-me'))return;
    var a=document.createElement('span');a.id='ag-me';a.style.cssText='font-size:13px;margin-right:8px;white-space:nowrap';a.innerHTML=(m.role=='owner'?'<a href="/costs">Costs</a> · <a href="/people">People</a> · ':'')+esc(m.user=='team'?'Team':m.name)+' · <a href="/logout">Sign out</a>';nr.prepend(a)}).catch(function(){});
})();
