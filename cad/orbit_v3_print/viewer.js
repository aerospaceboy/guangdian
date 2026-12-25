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
 let m=new T.Mesh(geo[i.key],mat[i.key]);m.userData=i;let p=i.group===5?board:[1,3,4].includes(i.group)?rotor:fixed;
 if(i.key==='C04_Pinion'||i.key==='C03_Shaft'){p=motor;motor.position.set(i.T[0][3],i.T[1][3],0);}
 p.add(m);m.applyMatrix4(new T.Matrix4().set(...i.T.flat()));if(p===motor)m.position.sub(motor.position);
 m.userData.z=m.position.z;all.push(m);m.add(new T.LineSegments(edges[i.key],edgeMat));
}
const hemi=new T.HemisphereLight(0xffffff,0xb5c8df,1.81);hemi.position.set(0,0,500);scene.add(hemi);
for(const [p,v] of [[[300,500,690],2.0],[[-450,-380,380],1.45],[[120,60,-450],.8]]){
 let l=new T.DirectionalLight(0xffffff,v);l.position.set(...p);scene.add(l)}
const axes=node(rotor);
function line(p,q,c,pr=axes,r=.7){
 let a=new T.Vector3(...p),b=new T.Vector3(...q),m=new T.Mesh(new T.CylinderGeometry(r,r,a.distanceTo(b),8),new T.MeshBasicMaterial({color:c}));
 m.position.copy(a).lerp(b,.5);m.quaternion.setFromUnitVectors(new T.Vector3(0,1,0),b.sub(a).normalize());pr.add(m)}
spec.optics.forEach((a,i)=>line(a.origin,[0,0,211],i?0xe2492c:0x159eae,axes,i?.82:1));
let guide=new T.Mesh(new T.CylinderGeometry(100,100,200,100),new T.MeshBasicMaterial({color:0x078ca1,transparent:true,opacity:.115,depthWrite:false}));
guide.position.z=211;guide.rotation.x=Math.PI/2;scene.add(guide);guide.add(new T.LineSegments(new T.EdgesGeometry(guide.geometry),new T.LineBasicMaterial({color:0x399ca9})));
let workplane=node(board);
for(let x=-4;x<4;x++)for(let z=0;z<6;z++)if((x+z)%2===0){
 const tile=new T.Mesh(new T.BoxGeometry(14.92,0.4,14.92),new T.MeshBasicMaterial({color:0x293f53}));
 tile.position.set(15*x+7.5,1.305,15*z+138.5);workplane.add(tile)}
let baseH=650,height=650,view='whole',angle=0,play=false;
function show(){renderer.render(scene,camera)}
function resize(){
 let w=el.clientWidth,h=el.clientHeight;renderer.setSize(w,h);
 let vert=Math.max(height,height*1.04*h/w);camera.top=vert/2;camera.bottom=-vert/2;camera.right=vert*w/h/2;camera.left=-camera.right;camera.updateProjectionMatrix();show()}
function refresh(){
 angle=Number($('turn').value);$('deg').textContent=angle+'°';rotor.rotation.z=T.MathUtils.degToRad(angle);motor.rotation.z=-rotor.rotation.z*12;
 let f=Number($('explode').value)/100;
 if(height!==baseH+f*275){height=baseH+f*275;resize()}
 for(let m of all){
  let {key:k,group:g,z}=m.userData;
  m.visible=(view==='table'?g<=2:view==='gear'?g<=2&&(g!==1||k==='B04_Arc30T')&&!['A08_Platen','A06_Lip'].includes(k):view==='head'?g===4||k.startsWith('D05')||k.startsWith('D06')||k.startsWith('D07'):view==='dial'?g===2||k==='B04_Arc30T'||k==='A01_DriveQuad':view==='joint'?g===3:true);
  if((g===3||g===4)&&view==='cal')m.visible=false;
  if(spec.parts[k].kind==='功能件替身'&&!$('bolts').checked)m.visible=false;
  let dz=g===1?(k==='B04_Arc30T'?36:k==='B03_Balance'?145:82):g===3?124:g===4?124:k==='A06_Lip'?132:k==='A08_Platen'?180:0;
  m.position.z=z+dz*f
 }
 axes.visible=$('axis').checked&&['whole','side','head'].includes(view)&&!f;
 guide.visible=$('target').checked&&['whole','side'].includes(view);board.visible=view==='cal';
 show()
}
function setView(v){
 view=v;if(play)$('play').click();$('turn').value=0;let [p,t,h]={
 whole:[[510,930,650],[0,0,215],735],dial:[[850,255,-405],[174,61,46],220],joint:[[310,730,447],[0,-128,280],502],side:[[1100,0,220],[0,0,220],564],
 table:[[380,680,880],[0,0,65],622],gear:[[0,-1,1000],[0,0,60],572],
 head:[[290,490,145],[0,-141,411],342],cal:[[520,770,525],[0,0,130],635]}[v];
 height=baseH=h;camera.position.set(...p);controls.target.set(...t);camera.zoom=1;controls.update();$('explode').value=0;
 for(const b of document.querySelectorAll('[data-view]'))b.classList.toggle('active',b.dataset.view===v);
 $('hint').textContent={whole:'橙色手轮驱动外环。点选任一件查看打印盘号。',dial:'手轮与 D 轴一体打印。拨动手轮 12 圈，外环反向一圈。',joint:'两节中空立柱由内芯连接，顶部跨缝盖板连接左右半梁。',side:'青色为相机轴，橙红色为两束激光的中心轴。',table:'拖动分解滑块，查看滑块、齿圈、环板与配重。',gear:'已隐藏环板。橙色齿圈与小齿轮按 12∶1 反转。',head:'关闭替身可以检查 U 形托架和双激光座。',cal:'标定板为可拆附件，图案仅供示意。第 16 盘换色打印。'}[v];
 $('explode').disabled=!['whole','table','side'].includes(v);resize();refresh()
}
controls.addEventListener('change',show);
for(const b of document.querySelectorAll('[data-view]'))b.onclick=()=>setView(b.dataset.view);
for(const inp of document.querySelectorAll('input'))inp.addEventListener('input',refresh);
$('play').onclick=()=>{play=!play;$('play').textContent=play?'暂停':'演示回转';if(play)tick()};
let last=0,dir=1;
function tick(t=0){if(!play)return;if(t-last>45){last=t;if(angle>=180)dir=-1;if(angle<=-180)dir=1;$('turn').value=angle+dir;refresh()}requestAnimationFrame(tick)}
$('reset').onclick=()=>{if(play)$('play').click();$('turn').value=0;$('target').checked=false;$('axis').checked=true;$('bolts').checked=true;setView('whole')};
let down;
el.onpointerdown=e=>down=[e.clientX,e.clientY];
el.onpointerup=e=>{if(!down||Math.hypot(e.clientX-down[0],e.clientY-down[1])>4)return;
 let r=el.getBoundingClientRect(),ray=new T.Raycaster();ray.setFromCamera({x:2*(e.clientX-r.left)/r.width-1,y:1-2*(e.clientY-r.top)/r.height},camera);
 let result=ray.intersectObjects(all.filter(m=>m.visible&&m.parent.visible),false)[0];
 if(result){let k=result.object.userData.key,b=spec.parts[k];$('sel').textContent=b.name;$('code').textContent=k+'   /   '+b.kind+'   × '+b.qty+'  ·  第 '+b.plates.join('、')+' 盘'}};
window.onresize=resize;setView('whole');window.ready=true;
