function sessionPage(){return screenView()}
function mousePage(){return trackView()}
function fitPicture(){if($('.screenPlane'))sizeScreen()}
const shortcuts=()=>[
 ['复制',primaryKey()+' + C','copy'],['粘贴',primaryKey()+' + V','clipboard'],['撤销',primaryKey()+' + Z','undo-2'],['全选',primaryKey()+' + A','scan'],['保存',primaryKey()+' + S','download'],['切换窗口',host().os==='macOS'?'⌘ + Tab':'Alt + Tab','panels-top-left']
];
function keyGrid(n=6){
 return `<div class="keyGrid">${shortcuts().slice(0,n).map(([a,b,c],i)=>act('key:'+i,'keyTile',ic(c,19)+`<span>${a}<small>${b}</small></span>`)).join('')}</div>`;
}
const pointerIcon=()=>`<svg viewBox="0 0 24 28" width="24" height="28" class="cursorShape" aria-hidden="true"><path d="M1.65 2.4Q1.57.4 3.24 1.68L20.4 14.1Q22.34 15.6 19.89 16.12L13.91 17.12L17.08 23.49Q17.78 25.03 16.1 25.79L14.51 26.49Q13.14 27.16 12.41 25.62L9.22 19L4.61 23.19Q2.53 24.94 2.48 22.38Z" fill="#f8f8f6" stroke="#101214" stroke-width="1.65" stroke-linejoin="round"/></svg>`;
const tinyOS=(isMac)=>isMac?ic('command',24):'<i class="winMark"><i></i><i></i><i></i><i></i></i>';
function syntheticScreen(d,idx=0){
 const isMac=d.os==='macOS';
 const icons=[['folder','文件'],['square-terminal','终端'],['globe','浏览器'],['notebook-pen','记事本'],['image','照片'],['settings','设置']];
 return `<div class="screenWell ${idx===s.h?'currentWell':'secondaryWell'}" tabindex="-1" data-host="${idx}">
 <div class="screenPlane wall-${d.art} ${isMac?'appleDesktop':''}" data-mac="${isMac}">
 ${isMac?`<div class="macMenu"><b>⌘ &nbsp;&nbsp; 访达</b> 文件　 编辑　 显示　 窗口　 帮助 <span>${ic('wifi',18)}　12月16日 星期三　10:24</span></div>`:''}
 <div class="deskFolders">${[['folder','项目资料'],['file-text','工作记录']].map(([i,l])=>`<div>${ic(i,46)}<span>${l}</span></div>`).join('')}</div>
 <div class="noteWindow ${s.activeApp?'':'away'}">
  <div class="noteTab">${ic('notebook-pen',21)} <span>工作记录.txt ${ic('x',14)}</span>${ic('plus',16)}<div class="fill"></div>${ic('minus',16)}${ic('square',13)}${ic('x',15)}</div>
  <div class="noteMenu">文件　 编辑　 查看 <div class="fill"></div>${ic('settings',18)}</div>
  <div class="noteBody"><b>本周工作安排</b><p>周三　·　12 月 16 日</p>
     <div>01　整理本周会议记录</div><div>02　确认新版本的界面细节</div><div>03　整理演示素材并发给小组</div><br>
     <span class="demoOutput">${esc((idx===s.h?s.demoText:'')||'下次讨论时间：')}</span><i class="caret"></i>
  </div>
  <div class="noteFoot">第 8 行，第 8 列<span>100%　　　 UTF-8</span></div>
 </div>
 <div class="taskBar">
  ${tinyOS(isMac)}${!isMac?ic('search',24):''}
  ${icons.map(([k,l],i)=>`<div class="taskItem task${i} ${i===3&&s.activeApp?'taskFocus':''}" data-task="${i}" title="${l}">${ic(k,25)}</div>`).join('')}
  ${isMac?'':`<span class="clock">${ic('wifi',19)}${ic('volume-2',19)}<b>10:24<br>2026/12/16</b></span>`}
 </div></div>
 <div class="cursorLayer" aria-hidden="true"><div class="remotePointer ${s.cursor}">${pointerIcon()}</div></div>
 ${s.multi?act('activate:'+idx,'windowLabel',dot()+esc(d.name)+(idx===s.h?' · 当前':'')):''}
 </div>`;
}
const quickTool=(id,sym,label,cls='')=>act(id,'sessionTool '+cls,ic(sym,17)+`<span>${label}</span>`,label);
function monitorStrip(){
 return act('open:stats','readout',dot()+`<span class="ms">${host().ping} ms</span><span class="speed">${ic('arrow-down',13)}36 KB/s</span><span class="speed up">${ic('arrow-up',13)}2 KB/s</span>`,'查看连接状态');
}
function topSession(){
 const view=viewing(),mob=touchOS(),small=phone()&&tall();
 if(!s.tools)return act('showTools','toolHandle',ic('chevron-left',15),'展开会话工具');
 return `<header class="sessionTop">
  ${macButtons()}${ib('end','返回并断开','chevron-left','backArrow',21)}
  ${act('open:stats','linkName',`<b class="clip">${nameOfHost()}</b>${view?'<small>仅显示</small>':''}`,'连接状态')}
  ${mob&&!small?monitorStrip():''}
  <div class="fill"></div>
  ${!mob?quickTool('another','columns-2',s.multi?'单窗口':'并排')+divider:''}
  ${!small?quickTool('open:picture','sliders-horizontal','画面'):ib('open:picture','画面','sliders-horizontal')}
  ${!view?`${mob?quickTool('cursorToggle',s.visibleMouse?'mouse-pointer-2':'hand',s.visibleMouse?'鼠标':'平移',s.visibleMouse?'isOn':''):quickTool('open:input','keyboard','输入')}
  ${quickTool('open:keys','command','快捷键')}${tablet()?quickTool('open:input','keyboard','输入'):''}${!phone()?quickTool('fromSession','folder','文件'):''}`:''}
  ${ib('open:more','更多工具','ellipsis','',20)}
  ${ib('hideTools','全屏','maximize','',17)}
  ${!mob?divider+ib('end','断开连接','power','danger',18):''}
  ${winButtons()}
 </header>`;
}
function screenView(){
 const isVert=touchOS()&&tall(),view=viewing(),showBottom=isVert&&s.tools;
 return `<div class="sessionStage ${s.tools?'':'bare'} ${view?'viewOnly':''} ${showBottom?'stacked':''}">${statusBar()}
    ${topSession()}
    <div class="workScreens ${s.multi?'dual':''}">
      ${s.multi?[s.h,s.other].sort((a,b)=>a-b).map(id=>syntheticScreen(s.hosts[id],id)).join(''):syntheticScreen(host(),s.h)}
    </div>
    ${showBottom?`<div class="monitorBar">${monitorStrip()}${act('open:stats','monitorProps',(s.res==='native'?'1080p':'适配')+' · '+(s.frame==='30'?'30':'60')+' FPS'+ic('chevron-down',14))}</div>`:''}
    ${showBottom&&!view?portraitControls():''}
    ${desktop()&&s.tools?`<footer class="sessionFoot"><div class="line">${dot()}${view?'仅显示':'显示与控制'}${divider}${host().network} · ${host().ping} ms</div>${act('open:stats','line',`${s.res==='native'?'1920 × 1080':'适配窗口'}　 H.264　 ${s.frame==='30'?'30':'60'} FPS　 ${ic('arrow-down',13)} 36 KB/s　 ${ic('arrow-up',13)} 2 KB/s ${ic('chevron-down',12)}`,'连接状态')}</footer>`:''}
    ${!view&&phone()&&!showBottom&&s.tools?ib('open:input','输入','keyboard','inputFab',21):''}
    ${showBottom?homeBar():''}
 </div>`;
}
function portraitControls(){
 return `<div class="touchCommands" data-scroll="touchCommands">
    <div class="portraitPad"><div class="sectionHeading"><h3>${s.visibleMouse?'全屏触控':'移动画面'}</h3>${btn('open:gestures','手势','circle-help','small flat')}</div>
     ${pad('session')}
    </div>
    <div class="portraitKeys"><div class="sectionHeading"><h3>常用操作</h3>${btn('open:keys','全部','command','small flat')}</div>
     ${keyGrid()}
     <div class="inputRow">${btn('open:keyboard','键盘','keyboard','flat')}${btn('open:batch','批量输出','square-pen','flat')}${btn('voice','语音','mic','flat')}</div>
    </div>
 </div>`;
}
function sizeScreen(){
 for(const well of $$('.screenWell')){
   const plane=$('.screenPlane',well),cursor=$('.cursorLayer',well),w=well.clientWidth,h=well.clientHeight;
   const originalH=s.res==='native'?900:Math.min(1380,Math.max(695,1600*h/w));
   const z=Math.min(w/1600,h/originalH)*s.zoom;
   const dx=Math.max(0,(1600*z-w)*.5),dy=Math.max(0,(originalH*z-h)*.5);
   s.sx=Math.min(dx,Math.max(-dx,s.sx));s.sy=Math.min(dy,Math.max(-dy,s.sy));
   plane.style.height=originalH+'px';plane.style.transform=`translate(-50%,-50%) translate(${s.sx}px,${s.sy}px) scale(${z})`;
   Object.assign(cursor.style,{width:1600*z+'px',height:originalH*z+'px',transform:`translate(-50%,-50%) translate(${s.sx}px,${s.sy}px)`});
 }
 plotCursor()
}
function plotCursor(){
 for(const pointer of $$('.remotePointer'))Object.assign(pointer.style,{left:(s.px*100)+'%',top:(s.py*100)+'%'});
}
const mouseModes=[['touch','触控板','hand'],['tilt','摇杆','gamepad-2'],['slide','平移','move'],['point','遥控器','navigation']];
function pad(which='mouse'){
 const point=which==='mouse'&&s.mode==='point',type=which==='session'?'touch':s.mode;
 const options={touch:['滑动移动指针','轻点左键，双指轻点右键，双指滑动滚屏'],tilt:['倾斜手机移动指针','回到自然握姿停下，按住下方可拖动'],slide:['平放手机，沿桌面移动','抬起暂停，放下继续移动'],point:['指向屏幕，轻点左键','按住可拖拽，右上角为右键']};
 const [title,sub]=options[type];
 return `<div class="padSurface ${point?'pointerMode':''} ${s.pause?'paused':''} ${which}" data-pad="${which}">
    ${which==='mouse'?act('right','rightTile',ic('mouse',15)+' 右键','右键单击'):''}
    <div class="padMessage"><div class="aimMarker ${type}">${type==='touch'?'<i></i>':ic(mouseModes.find(it=>it[0]===type)[2],27)}</div>
    <b>${s.pause?'已暂停':title}</b><small>${s.pause?'点“继续”恢复操作':sub}</small></div>
    <span class="touchTrail"></span>
 </div>`;
}
function trackView(){
 return `<div class="trackShell">${statusBar()}
 <header class="trackTop">${ib('end','断开并返回','chevron-left','',23)}<div class="trackLabel"><h2>独立鼠标</h2><small>${dot()} ${nameOfHost()} · ${host().ping} ms</small></div>
  <div class="fill"></div>${ib('open:gestures','操作说明','circle-help','',20)}${ib('open:sensitivity','灵敏度和触感','sliders-horizontal','',20)}
 </header>
 <div class="trackMain">
 <div class="trackSidebar">${tabs('mouseMode',mouseModes,s.mode,'modeTabs')}
   <div class="modeState"><span>${s.mode==='point'?(s.modeRef==='monitor'?'电脑屏幕':'平板画面')+' · 已校准':'灵敏度　'+s.sens.toFixed(1)+'×'}</span>${s.mode==='point'||s.mode==='tilt'?btn('calibrate','重新校准','crosshair','flat small'):btn('open:sensitivity','调整','sliders-horizontal','flat small')}</div>
 </div>
 <div class="trackPad">${pad()}</div>
 <footer class="trackActions">${btn('open:input','输入','keyboard','flat')}${btn('open:keys','快捷键','command','flat')}${btn('pause',s.pause?'继续':'暂停',s.pause?'play':'pause',s.pause?'main':'flat')}</footer>
 </div>
 ${homeBar()}</div>`;
}
// end src/session.js
