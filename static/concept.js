// Celani Studio: pick a concept from the Concept Roadmap on any tab. It fills the tab's fields from the
// concept's stored brief (avatar, angle, awareness, real customer words, failed solutions, watch-outs) and,
// when the creative is rendered or launched, writes the format and creator back to the roadmap (one row per creative).
(function(){
  var P=location.pathname.replace(/\/$/,'')||'/';
  var AW={'unaware':'unaware','problem aware':'problem','solution aware':'solution','product aware':'product','most aware':'most'};
  function aw(v){return AW[String(v||'').toLowerCase().trim()]||'problem'}
  function animFmt(){var s=document.getElementById('astyle');return s&&s.value==='clay'?'Claymation':'Pixar'}
  var TABS={
    '/':{fmt:'Voiceover',done:'#b-render',fill:function(c,t){setSel('sg-avatar',c.avatar);setSel('sg-aware',aw(c.awareness));setVal('sg-angle',t.brief);setVal('sg-emo',c.emotion)}},
    '/drama':{fmt:'Drama',done:'#b-st',fill:function(c,t){setVal('brief',t.story)}},
    '/scenes':{fmt:'Drama',done:'#b-st',fill:function(c,t){setVal('brief',t.story)}},
    '/animation':{fmt:animFmt,done:'[onclick^="renderGo"]',fill:function(c,t){setSel('r-avatar',c.avatar);setSel('r-aware',aw(c.awareness));setVal('r-emo',c.emotion);setVal('r-angle',t.brief)}},
    '/pixar':{fmt:animFmt,done:'[onclick^="renderGo"]',fill:function(c,t){setSel('r-avatar',c.avatar);setSel('r-aware',aw(c.awareness));setVal('r-emo',c.emotion);setVal('r-angle',t.brief)}},
    '/native':{fmt:'Native',done:'#b-write',fill:function(c,t){setSel('avatar',c.avatar);setVal('focus',t.brief)}},
    '/advertorial':{fmt:'Advertorial',done:'#b-write',fill:function(c,t){setSel('avatar',c.avatar);setVal('focus',t.brief);setSel('awareness',aw(c.awareness))}},
    '/listicle':{fmt:'Listicle',done:'#b-write',fill:function(c,t){setSel('avatar',c.avatar);setVal('focus',t.brief);setSel('awareness',aw(c.awareness))}},
    '/song':{fmt:'Song',done:'#b-render',fill:function(c,t){setVal('concept',t.story)}},
    '/yapper':{fmt:'Yapper',done:'#b-stitch',fill:function(c,t){setVal('concept',t.story);setSel('ravatar',c.avatar);setVal('angle',t.angle)}},
    '/ugc':{fmt:'Yapper',done:'#b-stitch',fill:function(c,t){setVal('concept',t.story);setSel('ravatar',c.avatar);setVal('angle',t.angle)}},
    '/podcast':{fmt:'Podcast',done:'#b-stitch',fill:function(c,t){setVal('concept',t.story);setSel('ravatar',c.avatar);setVal('angle',t.angle)}},
    '/multiplier':{fmt:'Multiplier',done:'#b-run',fill:function(c,t){setVal('note',t.short)}},
    '/launch':{fmt:'',done:'#go',launch:1,fill:function(c,t){setVal('concept',(c.code?c.code+' ':'')+c.name)}}
  };
  var T=TABS[P];if(!T)return;
  var main=document.querySelector('main');if(!main)return;
  var KEY='celani-concept:'+P,CKEY='celani-creator';
  var cur=null,list=[];
  function $(id){return document.getElementById(id)}
  function esc(s){return String(s==null?'':s).replace(/[&<>"]/g,function(c){return{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]})}
  function fire(el){['input','change'].forEach(function(e){el.dispatchEvent(new Event(e,{bubbles:true}))})}
  function setVal(id,v){var el=$(id);if(!el||v==null)return;el.value=v;fire(el)}
  function setSel(id,v){if(!v)return;var n=0;(function tryit(){var el=$(id);if(el&&[].some.call(el.options,function(o){return o.value===v})){el.value=v;fire(el);return}
    if(++n<40)setTimeout(tryit,250)})()}
  function fmtNow(){return typeof T.fmt==='function'?T.fmt():T.fmt}
  async function api(m,u,b){var r=await fetch(u,{method:m,headers:{'Content-Type':'application/json'},body:b?JSON.stringify(b):undefined});if(!r.ok){var t=await r.text();try{t=JSON.parse(t).detail||t}catch(e){}throw new Error(t)}return r.json()}

  function texts(row){
    var c=row.context||{},f=fmtNow()||'this',q=(c.quotes||[]).slice(0,6).map(function(x){return '"'+x.t+'"'}).join(' | ');
    var tb=c.tables||{},failed=(tb['Failed solutions']||[]).slice(0,5).map(function(r){return r.theme+' (n='+r.n+')'}).join('; ');
    var obj=(tb['Objections']||[]).slice(0,4).map(function(r){return r.theme}).join('; ');
    var hooks=(c.hooks||[]).map(function(h,i){return (i+1)+') '+h.hook}).join(' ');
    var watch=(c.watchouts||[]).join(' ');
    var who=row.persona||c.persona||c.avatar_name||row.avatar||'',angle=row.angle||c.big_idea||'';
    var head=(c.code||row.batch||'')+' · '+(c.name||row.concept||'');
    var core=[c.core&&('Core desire/fear: '+c.core),c.belief&&('Belief to confirm, then redirect: '+c.belief),c.emotion&&('Emotion: '+c.emotion),'Awareness: '+(row.awareness||c.awareness||'')].filter(Boolean).join('\n');
    var tail=['Her real words (use them, never invent quotes): '+q,failed&&('Already tried and failed: '+failed),obj&&('Objections to handle: '+obj),watch&&('Watch-outs: '+watch),
      'Write fresh hooks shaped to a '+f+' ad. The brief\'s hooks are examples only, do not copy them: '+hooks].filter(Boolean).join('\n');
    return {
      brief:head+'\nAvatar: '+who+'\nAngle: '+angle+'\n'+core+'\n'+tail,
      story:head+'\nWho: '+who+'\nThe idea: '+angle+'\n'+core+'\n'+tail,
      angle:angle,
      short:head+': '+angle
    };
  }

  // the card
  var card=document.createElement('div');card.className='card';card.id='concept-card';
  card.innerHTML='<h2><i class="ph ph-kanban"></i> Concept <span class="mute">from the Concept Roadmap: fills this tab with the brief</span></h2>'+
   '<div style="display:grid;grid-template-columns:2fr 1fr;gap:16px">'+
   '<div><label style="margin-top:0">Concept</label><select id="cc-pick"><option value="">Loading the roadmap…</option></select></div>'+
   '<div><label style="margin-top:0">Made by</label><select id="cc-who"><option>Benson</option><option>Milo</option><option>Shayan</option><option>Other</option></select></div></div>'+
   '<div id="cc-info" class="mute" style="margin-top:12px"></div>'+
   '<div id="cc-manual" style="display:none;margin-top:8px">'+
   '<div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:16px">'+
   '<div><label>Research avatar (required)</label><select id="cc-mav"><option value="">Loading…</option></select></div>'+
   '<div><label>Awareness stage (required)</label><select id="cc-maw"><option>Unaware</option><option selected>Problem Aware</option><option>Solution Aware</option><option>Product Aware</option><option>Most Aware</option></select></div>'+
   '<div><label>Concept name</label><input id="cc-mname" placeholder="e.g. Three Dogs, One Couch"></div></div>'+
   '<label>Angle (required): the one idea the ad argues</label><textarea id="cc-mang" rows="2" placeholder="e.g. She can\'t smell her own house; her guests can"></textarea>'+
   '<div style="display:flex;gap:8px;align-items:center;margin-top:12px"><button type="button" id="cc-mgo">Build the brief from the research</button><span class="mute" id="cc-mmsg">Pulls the avatar\'s most-mentioned lines and real quotes from the Research Map and adds it to the roadmap.</span></div></div>';
  main.insertBefore(card,main.firstChild);
  try{var w=localStorage.getItem(CKEY);if(w)$('cc-who').value=w}catch(e){}
  $('cc-who').onchange=function(){try{localStorage.setItem(CKEY,this.value)}catch(e){}};

  async function loadList(sel){
    try{var d=await api('GET','/api/roadmap/concepts');list=d.concepts;
      var o='<option value="">Pick a concept…</option><option value="manual">✍️ Manual Brief</option>';
      o+=list.map(function(c){var bad=c.missing.length;return '<option value="'+c.id+'"'+(bad?' disabled':'')+'>'+esc((c.batch?c.batch+' · ':'')+c.concept)+(bad?'  (needs '+c.missing.join(', ')+')':'')+(c.creatives?'  · '+c.creatives+' made':'')+'</option>'}).join('');
      $('cc-pick').innerHTML=o;
      var want=sel||new URLSearchParams(location.search).get('concept');try{want=want||localStorage.getItem(KEY)}catch(e){}
      if(want&&list.some(function(c){return c.id===want&&!c.missing.length})){$('cc-pick').value=want;pick(want,!sel&&!new URLSearchParams(location.search).get('concept'))}
    }catch(e){$('cc-pick').innerHTML='<option value="">Roadmap not available</option>';$('cc-info').textContent=e.message}
  }
  async function pick(id,quiet){
    $('cc-manual').style.display=id==='manual'?'block':'none';
    if(id==='manual'){cur=null;$('cc-info').textContent='Every brief needs an Avatar, an Angle and an Awareness stage.';loadAvatars();return}
    if(!id){cur=null;$('cc-info').textContent='';try{localStorage.removeItem(KEY)}catch(e){}return}
    try{localStorage.setItem(KEY,id)}catch(e){}
    var row=await api('GET','/api/roadmap/row/'+id);cur=row;
    var c=row.context||{};
    var miss=['avatar','angle','awareness'].filter(function(k){return !row[k]});
    $('cc-info').innerHTML=(miss.length?'<span style="color:#d92d20;font-weight:600">This brief is missing '+miss.join(', ')+'. Add it in the Concept Roadmap first.</span><br>':'')+
      '<b>'+esc(c.avatar_name||row.avatar)+'</b> · '+esc(row.awareness)+' · '+esc(row.angle)+
      (row.context?'':' <span style="color:#b45309">(no stored research yet: the fields get the angle only)</span>')+
      (row.brief?' · <a href="'+esc(row.brief)+'" target="_blank" rel="noopener">Open brief</a>':'');
    if(miss.length)return;
    var fe=document.getElementById('focus');   // 11-12: a remembered concept still fills an empty page (Generate said "pick a concept first")
    if(!quiet||(fe&&!fe.value.trim()))T.fill(Object.assign({code:row.batch,name:row.concept,avatar:row.avatar,awareness:row.awareness,emotion:c.emotion||''},c),texts(row));
  }
  $('cc-pick').onchange=function(){pick(this.value)};
  var avLoaded=false;
  async function loadAvatars(){if(avLoaded)return;try{var m=await api('GET','/api/sg/meta');$('cc-mav').innerHTML='<option value="">Pick one…</option>'+m.avatars.map(function(a){return '<option value="'+esc(a.id)+'">'+esc(a.name)+' · '+a.lines+' lines</option>'}).join('');avLoaded=true}catch(e){$('cc-mav').innerHTML='<option value="">Research map not connected</option>'}}
  $('cc-mgo').onclick=async function(){
    var b={avatar:$('cc-mav').value,awareness:$('cc-maw').value,angle:$('cc-mang').value.trim(),concept:$('cc-mname').value.trim()};
    if(!b.avatar||!b.angle){$('cc-mmsg').innerHTML='<span style="color:#d92d20">Avatar and Angle are required.</span>';return}
    this.disabled=true;$('cc-mmsg').textContent='Reading the research…';
    try{var r=await api('POST','/api/roadmap/manual',b);$('cc-mmsg').textContent='Added to the roadmap as '+r.batch+'.';$('cc-manual').style.display='none';await loadList(r.id);$('cc-pick').value=r.id;pick(r.id)}
    catch(e){$('cc-mmsg').innerHTML='<span style="color:#d92d20">'+esc(e.message)+'</span>'}finally{this.disabled=false}
  };
  // write-back: the moment a creative is rendered or launched from this concept
  document.addEventListener('click',function(e){
    var b=e.target.closest&&e.target.closest(T.done);if(!b||!cur||b.disabled)return;
    var d=new Date(),today=d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');
    api('POST','/api/roadmap/use',{id:cur.id,format:fmtNow(),creator:$('cc-who').value,launched:T.launch?today:''})
      .then(function(r){$('cc-info').insertAdjacentHTML('beforeend','<br><span style="color:#127a3a">Logged on the roadmap: '+esc(r.batch)+(r.format?' · '+esc(r.format):'')+' · '+esc(r.creator)+'</span>')})
      .catch(function(){});
  },true);
  loadList();
})();
