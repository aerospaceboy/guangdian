import * as T from "three";
import {OrbitControls} from "three/addons/controls/OrbitControls.js";

const el=id=>document.getElementById(id), write=(id,text)=>el(id).textContent=text;
const data=JSON.parse(el("surface").textContent);
const {w,h,pitch,peak,limit}=data;
const cell=(i,j)=>j*w+i, X=i=>data.x+pitch*i,Y=j=>data.y+pitch*j;
const valid=v=>Number.isFinite(v)&&v>=0, desc=v=>v===-2?"域外":valid(v)?v.toFixed(3):"缺测";
const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));
const hot=["#274392","#227cba","#1ab1ac","#7bd68d","#f7db60","#fff4ad"];
const diverge=["#4169d0","#90bfeb","#d6e0e1","#fcaa66","#e04a37"];
let first,second,mode="viewA",line=Math.round(h/2),column=Math.round(w/2),cut=false,walls=false,guide=true;
let scene,need=false,plot={},maxZ,minZ;
const a=x=>x>0.4;
const cx=(w-1)/2,cy=(h-1)/2,span=Math.max(w,h)*pitch;
async function decode(raw){
    const b=Uint8Array.from(atob(raw),q=>q.charCodeAt(0));
    const stream=new Blob([b]).stream().pipeThrough(new DecompressionStream("deflate"));
    const buffer=await new Response(stream).arrayBuffer();
    if(buffer.byteLength!==w*h*8)throw Error("高度图尺寸不一致");
    return new Float64Array(buffer);
}
function palette(stops){
    const vals=stops.map(c=>[1,3,5].map(k=>parseInt(c.slice(k,k+2),16)));
    return Array.from({length:512},(_,j)=>{
        const x=j*(vals.length-1)/511,i=Math.min(vals.length-2,Math.floor(x)),u=x-i;
        return vals[i].map((v,k)=>Math.round(v*(1-u)+vals[i+1][k]*u));
    })
}
const colors=palette(hot),changes=palette(diverge);
function level(k){
    if(mode==="delta")return a(second[k])?second[k]:first[k];
    return mode==="viewA"?first[k]:second[k];
}
function color(k){
    const v=level(k);
    if(mode==="delta"){
        if(!valid(first[k]))return [12,227,177];
        if(!valid(second[k]))return [255,82,148];
        return changes[clamp(Math.round((.5+.5*(second[k]-first[k])/limit)*511),0,511)];
    }
    return colors[clamp(Math.round((v-minZ)/(maxZ-minZ)*511),0,511)];
}
function label(){
    const k=cell(column,line);
    write("location","X "+X(column).toFixed(2)+"　A "+desc(first[k])+(data.single?" mm":"　B "+desc(second[k])));
    write("yLabel","Y = "+Y(line).toFixed(2)+" mm");
}
function graph(){
    const canvas=el("curve"),width=canvas.clientWidth,height=canvas.clientHeight;
    if(!width||!height)return;
    const dpi=Math.min(devicePixelRatio||1,2);
    canvas.width=Math.round(width*dpi);canvas.height=Math.round(height*dpi);
    const g=canvas.getContext("2d");
    g.setTransform(dpi,0,0,dpi,0,0);
    const L=34,T=17,R=width-10,B=height-27;
    const x=i=>L+(i+.5)/w*(R-L),y=z=>B-(B-T)*z/peak;
    plot={L,R};
    const stroke=(x0,y0,x1,y1,c)=>{g.strokeStyle=c;g.beginPath();g.moveTo(x0,y0);g.lineTo(x1,y1);g.stroke()};
    g.fillStyle="#9fb5c7";g.textBaseline="middle";g.textAlign="right";g.font='11px "Consolas",monospace';
    for(let j=0;j<=4;j++){
        const yy=y(peak*j/4),xx=L+(R-L)*j/4;
        stroke(L,yy,R,yy,"#31485a");stroke(xx,T,xx,B,"#20384e");
        g.textAlign="right";g.fillText((peak*j/4).toFixed(0),L-6,yy);
        g.textAlign="center";if(j<4)g.fillText(X((w-1)*j/4).toFixed(1),xx,B+15)
    }
    g.textAlign="right";g.fillText("X / mm",R,B+15);
    for(const [k,row] of (data.single?[first]:[first,second]).entries()){
        g.beginPath();let connected=false;
        const step=(R-L)/w;
        for(let i=0;i<w;i++){
            const z=row[cell(i,line)];
            if(!valid(z)){
                if(z===-1){g.fillStyle="#dc477d44";g.fillRect(x(i)-step*.5,T,step+.35,B-T)}
                connected=false;continue;
            }
            if(connected)g.lineTo(x(i)-step/2,y(z));else g.moveTo(x(i)-step/2,y(z));
            g.lineTo(x(i)+step/2,y(z));connected=true;
        }
        g.lineWidth=k===0?2.5:1.6;g.setLineDash(k===1?[5,4]:[]);
        g.strokeStyle=k===0?"#50e2dc":"#ffad59";g.stroke();g.setLineDash([]);
    }
    stroke(x(column),T,x(column),B,"#e4e9efa1");label();
}
function make3D(){
    const host=el("view"),world=new T.Scene();
    const renderer=new T.WebGLRenderer({antialias:true,alpha:true,preserveDrawingBuffer:true});
    renderer.setPixelRatio(Math.min(2,devicePixelRatio||1));renderer.localClippingEnabled=true;
    host.replaceChildren(renderer.domElement);
    const camera=new T.OrthographicCamera(-110,110,110,-110,.1,5000);
    camera.up.set(0,0,1);
    const orbit=new OrbitControls(camera,renderer.domElement);
    orbit.enablePan=false;orbit.minZoom=.45;orbit.maxZoom=10;orbit.maxPolarAngle=Math.PI*.68;
    orbit.addEventListener("change",queue);
    const mid=(maxZ+minZ)*.5;
    const ground=new T.GridHelper(span*1.25,20,0x396775,0x2b4658);
    ground.rotation.x=Math.PI/2;ground.material.transparent=true;ground.material.opacity=.6;
    world.add(ground);
    world.add(new T.AmbientLight(0xffffff,1.35));
    const light=new T.DirectionalLight(0xfffbec,1.8);light.position.set(-140,-160,360);world.add(light);
    const edge=new T.DirectionalLight(0x8bd8f8,1.1);edge.position.set(200,300,240);world.add(edge);
    const plane=new T.Plane(new T.Vector3(0,1,0),0);
    const group=new T.Group();world.add(group);
    const cursor=new T.LineSegments(new T.BufferGeometry(),new T.LineBasicMaterial({color:0xffffff,transparent:true,opacity:.92,depthTest:false}));
    cursor.renderOrder=4;world.add(cursor);
    const sideMaterial=new T.MeshStandardMaterial({color:"#72979d",roughness:.78,
        metalness:.1,transparent:true,opacity:.56,side:T.DoubleSide});
    const material=new T.MeshStandardMaterial({vertexColors:true,side:T.DoubleSide,roughness:.72});
    const pointMaterial=new T.PointsMaterial({size:1.9,vertexColors:true});
    let mesh,side,points;
    let focus=mid,overhead=false;
    function resize(){
        const W=host.clientWidth,H=host.clientHeight;if(!W||!H)return;
        renderer.setSize(W,H);
        const ratio=W/H,extent=overhead?span*1.28:
            walls?span*1.06+peak*.97:span*1.16+Math.max(4.,maxZ-minZ)*.85;
        const size=Math.max(extent,span*(overhead?1.12:1.5)/ratio);
        camera.top=size/2;camera.bottom=-size/2;camera.right=ratio*size/2;camera.left=-camera.right;
        camera.updateProjectionMatrix();queue();
    }
    function fit(top=false){
        overhead=top;
        focus=walls?peak*.49:mid;
        orbit.target.set(0,0,focus);
        camera.position.set(top?0:165,top?-.01:-245,top?470:focus+210);
        camera.zoom=top?1.03:.98;orbit.update();resize();
    }
    function build(){
        while(group.children.length){
            const m=group.children[0];m.geometry.dispose();group.remove(m);
        }
        const xyz=new Float32Array(w*h*3),rgb=new Float32Array(w*h*3),idx=[],borders=[],dots=[];
        const cutHeight=Math.max(.7,pitch*5);
        const difference=mode==="delta";
        const precalc=(difference?changes:colors).map(c=>new T.Color(...c.map(v=>v/255)).convertSRGBToLinear());
        const mapped=new Map((difference?changes:colors).map((c,k)=>[c,precalc[k]]));
        const toLinear=c=>mapped.get(c)??new T.Color(...c.map(v=>v/255)).convertSRGBToLinear();
        const wall=(k,j,x0,y0,x1,y1)=>{
            const z=level(k),other=level(j);
            if(!valid(z)||!valid(other)||Math.abs(z-other)<=cutHeight||borders.length>2500000)return;
            borders.push(x0,y0,z,x1,y1,z,x1,y1,other,x1,y1,other,x0,y0,other,x0,y0,z);
        };
        for(let j=0;j<h;j++)for(let i=0;i<w;i++){
            const k=cell(i,j),x=(i-cx)*pitch,y=(j-cy)*pitch;
            const z=level(k);
            if(a(z)){
                const shade=toLinear(color(k));
                xyz.set([x,y,z],3*k);rgb.set([shade.r,shade.g,shade.b],3*k);
                dots.push(k);
            }
            if(i+1<w)wall(k,k+1,x+pitch/2,y-pitch/2,x+pitch/2,y+pitch/2);
            if(j+1<h)wall(k,k+w,x-pitch/2,y+pitch/2,x+pitch/2,y+pitch/2);
            if(i+1===w||j+1===h||!a(z))continue;
            const u=level(k+1),v=level(k+w),t=level(k+w+1);
            if(Math.min(u,v,t)<=.4||Math.max(z,u,v,t)-Math.min(z,u,v,t)>cutHeight)continue;
            idx.push(k,k+1,k+w+1,k,k+w+1,k+w);
        }
        const geo=new T.BufferGeometry();
        geo.setAttribute("position",new T.BufferAttribute(xyz,3));geo.setAttribute("color",new T.BufferAttribute(rgb,3));
        geo.setIndex(idx);geo.computeVertexNormals();mesh=new T.Mesh(geo,material);
        const layer=new T.BufferGeometry();
        layer.setAttribute("position",geo.attributes.position);layer.setAttribute("color",geo.attributes.color);
        layer.setIndex(dots);points=new T.Points(layer,pointMaterial);
        const bg=new T.BufferGeometry();bg.setAttribute("position",new T.Float32BufferAttribute(borders,3));bg.computeVertexNormals();
        side=new T.Mesh(bg,sideMaterial);group.add(mesh,points,side);
    }
    function draw(){
        if(!mesh)return;
        const yy=(line-cy)*pitch;plane.constant=-yy+pitch*.02;
        for(const mat of [sideMaterial,material,pointMaterial]){
            if((mat.clippingPlanes?.length>0)!==cut){mat.clippingPlanes=cut?[plane]:[];mat.needsUpdate=true}
        }
        side.visible=walls;ground.visible=walls||minZ<span*.7;
        cursor.visible=guide;
        if(guide){
            const v=[];
            for(let i=0;i<w-1;i++){
                const z=level(cell(i,line)),b=level(cell(i+1,line));
                if(!a(z)||!a(b)||Math.abs(z-b)>Math.max(.7,pitch*5))continue;
                v.push((i-cx)*pitch,yy,z+.10,(i+1-cx)*pitch,yy,b+.10);
            }
            cursor.geometry.dispose();cursor.geometry=new T.BufferGeometry();
            cursor.geometry.setAttribute("position",new T.Float32BufferAttribute(v,3));
        }
        renderer.render(world,camera);
    }
    return {resize,build,draw,fit,three:true};
}

function make2D(){
    const q=document.createElement("canvas");el("view").replaceChildren(q);
    const pixel=document.createElement("canvas");pixel.width=w;pixel.height=h;
    el("cut").hidden=el("top").hidden=el("walls").hidden=el("fit").hidden=true;
    write("description","已使用二维视图。蓝色较低，橙红较高，粉色为缺测。截面使用存档中的测量值。");
    function draw(){
        const g=q.getContext("2d"),W=q.parentElement.clientWidth,H=q.parentElement.clientHeight;
        q.width=W;q.height=H;
        const s=Math.min((W-30)/w,(H-150)/h),x=(W-w*s)/2,y=(H-h*s)/2;
        g.imageSmoothingEnabled=false;g.drawImage(pixel,x,y,w*s,h*s);
        if(guide){g.fillStyle="white";g.fillRect(x,y+(h-line-.5)*s,w*s,1.5)}
    }
    function build(){
        const g=pixel.getContext("2d"),data=g.createImageData(w,h);
        for(let j=0;j<h;j++)for(let i=0;i<w;i++){
            const k=cell(i,j),z=level(k);
            data.data.set([...(a(z)?color(k):z===-1?[214,68,124]:[23,40,59]),255],4*cell(i,h-1-j));
        }
        g.putImageData(data,0,0);
    }
    return {resize:queue,build,draw,fit:queue,three:false};
}
function queue(){
    if(need)return;
    need=true;requestAnimationFrame(()=>{need=false;scene?.draw()});
}
function select(key){
    mode=key;
    for(const b of el("modes").children)b.setAttribute("aria-pressed",String(b.id===key));
    const diff=mode==="delta";
    el("scale").style.background="linear-gradient(90deg,"+(diff?diverge:hot).join(",")+")";
    write("lo",diff?"−"+limit.toFixed(2):minZ.toFixed(1));
    write("hi",(diff?"+"+limit.toFixed(2):maxZ.toFixed(1))+" mm");
    write("lineLegend",diff?"B 减 A · 青绿新增可见，粉色新增缺测":scene.three?"表面高度 · 拖动旋转，滚轮缩放":"表面高度 · 俯视");
    scene.build();queue();graph();
}
async function start(){
    first=await decode(data.a);second=data.single?first:await decode(data.b);
    // Clip only the display ramp. A few isolated spikes should not hide
    // the contrast between a lip and a shallow bottom.
    const levels=new Uint32Array(100002);let n=0;
    for(const source of [first,second])for(const z of source)if(a(z)){
        levels[Math.min(100001,Math.round(100*z))]++;n++;
    }
    function quantile(f){
        let count=0;
        for(let i=0;i<levels.length;i++){count+=levels[i];if(count>=f*n)return i/100}
        return peak;
    }
    minZ=Math.max(0,quantile(.005)-.15);maxZ=quantile(.995)+.15;
    write("title",data.title);
    document.title=data.title+" · 光测实验室";
    write("tag",data.simulated?"模拟数据 · 仅供演练":"采集数据 · 仅作复核");
    if(!data.simulated)el("tag").classList.add("measured");
    write("va",data.volumes[0].toFixed(4));write("vb",data.volumes[1]?.toFixed(4)??"—");
    write("pitch",pitch.toFixed(3)+" mm 网格");
    if(data.single){
        write("labelA","原始高度场");write("labelB","径向对照");
        write("desc","此记录未保留原始照片，仅展示已测高度。径向对照的适用性见实验报告。");
        el("viewB").hidden=true;el("delta").hidden=true;
        document.querySelector(".plot .b").hidden=true;
    }else if(data.precision){
        write("labelA","A　原始高度场");write("labelB","B　端点高度场");
        write("desc","仅比较端点前后两张高度图。径向积分只有体积读数，单独见实验报告。");
    }else write("desc","B 已按所选的平移和旋转映射到 A 的台面坐标。数值为两次各自的原始体积。");
    try{
        if(w*h>1200000||!document.createElement("canvas").getContext("webgl2"))throw Error("二维预览");
        scene=make3D();
    }catch{scene=make2D()}
    scene.fit();
    for(const button of el("modes").children)button.onclick=()=>select(button.id);
    el("row").max=h-1;el("row").value=line;
    el("row").oninput=e=>{line=e.target.valueAsNumber;graph();queue()};
    for(const id of ["cut","walls","guide"])el(id).onclick=()=>{
        const active=el(id).getAttribute("aria-pressed")!=="true";
        el(id).setAttribute("aria-pressed",String(active));
        if(id==="guide")guide=active;
        if(id==="cut")cut=active;
        if(id==="walls"){walls=active;scene.fit()}
        queue();
    };
    el("top").onclick=()=>scene.fit(true);el("fit").onclick=()=>scene.fit();
    el("curve").onpointermove=e=>{column=clamp(Math.floor(w*(e.offsetX-plot.L)/(plot.R-plot.L)),0,w-1);graph()};
    el("curve").onpointerdown=el("curve").onpointermove;
    el("export").onclick=()=>{
        const csv=[data.single?"来源,X_mm,Y_mm,A高度_mm,A状态":"来源,X_mm,Y_mm,A高度_mm,B高度_mm,高差_mm,A状态,B状态"];
        const state=v=>v===-1?"缺测":v===-2?"域外":v===0?"实测零面":"有高度";
        for(let j=0;j<w;j++){
            const k=cell(j,line),a=first[k],b=second[k];
            const values=[data.simulated?"模拟":"采集",X(j).toFixed(6),Y(line).toFixed(6),valid(a)?a:""];
            if(!data.single)values.push(valid(b)?b:"",valid(a)&&valid(b)?b-a:"",state(a),state(b));
            else values.push(state(a));
            csv.push(values.join(","));
        }
        const link=document.createElement("a");
        link.href=URL.createObjectURL(new Blob(["\ufeff"+csv.join("\r\n")+"\r\n"],{type:"text/csv;charset=utf-8"}));
        link.download="三维复核_Y"+Y(line).toFixed(3)+"mm.csv";link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1500)
    };
    select(mode);
    new ResizeObserver(()=>{scene.resize();graph()}).observe(el("view"));
    new ResizeObserver(graph).observe(el("graph"));
    el("status").hidden=true;
    document.body.dataset.ready=scene.three?"webgl2":"canvas";
}
start().catch(e=>{write("status","无法载入高度，请用近期版本的浏览器重新打开。");console.error(e)});
