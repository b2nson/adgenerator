// Celani Studio: mark the current page in the nav, reveal cards as they scroll in.
(function(){
  var p=location.pathname.replace(/\/$/,'')||'/';
  var nav=document.querySelector('header.nav nav');
  if(nav&&!nav.querySelector('a[href="/advertorial"]')){   // 11-11: Advertorial + Listicle tabs, added once here instead of in every page's nav
    var na=nav.querySelector('a[href="/native"]');if(na){var mk=function(h,i,t){var x=document.createElement('a');x.href=h;x.innerHTML='<i class="ph '+i+'"></i>'+t;return x};
      na.after(mk('/advertorial','ph-article','Advertorial'));nav.querySelector('a[href="/advertorial"]').after(mk('/listicle','ph-list-numbers','Listicle'))}}
  if(nav&&!nav.querySelector('a[href="/learned"]')){   // 11-13: Learned rules page (edit-learning loop)
    var rs2=nav.querySelector('a[href="/research"]');if(rs2){var lr=document.createElement('a');lr.href='/learned';lr.innerHTML='<i class="ph ph-graduation-cap"></i>Learned';rs2.after(lr)}}
  if(nav&&!nav.querySelector('a[href="/avatars"]')){   // 11-13: Avatar files page, next to Research
    var rs=nav.querySelector('a[href="/research"]');if(rs){var av=document.createElement('a');av.href='/avatars';av.innerHTML='<i class="ph ph-identification-card"></i>Avatars';rs.after(av)}}
  if(nav){
    // one clean row: the ad makers inline, the tools under "More"
    var TOOLS=['/multiplier','/research','/launch'],tools=[];
    nav.querySelectorAll('a').forEach(function(a){if(TOOLS.indexOf(a.getAttribute('href'))>=0)tools.push(a)});
    if(tools.length){
      var dd=document.createElement('div');dd.className='nav-more';
      var on=tools.filter(function(a){return a.getAttribute('href')===p})[0];
      dd.innerHTML='<button type="button" class="nav-more-b'+(on?' on':'')+'">'+(on?on.innerHTML:'<i class="ph ph-dots-three-circle"></i>More')+'<i class="ph ph-caret-down" style="font-size:11px"></i></button><div class="nav-menu"></div>';
      tools.forEach(function(a){dd.lastChild.appendChild(a)});
      nav.appendChild(dd);
      var b=dd.firstChild;b.onclick=function(e){e.stopPropagation();dd.classList.toggle('open')};
      document.addEventListener('click',function(){dd.classList.remove('open')});
    }
    nav.querySelectorAll('a').forEach(function(a){if(a.getAttribute('href')===p)a.classList.add('on')});
  }
  // balances: one small pill that opens the details, settings as a gear
  var nr=document.querySelector('header.nav .nav-r'),chips=nr?nr.querySelectorAll('.chip'):[];
  if(nr&&chips.length>1){
    var w=document.createElement('div');w.className='nav-stat';
    w.innerHTML='<button type="button" class="nav-stat-b"><span class="dot"></span><span class="t">…</span></button><div class="nav-menu"></div>';
    chips.forEach(function(c){w.lastChild.appendChild(c)});
    nr.insertBefore(w,nr.firstChild);
    var t=w.querySelector('.t');
    function sum(){var k=(document.getElementById('c-kie')||{}).textContent||'',e=(document.getElementById('c-el')||{}).textContent||'';
      var km=k.match(/\$[\d.,]+/),em=e.match(/([\d,]+)\s*credits/),parts=[];
      if(km)parts.push('Kie '+km[0]);if(em){var n=+em[1].replace(/,/g,'');parts.push('EL '+(n>=1000?Math.round(n/1000)+'k':n))}
      t.textContent=parts.join(' · ')||'Balances';w.firstChild.title=Array.prototype.map.call(w.querySelectorAll('.chip'),function(c){return c.textContent}).join('\n')}
    sum();new MutationObserver(sum).observe(w.lastChild,{subtree:true,childList:true,characterData:true});
    w.firstChild.onclick=function(e){e.stopPropagation();w.classList.toggle('open')};
    document.addEventListener('click',function(){w.classList.remove('open')});
    var sb=nr.querySelector('button.ghost.small');if(sb&&/Settings/.test(sb.textContent)){sb.classList.add('nav-gear');sb.title='Settings';sb.innerHTML='<i class="ph ph-gear-six"></i>'}
  }
})();

// closing any popup stops every video and sound inside it (no audio keeps playing after you exit a clip)
document.addEventListener('close',function(e){var d=e.target;if(!d||!d.querySelectorAll)return;
  d.querySelectorAll('video,audio').forEach(function(v){try{v.pause()}catch(_){}})},true);


// ---------- 2026-11-08: theme, toasts, small quality-of-life ----------
(function(){
  var KEY='celani-theme',root=document.documentElement;
  function cur(){return root.dataset.theme==='dark'?'dark':'light'}
  function apply(t){if(t==='dark')root.dataset.theme='dark';else delete root.dataset.theme;try{localStorage.setItem(KEY,t)}catch(e){}
    var b=document.querySelector('.nav-theme');if(b){b.innerHTML='<i class="ph ph-'+(t==='dark'?'sun':'moon')+'"></i>';b.title=t==='dark'?'Light mode':'Dark mode'}}
  // the theme toggle: one deliberate moment, a circle that opens from the button
  var nr=document.querySelector('header.nav .nav-r');
  if(nr&&!nr.querySelector('.nav-theme')){
    var b=document.createElement('button');b.type='button';b.className='nav-theme';nr.appendChild(b);apply(cur());
    b.onclick=function(){var next=cur()==='dark'?'light':'dark';
      var still=matchMedia('(prefers-reduced-motion: reduce)').matches;
      if(!document.startViewTransition||still){apply(next);return}
      var r=b.getBoundingClientRect(),x=r.left+r.width/2,y=r.top+r.height/2,R=Math.hypot(Math.max(x,innerWidth-x),Math.max(y,innerHeight-y));
      document.startViewTransition(function(){apply(next)}).ready.then(function(){
        root.animate({clipPath:['circle(0px at '+x+'px '+y+'px)','circle('+R+'px at '+x+'px '+y+'px)']},
          {duration:420,easing:'cubic-bezier(.77,0,.175,1)',pseudoElement:'::view-transition-new(root)'})})};
  }
  // follow the system setting until the person picks one
  try{if(!localStorage.getItem(KEY))matchMedia('(prefers-color-scheme: dark)').addEventListener('change',function(e){if(!localStorage.getItem(KEY)){if(e.matches)root.dataset.theme='dark';else delete root.dataset.theme}})}catch(e){}

  // toasts instead of the browser's alert box (alert never blocked anything we rely on)
  var box;function toast(msg,kind,ms){msg=String(msg==null?'':msg);if(!box){box=document.createElement('div');box.className='toasts';box.setAttribute('role','status');box.setAttribute('aria-live','polite');document.body.appendChild(box)}
    kind=kind||(/fail|error|could not|can't|cannot|not enough|no clips|missing|denied|invalid|went wrong/i.test(msg)?'bad':'');
    var t=document.createElement('div');t.className='toast '+kind;
    t.innerHTML='<i class="ph ph-'+(kind==='bad'?'warning-circle':kind==='ok'?'check-circle':'info')+'"></i><div></div>';t.lastChild.textContent=msg;
    box.appendChild(t);while(box.children.length>4)box.firstChild.remove();
    var gone=false;function close(){if(gone)return;gone=true;t.classList.add('out');setTimeout(function(){t.remove()},220)}
    t.onclick=close;setTimeout(close,ms||Math.min(12000,3200+msg.length*45));return t}
  window.toast=toast;
  window.alert=function(m){toast(m)};

  // a clip that just arrived on the storyboard settles in (only new ones, never the whole board on redraw)
  var seen=null;
  function mark(){var tiles=document.querySelectorAll('.clip img[src^="/thumb/"]');var ids=new Set();
    tiles.forEach(function(im){var id=im.getAttribute('src').slice(7);ids.add(id);if(seen&&!seen.has(id))im.closest('.clip').classList.add('new')});seen=ids}
  var sbEl=document.getElementById('sb');if(sbEl){new MutationObserver(function(){requestAnimationFrame(mark)}).observe(sbEl,{childList:true,subtree:true});mark()}

  // Escape closes the open menu
  document.addEventListener('keydown',function(e){if(e.key==='Escape')document.querySelectorAll('header.nav .open').forEach(function(x){x.classList.remove('open')})});
})();
// 11-11: the Studio agent button on every page, even pages that don't list agent.js
(function(){if(!document.querySelector('script[src*="/static/agent.js"]')){var x=document.createElement('script');x.src='/static/agent.js?v=1';x.defer=true;document.body.appendChild(x)}})();
