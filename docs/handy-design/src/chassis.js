function rackCase({mini,top,front,edge,dark,light}){
 // A 19-inch chassis stack in a shallow three-quarter view. No monitor.
 const side=hwPath('M34 64L84 31H382L383 182L334 216H34Z',paint('black'))+
    hwPath('M34 64L84 31H382L334 64Z',top)+hwPath('M334 64L382 31V182L334 216Z',dark);
 let box=hwShadow(210,216,203,16)+side;
 box+=hwLine('M36 65H333L381 32',light,1.7)+hwLine('M53 63L93 36H369',light,1,.48);
 for(let n=0;n<3;n++){
   const y=65+n*50;
   box+=hwPath(`M333 ${y}L382 ${y-33}v46l-49 33Z`,front)+
    hwPath(`M340 ${y+3}l37 -25v31l-37 25Z`,mini?dark:paint('mesh'),'opacity=".75"')+
    hwRect(33,y,301,47,3,edge)+hwRect(46,y+3,273,41,1.8,'#1d2024')+
    hwRect(283,y+8,30,32,1.7,paint('black'));
   for(const x of [34,320]){
     box+=hwRect(x,y+3,12,41,2,front)+hwDot(x+6,y+9,2.7,dark)+hwDot(x+6,y+38,2.7,dark)+
       hwRect(x+4,y+17,4,11,1.6,'#13181c')
   }
   if(n===1)box+=hwRect(49,y+6,230,35,2,mini?dark:paint('mesh'))+hwRect(134,y+15,62,17,3,front)+hwLine(`M144 ${y+23}h42`,dark,4);
   else for(let j=0;j<8;j++){
     const x=49+29*j;
     box+=hwRect(x,y+6,26.6,35,1.5,'#0e1014',`stroke="${dark}" stroke-width="1"`)+hwRect(x+3,y+9,20.8,20,1,mini?dark:paint('mesh'))+
       hwRect(x+3,y+31.5,20,6,1,front)+hwRect(x+16,y+33,5,2,1,j===n?'#ffbd74':'#8bdabd')
   }
   box+=hwDot(298,y+19,5.2,'#1d232b','stroke="#94d3c6" stroke-width="1.85"')+hwLine(`M291 ${y+31}h14`,'#87909e',2)
 }
 return box+hwLine('M39 214H329',dark,3)
}

function foldedCase({mini,front,edge,light,dark}){
 // A single flexible panel, with two projected halves and a recessed hinge.
 let body=hwShadow(210,221,131,13)+hwShadow(210,229,45,6);
 for(const side of [-1,1]){
   const width=side===1?106:93;
   const slant=side===1?-.17:-.225;
   body+=`<g transform="translate(${210+side*1.4} 22) matrix(${side} ${slant} 0 1 0 0)">`+
     hwRect(-1,1,width+2,204,10,edge,`stroke="${dark}" stroke-width="1"`)+
     hwRect(0,0,width-1.5,203,9.5,'#0b0b0f')+
     hwRect(1,4,width-7,195,6.5,paint('wing-base'))+
     `<g transform="scale(${(width-7)/96} 1)">`+
     hwPath('M1 101C16 53 47 8 88 29C114 42 66 88 1 101Z',paint('wing-sky'))+
     hwPath('M1 101C22 111 81 72 93 124C105 169 21 194 1 101Z',paint('wing-tail'))+
     hwPath('M1 101Q69 24 91 49Q47 66 1 101Z',paint('wing-edge'))+
     hwPath('M1 101Q81 124 54 162Q34 151 1 101Z',paint('wing-edge'),'opacity=".74"')+
     '</g>'+
     (side===1?hwLens(width-17,15,2.45):hwRect(1,4,width-7,195,6.5,'#03071b','opacity=".19"'))+
     hwRect(0,4,mini?6:10,195,1,paint('wing-fold'))+
     hwLine(`M${width} 15V191`,light,1.2,.76)+'</g>'
 }
 return body+hwRect(208.2,21.6,3.6,204,1,dark)+hwLine('M210.9 28V220',front,.78)
}

// Cases use small tonal changes, recessed lenses, hinges, keyboard decks and
// shadows. Silhouettes and proportions remain distinct after desaturation.
const hwLens=(x,y,r=1.7)=>hwDot(x,y,r,'#08090b')+hwDot(x,y,r*.67,'#233549')+hwDot(x-.3*r,y-.24*r,.27*r,'#7789a6');
function notebookCase({key,panel,mini,c,front,top,edge,light,dark}){
 const win=key==='laptop',neo=key==='neo',pro=key==='pro',air=key==='air',classic=key==='book';
 const notch=air||pro;
 const [w,h,corner,rim,deck,lip]=win?[320,189,7,5.6,27,7.5]:
   neo?[292,195,15,10.8,20,8.4]:air?[303,193,12,6.8,20,4]:
   classic?[282,186,10,11.2,20,5]:[313,198,14,6.1,15,10];
 const x=210-w/2, y=224-deck-lip-h,base=y+h,outer=x-(win?29:neo?27:21),sy=base+deck;
 const bottom=win?16:classic?17:neo?14:10, ink='#111214',keyboard=neo?light:win?tone(c,-.57):'#1d1e22';
 const rimColor=neo?c:air?light:win?dark:edge;
 const trim=mini?(win?2.2:3.6):neo?3:air?2.3:1.65;
 let result=hwShadow(210,225,203,14)+hwShadow(210,224,177,5);
 if(win)result+=hwRect(184,y-2.8,52,11,4,front);
 result+=hwRect(x,y,w,h,corner,ink,`stroke="${rimColor}" stroke-width="${trim}"`)+
  hwRect(x+.8,base-18,w-1.6,16,1.8,ink)+
  panel(x+rim,y+rim,w-2*rim,h-rim-bottom,notch?6:neo?3:1.5);
 if(notch){
   const d=pro?22:17;
   result+=hwPath(`M${210-d-3} ${y+rim-.6}H${210+d+3}q-3 0-3 3v1.8q0 4-4 4h-${d*2-8}q-4 0-4-4v-1.8q0-3-3-3Z`,ink)
 }
 result+=hwLens(210,y+(notch?10.5:win?1.8:5.6),win?1.45:2);
 if(classic&&!mini)result+=hwLine('M200 '+(base-7.2)+'h20','#a7a7a9',1.8,.6);
 if(win){
   result+=hwRect(x+22,base-4,52,6,1.2,edge)+hwRect(420-x-74,base-4,52,6,1.2,edge);
   result+=hwLine(`M${x+6} ${base-3}H${420-x-6}`,'#35383d',1.5);
 }else result+=hwRect(x+10,base-4,w-20,6,2,paint('black'));
 const L=outer,R=420-outer, bevel=win?3:neo?9:8;
 result+=hwPath(`M${L} ${sy-1}H${R}V${sy+1}Q${R-1} 224 ${R-bevel-4} 224H${L+bevel+4}Q${L+1} 224 ${L} ${sy+1}Z`,edge,`stroke="${dark}" stroke-width=".59"`);
 result+=hwPath(`M${x} ${base}H${420-x}L${R} ${sy}H${L}Z`,top,`stroke="${light}" stroke-width=".65"`);
 if(!mini){
   const kL=x+(pro?22:10),kR=420-kL,left=kL-10,right=kR+10;
   const ky=base+1.6,last=base+deck*.59;
   result+=hwPath(`M${kL-2} ${ky-1}H${kR+2}L${right+2} ${last+1}H${left-2}Z`,pro?'#17181b':neo?tone(c,-.18):tone(c,-.24));
   const rows=5;
   for(let row=0;row<rows;row++){
     const n=win?18:14, yy=ky+row*(last-ky)/rows,xx=kL-row*2,ww=(420-xx*2)/n;
     for(let col=0;col<n;col++){
       if(row===rows-1&&col>=5&&col<=8)continue;
       const len=ww*((row===rows-1&&col===4)?5:1)-1.75;
       result+=hwRect(xx+ww*col,yy,len,(last-ky)/rows*.71,.42,keyboard);
     }
   }
   if(pro||win)result+=hwLine(`M${kL-7} ${ky+.5}l-7 ${last-ky-1}M${kR+7} ${ky+.5}l7 ${last-ky-1}`,dark,win?3:7,.64);
   const padWidth=win?47:61,center=win?193:210;
   result+=hwLine(`M${center-padWidth} ${sy-1.7}l3 -${sy-last-3.7}H${center+padWidth-3}l3 ${sy-last-3.7}Z`,dark,.68,.66);
 }else result+=hwPath(`M${x+15} ${base+1}H${405-x}L${415-x} ${base+deck*.55}H${x+5}Z`,keyboard,'opacity=".83"');
 result+=hwLine(`M${L+1} ${sy}H${R-1}`,light,.85);
 if(!win)result+=hwPath(`M179 ${sy}H241q-1 3-7 3h-48q-6 0-7-3Z`,dark,'opacity=".64"');
 else result+=hwLine(`M${L+9} ${sy+2.2}H${R-9}`,dark,1.2,.6)+hwDot(R-25,sy+4,.98,'#e4f9ff');
 return result
}

function touchCase({key,mini,panel,top,front,dark,edge,light}){
 const phone=profile.models[key].group==='phone',isWin=key==='convertible'||key==='winpad';
 const isPhone=key==='iphone',applePad=key==='ipad', isMate=key==='matepad',hybrid=key==='convertible';
 const [w,h,r,rim]=phone?(isPhone?[106,220,23,4.1]:key==='harmony'?[108,220,22,3.4]:[104,220,13,4]):
  (applePad?[287,214,15,10]:isWin?[294,184,10,10.5]:isMate?[304,206,16,8.4]:[322,206,15,10]);
 const x=210-w/2,y=phone?9:hybrid?11:(234-h)*.5,b=y+h;
 let out=hwShadow(210,phone?229:hybrid?225:b+1,phone?86:190,10)+hwShadow(210,phone?229:hybrid?225:b,phone?57:153,4);
 out+=hwRect(x-1.6,y+26,4,phone?22:29,1.3,front)+hwRect(420-x-2,y+45,4,phone?28:17,1.4,front);
 if(!phone)out+=hwRect(x+30,y-1.9,36,4,1.75,edge);
 out+=hwRect(x-1.5,y-1.5,w+3,h+3,r+2,edge,`stroke="${dark}" stroke-width=".9"`)+
     hwRect(x,y,w,h,r,'#111215')+panel(x+rim,y+rim,w-rim*2,h-rim*2,r*.7);
 if(isPhone||key==='harmony'){
    const width=isPhone?32:26;
    out+=hwRect(210-width/2,y+7.4,width,7.7,4,'#090909')+hwLens(210+width*.3,y+11.2,1.78)
 }else if(phone)out+=hwLens(210,y+10.4,2.25);
 else out+=hwLens(isMate?x+5:210,isMate?y+h/2:y+5,1.6);
 if(!isWin)out+=hwRect(210-(phone?19:45),b-rim-6,phone?38:90,2,1,'#fff','opacity=".74"');
 if(hybrid){
   out+=hwPath('M61 194H359L394 224H26Z',front)+hwPath('M26 224H394L389 227H32Z',dark);
   out+=hwPath('M72 197H348L364 212H56Z',mini?dark:paint('keybed'));
   out+=hwLine('M156 222L161 214H259L264 222Z',dark,.8)+hwLine('M62 194H358',light,1.5)
 }
 if(isWin||isMate){
   const xp=isMate?368:371;
   out+=`<g transform="rotate(7 ${xp} 105)">${hwRect(xp,41,7,150,3.5,edge,`stroke="${dark}" stroke-width=".44"`)}${hwPath(`M${xp} 187h7l-3.5 10Z`,dark)}${hwRect(xp,63,7,1,.2,dark)}</g>`
 }
 return out
}

function computerBody({key,mini,edge,front,top,c,dark,light}){
 if(key==='tower'){
   return hwShadow(349,218,68,8)+
    hwPath('M303 53L340 44L402 46V206L363 215L303 211Z',dark,`stroke="${c}" stroke-width=".8"`)+
    hwPath('M303 53L340 44L402 46L363 55Z',top)+
    hwPath('M303 53L363 55V215L303 212Z',front,`stroke="${light}" stroke-width=".5"`)+
    hwPath('M307 57H359V210H307Z',paint('black'))+
    hwPath('M309 59H357V190H309Z',mini?dark:paint('mesh'))+
    hwPath('M370 67L396 61V181L370 187Z',paint('mesh'),'opacity=".47"')+
    hwLine('M363 54V214',light,.77)+hwRect(311,212,46,4,.4,dark)+
    hwRect(324,199,5.8,2.4,.6,'#090a0a')+hwRect(334,199,5.8,2.4,.6,'#090a0a')+
    hwDot(349,200,3.4,'#16171a','stroke="#919196" stroke-width=".7"')+hwDot(349,200,1,'#ffcf8a')
 }
 if(key==='macpro'){
   const rail=d=>hwLine(d,'#44464d',7)+hwLine(d,paint('edge'),6)+hwLine(d,'#f7f8f8',1.4,.95);
   return hwShadow(350,219,74,9)+
    rail('M312 213V47Q312 37 321 35L344 31Q351 30 351 38V201')+
    rail('M367 213V47Q367 37 376 35L399 31Q406 30 406 38V201')+
    hwPath('M305 52L342 46H410V199L373 206H305Z',paint('stand'))+
    hwPath('M305 52L343 45H409L373 52Z',top)+
    hwPath('M373 52L410 46V199L373 206Z',front)+
    hwRect(305,52,68,154,2,edge)+
    hwRect(310,56,58,146,1.5,mini?paint('stand'):paint('lattice'))+
    hwRect(309,210,11,7,1,paint('edge'))+hwRect(362,210,11,7,1,paint('edge'))+
    hwLine('M375 54V203',light,1.05)+hwDot(360,49,1.5,'#8c8e91')
 }
 if(key==='macstudio'||key==='mini'||key==='winmini'){
   const studio=key==='macstudio',small=key==='mini',win=key==='winmini';
   const left=studio?278:small?302:289, width=studio?124:small?91:103, ht=studio?66:small?37:48,
    topY=219-ht, cap=small?7:10,cy=topY+ht*.6;
   let body=hwShadow(left+width/2,221,width*.61,7)+hwRect(left+9,211,width-18,10,4,'#1d2022')+
    hwRect(left,topY,width,ht,win?5:10,front,`stroke="${dark}" stroke-width=".6"`)+
    hwPath(`M${left+.6} ${topY+cap}Q${left+1.5} ${topY} ${left+12} ${topY}H${left+width-12}Q${left+width-2} ${topY} ${left+width-.6} ${topY+cap}Z`,top)+
    hwLine(`M${left+2} ${topY+cap}h${width-4}`,light,.68);
   if(win){
     body+=hwRect(left+4,topY+cap+3,width-8,ht-cap-6,3,dark)+hwRect(left+9,topY+cap+7,width-41,ht-cap-15,1,paint('mesh'))+
     hwDot(left+width-16,cy,5,dark,'stroke="#7aaadc" stroke-width="1.55"')
   }else{
     const p=left+(studio?22:16);
     body+=hwRect(p,cy-1.4,8,3,1.4,'#15171d')+hwRect(p+13,cy-1.4,8,3,1.4,'#15171d')+
       hwDot(left+width-10,cy,.9,'#fff');
     if(studio)body+=hwRect(left+width-49,cy-1,26,2,.55,'#28292d');
     else body+=hwDot(left+width-24,cy,2.4,'#202123')
   }
   return body;
 }
 return ''
}

function desktopCase(ctx){
 const {key,mini,panel,c,dark,front,edge,top,foot,light}=ctx;
 const tower=key==='tower'||key==='macpro',compactBox=['mini','macstudio','winmini'].includes(key);
 const standMac=['mac','mini','macstudio','macpro'].includes(key);
 const imac=key==='imac',imacPro=key==='imacpro',aio=key==='aio';
 const center=tower?160:compactBox?161:210;
 const w=tower?283:compactBox?288:imac||imacPro?287:315;
 const x=center-w/2,px=imac?8.5:imacPro?12.5:aio?5.8:6.1;
 const y=imac?9:imacPro?8:standMac?14:15;
 const panelH=(w-2*px)*.5625,chin=imac?23:imacPro?24:aio?17:0;
 const bottom=y+panelH+px+(imac||imacPro||standMac?px:9.1),end=bottom+chin;
 let body=hwShadow(209,222,207,16)+hwShadow(center,218,93,7);
 if(tower)body+=computerBody(ctx);
 if(imac||imacPro||standMac){
   const neck=imac?27:imacPro?26:20,span=imac?36:imacPro?39:40;
   body+=hwPath(`M${center-neck} 150h${2*neck}l3 59 8 8H${center-neck-11}l8-8Z`,foot,
     `stroke="${dark}" stroke-width=".6"`)+
     hwPath(`M${center-span+5} 211H${center+span-5}l7 6v2h-${span*2+4}v-2Z`,edge)+
     hwPath(`M${center-span+5} 211H${center+span-5}l7 5h-${span*2+4}Z`,front)+
     hwLine(`M${center-span} 216h${2*span}`,light,.8)
 }else if(aio){
   body+=hwLine('M191 167L132 218H288L229 167',dark,7)+hwLine('M191 167L132 218H288L229 167',front,5);
 }else if(key==='pc'){
   body+=hwPath('M192 153H228L231 212L298 220L291 222L210 216L129 222L122 220L189 212Z',front,'stroke="#72757b" stroke-width=".8"')
 }else{
   body+=hwPath(`M${center-23} 150h46l4 62h-54Z`,foot)+hwPath(`M${center-45} 209h90l13 8v3h-116v-3Z`,edge)+
     hwPath(`M${center-45} 209h90l13 8h-116Z`,top);
 }
 const border=imac?'#fbfaf7':'#0d0e10',rim=imac?6:standMac?4:5;
 body+=hwRect(x,y,w,end-y,rim,border,`stroke="${imac?dark:standMac?edge:paint('edge')}" stroke-width="${imac?1.25:1.6}"`)+
    panel(x+px,y+px,w-2*px,panelH,imac?1.5:1);
 if(imac||imacPro||aio){
   body+=hwPath(`M${x} ${bottom}h${w}v${chin-rim}q0 ${rim}-${rim} ${rim}h-${w-2*rim}q-${rim} 0-${rim}-${rim}Z`,imac?c:front)+
     hwLine(`M${x+1} ${bottom}H${x+w-1}`,imac?light:dark,.8)+hwLens(center,y+px/2,imac?1.94:1.4);
   if(aio)body+=hwRect(x+5,bottom+3,w-10,chin-6,1.5,paint('speaker'),'opacity=".6"');
 }else{
   if(standMac)body+=hwLens(center,y+3,1.2);
   else body+=hwLine(`M${x+3} ${bottom-2}h${w-6}`,'#323338',.65)+hwDot(x+w-13,bottom-4.2,.84,'#e7eafa')
 }
 if(compactBox)body+=computerBody(ctx);
 if(!mini){
   const k=center-(compactBox?95:99),mat=imac?c:standMac?front:paint('stand');
   body+=`<g transform="translate(${k} 0)">${hwShadow(88,229,103,5)}
    ${hwPath('M9 217H162L171 224V228H0V224Z',mat,`stroke="${dark}" stroke-width=".6"`)}
    ${hwPath('M9 217H162L171 224H0Z',imac?light:mat)}${hwPath('M12 217H161L168 224H4Z',paint('keybed'),imac?'opacity=".45"':'')}
    ${hwRect(62,222,45,1.6,.55,imac?light:'#191b1c')}
    ${hwShadow(193,228,23,5)}${hwPath('M181 226C181 212 207 212 207 226Q206 229 194 229Q182 229 181 226Z',imac?top:edge,`stroke="${dark}" stroke-width=".65"`)}
    ${!standMac&&!imac?hwLine('M194 217v4',dark,1):''}
   </g>`
 }
 return body
}
