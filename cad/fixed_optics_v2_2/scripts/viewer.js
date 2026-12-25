import * as T from 'three';
import {OrbitControls} from 'three/examples/jsm/controls/OrbitControls.js';
import {STLLoader} from 'three/examples/jsm/loaders/STLLoader.js';
import {mergeVertices} from 'three/examples/jsm/utils/BufferGeometryUtils.js';
const $=s=>document.getElementById(s),spec=window.model,scene=new T.Scene(),el=$('render'),bg=0xf2f5f7;
let camera=new T.OrthographicCamera(-360,360,360,-360,1,6000);camera.up.set(0,0,1);
const renderer=new T.WebGLRenderer({antialias:true,alpha:true,preserveDrawingBuffer:true});
renderer.setPixelRatio(Math.min(devicePixelRatio,2));el.appendChild(renderer.domElement);
const controls=new OrbitControls(camera,renderer.domElement);controls.screenSpacePanning=true;
controls.zoomSpeed=1.2;controls.minZoom=.22;controls.maxZoom=8;controls.enableDamping=false;
const node=(p=scene)=>{let g=new T.Group();p.add(g);return g},rotor=node(),motor=node(),fixed=node(),board=node();
const loader=new STLLoader(),geo={},mat={},edges={},all=[],objT=new T.Matrix4();
for(let [key,a] of Object.entries(spec.parts)){
 let b=Uint8Array.from(atob(a.data),t=>t.charCodeAt(0));
 let g=loader.parse(b.buffer);geo[key]=g;
 mat[key]=new T.MeshStandardMaterial({color:'#'+a.color,metalness:.17,roughness:.64,side:T.DoubleSide});
 edges[key]=new T.EdgesGeometry(g,29);
}
const edgeMat=new T.LineBasicMaterial({transparent:true,opacity:.30,color:0x182934});
for(let i of spec.instances){
 let m=new T.Mesh(geo[i.key],mat[i.key]);m.userData=i;let p=['spin','gauge'].includes(i.group)?rotor:fixed;
 if(i.key==='T13_Pin'||i.key==='T12_Axis'){p=motor;motor.position.set(-spec.c,0,0);}
 p.add(m);m.applyMatrix4(new T.Matrix4().set(...i.T.flat()));if(p===motor)m.position.sub(motor.position);
 m.userData.z=m.position.z;all.push(m);m.add(new T.LineSegments(edges[i.key],edgeMat));
}
const hemi=new T.HemisphereLight(0xffffff,0xb5c8df,1.81);hemi.position.set(0,0,500);scene.add(hemi);
for(const [p,v] of [[[300,500,690],2.0],[[-450,-380,380],1.45],[[120,60,-450],.8]]){
 let l=new T.DirectionalLight(0xffffff,v);l.position.set(...p);scene.add(l)}

const axes=node(),planes=node();
function seg(a,b,col,r=.65,p=axes){
 let A=new T.Vector3(...a),B=new T.Vector3(...b),m=new T.Mesh(new T.CylinderGeometry(r,r,A.distanceTo(B),8),new T.MeshBasicMaterial({color:col}));
 m.position.copy(A).lerp(B,.5);m.quaternion.setFromUnitVectors(new T.Vector3(0,1,0),B.sub(A).normalize());p.add(m)
}
for(let [key,[v]] of Object.entries(spec.lights)){
 let color={camera:0x008bbf,A:0xe65027,B:0xb44885}[key];seg(v,[0,0,key==='camera'?330-276*Math.tan(41.3*Math.PI/180):60],color,.65,axes);
 if(key!='camera'){
 let r=Math.hypot(...v.slice(0,2)),x=v[0]/r*84.853,y=v[1]/r*84.853;
 let g=new T.BufferGeometry().setFromPoints([[x,y,0],[-x,-y,0],[-x,-y,120],[x,y,120]].map(a=>new T.Vector3(...a)));g.setIndex([0,1,2,0,2,3]);
 planes.add(new T.Mesh(g,new T.MeshBasicMaterial({color,side:T.DoubleSide,transparent:true,opacity:.22,depthWrite:false})))}
}
const frustum=node();let cv=new T.Vector3(-138,-239.02301144,330),aF=41.3*Math.PI/180;
let uF=.5,vF=Math.sqrt(.75);
let main=new T.Vector3(uF*Math.cos(aF),vF*Math.cos(aF),-Math.sin(aF)),right=new T.Vector3(vF,-uF,0),up=new T.Vector3(uF*Math.sin(aF),vF*Math.sin(aF),Math.cos(aF));
let eye=cv.clone().addScaledVector(main,30);
let corners=[[-1,-1],[-1,1],[1,1],[1,-1]].map(([a,b])=>eye.clone().addScaledVector(main,460).addScaledVector(right,a*460*1.863/6).addScaledVector(up,b*460*2.484/6));
corners.forEach((p,i)=>{seg(eye.toArray(),p.toArray(),0x307bb4,.4,frustum);seg(p.toArray(),corners[(i+1)%4].toArray(),0x307bb4,.38,frustum)})
const dialmark=node(rotor);seg([41,0,1],[91,0,1],0xffac31,1.1,dialmark);
let height=700,view='whole',angle=0,play=false;
function show(){renderer.render(scene,camera)}
function resize(){let w=el.clientWidth,h=el.clientHeight;renderer.setSize(w,h);let d=Math.max(height,height*1.1*h/w);camera.top=d/2;camera.bottom=-d/2;camera.right=d*w/h/2;camera.left=-camera.right;camera.updateProjectionMatrix();show()}
function refresh(){
 angle=Number($('turn').value);$('deg').textContent=angle+'°  /  '+Math.round(angle*40)+' 脉冲';
 rotor.rotation.z=T.MathUtils.degToRad(angle);motor.rotation.z=rotor.rotation.z*4.5
 for(let m of all){
 let {key:k,group:g}=m.userData;
 if (m.userData.Alt) {let mm=new T.Matrix4().set(...($('alt').checked?m.userData.Alt:m.userData.T).flat());mm.decompose(m.position,m.quaternion,m.scale)}
 let cover=g==='cover', env=g==='envelope';
 m.visible=view==='cover'?!env:view==='drive'?['drive','spin'].includes(g)&&!['T03_Hub','T04_Table','S09_Table','T08_HomeMark','T09_Hall','T10_HallClip'].includes(k):view==='under'?!cover&&!env&&!['A02D_Deck','A06_Brace','A04_Lip'].includes(k)&&g!=='optic'&&g!=='bolt'&&!k.startsWith('A05'):view==='head'?(m.position.x< -50&&m.position.y< -184&&(['optic','bolt'].includes(g)||k.startsWith('A05'))):view==='cal'?k.startsWith('T0')||k==='T17_Collar':!env&&!cover;
 if(view==='gauge')m.visible=false;
 if(g==='gauge')m.visible=view==='gauge'||($('block').checked&&['whole','side','top'].includes(view));
 if(env)m.visible=$('target').checked&&['whole','top','side'].includes(view);
 if(env){m.material.transparent=true;m.material.opacity=.18;m.material.depthWrite=false}
 if(g==='bolt'&&!$('bolts').checked)m.visible=false;
 }
 dialmark.visible=['whole','side','top','cal','under'].includes(view);frustum.visible=$('alt').checked&&['whole','top','side'].includes(view);axes.visible=$('axis').checked&&['whole','top','side'].includes(view);
 planes.visible=$('planes').checked&&['whole','top','side','gauge'].includes(view);show()
}
function setView(v){
 view=v;let [p,t,h]={
 whole:[[180,900,540],[-40,-87,124],767],top:[[-40,-88,1000],[-40,-87,0],575],side:[[-840,390,175],[-40,-87,122],706],gauge:[[0,-54,410],[0,0,106],125],
 cover:[[485,850,520],[-40,-87,127],844],head:[[380,610,278],[-122,-249,324],230],
 drive:[[460,700,528],[-56,0,-57],323],under:[[140,880,970],[-40,-87,-55],676],cal:[[105,395,38],[0,0,-47],250]}[v];
 height=h;camera.position.set(...p);controls.target.set(...t);camera.zoom=1;controls.update()
 for(const b of document.querySelectorAll('[data-view]'))b.classList.toggle('active',b.dataset.view===v)
 $('hint').textContent={gauge:'中央与偏置圆孔 Ø15，方槽 15 × 15，深度均为 5 mm。',whole:'相机竖装，试块高 120 mm。可拖动回转角检查激光切面。',top:'相机沿对角线观察。两光面锐角约 80°。',side:'显示轴线及理想光平面，未计镜头畸变和遮挡。',cover:'前侧快拆门向外取下。联锁性能待实物验证。',head:'相机竖装，双耳支撑。左侧锁紧，右侧装配前预紧。',drive:'16 齿与 72 齿同步轮。带和轮按节径简化。',under:'已移除上盖及光学组件，展示驱动和布线区域。',cal:'主轴、轴承座、从动轮及零位磁标。'}[v];resize();refresh()
}
controls.addEventListener('change',show);
for(const b of document.querySelectorAll('[data-view]'))b.onclick=()=>setView(b.dataset.view);
for(const inp of document.querySelectorAll('input'))inp.addEventListener('input',refresh);
$('play').onclick=()=>{play=!play;$('play').textContent=play?'暂停':'回转演示';if(play)tick()};
let last=0;
function tick(t=0){if(!play)return;if(t-last>45){last=t;$('turn').value=(angle+1)%360;refresh()}requestAnimationFrame(tick)}
$('reset').onclick=()=>{if(play)$('play').click();$('turn').value=0;$('target').checked=false;$('block').checked=true;$('alt').checked=false;$('axis').checked=true;$('bolts').checked=true;$('planes').checked=true;setView('whole')};
let down;
el.onpointerdown=e=>down=[e.clientX,e.clientY];
el.onpointerup=e=>{if(!down||Math.hypot(e.clientX-down[0],e.clientY-down[1])>4)return;
 let r=el.getBoundingClientRect(),ray=new T.Raycaster();ray.setFromCamera({x:2*(e.clientX-r.left)/r.width-1,y:1-2*(e.clientY-r.top)/r.height},camera);
 let result=ray.intersectObjects(all.filter(m=>m.visible&&m.parent.visible),false)[0];
 if(result){let k=result.object.userData.key,b=spec.parts[k];$('sel').textContent=b.name;$('code').textContent=k+'   /   '+b.material+'  × '+b.qty}};
window.onresize=resize;setView('whole');window.ready=true;
