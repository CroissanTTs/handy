/* Original generative wallpaper and device renderings. These are not captured desktops.
   Run tests/render_art.py to regenerate the WebP assets with a local browser. */
(() => {
'use strict';
const clamp = x => Math.max(0, Math.min(1,x));
const mix = (a,b,t) => a + (b-a)*clamp(t);
const lerp = (a,b,t) => a.map((v,i)=>mix(v,b[i],t));
let seed=126477;
function random(){seed=(Math.imul(1664525,seed)+1013904223)>>>0;return seed/4294967296}
const ngrid=Float32Array.from({length:512*512},()=>random()-.5);
function noise(x,y) {
  const i=Math.floor(x), j=Math.floor(y), u=x-i,v=y-j;
  const X=(i+1)&511, Y=((j+1)&511)<<9, A=i&511,B=(j&511)<<9;
  const s=u*u*(3-2*u), t=v*v*(3-2*v);
  return (1-t)*((1-s)*ngrid[A+B]+s*ngrid[X+B])+t*((1-s)*ngrid[A+Y]+s*ngrid[X+Y]);
}
function fbm(x,y,oct=5,decay=.53) {
  let value=0,amp=1;
  for (let i=0;i<oct;i++){
    value+=noise(x,y)*amp;
    const x1=1.89*x+.79*y;
    y=-.79*x+1.89*y; x=x1; amp*=decay;
  }
  return value;
}
function surface(w,h){
  const cvs=document.createElement('canvas');cvs.width=w;cvs.height=h;
  return cvs.getContext('2d');
}
function ridge(arr,x){
  for(let n=1;n<arr.length;n++){
    const a=arr[n-1], b=arr[n];
    if(x<=b[0])return mix(a[1],b[1],(x-a[0])/(b[0]-a[0]));
  }
  return arr.at(-1)[1];
}
const peaks=[
 [[0,.29],[.14,.34],[.265,.29],[.315,.333],[.42,.366],[.55,.39],[.644,.405],[.786,.35],[.88,.355],[1,.32]],
 [[0,.304],[.19,.41],[.25,.366],[.38,.435],[.54,.49],[.69,.408],[.76,.47],[.94,.34],[1,.33]],
 [[0,.43],[.155,.334],[.226,.396],[.35,.389],[.465,.494],[.59,.49],[.63,.53],[.72,.47],[.84,.342],[.895,.362],[1,.23]],
 [[0,.255],[.092,.369],[.145,.414],[.164,.399],[.218,.443],[.267,.455],[.309,.491],[.41,.507],[.52,.552],[.66,.59],[.79,.578],[1,.466]],
 [[0,.58],[.26,.61],[.483,.61],[.55,.571],[.712,.515],[.766,.498],[.814,.46],[.843,.454],[.89,.416],[.934,.41],[1,.35]],
 [[0,.44],[.105,.499],[.19,.562],[.29,.611],[.38,.625],[.59,.68],[.73,.69],[.83,.74],[1,.72]],
 [[0,.778],[.237,.74],[.41,.714],[.553,.69],[.593,.675],[.7,.62],[.77,.618],[.86,.589],[.9,.539],[1,.52]],
 [[0,.528],[.055,.546],[.16,.632],[.23,.672],[.312,.706],[.39,.717],[.46,.752],[.55,.805],[.6,.81],[.72,.851],[.87,.85],[1,.9]],
 [[0,.914],[.215,.904],[.33,.857],[.49,.817],[.57,.771],[.7,.713],[.79,.73],[.826,.675],[.88,.654],[1,.582]],
 [[0,.676],[.087,.724],[.158,.78],[.21,.827],[.393,.916],[.56,.923],[.68,.973],[1,1.15]],
 [[0,1.3],[.32,1.04],[.47,.968],[.59,.909],[.68,.885],[.755,.84],[.837,.817],[.92,.745],[1,.73]]
];
function landscape(w=2048,h=1152){
 const ctx=surface(w,h), data=ctx.createImageData(w,h), out=data.data;
 const ox=.586,oy=.297;
 const range=peaks.map((ridgePoints,i)=>Float32Array.from({length:w},(_,px)=>{
    const x=px/w;
    return ridge(ridgePoints,x)+fbm(x*18+18*i,171+i,8,.64)*(.032+.006*Math.sin(i*7)) + noise(x*562,i*8+37)*.0022;
 }));
 const shades=[[185,109,64],[154,89,55],[116,72,54],[88,56,43],[74,49,43],[59,41,38],[46,37,35],[33,30,30],[25,25,27],[15,19,22],[11,15,19]];
 for(let y=0;y<h;y++){
  const v=y/h;
  for(let x=0;x<w;x++){
    const u=x/w;
    let k=range.length-1;
    while(k>=0&&range[k][x]>v)k--;
    const dx=(u-ox)*w/h,dy=v-oy;
    const d2=dx*dx+dy*dy, light=Math.exp(-2.9*d2);
    let c;
    if(k<0){
      const cloud=fbm(6*u,11*v,4);
      const haze=fbm(7*u+cloud*.7,v*37+cloud*.8,5);
      const wisps=fbm(6*u-12*v,v*93+cloud*4,4);
      const band=clamp(1.4*v+light*.6+.085*cloud+.065*haze);
      const dark=[52,52,61], dusk=[199,106,63], apricot=[255,197,117];
      const t=band+.03*wisps;
      c=lerp(lerp(dark,dusk,t*1.45),apricot,(t-.61)*2.42);
      const nc=clamp((haze+wisps*.29+.32*cloud-.11)*2.2)*clamp(1-v*2);
      const bloom=1/(1+d2*80);
      const sun=clamp((.046-Math.sqrt(d2))*h+.5);
      c=c.map((z,i)=>z+nc*[-35,-38,-26][i]+bloom*[76,69,54][i]);
      c=lerp(c,[255,248,206],sun);
    }else{
      const depth=v-range[k][x];
      const side=Math.tanh((u-ox)*11);
      const shift=Math.floor(x+(v-.5)*w*side*.28+4*noise(u*40,v*62)+18*noise(u*12,v*12));
      const pos=Math.min(w-9,Math.max(8,shift));
      const slope=range[k][pos+8]-range[k][pos-8];
      const atmos=light*light*clamp(1.24-k*.139)*(1+Math.max(0,depth*2));
      const r=fbm(u*14+k*31,v*6+.3*k,4);
      const volume=fbm(u*53+side*(v-.5)*31+r*2.1,v*20+13*k,6,.62);
      const clefts=fbm(127*u+side*(v-.48)*52+r*4+volume*.9,50*v,4);
      const shadow=Math.max(0,Math.min(1,-side*slope*21+volume*.62+clefts*.38-.025));
      const lit=shadow*Math.min(1,Math.exp(-depth*11))*(1.1-Math.abs(.21-k*.1));
      const haze=Math.min(.28,Math.max(0,(v-.43-k*.03)*2))*(1+volume*.29);
      c=shades[k].map((z,i)=>z+(volume+.35*clefts+.35*r)*(12-k*.7)+lit*[44,27,12][i]+haze*[110,56,23][i]*(1-k/11)+atmos*[66,41,19][i]);
      if(k<4)c=lerp(c,[255,203,131],1/(1+95*d2)*.59);
    }
    const grain=(random()+random()+random()-1.5)*5;
    const shade=1-.18*((u-.5)**2+(v-.5)**2);
    const p=4*(x+w*y);
    for(let i=0;i<3;i++)out[p+i]=Math.min(255,c[i])*shade+grain;
    out[p+3]=255;
  }
 }
 ctx.putImageData(data,0,0);
 return ctx.canvas;
}
function bands(w=1600,h=1000,style=0) {
  const ctx=surface(w,h), data=ctx.createImageData(w,h),out=data.data;
  const palettes=[[[13,26,46],[32,75,125],[119,177,204],[229,219,184]],[[28,35,37],[69,87,80],[151,157,117],[230,201,142]],[[39,35,45],[88,76,101],[154,133,152],[239,182,140]]];
  const [a,b,c,d]=palettes[style];
  for(let y=0;y<h;y++)for(let x=0;x<w;x++){
    const u=x/w,v=y/h;
    const r=Math.sqrt((u-.76)**2+((v-.5)*.6)**2);
    const n=v-.43*Math.sin(u*4-2.9)+.17*Math.cos(v*4+u*3)+.62*u;
    const f=(n*1.72-.22+Math.cos(r*8)*.08);
    const m=f-Math.floor(f);
    let col=lerp(a,lerp(b,c,m*m*m),Math.sqrt(m));
    col=lerp(col,d,m**17*clamp(1.4-r));
    const p=(x+y*w)*4;
    const grain=(random()+random()-1)*6;
    for(let i=0;i<3;i++)out[p+i]=col[i]*(1-.25*r)+grain;
    out[p+3]=255;
  }
  ctx.putImageData(data,0,0);
  return ctx.canvas;
}
window.createHandyArt=(name)=>{
  let canvas=name==='ridge'?landscape():bands(1600,1000,Number(name));
  return canvas.toDataURL('image/webp',name==='ridge'?.93:.88);
};
})();
