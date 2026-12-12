/* Additive upgrade: original UI and functions remain in index.html. */
(() => {
  'use strict';
  const oldSave=save, oldSaveGroups=saveGroups, oldRender=render;
  const prefix='api/personal/';
  let user=null, revision=0, dirty=false, generation=0, timer=0, flight=null, conflict=false, ready=false, switching=false;
  let googleClient='', googleLoad=null, lastError='', draftChain=Promise.resolve(), draftToken='', sessionEpoch=0;
  let familyBusy=false, familyEpoch=0;
  const byId=id=>document.getElementById(id);
  const status=document.createElement('button'); status.id='personalStatus'; status.type='button'; status.textContent='Đang kết nối…';
  const trash=document.createElement('button'); trash.id='trashBtn'; trash.type='button'; trash.textContent='🗑 Thùng rác (0)';
  $('#acctBtn').after(status); $('#onlyImp').after(trash);
  const style=document.createElement('style'); style.textContent=`
    #personalStatus{font-size:12px;max-width:210px;white-space:normal;color:var(--mut)}
    #personalStatus[data-state=bad]{color:#b45309;border-color:#d97706}
    #trashBtn{white-space:nowrap} .personal-trash{display:grid;gap:8px;margin-top:12px}
    .personal-trash-item{border:1px solid var(--line);border-radius:10px;padding:10px;overflow-wrap:anywhere}
    .personal-trash-item p{white-space:pre-wrap;max-height:110px;overflow:auto}
    .personal-trash-item .actions{display:flex;gap:6px;flex-wrap:wrap;margin-top:7px}
    .personal-danger{color:#b91c1c!important} .personal-row{display:flex;gap:8px;flex-wrap:wrap;margin:8px 0}
    .personal-trash-item img{max-width:100%;max-height:110px;border-radius:6px} #personalSearch{width:100%;margin:8px 0}
    .personal-boot #app{visibility:hidden} .personal-boot::after{content:'Đang tải ghi chú…';position:fixed;inset:40% 0 auto;text-align:center;color:var(--ink)}
  `; document.head.append(style);
  const setStatus=(t,bad=false)=>{status.textContent=t;status.dataset.state=bad?'bad':'ok';status.title=lastError||t;};
  const snapshot=()=>({notes:JSON.parse(JSON.stringify(notes)),groups:JSON.parse(JSON.stringify(groups)),family:localStorage.getItem('fam')||''});
  const canonical=x=>JSON.stringify(x);
  const readLocal=k=>{try{return JSON.parse(localStorage.getItem(k)||'[]');}catch{return [];}};
  const makeButton=(text,fn,cls='')=>{const b=document.createElement('button');b.type='button';b.textContent=text;b.className=cls;b.onclick=fn;return b;};
  const api=async (path,body,keepalive=false)=>{
    const init={cache:'no-store',credentials:'same-origin'};
    if(body!==undefined){const data=JSON.stringify(body);Object.assign(init,{method:'POST',headers:{'Content-Type':'application/json','X-Notes-Request':'1'},body:data,keepalive:keepalive&&new Blob([data]).size<60000});}
    const r=await fetch(prefix+path,init);let d;try{d=await r.json();}catch{throw new Error('Không kết nối được API mới. Hãy chạy app.py đã nâng cấp.');}
    if(!r.ok){const e=new Error(d.error||('HTTP '+r.status));e.status=r.status;e.data=d;throw e;}return d;
  };
  // A local outbox survives refresh/close. Only loaded after authenticated account is known.
  let draftDB;
  function openDraft(){if(!draftDB)draftDB=new Promise((resolve,reject)=>{const r=indexedDB.open('ghichu-personal-outbox',1);r.onupgradeneeded=()=>r.result.createObjectStore('drafts');r.onsuccess=()=>resolve(r.result);r.onerror=()=>reject(r.error);});return draftDB;}
  async function draftOp(mode,fn){const db=await openDraft();return new Promise((resolve,reject)=>{const tx=db.transaction('drafts',mode), store=tx.objectStore('drafts');let result;fn(store,v=>result=v);tx.oncomplete=()=>resolve(result);tx.onerror=tx.onabort=()=>reject(tx.error||new Error('Không lưu được bản nháp.'));});}
  const readDraft=id=>draftOp('readonly',(s,out)=>{const r=s.get(id);r.onsuccess=()=>out(r.result);});
  function writeDraft(record){draftChain=draftChain.catch(()=>{}).then(()=>draftOp('readwrite',s=>s.put(record,record.id))).catch(()=>{lastError='Không lưu được bản nháp trên thiết bị.';if(dirty)setStatus('⚠ Bản nháp chưa lưu',true);});return draftChain;}
  function clearDraft(id,token){draftChain=draftChain.catch(()=>{}).then(()=>draftOp('readwrite',s=>{const r=s.get(id);r.onsuccess=()=>{if(r.result?.token===token)s.delete(id);};})).catch(()=>{});return draftChain;}
  function remember(){if(!user)return;draftToken=newId();return writeDraft({id:user.id,token:draftToken,revision,state:snapshot()});}
  function changed(){if(!user||!ready)return;dirty=true;generation++;remember();if(!conflict){setStatus('Đang chờ lưu…');clearTimeout(timer);timer=setTimeout(()=>flush(),180);}else setStatus('⚠ Xung đột dữ liệu',true);}
  async function flush(keepalive=false){
    clearTimeout(timer);if(!user||!dirty||conflict||!ready)return !dirty;if(flight){await flight;return !dirty;}
    const id=user.id, epoch=sessionEpoch, g=generation, token=draftToken, state=snapshot(), rev=revision;
    let ok=false;setStatus('Đang lưu…');
    flight=(async()=>{try{
      const d=await api('data',{account:id,revision:rev,state},keepalive);
      if(epoch!==sessionEpoch)return;
      revision=d.revision;lastError='';ok=true;
      if(g===generation){dirty=false;clearDraft(id,token);setStatus('✓ Đã lưu máy chủ');}
      else {remember();setStatus('Đang chờ lưu…');}
    }catch(e){if(epoch!==sessionEpoch)return;lastError=e.message;conflict=e.status===409;setStatus(conflict?'⚠ Xung đột dữ liệu':'⚠ Chưa lưu máy chủ',true);}})();
    await flight;flight=null;if(ok&&dirty&&!conflict&&epoch===sessionEpoch){clearTimeout(timer);timer=setTimeout(()=>flush(),40);}return ok&&!dirty;
  }
  save=function(){if(user){changed();}else oldSave();};
  saveGroups=function(){if(user){changed();}else oldSaveGroups();};
  function renderCount(){trash.textContent='🗑 Thùng rác ('+notes.filter(n=>n.deleted&&!n.purged).length+')';}
  render=function(){oldRender();renderCount();};
  function resetFilters(){curGrp='';sel='';editG=null;onlyImp=false;due.clear();dragId=null;$('#q').value='';$('#onlyImp').classList.remove('on');$('#toasts').replaceChildren();}
  function applyState(state){notes=state.notes||[];groups=state.groups||[];if(state.family)localStorage.setItem('fam',state.family);else localStorage.removeItem('fam');familyEpoch++;pushedAt=0;if(state.family)localStorage.removeItem(revKey(state.family));resetFilters();render();}
  function setAcct(){ $('#acctBtn').textContent=user?'Tài khoản: '+(user.username||'Google'):'Đăng nhập / Đăng ký'; }
  function closePip(){if(typeof pipOpen==='function'&&pipOpen()){documentPictureInPicture.window.close();restoreApp();}}
  function closeModal(){if($('#dlg').open)$('#dlg').close();}
  async function activate(d,checkDraft=true){
    switching=true;ready=false;sessionEpoch++;clearTimeout(timer);dirty=false;conflict=false;generation=0;lastError='';
    user=d.user||null;uid=user?'server_'+user.id:'guest';revision=d.revision||0;
    localStorage.removeItem('uid');localStorage.removeItem('uname');
    if(user){applyState(d.state);if(checkDraft){let dr;try{dr=await readDraft(user.id);}catch{}if(dr){
      if(canonical(dr.state)===canonical(d.state)){clearDraft(user.id,dr.token);}
      else {applyState(dr.state);draftToken=dr.token;dirty=true;generation++;if(dr.revision!==revision){conflict=true;lastError='Có bản nháp chưa lưu và dữ liệu trên máy chủ đã thay đổi.';}}
    }}}
    else {applyState({notes:load(),groups:loadGroups(),family:localStorage.getItem('personal-guest-family')||''});}
    setAcct();ready=true;switching=false;document.documentElement.classList.remove('personal-boot');
    setStatus(user?(conflict?'⚠ Xung đột dữ liệu':dirty?'Đang chờ lưu…':'✓ Đã lưu máy chủ'):'Lưu trên thiết bị',conflict);if(dirty&&!conflict)flush();sync();
  }
  // Soft delete retains text, drawings and attachments. Shared deletion is still propagated as a tombstone.
  removeNote=function(n){if(!ready||n.deleted)return;const owner=uid;n.deleted=true;n.deletedAt=Date.now();n.updated=Date.now();save();render();sync();toast('Đã chuyển ghi chú vào Thùng rác.',8000,['Hoàn tác',()=>{if(uid!==owner)return;const current=notes.find(x=>x.id===n.id);if(current)restore(current); }]);};
  function restore(n){if(!n.deleted||n.purged)return;n.deleted=false;delete n.deletedAt;n.updated=Date.now();if(n.group&&!groups.some(g=>g.id===n.group))n.group='';save();render();sync();}
  function purge(n){if(n.family){Object.assign(n,{deleted:true,purged:true,deletedAt:n.deletedAt||Date.now(),title:'',body:'',media:[],drawing:'',remind:'',updated:Date.now()});}else notes=notes.filter(x=>x!==n);}
  function showTrash(){closePip();if(!ready)return;modal('Thùng rác',db=>{
    const intro=document.createElement('p');intro.textContent='Ghi chú đã xóa được giữ cho đến khi anh khôi phục hoặc xóa vĩnh viễn.';db.replaceChildren(intro);
    const search=document.createElement('input');search.type='search';search.id='personalSearch';search.placeholder='Tìm trong thùng rác…';db.append(search);
    const list=document.createElement('div');list.className='personal-trash';
    const all=makeButton('Dọn sạch thùng rác',()=>{const a=notes.filter(n=>n.deleted&&!n.purged);if(a.length&&confirm('Xóa vĩnh viễn '+a.length+' ghi chú? Không thể hoàn tác.')){a.forEach(purge);save();render();sync();draw();}},'personal-danger');db.append(all,list);
    function draw(){list.replaceChildren();const a=notes.filter(n=>n.deleted&&!n.purged).sort((a,b)=>(b.deletedAt||b.updated||0)-(a.deletedAt||a.updated||0));all.disabled=!a.length;const q=search.value.trim().toLowerCase();const filtered=a.filter(n=>((n.title||'')+' '+(n.body||'')).toLowerCase().includes(q));if(!filtered.length){const p=document.createElement('p');p.textContent=a.length?'Không tìm thấy ghi chú.':'Thùng rác trống.';list.append(p);}
      filtered.forEach(n=>{const item=document.createElement('div');item.className='personal-trash-item';const title=document.createElement('b');title.textContent=n.title||'Ghi chú không tiêu đề';const date=document.createElement('p');date.textContent='Đã xóa: '+new Date(n.deletedAt||n.updated||Date.now()).toLocaleString('vi-VN')+(n.important?' · ★ Quan trọng':'')+(n.media?.length?' · '+n.media.length+' tệp':'');const text=document.createElement('p');text.textContent=n.body||'';item.append(title,date,text);
        if(n.drawing&&n.drawing.startsWith('data:image/')){const img=document.createElement('img');img.src=n.drawing;img.alt='Bản vẽ';item.append(img);}
        const row=document.createElement('div');row.className='actions';row.append(makeButton('Khôi phục',()=>{restore(n);draw();toast('Đã khôi phục ghi chú.');},'primary'),makeButton('Xóa vĩnh viễn',()=>{if(confirm('Xóa vĩnh viễn ghi chú này?')){purge(n);save();render();sync();draw();}},'personal-danger'));item.append(row);list.append(item);});}
    search.oninput=draw;draw();
  });}
  trash.onclick=showTrash;
  // Account-scoped family selection; keep the old sharing protocol and its features.
  sync=async function(){
    const fam=localStorage.getItem('fam');if(!ready||!fam||familyBusy||switching)return;familyBusy=true;const epoch=familyEpoch,owner=uid,mark=Date.now();
    try{const since=+localStorage.getItem(revKey(fam))||0;const mine=notes.filter(n=>n.family===fam&&n.updated>pushedAt).map(n=>n.deleted?{...n,title:'',body:'',drawing:'',media:[]}:n);
      const r=await fetch('api/family/'+fam,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({since,notes:mine})});if(!r.ok)return;const d=await r.json();if(owner!==uid||epoch!==familyEpoch||fam!==localStorage.getItem('fam'))return;pushedAt=mark;let ch=false;
      d.notes.forEach(rn=>{if(!rn||typeof rn.id!=='string'||!/^[A-Za-z0-9_-]{1,100}$/.test(rn.id))return;const i=notes.findIndex(n=>n.id===rn.id);if(i<0){if(!rn.deleted){notes.push({...rn,group:''});ch=true;}}else if(rn.updated>notes[i].updated){const n=notes[i];if(rn.deleted){if(!n.purged)Object.assign(n,{deleted:true,deletedAt:rn.deletedAt||rn.updated,updated:rn.updated});else n.updated=rn.updated;}else{notes[i]={...rn,w:n.w,h:n.h,order:n.order,group:n.group};delete notes[i].purged;}ch=true;}});
      localStorage.setItem(revKey(fam),d.rev);if(ch){save();if(!app.ownerDocument.activeElement?.closest('.note'))render();}
    }catch{}finally{familyBusy=false;}
  };
  const legacyFamilyClick=$('#family').onclick;
  $('#family').onclick=async()=>{if(!ready)return;await legacyFamilyClick();familyEpoch++;pushedAt=0;if(user)changed();else localStorage.setItem('personal-guest-family',localStorage.getItem('fam')||'');sync();};
  // Notebook family dialog upgrade: additive; preserve original handler above.
  $('#family').onclick=()=>{
    closePip();
    if(!ready||switching)return toast('Ghi chú đang tải. Hãy thử lại.');
    if($('#dlg').open)return;
    const owner=uid, epoch=sessionEpoch;
    modal('Nhóm gia đình',db=>{
      const doc=db.ownerDocument;
      const el=(tag,text)=>{const x=doc.createElement(tag);if(text!==undefined)x.textContent=text;return x;};
      const current=el('input');current.type='text';current.readOnly=true;current.id='nbFamilyCurrent';current.setAttribute('aria-label','Mã nhóm hiện tại');
      const input=el('input');input.type='text';input.id='nbFamilyJoin';input.placeholder='Dán mã nhóm của người khác';input.autocomplete='off';input.spellcheck=false;input.maxLength=64;input.setAttribute('aria-label','Nhập mã nhóm gia đình');
      const msg=el('p');msg.id='nbFamilyMessage';msg.setAttribute('role','status');msg.setAttribute('aria-live','polite');
      let busy=false;
      const say=(text,bad=false)=>{msg.textContent=text;msg.style.color=bad?'var(--mut)':'var(--ac)';if(bad)msg.style.color='#b91c1c';};
      const copy=makeButton('Sao chép mã',async()=>{if(!current.value)return;try{await navigator.clipboard.writeText(current.value);say('Đã sao chép mã nhóm.');}catch{current.focus();current.select();say('Mã đã được chọn. Nhấn Ctrl+C để sao chép.');}});
      const create=makeButton('Tạo nhóm mới',()=>selectGroup(newId().replace(/-/g,''),true));
      const join=makeButton('Tham gia nhóm',()=>selectGroup(input.value.trim().toLowerCase(),false),'primary');
      const refresh=()=>{const code=localStorage.getItem('fam')||'';current.value=code;current.placeholder='Chưa tham gia nhóm';copy.disabled=busy||!code;create.disabled=join.disabled=input.disabled=busy;};
      async function selectGroup(code,isNew){
        if(busy||owner!==uid||epoch!==sessionEpoch)return;
        if(!/^[a-z0-9_-]{6,64}$/.test(code)){say('Mã phải có 6–64 ký tự, chỉ gồm chữ, số, dấu - hoặc _.',true);input.focus();return;}
        const old=localStorage.getItem('fam')||'';
        if(old&&old!==code&&!confirm('Chuyển sang nhóm khác? Ghi chú đang có vẫn được giữ. Chỉ nhóm hiện tại được đồng bộ.'))return;
        busy=true;refresh();say('Đang kết nối nhóm…');
        try{
          const r=await fetch('api/family/'+encodeURIComponent(code),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({since:0,notes:[]})});
          if(!r.ok)throw new Error('Máy chủ trả về HTTP '+r.status);
          const d=await r.json();if(!Array.isArray(d.notes)||!Number.isInteger(d.rev))throw new Error('Phản hồi nhóm không hợp lệ.');
          if(owner!==uid||epoch!==sessionEpoch||!db.isConnected||!$('#dlg').open||!db.contains(input))return;
          localStorage.setItem('fam',code);familyEpoch++;pushedAt=0;localStorage.removeItem(revKey(code));
          if(user)changed();else localStorage.setItem('personal-guest-family',code);
          render();
          // An earlier request for another group may still be in flight. The existing timer retries.
          await sync();
          if(owner!==uid||epoch!==sessionEpoch||!db.contains(input))return;
          input.value='';say(isNew?'Đã tạo mã nhóm. Sao chép và gửi cho người thân.':(d.notes.some(n=>!n.deleted)?'Đã chọn nhóm. Ghi chú chia sẻ sẽ đồng bộ về bảng ghi chú.':'Đã chọn mã nhóm. Hiện chưa có ghi chú chia sẻ; kiểm tra lại mã nếu cần.'));
        }catch(e){say('Không kết nối được nhóm: '+(e.message||String(e))+'. Hãy chạy máy chủ và thử lại.',true);}
        finally{busy=false;refresh();}
      }
      const intro=el('p','Dùng cùng một mã để cùng xem các ghi chú được bật Chia sẻ. Ghi chú cá nhân và tài khoản vẫn riêng tư.');
      const label=el('label','Mã nhóm hiện tại');label.htmlFor=current.id;
      const joinLabel=el('label','Nhập mã để tham gia nhóm của người khác');joinLabel.htmlFor=input.id;
      const hint=el('p','Sau khi tham gia, bấm Chia sẻ trên ghi chú muốn gửi. Người dùng khác cần mở cùng địa chỉ website/máy chủ.');
      db.replaceChildren(intro,label,current,copy,create,el('hr'),joinLabel,input,join,msg,hint);
      copy.style.marginRight='6px';[label,joinLabel].forEach(x=>{x.style.display='block';x.style.fontWeight='600';x.style.marginTop='8px';});
      input.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();join.click();}});refresh();
    });
  };
  // The original timer is redirected to this guarded sync by the additive bootstrap.
  function download(data,name){const a=document.createElement('a');a.download=name;const url=URL.createObjectURL(new Blob([JSON.stringify(data)],{type:'application/json'}));a.href=url;a.click();setTimeout(()=>URL.revokeObjectURL(url),5000);}
  function mergeState(incoming){const valid=x=>x&&typeof x.id==='string'&&/^[A-Za-z0-9_-]{1,100}$/.test(x.id);const merge=(a,b)=>{const m=new Map(a.map(x=>[x.id,x]));b.filter(valid).forEach(x=>{if(!m.has(x.id))m.set(x.id,x);});return [...m.values()];};notes=merge(notes,incoming.notes||[]);groups=merge(groups,incoming.groups||[]);save();saveGroups();render();}
  function offerLegacy(id,label){if(!id)return;const n=readLocal('notes:'+id),g=readLocal('groups:'+id);if((n.length||g.length)&&confirm('Tìm thấy dữ liệu '+label+' trên thiết bị này. Nhập vào tài khoản hiện tại? (Không xóa bản cũ.)')){mergeState({notes:n,groups:g});}}
  async function legacyMatch(name,pw){try{const a=accounts()[name];if(!a||a.hash!==await hashPw(pw,Uint8Array.from(atob(a.salt),c=>c.charCodeAt(0))))return null;return a.uid||'u_'+await sha(name);}catch{return null;}}
  async function signIn(name,pw,register,msg){
    if(!ready||switching)return;switching=true;try{const legacy=await legacyMatch(name,pw);let d;
      try{d=await api(register?'register':'login',{username:name,password:pw});}
      catch(e){if(!register&&e.status===401&&legacy&&confirm('Tài khoản cũ chỉ nằm trên thiết bị. Tạo tài khoản máy chủ với tên và mật khẩu này để chuyển dữ liệu?'))d=await api('register',{username:name,password:pw});else throw e;}
      closeModal();await activate(d);offerLegacy(legacy,'tài khoản cũ');toast('Đăng nhập thành công.');
    }catch(e){msg(e.message);}finally{switching=false;}
  }
  async function googleSign(db,box,msg){
    if(!googleClient){msg('Google chưa được cấu hình trên máy chủ.');return;}
    try{if(!googleLoad)googleLoad=new Promise((resolve,reject)=>{if(window.google?.accounts?.id)return resolve();const s=document.createElement('script');s.src='https://accounts.google.com/gsi/client';s.async=true;s.onload=resolve;s.onerror=()=>reject(new Error('Không tải được Google.'));document.head.append(s);});await googleLoad;
      const d=await api('google-nonce',{});if(!box.isConnected||!$('#dlg').open)return;
      google.accounts.id.initialize({client_id:googleClient,nonce:d.nonce,auto_select:false,callback:async r=>{if(!ready||switching||user)return;switching=true;try{const result=await api('google',{credential:r.credential});closeModal();await activate(result);offerLegacy(result.user.legacy_google,'Google cũ');toast('Đăng nhập Google thành công.');}catch(e){msg(e.message);switching=false;googleSign(db,box,msg);}finally{switching=false;}}});
      box.replaceChildren();google.accounts.id.renderButton(box,{theme:'outline',size:'large',text:'continue_with'});msg('');
    }catch(e){googleLoad=null;msg(e.message);}
  }
  async function logout(msg){if(switching)return;switching=true;try{await flush();if(dirty&&!conflict&&!lastError)await flush();if(dirty){msg('Ghi chú chưa lưu máy chủ. Hãy lưu hoặc xử lý xung đột trước khi đăng xuất.');return;}
    await api('logout',{account:user.id});window.google?.accounts.id.disableAutoSelect();closeModal();await activate({user:null});toast('Đã đăng xuất.');
  }catch(e){msg(e.message);}finally{switching=false;}}
  function accountUI(db){db.replaceChildren();const msgEl=document.createElement('p');msgEl.id='amsg';const msg=t=>msgEl.textContent=t;
    if(user){const p=document.createElement('p');p.textContent='Đang đăng nhập: '+(user.username||'Google')+'. Ghi chú và thùng rác lưu riêng trên máy chủ.';db.append(p);
      db.append(makeButton('Nhập ghi chú khách trên máy này',()=>offerLegacy('guest','khách')));
      if(user.google&&!user.username){const h=document.createElement('p');h.textContent='Thêm tên đăng nhập và mật khẩu cho tài khoản Google hiện tại.';const a=document.createElement('input'),b=document.createElement('input'),c=document.createElement('input');a.type='text';a.placeholder='Tên đăng nhập';b.type=c.type='password';b.placeholder='Mật khẩu';c.placeholder='Nhập lại mật khẩu';db.append(h,a,b,c,makeButton('Thêm đăng nhập bằng tên',async()=>{if(b.value!==c.value)return msg('Mật khẩu chưa khớp.');try{const d=await api('link',{account:user.id,username:a.value,password:b.value});user=d.user;setAcct();accountUI(db);}catch(e){msg(e.message);}}));}
      else if(user.google&&user.username){db.append(makeButton('Gỡ đăng nhập bằng tên',async()=>{const pw=prompt('Nhập mật khẩu để xác nhận');if(pw===null)return;try{const d=await api('unlink',{account:user.id,password:pw});user=d.user;setAcct();accountUI(db);}catch(e){msg(e.message);}}));}
      const row=document.createElement('div');row.className='personal-row';row.append(makeButton('Đăng xuất',()=>logout(msg),'primary'));db.append(row,msgEl);return;
    }
    const intro=document.createElement('p');intro.textContent='Tài khoản mới và dữ liệu được lưu trên máy chủ. Anh có thể đăng nhập lại trên trình duyệt khác.';db.append(intro);
    const tabs=document.createElement('div');tabs.className='tabs';let reg=false;const l=makeButton('Đăng nhập',()=>tab(false)),r=makeButton('Đăng ký',()=>tab(true));tabs.append(l,r);db.append(tabs);
    const a=document.createElement('input'),b=document.createElement('input'),c=document.createElement('input');a.type='text';a.id='au';a.placeholder='Tên đăng nhập';a.autocomplete='username';b.type=c.type='password';b.id='ap';c.id='ap2';b.placeholder='Mật khẩu (từ 6 ký tự)';c.placeholder='Nhập lại mật khẩu';c.autocomplete='new-password';
    const go=makeButton('Đăng nhập',()=>{if(reg&&b.value!==c.value)return msg('Hai mật khẩu chưa giống nhau.');signIn(a.value.trim().toLowerCase(),b.value,reg,msg);},'primary');go.id='ago';
    function tab(v){reg=v;l.classList.toggle('on',!v);r.classList.toggle('on',v);c.hidden=!v;b.autocomplete=v?'new-password':'current-password';go.textContent=v?'Tạo tài khoản':'Đăng nhập';msg('');}tab(false);
    [a,b,c].forEach(i=>i.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();go.click();}});db.append(a,b,c,msgEl,go,document.createElement('hr'));
    const gp=document.createElement('p');gp.textContent='Hoặc đăng nhập bằng Google:';const box=document.createElement('div');box.id='gbtn';const gm=document.createElement('p');gm.id='gmsg';db.append(gp,box,gm);googleSign(db,box,t=>gm.textContent=t);
  }
  $('#acctBtn').onclick=()=>{closePip();if(ready)modal('Tài khoản',accountUI);};
  // Backup is now scoped to the current user, including trash and no password hashes.
  $('#backup').onclick=()=>{closePip();if(!ready)return;modal('Sao lưu dữ liệu',db=>{
    const p=document.createElement('p');p.textContent='Sao lưu ghi chú, nhóm và thùng rác của tài khoản hiện tại. Tệp có thể chứa dữ liệu riêng tư.';const msg=document.createElement('p');
    const input=document.createElement('input');input.type='file';input.accept='.json';input.onchange=async()=>{try{const f=input.files[0];if(!f)return;const d=JSON.parse(await f.text());let st=d.state;if(!st&&d.data){const keys=Object.keys(d.data).filter(k=>k.startsWith('notes:'));const key=keys.length===1?keys[0]:prompt('Nhập khóa dữ liệu muốn nhập:\n'+keys.join('\n'));if(!key||!keys.includes(key))return;st={notes:JSON.parse(d.data[key]),groups:JSON.parse(d.data['groups:'+key.slice(6)]||'[]')};}if(!st||!Array.isArray(st.notes)||!Array.isArray(st.groups))throw Error();if(!confirm('Nhập ghi chú từ bản sao lưu? Ghi chú trùng ID hiện có sẽ được giữ nguyên.'))return;mergeState(st);msg.textContent='Đã nhập. Kiểm tra trạng thái lưu.';}catch{msg.textContent='Tệp sao lưu không hợp lệ.';}};
    db.replaceChildren(p,makeButton('Tải bản sao lưu',()=>download({app:'ghi-chu-personal',state:snapshot()},'ghi-chu-'+dstr(Date.now())+'.json'),'primary'),input,msg);
  });};
  status.onclick=async()=>{closePip();if(!ready)return;if(!user){toast('Đăng nhập để lưu ghi chú trên máy chủ.');return;}
    if(!conflict){if(dirty){await flush();if(dirty)toast(lastError||'Chưa lưu được.',6000);}else toast('Dữ liệu đã lưu trên máy chủ.');return;}
    modal('Xung đột dữ liệu',db=>{const p=document.createElement('p');p.textContent='Có bản cập nhật từ tab hoặc thiết bị khác. Hãy tải bản nháp trước khi chọn phiên bản giữ lại.';db.replaceChildren(p,makeButton('Tải bản nháp',()=>download({app:'ghi-chu-personal',state:snapshot()},'ghi-chu-ban-nhap.json')));
      db.append(makeButton('Dùng dữ liệu máy chủ',async()=>{if(!confirm('Bỏ bản nháp trên thiết bị?'))return;try{const d=await api('session');if(d.user?.id!==user.id)throw Error('Tài khoản đã thay đổi.');await clearDraft(user.id,draftToken);closeModal();await activate(d,false);}catch(e){toast(e.message);}}),makeButton('Giữ bản nháp, ghi đè máy chủ',async()=>{if(!confirm('Ghi đè toàn bộ dữ liệu máy chủ bằng bản nháp hiện tại?'))return;try{const d=await api('session');if(d.user?.id!==user.id)throw Error('Tài khoản đã thay đổi.');revision=d.revision;conflict=false;remember();closeModal();await flush();}catch(e){toast(e.message);}},'personal-danger'));
    });
  };
  window.addEventListener('pagehide',()=>{if(dirty&&!conflict)flush(true);});
  document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='hidden'&&dirty&&!conflict)flush(true);});
  window.addEventListener('online',()=>{if(dirty&&!conflict)flush();});
  window.addEventListener('beforeunload',e=>{if(dirty&&conflict){e.preventDefault();e.returnValue='';}});
  setInterval(()=>{if(dirty&&!conflict&&!flight&&navigator.onLine)flush();},10000);
  // Prevent the old boot callback from restoring local account labels.
  drawAcct=setAcct;
  (async()=>{try{const [d,c]=await Promise.all([api('session'),api('config')]);googleClient=c.google_client_id||'';await activate(d);}
    catch(e){lastError=e.message;await activate({user:null});setStatus('⚠ Máy chủ chưa kết nối',true);toast('Không kết nối được máy chủ mới. Chế độ khách vẫn dùng được.',7000);}})();
})();

