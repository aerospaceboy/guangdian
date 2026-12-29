const {chromium}=require("playwright");
const fs=require('fs'),path=require('path'),{pathToFileURL}=require('url');
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.P03_BROWSER||"C:/Program Files/Google/Chrome/Application/chrome.exe",args:["--disable-background-networking","--no-first-run","--enable-unsafe-swiftshader","--use-gl=angle","--use-angle=swiftshader"]});
 try{
 const dir=process.env.P03_OUTPUT ? path.resolve(process.env.P03_OUTPUT) : path.resolve(__dirname,'..','18_P03定角');
 const p=await browser.newPage({viewport:{width:1100,height:900},deviceScaleFactor:1.5});
 await p.goto(pathToFileURL(path.join(dir,"P03_定角对比.html")).href);
 await p.waitForSelector("canvas[data-ready=true]");
 const targets=[["old","bare",0,1.20,.28,1.24,"old"],["direct","bare",0,1.20,.28,1.24,"direct"],["reuse","bare",0,1.20,.28,1.24,"reuse"],
 ["reuse","fitted",.83,1.1,.50,1.82,"assembled"],["reuse","bare",1,1.08,.57,1.22,"cap_placement"]];
 for(const [m,v,sep,phi,elev,magnify,label] of targets){
  const data=await p.evaluate(([m,v,sep,phi,elev,magnify,label])=>{
   station="B";mode=m;view=v;ui();yaw=phi;pitch=elev;zoom=magnify;panX=0;panY=14;
   document.querySelector('#exp').value=sep*100;
   draw();return document.querySelector('canvas').toDataURL('image/png').split(',')[1];
  },[m,v,sep,phi,elev,magnify,label]);
  fs.writeFileSync(path.join(dir,"预览","CAD_"+label+".png"),Buffer.from(data,"base64"),{flag:'wx'})
 }
 const checks=[];
 for(const stationId of ['camera','A','B']){
  await p.locator('#stations [data-id='+stationId+']').click();
  for(const modeId of ['direct','reuse','old']){
   await p.locator('#modes [data-id='+modeId+']').click();
   for(const stateId of ['bare','fitted','all']){
    await p.locator('#views [data-id='+stateId+']').click();
    const count=Number(await p.locator('#cv').getAttribute('data-count'));
    if(!(count>0) || await p.locator('#cv').getAttribute('data-ok')!=='1')throw Error('WebGL draw failed');
    const deg=await p.locator('#pitch').innerText();
    if(deg!==(stationId==='camera'?'51.892°':'66.438°'))throw Error('Incorrect label');
    checks.push([stationId,modeId,stateId,count]);
   }
  }
 }
 await p.setViewportSize({width:390,height:844});
 const dims=await p.evaluate(()=>[document.body.scrollWidth,document.documentElement.clientWidth]);
 if(dims[0]>dims[1])throw Error('Mobile layout exceeds screen');
 fs.writeFileSync(path.join(dir,'验证','viewer.json'),JSON.stringify({checks,dims})+'\n',{flag:'wx'});
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
