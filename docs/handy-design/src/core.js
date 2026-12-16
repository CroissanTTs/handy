const $=(s,r=document)=>r.querySelector(s), $$=(s,r=document)=>Array.from(r.querySelectorAll(s));
const page=$('#app'), device=$('#device'), overlay=$('#overlay'), stage=$('#stage'), bar=$('#bar');
const param=new URLSearchParams(location.hash.slice(1));
const platforms={win:'Windows',mac:'macOS',ios:'iOS',android:'Android',harmony:'鸿蒙',ipad:'iPadOS',droidpad:'Android',matepad:'鸿蒙'};
const types={desktop:['win','mac'],phone:['ios','android','harmony'],tablet:['ipad','droidpad','matepad']};
const textTypes={desktop:'电脑',phone:'手机',tablet:'平板'};
const hierarchy={devices:['我的电脑','monitor'],share:['共享本机','monitor-up'],files:['文件传输','folder'],combos:['快捷操作','command'],access:['设备与权限','shield-check'],settings:['设置','settings'],session:['远程桌面','monitor-play'],mouse:['独立鼠标','mouse']};
const screens={...hierarchy,pair:['添加电脑','plus'],view:['仅显示','eye'],voice:['语音输入','mic'],shortcuts:['快捷键','keyboard'],approval:['连接请求','shield'],traffic:['连接状态','activity'],input:['输入','keyboard'],calibrate:['遥控器校准','crosshair'],models:['机型图鉴','monitor-smartphone']};
const isKey=(obj,key)=>Object.prototype.hasOwnProperty.call(obj,key);
const esc=t=>String(t??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'",'&#39;');
const ic=(name,size=18,cls='')=>name?`<svg class="ic ${cls}" width="${size}" height="${size}" aria-hidden="true"><use href="#ic-${name}"/></svg>`:'';
const act=(id,classes,html,label='',attrs='')=>`<button type="button" class="${classes}" data-act="${esc(id)}" ${label?`aria-label="${esc(label)}" title="${esc(label)}"`:''} ${attrs}>${html}</button>`;
const btn=(id,label,icon='',classes='',attrs='')=>act(id,'btn '+classes,ic(icon,17)+`<span>${esc(label)}</span>`,'',attrs);
const ib=(id,label,icon,classes='',sz=18,attrs='')=>act(id,'ib '+classes,ic(icon,sz),label,attrs);
const toggle=(id,label,on,attrs='')=>act(id,'switch'+(on?' on':''),'<i></i>',label,`role="switch" aria-checked="${!!on}" ${attrs}`);
const tabs=(id,rows,current,cls='')=>`<div class="tabs ${cls}">${rows.map(([key,label,sym])=>act(id+':'+key,key===current?'active':'',ic(sym,16)+esc(label),'',`aria-pressed="${key===current}"`)).join('')}</div>`;
const logo=(n=28)=>`<span class="wordmark">${mark(n)}<b>Handy</b></span>`;
const dot=(kind='online')=>`<i class="dot ${kind}"></i>`;
const divider='<i class="divider"></i>';
const orgHosts=()=>[
 {name:'工作室主机',os:'Windows 11 Pro',ip:'192.0.2.16',chassis:[7],art:'ridge',seen:'刚刚',network:'局域网',ping:6,state:'online',paired:true},
 {name:'MacBook Pro',os:'macOS',ip:'192.0.2.28',modelID:'Mac16,5',art:'tide',seen:'今天 10:24',network:'局域网',ping:9,state:'online',paired:true},
 {name:'随身笔记本',os:'Windows 11',ip:'198.51.100.8',chassis:[10],art:'moss',seen:'昨天 21:06',network:'虚拟局域网',ping:26,state:'online',paired:true},
 {name:'iMac',os:'macOS',ip:'192.0.2.42',modelID:'Mac16,3',art:'clay',seen:'12 月 12 日',network:'局域网',ping:8,state:'offline',paired:true}
];
const requestDevice={id:'tablet-demo',name:'设计用平板',model:'鸿蒙',kind:'matepad',group:'tablet',icon:'tablet'};
const savedRequest=()=>s.authorized.find(p=>p.id===requestDevice.id);
const scopeNames={folder:'传输目录',read:'只读',write:'全部文件'};
const fileRange=(action,scope)=>act(action,'textBtn',`范围 · ${scopeNames[scope]} ${ic('chevron-down',14)}`,'修改访问范围');
const lastScope=peer=>peer?.lastFiles||'write';
function resetApproval(){s.approval='view';s.grantFiles=false;s.pendingScope=lastScope(savedRequest())}
function forgetTemporary(){
 const selected=s.authorized[s.peer];
 s.authorized=s.authorized.filter(p=>!p.temporary);
 s.peer=Math.max(0,s.authorized.indexOf(selected));
}
const init=()=>({
  platform:'win',land:false,theme:'dark',scene:'devices',pane:'',full:false,raw:false,
  hosts:orgHosts(),h:0,locals:{win:{os:'Windows 11',chassis:[10]},mac:{os:'macOS'}},catalogGroup:'all',search:'',statusFilter:'all',addMode:'near',typed:'',pairStep:0,peer:0,
  receiving:true,authorized:[
    {id:'phone-demo',name:'随身手机',model:'Android',kind:'android',group:'phone',icon:'smartphone',control:true,files:'write',clip:true},
    {id:'iphone-demo',name:'iPhone',model:'iOS',kind:'iphone',group:'phone',icon:'smartphone',control:false,files:'read',clip:false},
    {id:'fold-demo',name:'折叠屏手机',model:'Android',kind:'fold',group:'phone',icon:'smartphone',control:true,files:'folder',clip:false},
    {id:'pad-demo',name:'iPad Air',model:'iPadOS',kind:'ipad',group:'tablet',icon:'tablet',control:false,files:'read',clip:false},
    {id:'mac-demo',name:'MacBook Pro',model:'macOS',kind:'pro',group:'mac',icon:'laptop',control:true,files:'folder',clip:false}
  ],
  privacy:true,notify:true,launch:false,toTray:true,autoRotate:true,dragVibrate:true,
  cursor:'fine',mode:'touch',step:0,sens:1.4,pause:false,visibleMouse:true,clipboard:false,
  view:false,zoom:1,px:.59,py:.5,sx:0,sy:0,quality:'auto',frame:'auto',res:'native',source:'local',tools:true,
  keys:'frequent',selected:new Set(),folder:'project',jobs:[],sub:'remote',uploaded:[],pendingName:'',approval:'view',grantFiles:false,pendingScope:'write',
  draft:'',live:'',listening:false,interim:'',speechFrom:'',focusTarget:true,keysDown:new Set(),
  combos:[{name:'保存并预览',icon:'monitor-play',steps:['Ctrl + S','等待 200 ms','F5']},{name:'切换窗口',icon:'panels-top-left',steps:['Alt + Tab']},{name:'打开终端',icon:'square-terminal',steps:['Ctrl + Shift + '+String.fromCharCode(96)]}],
  chosen:0,comboEdit:null,osBar:false,lookup:false,fileOrigin:'devices',lastTap:'',demoText:'',modeRef:'monitor',activeApp:true,returnPane:'',appState:'normal',aim:0,
  multi:false,other:1,pairedNow:false,stopAfter:false
});
let s=init(), W=1200,H=760,scale=1,toastTimer,connectTimer,voiceTimer,transferTimer;
const host=()=>s.hosts[s.h], type=()=>Object.keys(types).find(k=>types[k].includes(s.platform)),
 desktop=()=>type()==='desktop',phone=()=>type()==='phone',tablet=()=>type()==='tablet',
 apple=()=>['mac','ios','ipad'].includes(s.platform), mac=()=>s.platform==='mac', harmony=()=>['harmony','matepad'].includes(s.platform),
 compact=()=>!desktop() && (phone()||W<700), tall=()=>H>W, flat=()=>!desktop()&&W>H&&H<550,
 viewing=()=>s.scene==='session'&&s.view, touchOS=()=>!desktop();
const currentScreen=()=>s.scene==='session'&&s.view?'view':s.scene;
const sceneList=()=>Object.keys(screens).filter(k=>desktop()?!['mouse','calibrate'].includes(k):!['share','approval','access'].includes(k));
const platformName=()=>platforms[s.platform]+(desktop()?'':' '+textTypes[type()]+' '+(tall()?'竖屏':'横屏'));
const nameOfHost=()=>esc(host().name);
const desktopMode=()=>s.quality==='auto'?'自动均衡':s.quality==='sharp'?'清晰优先':'流畅优先';
const idOfTheme=()=>s.theme==='dark'?'石墨琥珀':'暖白陶橙';
const localName=()=>mac()?'我的 Mac':'书房电脑';
const primaryKey=()=>host().os==='macOS'?'⌘':'Ctrl';
const sceneTitle=()=>hierarchy[s.scene][0];
function notice(text){
  clearTimeout(toastTimer);const el=$('#toast'); el.textContent=text;el.classList.add('show');
  toastTimer=setTimeout(()=>el.classList.remove('show'),2400);
}
function infoLine(label,value,cls=''){return `<div class="infoLine ${cls}"><span>${label}</span><strong>${value}</strong></div>`}
function rowItem(title,desc,tail,icon='',id='',classes=''){
 const inner=(typeof icon==='object'&&icon?peerImage(icon):ic(icon,19))+`<span class="rowWords"><strong>${title}</strong>${desc?`<small data-wrap>${desc}</small>`:''}</span>${tail||''}`;
 return id?act(id,'rowItem press '+classes,inner):`<div class="rowItem ${classes}">${inner}</div>`;
}
const statusBar=()=>{
 if(desktop()||flat()||s.scene==='session'&&(!s.tools||!tall()))return '';
 return `<div class="osBar"><b>${apple()?'9:41':'10:08'}${tablet()&&apple()?'<span>12 月 16 日 星期三</span>':''}</b>${phone()?`<i class="cameraHole"></i>`:''}<div class="line">${ic('signal',16)}${ic('wifi',16)}${harmony()?'<small>86%</small>':''}${ic('battery-full',21)}</div></div>`;
};
const winButtons=()=>s.platform==='win'?`<div class="winButtons">${ib('minimize','最小化','minus','',15)}${act('maximize','ib','<i class="square"></i>','最大化或还原')}${ib('closeApp','关闭窗口','x','exit',16)}</div>`:'';
const macButtons=()=>mac()?`<div class="lights">${['closeApp','minimize','maximize'].map((a,i)=>act(a,'lamp','',['关闭窗口','最小化','缩放窗口'][i])).join('')}</div>`:'';
const homeBar=()=>touchOS()?'<div class="osHome"></div>':'';
const navButton=(id,label,icon)=>act('go:'+id,'navItem '+(s.scene===id?'chosen':''),ic(icon,19)+`<span>${label}</span>`+(id==='share'&&s.receiving?dot():'')+(id==='files'&&s.jobs.some(j=>!j.done)?'<b class="jobDot"></b>':''),'',s.scene===id?'aria-current="page"':'');
function sideNav(){
 const full=desktop(), user=localName();
 return `<aside class="sidebar">${macButtons()}<div class="identity">${logo(27)}</div>
    <nav class="sidenav" aria-label="主导航">
       ${navButton('devices','我的电脑','monitor')}
       ${full?navButton('share','共享本机','monitor-up'):''}
       ${navButton('files','文件传输','folder')}
       ${navButton('combos','快捷操作','command')}
       ${full?navButton('access','设备与权限','shield-check'):''}
    </nav>
    <div class="navFoot">
      ${navButton('settings','设置','settings')}
      ${full?act('go:share','localFoot',`<span class="localIcon">${hardware(localComputer(),true)}</span><span><b>${user}</b><small>${s.receiving?'正在接收':'接收已关闭'}</small></span>${ic('chevron-right',16) }`,'查看本机接收设置'):''}
    </div>
 </aside>`;
}
const tabbar=()=>`<nav class="bottomNav" aria-label="主导航">${navButton('devices','电脑','monitor')}${navButton('files','文件','folder')}${navButton('combos','快捷操作','command')}${navButton('settings','设置','settings')}</nav>`;
const appTop=(actions='')=>{
 const small=compact(), win=s.platform==='win';
 const back=(s.scene==='files'&&s.fileOrigin==='session');
 return `<header class="appTop">${back?ib('backSession','回到远程桌面','arrow-left'):''}${small&&s.scene==='devices'?logo(24):`<h1>${sceneTitle()}</h1>`}<div class="topActions">${actions}</div>${winButtons()}</header>`;
};
function ordinaryPage(){
 const content={devices:homePage,share:sharePage,files:filesPage,settings:settingsPage,combos:combosPage,access:accessPage}[s.scene]();
 return `${statusBar()}<div class="shell ${compact()?'narrow':''}">${compact()?'':sideNav()}<main class="workarea">${content}</main>${compact()?tabbar():''}</div>${homeBar()}`;
}
const safeMemo=new Map();
function measureLabels(){
 if(!window.Pretext)return;
 for(const node of $$('[data-wrap]',device)){
   if(!node.clientWidth)continue;
   const cs=getComputedStyle(node), f=cs.fontWeight+' '+cs.fontSize+' '+cs.fontFamily;
   const text=node.textContent.trim(), key=f+text;
   if(!text)continue;
   try{
     if(!safeMemo.has(key))safeMemo.set(key,Pretext.prepare(text,f));
     const layout=Pretext.layout(safeMemo.get(key),node.clientWidth,parseFloat(cs.lineHeight)||20);
     node.style.minHeight=layout.height+'px';
   }catch{node.style.minHeight=''}
 }
}
function scheduleLabels(){document.fonts.ready.then(()=>requestAnimationFrame(measureLabels))}
function render(keep=true){
 const locationBefore=keep?$$('[data-scroll]',page).map(n=>[n.dataset.scroll,n.scrollTop,n.scrollLeft]):[];
 const inert=s.pane?'true':'false';
 page.inert=!!s.pane;page.setAttribute('aria-hidden',inert);
 page.innerHTML=s.scene==='session'?sessionPage():s.scene==='mouse'?mousePage():ordinaryPage();
 for(const [k,y,x] of locationBefore){let n=$('[data-scroll="'+k+'"]',page);if(n){n.scrollTop=y;n.scrollLeft=x}}
 drawOverlay();drawBar();scheduleLabels();fitPicture();
}
