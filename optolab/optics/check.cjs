/* Run with Playwright on the offline file. No server, no physical device. */
const path=require("node:path");
const fs=require("node:fs");
const {pathToFileURL}=require("node:url");
const {chromium}=require("playwright");
const assert=require("node:assert/strict");

async function run(){
 const [file,out,chrome]=process.argv.slice(2);
 if(!file||!out)throw Error("Pass page.html, a new directory, and optionally an executable");
 fs.mkdirSync(out);
 const record={errors:[],external:[],views:[],modes:[],pulses:[],files:[],physical_io:false};
 for(const fallback of [false,true]){
  const br=await chromium.launch({executablePath:chrome,headless:true,args:["--disable-background-networking",...
   (fallback?["--disable-webgl"]:["--enable-unsafe-swiftshader","--use-angle=swiftshader","--ignore-gpu-blocklist"])]});
  try{
   record.browser=br.version();
   const p=await br.newPage({offline:true,viewport:{width:1420,height:850},acceptDownloads:true});
   p.on("pageerror",e=>record.errors.push(e.message));
   p.on("request",q=>{if(/^https?:/.test(q.url()))record.external.push(q.url())});
   const id=k=>p.locator("#"+k);
   const text=k=>id(k).textContent();
   const click=k=>id(k).click();
   const render=()=>p.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(true)))));
   async function set(k,val){
    await id(k).evaluate((q,s)=>{q.value=String(s);q.dispatchEvent(new Event('input',{bubbles:true}))},val);await render()
   }
   async function capture(name){
    await render();
    const dims=await p.evaluate(()=>[document.documentElement.scrollWidth,innerWidth]);
    assert(dims[0]<=dims[1]+1);
    const file=name+".png";await p.screenshot({path:path.join(out,file),fullPage:true});record.views.push(name);
   }
   async function save(tag){
     const d=p.waitForEvent("download");
     await click("export");const f=await d;
     const str=tag+".csv";
     await f.saveAs(path.join(out,str));
     const rows=fs.readFileSync(path.join(out,str),"utf8").trim().split(/\r?\n/);
     assert.equal(rows.length,1801);assert(rows.slice(1).every(row=>row.startsWith("模拟,")));
     record.files.push(str);
   }
   await p.goto(pathToFileURL(path.resolve(file)).href);
   await p.waitForFunction(()=>!!document.body.dataset.renderer);
   const mode=await p.getAttribute("body","data-renderer");record.modes.push(mode);
   assert.equal(mode,fallback?"canvas":"webgl2");
   if(fallback){
      await id("shape").selectOption("ring");await set("angle",195);await capture("fallback");
      assert.equal(await text("degrees"),"97.5°");continue
   }
   await capture("rig");
   await save("pockets");
   await click("pose");await render();await save("gauge");
   await p.click('[data-panel="height"]');await capture("gauge");
   await click("top");await render();await click("reset");
   await p.click('[data-mode="cycle"]');await render();
   for(const expected of ["暗场","左光","右光","步进","暗场"]){
       assert.equal(await text("phase"),expected);await click("phaseNext");await render()
   }
   await p.click('[data-mode="both"]');await click("center");
   await p.click('[data-panel="image"]');
   for(const [name,step] of [["gauge",".25"],["wave",".5"],["block","1"]]){
     await id("step").selectOption(step);
     await id("shape").selectOption(name);
     await set("angle",Math.round(360/Number(step)));
     assert.equal((await text("pulses")).replace(",",""),"14400");
     assert.equal(await text("sites"),(360/Number(step))+" / "+(360/Number(step)));
     record.pulses.push({step:Number(step),pulses:14400,stations:360/Number(step)});
     await click("rewind");await render();assert.equal(await text("pulses"),"0");
   }
   await id("step").selectOption(".5");
   await id("shape").selectOption("wave");
   await set("angle",453);
   await p.click('[data-view="cloud"]');
   await p.waitForFunction(()=>document.getElementById("headline").textContent.includes("已反旋"));
   await capture("cloud");
   await p.click('[data-view="drive"]');await capture("drive");
   await p.click('[data-view="detail"]');
   await set("dx",4.5);await set("dy",-3.5);
   for(const [i,name] of ["disc","cone","block","ring","wave","twin"].entries()){
     await id("shape").selectOption(name);await render();
     await set("angle",i*53+7);
     await save(name)
   }
   await click("play");await p.waitForFunction(()=>document.getElementById("play").textContent==="暂停");
   const before=await text("degrees");await p.waitForTimeout(420);await click("play");
   assert.notEqual(await text("degrees"),before);
   await click("help");assert(await id("manual").isVisible());await click("dismiss");
   await p.setViewportSize({width:1024,height:720});await capture("small");
   await p.setViewportSize({width:390,height:844});await capture("mobile");
  }finally{await br.close()}
 }
 assert.deepEqual(record.errors,[]);assert.deepEqual(record.external,[]);
 fs.writeFileSync(path.join(out,"browser.json"),JSON.stringify(record,null,2)+"\n");
 console.log(record);
}
run().catch(err=>{console.error(err);process.exitCode=1});
