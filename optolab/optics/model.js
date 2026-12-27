// The optical forward model has no dependency on the 3D renderer or the DOM.
export const TAU=2*Math.PI;
export const names={pockets:'偏心盲孔与方槽',gauge:'X02 孔槽试块',wave:'连续起伏曲面',ring:'偏心通孔',twin:'X03 双峰与倒扣',cone:'圆锥',disc:'圆柱',block:'方体'};
export const colors=['#43e8e0','#ffac52'];
export const RAD=90;
const sq=x=>x*x;
export function opening(k,x,y){
  if(k==='gauge'){
    if(x*x+y*y<56.25)return 1;
    if(sq(x-20)+y*y<56.25)return 2;
    if(Math.abs(x+20)<7.5&&Math.abs(y)<7.5)return 3;
    if(Math.abs(x)<10&&Math.abs(y-22)<7.5)return 4;
  }else if(k==='pockets'){
    if(sq(x-16)+sq(y-6)<56.25)return 1;
    if(Math.abs(x+16)<7.5&&Math.abs(y+6)<7.5)return 2;
  }else if(k==='ring'&&sq(x-14)+sq(y+5)<64)return 1;
  return 0;
}

export function height(k,x,y){
  const r=x*x+y*y;
  if(k==='gauge')return r>=1600?0:opening(k,x,y)?115:120;
  if(k==='pockets')return Math.max(Math.abs(x),Math.abs(y))>=40?0:opening(k,x,y)?65:70;
  if(k==='ring')return r<44*44&&!opening(k,x,y)?55:0;
  if(k==='wave')return r<43*43?55+12*Math.sin(x/10)*Math.cos(y/12)+8*Math.sin(y/8):0;
  if(k==='disc')return r<1600?65:0;
  if(k==='block')return Math.max(Math.abs(x),Math.abs(y))<40?80:0;
  if(k==='cone')return Math.max(0,90-2*Math.sqrt(r));
  if(k==='twin'){
    if(sq(x+18)+y*y<256)return 100;
    if(sq(x-18)+y*y<196)return 95;
    if(r<81)return 57;
    return r<1024?65:r<2025?45:0;
  }
  throw Error('未知工件');
}

export function visible(k,x,y,z,e){
  const dx=(e[0]-x)/(e[2]-z),dy=(e[1]-y)/(e[2]-z);
  function hitsCylinder(bottom,top,cx,r){
    if(z>=top)return false;
    const t=Math.min(top-z,Math.max(0,bottom-z,-((x-cx)*dx+y*dy)/Math.max(dx*dx+dy*dy,1.e-16)));
    return sq(x-cx+t*dx)+sq(y+t*dy)<r*r;
  }
  function hitsBox(h){
    let lo=0,hi=h;
    for(const [u,v] of [[x,dx],[y,dy]]){
      if(Math.abs(v)<1.e-14){if(Math.abs(u)>=40)return false;continue}
      const a=(-40-u)/v,b=(40-u)/v;
      lo=Math.max(lo,Math.min(a,b));hi=Math.min(hi,Math.max(a,b));
    }
    return lo<hi;
  }
  if(k==='twin'){
    if(hitsCylinder(0,45,0,45)||hitsCylinder(65,100,-18,16)||hitsCylinder(65,95,18,14))return false;
    if(z===57&&sq(x+8*dx)+sq(y+8*dy)>=81)return false;
    return !(z<57&&hitsCylinder(45,65,0,32));
  }
  if(k==='wave'){
    // March upward in physical millimetres for the non-analytic intersections.
    for(let t=.15;z+t<75;t+=.40)if(height(k,x+dx*t,y+dy*t)>z+t+.0001)return false;
    return true;
  }
  if(k==='cone'){
    const r=45-z/2;
    if(z>0)return x*dx+y*dy+.5*r>=0;
    const a=dx*dx+dy*dy-.25,b=2*(x*dx+y*dy)+45;
    if(a<=0)return true;
    const t=Math.max(0,Math.min(90,-.5*b/a));
    return (a*t+b)*t+x*x+y*y-2025>=0;
  }
  if(k==='ring'&&opening(k,x,y)){
    return opening(k,x+55*dx,y+55*dy)===1;
  }
  if(!z){
    if(k==='block'||k==='pockets')return !hitsBox(k==='block'?80:70);
    return !hitsCylinder(0,k==='gauge'?120:k==='disc'?65:55,0,k==='ring'?44:40);
  }
  if((k==='gauge'&&z===115)||(k==='pockets'&&z===65)){
    return opening(k,x,y)===opening(k,x+5*dx,y+5*dy);
  }
  return true;
}

export function project(rig,x,y,z){
  const o=rig.pupil,K=rig.K,[k1,k2,p1,p2,k3]=rig.dist;
  const mul=a=>a[0]*(x-o[0])+a[1]*(y-o[1])+a[2]*(z-o[2]);
  const w=mul(rig.rot[2]);
  if(w<=0)return null;
  const a=mul(rig.rot[0])/w,b=mul(rig.rot[1])/w,r2=a*a+b*b;
  const h=1+r2*(k1+r2*(k2+r2*k3));
  return [K[0][0]*(a*h+2*p1*a*b+p2*(r2+2*a*a))+K[0][2],
          K[1][1]*(b*h+2*p2*a*b+p1*(r2+2*b*b))+K[1][2]];
}

// Positive angles rotate the table counterclockwise as seen from +Z.
export function trace(rig,kind,degrees,dx,dy,channel,pitch=.20){
  const t=degrees*TAU/360,c=Math.cos(t),s=Math.sin(t);
  const turn=q=>[c*q[0]+s*q[1]-dx,c*q[1]-s*q[0]-dy,q[2]];
  const beam=rig.beams[channel],source=turn(beam.origin),eye=turn(rig.pupil);
  const [vx,vy]=beam.direction;
  const line=[];
  for(let i=0;i<Math.round(2*RAD/pitch);i++){
    const r=(i+.5)*pitch-RAD,X=vx*r,Y=vy*r;
    const x=c*X+s*Y-dx,y=c*Y-s*X-dy,z=height(kind,x,y);
    const illuminated=visible(kind,x,y,z,source);
    const seen=visible(kind,x,y,z,eye),uv=project(rig,X,Y,z);
    const inside=uv && uv[0]>=0&&uv[1]>=0&&uv[0]<rig.width&&uv[1]<rig.height;
    line.push({x,y,z,r,X,Y,uv,illuminated,seen,ok:!!(illuminated&&seen&&inside),
      reason:!illuminated?'照明受挡':!seen?'观察受挡':!inside?'超出画幅':'可见'});
  }
  return line;
}
