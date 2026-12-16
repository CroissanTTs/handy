function stateName(d){return d.state==='offline'?'离线':d.paired?'在线':'待配对'}
function hostAction(d=host(),mode='desktop'){
 const online=d.state==='online', label=!online?'重新检测':!d.paired?'开始配对':mode==='desktop'?'连接桌面':'仅显示';
 return `<div class="primaryPair">${btn(!online?'refresh':!d.paired?'requestPair':'start:'+mode,label,!online?'refresh-cw':!d.paired?'link':'monitor','main big')}${online&&d.paired?ib('open:mode','选择连接方式','chevron-down','splitAction',16):''}</div>`;
}
function selectedArt(){
 const d=host(),on=d.state==='online',mobile=!desktop();
 return `<section class="selection ${on?'':'dimmed'}" aria-label="所选电脑">
   <div class="deviceSummary">
     <div class="statusText">${dot(!on?'offline':!d.paired?'pending':'online')}<span>${stateName(d)}</span><i></i>${on?d.network:'上次在线 '+d.seen}${on&&d.paired?`<span class="latency">${ic('signal',15)}${d.ping} ms</span>`:''}</div>
     <h2 class="clip">${nameOfHost()}</h2>
     <div class="machineMeta"><span class="clip">${esc(modelHint(d))}</span><i></i><span>${d.ip}</span>${ib('copyAddress','复制地址','copy','',14)}</div>
     <div class="hostActions">${hostAction()}${mobile?btn('start:mouse','鼠标','mouse','big',!on||!d.paired?'disabled':''):''}
       ${btn('start:files',mobile?'文件':'文件传输','folder','big',!on||!d.paired?'disabled':'')}
     </div>
   </div>
   <div class="deviceArt">${detailArt(d)}</div>
 </section>`;
}
const computerRows=()=>{
 const filter=s.search.trim().toLowerCase(), arr=s.hosts.map((d,i)=>({d,i})).filter(({d})=>[d.name,d.ip,d.os,profile.look(d).title].join(' ').toLowerCase().includes(filter)&&(s.statusFilter==='all'||s.statusFilter===d.state));
 if(arr.some(({d})=>d.isSample))arr.sort((a,b)=>Number(!!b.d.isSample)-Number(!!a.d.isSample));
 return arr.length?arr.map(({d,i})=>`<div class="pcRow ${i===s.h?'current':''} ${d.state==='offline'?'dimmed':''}" data-pc="${i}">
   ${act('select:'+i,'deviceItem',`<span class="pcVisual">${hardware(d,true)}</span>
    <span class="pcName"><strong class="clip">${esc(d.name)}</strong><small class="clip">${esc(modelHint(d))}</small></span>
    <span class="pcAddr">${d.ip}</span>
    <span class="state">${dot(d.state)}${stateName(d)}</span><span class="lastUse">${d.seen}</span>`,'选择 '+d.name,`aria-pressed="${s.h===i}"`)}
    ${ib('actions:'+i,'更多操作 · '+d.name,'ellipsis','other',18)}
  </div>`).join(''):`<div class="empty">${ic('search',24)}<p>没有找到匹配的电脑</p>${btn('open:add','手动添加','plus','small')}</div>`;
};
function homePage(){
 const narrow=compact(),scan='';
 const add=narrow?btn('open:add','添加电脑','plus','small flat'):btn('open:add','添加电脑','plus');
 const q=`<label class="quickSearch">${ic('search',16)}<input type="search" placeholder="搜索名称、机型或 IP" aria-label="搜索电脑" data-field="search" value="${esc(s.search)}"/></label>`;
 return `${appTop(scan+add)}
 <div class="pageScroll homeScroll" data-scroll="home">
   <div class="homeBox">
    ${selectedArt()}
    <section class="library">
      <div class="listNav"><h2>${narrow?'我的电脑':'设备列表'}<span>${s.hosts.length}</span></h2>
       <div class="line">${!narrow?q:ib('lookup','搜索电脑','search')}${ib('refresh','重新搜索设备','refresh-cw','reload',17)}${ib('open:filter','筛选设备','list-filter',s.statusFilter!=='all'?'tinted':'',18)}</div>
      </div>
      ${s.lookup&&narrow?q:''}
      <div class="directoryLabels"><span>电脑名称</span><span>IP 地址</span><span>状态</span><span>上次连接</span></div>
      <div id="pcList">${computerRows()}</div>
    </section>
   </div>
 </div>`;
}
