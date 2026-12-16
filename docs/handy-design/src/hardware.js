// All components share a 420 × 246 coordinate space. The small artwork has
// its own framing and details. Definitions are cached once per finish and scale.
const hwRect=(x,y,w,h,r,color,more='')=>`<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${r}" fill="${color}" ${more}/>`;
const hwPath=(path,fill,more='')=>`<path d="${path}" fill="${fill}" ${more}/>`;
const hwLine=(path,color,width=1,alpha=1)=>hwPath(path,'none',`stroke="${color}" stroke-width="${width}" opacity="${alpha}" stroke-linejoin="round" stroke-linecap="round"`);
const hwDot=(x,y,r,color,attr='')=>`<circle cx="${x}" cy="${y}" r="${r}" fill="${color}" ${attr}/>`;
const ellipse=(x,y,rx,ry,color,alpha=1)=>`<ellipse cx="${x}" cy="${y}" rx="${rx}" ry="${ry}" fill="${color}" opacity="${alpha}"/>`;
const hwRepeat=(n,fn)=>Array.from({length:n},(_,i)=>fn(i)).join('');
const paint=id=>'url(#hw-'+id+')';
const hwShadow=(x,y,w,h,alpha=1)=>ellipse(x,y,w,h,paint('shadow'),alpha);
const hwStops=stops=>stops.map(([place,color,alpha])=>`<stop offset="${place}%" stop-color="${color}" stop-opacity="${alpha??1}"/>`).join('');
const hwGradient=(id,stops,dir='0% 0% 100% 0%')=>{
 const [x1,y1,x2,y2]=dir.split(' ');
 return `<linearGradient id="hw-${id}" x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}">${hwStops(stops)}</linearGradient>`;
};
const hwRadial=(id,stops,cx=50,cy=50,r=50)=>`<radialGradient id="hw-${id}" cx="${cx}%" cy="${cy}%" r="${r}%">${hwStops(stops)}</radialGradient>`;
function tone(hex,bias){
 const mix=v=>Math.round(bias<0?v*(1+bias):v+(255-v)*bias);
 return '#'+hex.slice(1).match(/../g).map(v=>mix(parseInt(v,16)).toString(16).padStart(2,'0')).join('')
}
function finishPaint([key,[,c]]){
 const f=delta=>tone(c,delta);
 const ramp=(suffix,steps,angle)=>hwGradient(key+suffix,steps.map(([p,t])=>[p,f(t)]),angle);
 return ramp('-front',[[0,-.3],[1.4,-.04],[4,.12],[12,.02],[51,.08],[86,-.06],[94,-.1],[98,-.25],[100,-.39]])+
  ramp('-top',[[0,.02],[38,.48],[82,.15],[100,-.04]],'0% 0% 90% 80%')+
  ramp('-edge',[[0,-.45],[1,.48],[2,-.16],[7,.18],[49,.05],[91,-.04],[97,-.19],[99,.3],[100,-.52]])+
  ramp('-foot',[[0,-.56],[35,-.27],[67,-.01],[94,.27],[100,-.2]],'0% 0% 0% 100%')
}
function hardwarePaint(){
 const toneDefs=Object.entries(profile.finishes).map(finishPaint).join('');
 const root=getComputedStyle(document.documentElement);
 const walls=['ridge','moss','tide','clay'].map(name=>{
   const raw=root.getPropertyValue('--'+name).trim().replace(/^url\(["']?|["']?\)$/g,'');
   return `<image id="hw-wall-${name}" href="${raw}" width="320" height="180" preserveAspectRatio="xMidYMid slice"/>`
 }).join('');
 return `<svg id="artMaterials" xmlns="http://www.w3.org/2000/svg" aria-hidden="true" width="0" height="0" style="position:absolute"><defs>${toneDefs}${walls}
  ${hwRadial('shadow',[[0,'#030407',.88],[48,'#030407',.45],[80,'#030407',.11],[100,'#030407',0]])}
  ${hwGradient('glass',[[0,'#FFF',.12],[40,'#FFF',0],[100,'#07081b',.084]],'0% 0% 65% 100%')}
  ${hwGradient('black',[[0,'#111214'],[55,'#25272a'],[100,'#101113']],'0% 0% 0% 100%')}
  ${hwGradient('stand',[[0,'#52555b'],[66,'#8d9098'],[92,'#606268'],[100,'#b0b2b6']],'0% 0% 0% 100%')}
  ${hwGradient('edge',[[0,'#d6d7d9'],[28,'#82848a'],[86,'#525562'],[100,'#b6b6b9']],'0% 0% 0% 100%')}
  <pattern id="hw-keybed" width="7" height="2.9" patternUnits="userSpaceOnUse"><rect width="6.3" height="2.1" rx=".46" fill="#101114"/></pattern>
  <pattern id="hw-mesh" width="3" height="3" patternUnits="userSpaceOnUse"><circle cx="1.5" cy="1.8" r=".9" fill="#9a9b9d"/><circle cx="1.5" cy="1.3" r=".99" fill="#151618"/></pattern>
  <pattern id="hw-speaker" width="2.8" height="2.8" patternUnits="userSpaceOnUse"><circle cx="1.4" cy="1.4" r=".6" fill="#242628"/></pattern>
  <pattern id="hw-lattice" width="10" height="11.55" patternUnits="userSpaceOnUse">${[[2.5,2.6],[7.5,8.4]].map(([x,y])=>hwDot(x,y,3.15,paint('stand'))+hwDot(x,y-.38,2.14,'#282b2e')+hwDot(x,y+.6,.91,'#09090b')).join('')}</pattern>
  ${screenArt()}
 </defs><defs id="artInstances"></defs></svg>`
}
function deviceArtwork(key,finish,mini,id){
 const item=profile.models[key],c=profile.finishes[finish][1];
 let clip=0,defs='';
 // Fit without stretching, including narrow screens for phones and tablets.
 function panel(x,y,w,h,r=0,art=item.wall){
   const ref=id+'-display-'+clip++;
   defs+=`<clipPath id="${ref}">${hwRect(x,y,w,h,r,'#fff')}</clipPath>`;
   const factor=Math.max(w/320,h/180);
   return `<g clip-path="url(#${ref})"><use href="#hw-wall-${art}" transform="translate(${x+(w-320*factor)/2} ${y+(h-180*factor)/2}) scale(${factor})"/>${hwRect(x,y,w,h,r,paint('glass'))}</g>`
 }
 const ctx={key,finish,mini,c,panel,
   top:paint(finish+'-top'),edge:paint(finish+'-edge'),foot:paint(finish+'-foot'),front:paint(finish+'-front'),
   dark:tone(c,-.5),light:tone(c,.38)};
 let body;
 if(key==='server')body=rackCase(ctx);
 else if(key==='fold')body=foldedCase(ctx);
 else if(item.form==='laptop')body=notebookCase(ctx);
 else if(item.group==='phone'||item.group==='tablet'||key==='winpad'||key==='convertible')body=touchCase(ctx);
 else body=desktopCase(ctx);
 return `<g id="${id}"><defs>${defs}</defs>${body}</g>`
}
function hardware(d,mini=false){
 const {key,finish,item}=profile.look(d),id='hw-'+key+'-'+finish+(mini?'-small':'-big');
 if(!document.getElementById(id))$('#artInstances').insertAdjacentHTML('beforeend',deviceArtwork(key,finish,mini,id));
 const box=mini?(key==='fold'?'97 1 230 239':key==='server'?'16 15 384 224':item.group==='phone'?'147 2 126 240':
    item.form==='laptop'?'12 2 396 237':item.group==='tablet'?'37 0 346 242':
    ['macpro','tower','macstudio','mini','winmini'].includes(key)?'3 0 414 237':'37 2 346 237'):'0 0 420 246';
 return `<svg class="hardware ${mini?'miniArt':''}" data-machine="${key}" data-finish="${finish}" viewBox="${box}" aria-hidden="true" xmlns="http://www.w3.org/2000/svg"><use href="#${id}"/></svg>`;
}
