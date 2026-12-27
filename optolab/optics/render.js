import * as T from "three";
import {OrbitControls} from "three/addons/controls/OrbitControls.js";
import {TAU,colors,height,trace,RAD} from "./model.js";

function metal(color,level=.22,rough=.5){
    return new T.MeshStandardMaterial({color,metalness:level,roughness:rough,side:T.DoubleSide});
}
function skin(k,original){
    if(k.startsWith("O04"))return metal("#b1c3d2",.54,.32);
    if(k.startsWith("O01"))return metal("#425771",.56);
    if(k.startsWith("O02")||k.startsWith("T11")||k.startsWith("O03"))return metal("#253344");
    if(k.startsWith("A01"))return metal("#213b51",.3);
    if(k.startsWith("A02"))return metal("#435e73",.27,.6);
    if(k.startsWith("A05"))return metal("#879fb0",.62,.34);
    if(k.startsWith("T04"))return metal("#203248",.38);
    if(k.startsWith("T16"))return metal("#242c37");
    if(k.startsWith("P0"))return metal("#138c91",.16,.37);
    if(k.startsWith("T05")||k.startsWith("T13"))return metal("#d9913b",.55,.34);
    if(k.startsWith("S")||k.startsWith("B"))return metal("#b3bfcd",.65,.32);
    if(k.startsWith("P")||k.startsWith("A"))return metal("#32546b");
    return metal("#"+original);
}
function path(r,x=0,y=0){
    const q=new T.Shape();q.absarc(x,y,r,0,TAU,false);return q;
}
function box(x,y,w,h){
    const q=new T.Shape();
    q.moveTo(x-w/2,y-h/2);q.lineTo(x+w/2,y-h/2);q.lineTo(x+w/2,y+h/2);q.lineTo(x-w/2,y+h/2);q.closePath();
    return q;
}
function solid(kind){
    const root=new T.Group();
    const surface=metal("#e4bb81",.15,.62),inner=metal("#c09a6e",.15,.62);
    function place(geometry,m=surface){
        const q=new T.Mesh(geometry,m);q.receiveShadow=q.castShadow=true;root.add(q);return q;
    }
    function extrude(shape,z,h,mat){
        const geo=new T.ExtrudeGeometry(shape,{bevelEnabled:false,depth:h,curveSegments:64,steps:1});
        const q=place(geo,mat);q.position.z=z;return q;
    }
    if(kind==="pockets"){
        extrude(box(0,0,80,80),0,65,inner);
        const face=box(0,0,80,80);
        face.holes.push(path(7.5,16,6),box(-16,-6,15,15));extrude(face,65,5);
    }else if(kind==="gauge"){
        extrude(path(40),0,115,inner);
        const face=path(40);face.holes.push(path(7.5),path(7.5,20,0),box(-20,0,15,15),box(0,22,20,15));
        extrude(face,115,5);
    }else if(kind==="ring"){
        const face=path(44);face.holes.push(path(8,14,-5));extrude(face,0,55);
    }else if(kind==="disc")extrude(path(40),0,65);
    else if(kind==="block")extrude(box(0,0,80,80),0,80);
    else if(kind==="cone"){
        const q=place(new T.ConeGeometry(45,90,168));q.rotation.x=Math.PI/2;q.position.z=45;
    }else if(kind==="twin"){
        extrude(path(45),0,45,inner);
        extrude(path(32),45,12);
        const mid=path(32);mid.holes.push(path(9));
        extrude(mid,57,8);
        extrude(path(16,-18,0),65,35);
        extrude(path(14,18,0),65,30);
    }else if(kind==="wave"){
        const v=[],idx=[],ring=192,n=83,r=43;
        for(let i=0;i<=n+2;i++){
            for(let j=0;j<ring;j++){
                const t=j*TAU/ring;
                const d=i===n+2?0:Math.min(n,i)*r/n;
                const x=Math.cos(t)*d,y=Math.sin(t)*d;
                v.push(x,y,i<=n?height(kind,x*.999999,y*.999999):0);
                if(i){
                    const a=(i-1)*ring+j,b=(i-1)*ring+(j+1)%ring;
                    idx.push(a,a+ring,b,b,a+ring,b+ring);
                }
            }
        }
        const geom=new T.BufferGeometry();
        geom.setAttribute("position",new T.Float32BufferAttribute(v,3));geom.setIndex(idx);geom.computeVertexNormals();place(geom);
    }
    return root;
}

function clear(group){
    group.traverse(child=>{child.geometry?.dispose();child.material?.dispose()});group.clear();
}

function beams(rig,i,stage){
    const tint=new T.Color(colors[i]);
    const sheetMaterial=new T.ShaderMaterial({
        transparent:true,side:T.DoubleSide,depthWrite:false,blending:T.AdditiveBlending,
        uniforms:{tint:{value:tint}},vertexShader:'attribute float strength; varying float alpha;void main(){alpha=strength;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}',
        fragmentShader:'uniform vec3 tint;varying float alpha;void main(){gl_FragColor=vec4(tint,alpha);}'
    });
    const N=900;
    const geometry=new T.BufferGeometry(),positions=new Float32Array((N+1)*3);
    positions.set(rig.beams[i].origin);
    const strength=new Float32Array(N+1).fill(.15);strength[0]=.52;
    geometry.setAttribute("position",new T.BufferAttribute(positions,3));
    geometry.setAttribute("strength",new T.BufferAttribute(strength,1));
    geometry.setIndex(new T.BufferAttribute(new Uint16Array(3*N),1));
    const sheet=new T.Mesh(geometry,sheetMaterial);
    sheet.frustumCulled=false;sheet.renderOrder=2;stage.add(sheet);
    const spot=new T.Mesh(new T.SphereGeometry(3,16,10),new T.MeshBasicMaterial({color:tint}));
    spot.position.fromArray(rig.beams[i].origin);stage.add(spot);
    const stripes=new T.BufferGeometry();
    stripes.setAttribute("position",new T.BufferAttribute(new Float32Array(N*3),3));
    stripes.setAttribute("color",new T.BufferAttribute(new Float32Array(N*3),3));
    const dots=new T.Points(stripes,new T.PointsMaterial({vertexColors:true,size:2.35,sizeAttenuation:false,depthTest:true}));
    const glow=new T.Points(stripes,new T.PointsMaterial({color:tint,size:6,depthWrite:false,opacity:.011,transparent:true,blending:T.AdditiveBlending}));
    glow.frustumCulled=dots.frustumCulled=false;dots.renderOrder=3;glow.renderOrder=4;stage.add(dots,glow);
    const end=new T.Color("#ff4f88");
    return function(line,on,detail){
        dots.visible=spot.visible=glow.visible=on;sheet.visible=on&&!detail;
        if(!on)return;
        let count=0;
        for(let j=0;j<line.length;j++){
            const p=line[j];
            positions.set([p.X,p.Y,p.z+.4],3*j+3);
            stripes.attributes.position.setXYZ(j,p.X,p.Y,p.z+.54);
            const c=p.ok?tint:end;
            stripes.attributes.color.setXYZ(j,c.r,c.g,c.b);
            if(j && p.illuminated && line[j-1].illuminated && Math.abs(p.z-line[j-1].z)<3.5){
                geometry.index.array.set([0,j,j+1],count);count+=3;
            }
        }
        stripes.setDrawRange(0,line.length);
        stripes.attributes.position.needsUpdate=stripes.attributes.color.needsUpdate=true;
        geometry.attributes.position.needsUpdate=geometry.index.needsUpdate=true;
        geometry.setDrawRange(0,count);
    };
}

async function getMeshes(){
    const data=document.getElementById("cad").textContent.trim(),binary=atob(data);
    const bytes=Uint8Array.from(binary,c=>c.charCodeAt(0));
    const stream=new Blob([bytes]).stream().pipeThrough(new DecompressionStream("deflate"));
    return JSON.parse(await new Response(stream).text());
}

export async function buildScene(host,rig,redraw){
    const stage=new T.Scene();
    const renderer=new T.WebGLRenderer({antialias:true,alpha:true,preserveDrawingBuffer:true,powerPreference:"high-performance"});
    renderer.setPixelRatio(Math.min(devicePixelRatio||1,2));
    renderer.setClearColor(0x000000,0);
    renderer.shadowMap.enabled=true;renderer.shadowMap.type=T.PCFSoftShadowMap;
    renderer.outputColorSpace=T.SRGBColorSpace;
    const cam=new T.OrthographicCamera(-280,280,260,-260,.1,5000);
    cam.up.set(0,0,1);
    const controls=new OrbitControls(cam,renderer.domElement);
    controls.minZoom=.5;controls.maxZoom=6;controls.enablePan=false;
    controls.minPolarAngle=.001;controls.maxPolarAngle=Math.PI*.81;
    controls.addEventListener("change",redraw);
    host.replaceChildren(renderer.domElement);
    const ambient=new T.HemisphereLight(0xe4f3ff,0x96aec7,1.65);
    ambient.position.set(0,0,1);stage.add(ambient);
    function light(x,y,z,color,intensity){
        const q=new T.DirectionalLight(color,intensity);
        q.position.set(x,y,z);stage.add(q);return q;
    }
    const key=light(300,325,760,0xfff8ea,1.90);key.castShadow=true;
    key.shadow.mapSize.set(1024,1024);
    Object.assign(key.shadow.camera,{near:20,far:1550,left:-350,right:350,top:350,bottom:-350});
    key.shadow.bias=-.0002;key.shadow.normalBias=.36;key.shadow.camera.updateProjectionMatrix();
    light(-550,120,270,0x94ddea,1.2);light(270,-340,290,0xf4ffff,1.45);
    const grid=new T.GridHelper(1560,52,0x386276,0x274756);
    grid.rotation.x=Math.PI/2;grid.material.transparent=true;grid.material.opacity=.37;
    grid.position.z=-145;stage.add(grid);
    const base=new T.Group(),spin=new T.Group(),motor=new T.Group(),sample=new T.Group();
    stage.add(base,spin,motor);spin.add(sample);
    const [geometry,items]=await getMeshes();
    const gear=items.find(a=>a[0]==="T13_Pin")[3].slice(12,15);
    motor.position.fromArray(gear);
    const blocks={};
    for(const [k,level,turn,m] of items){
        const small=["T13_Pin","T12_Axis"].includes(k);
        const group=turn?spin:small?motor:base;
        const tag=k+"-"+group.id+"-"+level;
        const part=blocks[tag]??={group,k,level,matrices:[]};
        const matrix=new T.Matrix4().fromArray(m);
        if(small)matrix.premultiply(new T.Matrix4().makeTranslation(...gear.map(x=>-x)));
        part.matrices.push(matrix);
    }
    const parts=[];
    for(const {group,k,level,matrices} of Object.values(blocks)){
        const [pos,indices,title,color]=geometry[k];
        const raw=new T.BufferGeometry();
        raw.setAttribute("position",new T.Float32BufferAttribute(pos.flat(),3));
        raw.setIndex(indices);
        const geo=raw.toNonIndexed();geo.computeVertexNormals();raw.dispose();
        const material=skin(k,color);
        const mesh=new T.InstancedMesh(geo,material,matrices.length);
        matrices.forEach((m,i)=>mesh.setMatrixAt(i,m));
        mesh.castShadow=mesh.receiveShadow=true;mesh.name=title;
        group.add(mesh);
        parts.push({mesh,k,level});
    }
    const drawA=beams(rig,0,stage),drawB=beams(rig,1,stage);
    const guide=new T.BufferGeometry().setFromPoints([
        new T.Vector3().fromArray(rig.pupil),new T.Vector3(0,0,60)
    ]);
    const axis=new T.Line(guide,new T.LineDashedMaterial({color:0xe9efff,dashSize:5,gapSize:4,opacity:.46,transparent:true}));
    axis.computeLineDistances();stage.add(axis);
    const rim=new T.Mesh(new T.TorusGeometry(94,.5,8,160),new T.MeshBasicMaterial({color:"#73cace"}));
    rim.position.z=.2;spin.add(rim);
    const tick=new T.Mesh(new T.BoxGeometry(3,12,.8),new T.MeshBasicMaterial({color:"#d8f6eb"}));
    tick.position.set(0,-86,.25);spin.add(tick);
    let lastKind,view="rig";
    const cloudGeo=new T.BufferGeometry();
    const positions=new Float32Array(360000*3),cols=new Float32Array(positions.length);
    cloudGeo.setAttribute("position",new T.BufferAttribute(positions,3));
    cloudGeo.setAttribute("color",new T.BufferAttribute(cols,3));
    const cloud=new T.Points(cloudGeo,new T.PointsMaterial({size:1.85,sizeAttenuation:false,vertexColors:true}));
    cloud.frustumCulled=false;
    const floor=new T.GridHelper(200,20,0x487c90,0x28475c);
    floor.rotation.x=Math.PI/2;stage.add(floor,cloud);
    const cache=new Map(),ink=colors.map(c=>new T.Color(c));
    let token="",through=-1,drawn=0;

    function collect(state){
        const {kind,dx,dy,step,angle,mode}=state;
        const next=[kind,dx,dy,step,mode].join("/");
        const limit=Math.min(Math.round(360/step)-1,Math.round(angle/step));
        if(next!==token||through>limit){
            cache.clear();through=-1;drawn=0;token=next;
        }
        const mark=performance.now();
        while(through<limit&&performance.now()-mark<14){
            through++;
            for(let c=0;c<2;c++){
                if((mode==="A"&&c===1)||(mode==="B"&&c===0))continue;
                const points=trace(rig,kind,through*step,dx,dy,c,.5);
                for(const p of points){
                    if(!p.ok||p.z<=0)continue;
                    const id=Math.floor(p.x*2)+512*Math.floor(p.y*2)+262144*Math.floor(p.z*2);
                    if(cache.has(id)||drawn>=positions.length/3)continue;
                    cache.set(id,drawn);
                    const value=.55+.45*Math.min(1,p.z/110);
                    const tone=ink[c];
                    positions.set([p.x,p.y,p.z],drawn*3);
                    cols.set([tone.r*value,tone.g*value,tone.b*value],drawn*3);
                    drawn++;
                }
            }
        }
        cloudGeo.attributes.position.needsUpdate=cloudGeo.attributes.color.needsUpdate=true;
        cloudGeo.setDrawRange(0,drawn);
        if(through<limit)redraw();
        return {count:drawn,busy:through<limit};
    }
    const framing={
        rig:[[0,-42,100],[205,790,394],700,620],
        detail:[[0,0,52],[340,540,465],246,242],
        cloud:[[0,0,46],[290,410,350],185,184],
        drive:[[0,-54,-45],[330,-476,212],385,320]
    };
    function resize(){
        const w=host.clientWidth,h=host.clientHeight;
        if(w<2||h<2)return;
        if(!renderer.domElement.style.width||parseFloat(renderer.domElement.style.width)!==w||parseFloat(renderer.domElement.style.height)!==h)
            renderer.setSize(w,h);
        const ratio=w/h,f=framing[view],v=Math.max(f[2],f[3]/ratio);
        cam.top=v*.5;cam.bottom=-v*.5;cam.left=-ratio*v*.5;cam.right=ratio*v*.5;
        cam.updateProjectionMatrix();
    }
    function reset(which,top=false){
        view=which;
        const [at,eye]=framing[view];
        controls.target.fromArray(at);
        cam.position.fromArray(top?[at[0],at[1]-.1,at[2]+760]:eye);
        cam.zoom=top?1.16:1;
        resize();controls.update();redraw();
    }
    reset("rig");
    return {
        reset,resize,
        render(state,profiles,active){
            if(lastKind!==state.kind){
                clear(sample);sample.add(solid(state.kind));lastKind=state.kind;
            }
            if(state.view!==view)reset(state.view);
            const full=view==="rig",close=view==="detail",points=view==="cloud",gearView=view==="drive";
            sample.visible=!gearView&&!points;
            spin.visible=base.visible=motor.visible=grid.visible=!points;
            rim.visible=tick.visible=full||close;
            for(const {mesh,k,level} of parts){
                mesh.visible=full||(close&&(level===8||level===7&&!k.startsWith("A07")))||
                  (gearView&&(level<5||level===6&&k.startsWith("T")));
            }
            sample.position.set(state.dx,state.dy,.08);
            spin.rotation.z=state.angle*TAU/360;
            motor.rotation.z=spin.rotation.z*rig.ratio;
            axis.visible=full;
            drawA(profiles[0],active[0]&&(full||close),close);
            drawB(profiles[1],active[1]&&(full||close),close);
            floor.visible=cloud.visible=points;
            const progress=points?collect(state):null;
            controls.update();
            renderer.render(stage,cam);
            return progress;
        },
        toScreen(point){
            const projected=new T.Vector3().fromArray(point).project(cam);
            return [(projected.x+1)*host.clientWidth/2,(1-projected.y)*host.clientHeight/2];
        }
    };
}
