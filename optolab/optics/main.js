import {names,colors,TAU,trace,height} from "./model.js";
import {buildScene} from "./render.js";
const el=id=>document.getElementById(id);
const write=(id,v)=>el(id).textContent=v;
const rig=JSON.parse(el("rig").textContent);
const state={kind:"pockets",angle:36,dx:0,dy:0,step:.5,view:"rig",mode:"both",panel:"image",part:1};
let playing=false,prev=0,progress=36,spinTime=0,viewer,scheduled=false,profiles=[],over=[],stateKey="";
const phases=["暗场","左光","右光","步进"];
const phaseName=()=>state.mode==="cycle"?phases[state.part]:({both:"分时采集 · 叠显",A:"左光通道",B:"右光通道"})[state.mode];
const fmt=v=>Math.abs(v)<1.e-8?"0":Number(v.toFixed(2)).toString();
function selected(){
    if(state.mode==="cycle")return [state.part===1,state.part===2];
    return [state.mode!=="B",state.mode!=="A"];
}
function size(canvas){
    const w=canvas.clientWidth,h=canvas.clientHeight;
    const ratio=Math.min(window.devicePixelRatio||1,2);
    if(canvas.width!==Math.round(w*ratio)||canvas.height!==Math.round(h*ratio)){
        canvas.width=Math.round(w*ratio);canvas.height=Math.round(h*ratio)
    }
    const g=canvas.getContext("2d");
    g.setTransform(ratio,0,0,ratio,0,0);g.clearRect(0,0,w,h);
    g.lineJoin="round";g.lineCap="round";g.textBaseline="middle";g.font='11px "Consolas","Microsoft YaHei"';
    return [g,w,h];
}
function line(g,x1,y1,x2,y2,color,width=1){
    g.strokeStyle=color;g.lineWidth=width;g.beginPath();g.moveTo(x1,y1);g.lineTo(x2,y2);g.stroke();
}
function drawLabels(active){
    const [g,w,h]=size(el("labels"));
    if(!viewer||!viewer.toScreen||w<460)return;
    const points=state.view==="rig"?
        [[rig.beams[0].origin,"左光 A",colors[0]],[rig.pupil,"相机","#dce8ed"],[rig.beams[1].origin,"右光 B",colors[1]]]:
        state.view==="drive"?[[[0,0,-29],"72 齿",colors[0]],[[0,-123,-29],"16 齿",colors[1]]]:[];
    const coords=points.map(([p,label,color])=>[...viewer.toScreen(p),label,color]).sort((a,b)=>a[0]-b[0]);
    g.font='600 12px "Segoe UI","Microsoft YaHei"';
    coords.forEach(([x,y,name,c],k)=>{
        if(!(x>8&&x<w-8&&y>51&&y<h-48))return;
        const camera=name==="相机",align=k===0?-1:1;
        const tx=Math.max(50,Math.min(w-50,x+align*(camera?56:Math.min(w*.15,122))));
        const ty=Math.max(72,Math.min(h-115,y+(camera?-56:25)));
        line(g,x,y,tx,ty,c+"88",1);
        g.fillStyle="#081522ed";g.lineWidth=.8;g.strokeStyle=c+"81";g.beginPath();
        g.roundRect(tx-33,ty-12,66,24,6);g.fill();g.stroke();
        g.fillStyle=c;g.textAlign="center";g.fillText(name,tx,ty);
        g.beginPath();g.arc(x,y,2.2,0,TAU);g.fill();
    });
}
function message(){
    write("readout",state.panel==="image"?"1440 × 1080 · 含镜头畸变 · 悬停读取坐标":"横轴为有符号半径，纵轴为高度 · 单位 mm");
}
function renderSensor(active){
    const [g,w,h]=size(el("sensor"));
    if(!w||!h)return;
    const photograph=state.panel==="image";
    const ex=photograph?Math.min((w-15)/rig.width,(h-8)/rig.height):0;
    const left=photograph?(w-ex*rig.width)/2:29;
    const top=photograph?(h-ex*rig.height)/2:14;
    const W=photograph?ex*rig.width:w-left-12,H=photograph?ex*rig.height:h-37;
    g.fillStyle="#0c1b28";g.fillRect(left,top,W,H);
    g.strokeStyle="#2a4255";g.strokeRect(left,top,W,H);
    g.fillStyle="#89a4b8";
    for(let k=0;k<=4;k++){
        const x=left+k*W/4,y=top+k*H/4;
        line(g,x,top,x,top+H,k===2?"#395062":"#1b3142");
        line(g,left,y,left+W,y,k===2?"#395062":"#1b3142");
        if(!photograph){
            g.textAlign="right";g.fillText(120-k*30,left-6,y);
            g.textAlign="center";g.fillText(k*45-90,x,top+H+13);
        }
    }
    over=[];
    for(let c=0;c<2;c++){
        if(!active[c])continue;
        const stripe=profiles[c];
        let before=null;
        for(const p of stripe){
            if(!p.uv||(photograph&&!p.ok)){before=null;continue}
            const x=left+(photograph?p.uv[0]*ex:(p.r+90)/180*W);
            const y=top+(photograph?p.uv[1]*ex:H-p.z*H/120);
            if(x<left-1||x>left+W+1||y<top-1||y>top+H+1){before=null;continue}
            const color=p.ok?colors[c]:"#ff719d";
            if(before&&Math.abs(before.z-p.z)<3.5&&before.ok===p.ok){
                line(g,before.x,before.y,x,y,color,1.7);
            }else{g.fillStyle=color;g.fillRect(x-.8,y-.8,1.6,1.6)}
            over.push({x,y,p,c});
            before={x,y,z:p.z,ok:p.ok};
        }
    }
    if(!active.some(Boolean)){
        g.textAlign="center";g.fillStyle="#9db6c8";g.fillText(phaseName()+" · 两路关闭",w/2,h/2)
    }
    message();
}
function updateSensorText(e){
    let dist=14*14,hit;
    for(const v of over){
        const d=(e.offsetX-v.x)**2+(e.offsetY-v.y)**2;
        if(d<dist){hit=v;dist=d}
    }
    if(!hit){message();return}
    const {p,c}=hit;
    write("readout",(c?"B":"A")+" · "+(state.panel==="image"?
        "u "+fmt(p.uv[0])+"　v "+fmt(p.uv[1])+" px":"r "+fmt(p.r)+"　z "+fmt(p.z)+" mm")+" · "+p.reason);
}
function details(channel){
    const data=profiles[channel],n=data.length;
    const counts=[0,0,0,0];
    for(const p of data)counts[p.ok?0:!p.illuminated?1:!p.seen?2:3]++;
    const id=channel===0?"a":"b";
    const bar=el(id+"Bar");
    bar.replaceChildren(...counts.map((v,k)=>{
        const layer=document.createElement("div");layer.style.width=100*v/n+"%";
        layer.style.background=["#5dcbb1","#ff719d","#ac8cea","#697c90"][k];return layer
    }));
    bar.title="可见 "+counts[0]+"，照明受挡 "+counts[1]+"，观察受挡 "+counts[2]+"，超出画幅 "+counts[3];
    write(id+"Count",counts[0]+" / "+n);
}

function refresh(t){
    scheduled=false;
    if(playing){
        const dt=Math.min(.25,Math.max(0,(t-prev)*.001));prev=t;
        if(state.mode==="cycle"){
            spinTime+=dt;
            const period=5/Number(el("rate").value);
            while(spinTime>=period){
                spinTime-=period;state.part=(state.part+1)%4;
                if(state.part===0)progress+=state.step;
            }
        }else progress+=dt*Number(el("rate").value);
        state.angle=Math.min(360,Math.floor((progress+1.e-7)/state.step)*state.step);
        if(state.angle>=360)play(false);
    }
    const {angle,step,kind,dx,dy,view}=state;
    const key=[angle,step,kind,dx,dy].join("/");
    if(stateKey!==key){
        profiles=[0,1].map(c=>trace(rig,kind,angle,dx,dy,c));
        stateKey=key;details(0);details(1);
        el("angle").max=String(360/step);el("angle").value=String(angle/step);
        write("sites",Math.round(angle/step)+" / "+360/step);
        write("pulses",Math.round(angle*rig.pulses*rig.ratio/360).toLocaleString("en-US"));
        write("degrees",angle.toFixed(step===.25?2:1)+"°");
        write("ox",fmt(dx)+" mm");write("oy",fmt(dy)+" mm");
    }
    const active=selected();
    const status=viewer?.render(state,profiles,active);
    drawLabels(active);renderSensor(active);
    write("phase",phaseName());
    write("viewTitle",({rig:"双光几何",detail:"表面交线",cloud:"累积点云",drive:"同步带传动"})[view]+"　/　"+names[kind]);
    let caption="左、右激光分时投射，当前颜色用于区分路径";
    if(view==="drive")caption="16 齿主动轮 → 72 齿从动轮　·　电机累计转角 "+fmt(angle*rig.ratio)+"°";
    if(view==="detail")caption="粉色标记表示预测受挡的表面采样，并非真实回波";
    if(view==="cloud"&&status)caption=(status.busy?"生成中　":"已反旋　")+status.count.toLocaleString("en-US")+" 个可见表面点　·　0.5 mm 抽稀";
    if(state.mode==="cycle"&&view!=="drive"&&view!=="cloud")caption="暗场 → 左光 → 右光 → 步进　·　示意时序，不计真实曝光与运动时间";
    write("headline",caption);
    if(playing)schedule();
}
function schedule(){if(!scheduled){scheduled=true;requestAnimationFrame(refresh)}}
function play(enable){
    if(enable&&state.angle>=360){state.angle=0;state.part=0}
    playing=enable;prev=performance.now();progress=state.angle;spinTime=0;
    write("play",playing?"暂停":state.angle===360?"重播":"播放");
    el("play").setAttribute("aria-pressed",String(playing));schedule();
}
function jump(angle){
    state.angle=Math.max(0,Math.min(360,Math.round(angle/state.step)*state.step));
    state.part=state.mode==="cycle"?0:1;play(false);
}
function buttons(group,data,select){
    const controls=[...el(group).querySelectorAll("button")];
    controls.forEach(k=>k.onclick=()=>{
        controls.forEach(b=>b.setAttribute("aria-pressed",String(k===b)));
        select(k.dataset[data]);schedule();
    });
}
function exportCSV(){
    const lines=["来源,工件,转角_deg,位置X_mm,位置Y_mm,光路,有符号半径_mm,世界X_mm,世界Y_mm,高度_mm,像素u,像素v,状态"];
    profiles.forEach((sample,c)=>sample.forEach(p=>lines.push(["模拟",names[state.kind],
       state.angle,state.dx,state.dy,c?"B":"A",p.r.toFixed(4),p.X.toFixed(5),p.Y.toFixed(5),
       p.z.toFixed(5),p.uv?p.uv[0].toFixed(5):"",p.uv?p.uv[1].toFixed(5):"",p.reason].join(","))));
    const link=document.createElement("a");
    link.href=URL.createObjectURL(new Blob(["\ufeff"+lines.join("\r\n")+"\r\n"],{type:"text/csv;charset=utf-8"}));
    link.download="V35_模拟截面_"+names[state.kind]+"_"+fmt(state.angle)+"度.csv";link.click();setTimeout(()=>URL.revokeObjectURL(link.href),2000);
}

function fallback(){
    const host=el("view");
    const canvas=document.createElement("canvas");canvas.style.width=canvas.style.height="100%";
    host.replaceChildren(canvas);el("views").hidden=true;el("top").hidden=true;el("reset").hidden=true;
    write("hint","无 WebGL · 二维俯视");
    const cache=document.createElement("canvas");cache.width=cache.height=360;
    let last;
    return {reset(){},resize(){},render(s,lines,active){
        const [g,w,h]=size(canvas),k=Math.min(w-35,h-100)/198;
        if(last!==s.kind){
            last=s.kind;
            const c=cache.getContext("2d"),pixels=c.createImageData(360,360);
            for(let i=0;i<360;i++)for(let j=0;j<360;j++){
                const z=height(s.kind,.5*i-90,90-j*.5);
                if(z<=0)continue;
                pixels.data.set([100+1.25*z,96+1.12*z,92+.85*z,255],4*(i+360*j));
            }
            c.putImageData(pixels,0,0);
        }
        g.save();g.translate(w/2,(h-24)/2);g.scale(k,k);
        g.fillStyle="#263951";g.beginPath();g.arc(0,0,95,0,TAU);g.fill();g.strokeStyle="#77acae";g.stroke();
        g.save();g.rotate(-TAU*s.angle/360);g.drawImage(cache,s.dx-90,-s.dy-90,180,180);g.restore();
        lines.forEach((ls,i)=>{if(active[i])for(const p of ls){
            g.fillStyle=p.ok?colors[i]:"#ff719d";g.fillRect(p.X-.45,-p.Y-.45,.9,.9);
        }});
        g.restore();
    }};
}
async function boot(){
    Object.entries(names).forEach(([key,v])=>el("shape").add(new Option(v,key)));
    el("shape").value=state.kind;
    buttons("views","view",v=>{state.view=v;viewer?.reset(v)});
    buttons("mode","mode",v=>{
        state.mode=v;state.part=v==="cycle"?0:1;spinTime=0;
        el("phaseNext").hidden=v!=="cycle";
    });
    el("phaseNext").onclick=()=>{
        play(false);
        if(state.angle===360){jump(0);return}
        state.part=(state.part+1)%4;
        if(state.part===0)jump(state.angle+state.step);
        schedule();
    };
    buttons("panels","panel",v=>{state.panel=v;write("panelTitle",v==="height"?"沿光条高度":"相机投影")});
    el("play").onclick=()=>play(!playing);
    el("angle").oninput=e=>jump(e.target.valueAsNumber*state.step);
    el("step").onchange=e=>{state.step=Number(e.target.value);jump(state.angle)};
    el("shape").onchange=e=>{state.kind=e.target.value;el("dx").value=el("dy").value=0;state.dx=state.dy=0;schedule()};
    el("previous").onclick=()=>jump(state.angle-state.step);
    el("next").onclick=()=>jump(state.angle+state.step);
    el("rewind").onclick=()=>jump(0);
    el("view").ondblclick=el("reset").onclick=()=>viewer?.reset(state.view);
    el("top").onclick=()=>viewer?.reset(state.view,true);
    for(const key of ["dx","dy"])el(key).oninput=e=>{state[key]=e.target.valueAsNumber;schedule()};
    el("center").onclick=()=>{el("dx").value=el("dy").value=0;state.dx=state.dy=0;schedule()};
    el("pose").onclick=()=>{
        el("shape").value=state.kind="gauge";el("dx").value=state.dx=12;el("dy").value=state.dy=-14;
        el("views").querySelector('[data-view="detail"]').click();jump(36);
    };
    el("export").onclick=exportCSV;
    el("sensor").onpointermove=updateSensorText;el("sensor").onpointerleave=message;
    el("help").onclick=()=>{play(false);el("manual").showModal()};
    el("dismiss").onclick=()=>el("manual").close();
    el("full").onclick=async()=>{
        try{if(!document.fullscreenElement)await document.documentElement.requestFullscreen();else await document.exitFullscreen()}
        catch{write("hint","浏览器不支持全屏")}
    };
    el("constants").replaceChildren(...[
        "左光中心 ("+rig.beams[0].center.map(x=>fmt(x)).join(", ")+")",
        "右光中心 ("+rig.beams[1].center.map(x=>fmt(x)).join(", ")+")",
        "相机中心 ("+rig.camera.join(", ")+")",
        "入瞳 ("+rig.pupil.map(x=>fmt(x)).join(", ")+")",
        "台面直径 "+rig.table+" mm","电机减速比 "+rig.ratio+" ∶ 1"
    ].map(v=>{const div=document.createElement("div");div.textContent=v;return div}));
    document.addEventListener("visibilitychange",()=>{if(document.hidden)play(false)});
    window.addEventListener("keydown",e=>{
        if(el("manual").open||["INPUT","SELECT","BUTTON"].includes(e.target.tagName))return;
        if(e.code==="Space"){e.preventDefault();play(!playing)}
        if(e.key==="ArrowRight")jump(state.angle+state.step);
        if(e.key==="ArrowLeft")jump(state.angle-state.step);
    });
    try{
        if(!window.WebGL2RenderingContext||!window.DecompressionStream||!document.createElement("canvas").getContext("webgl2"))throw Error("No WebGL2");
        viewer=await buildScene(el("view"),rig,schedule);
        document.body.dataset.renderer="webgl2";
    }catch(err){
        console.warn("改用二维俯视",err.message);
        viewer=fallback();document.body.dataset.renderer="canvas";
    }
    el("loading").hidden=true;
    new ResizeObserver(()=>{viewer.resize();schedule()}).observe(el("view"));
    viewer.resize();schedule();
}
boot().catch(e=>{write("loading","加载失败 · "+e.message);console.error(e)});
