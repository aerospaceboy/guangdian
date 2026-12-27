const path=require("node:path"),fs=require("node:fs"),{pathToFileURL}=require("node:url"),assert=require("node:assert/strict");
const {chromium}=require("playwright");

async function main(){
    const [root,output,chrome]=process.argv.slice(2);
    fs.mkdirSync(output);
    const summary={checked:[],errors:[],remote:[],physical_io:false};
    for(const fallback of [false,true]){
        const browser=await chromium.launch({executablePath:chrome,headless:true,args:["--disable-background-networking",...(fallback?["--disable-webgl"]:["--use-angle=swiftshader","--ignore-gpu-blocklist","--enable-unsafe-swiftshader"])]});
        try{
            const page=await browser.newPage({offline:true,acceptDownloads:true,viewport:{width:1370,height:822}});
            page.on("pageerror",e=>summary.errors.push(e.message));
            page.on("request",r=>{if(/^https?:/.test(r.url()))summary.remote.push(r.url())});
            const wait=()=>page.evaluate(()=>new Promise(ok=>requestAnimationFrame(()=>requestAnimationFrame(()=>ok(true)))));
            const capture=async k=>{await wait();await page.screenshot({path:path.join(output,k+".png"),fullPage:true})};
            const click=async id=>{await page.locator("#"+id).click();await wait()};
            for(const n of fallback?[6]:[0,6,10]){
                const pathName="surface_"+n;
                await page.goto(pathToFileURL(path.resolve(root,pathName+".html")).href);
                await page.waitForFunction(()=>document.body.dataset.ready);
                const mode=await page.getAttribute("body","data-ready");
                assert.equal(mode,fallback?"canvas":"webgl2");
                assert.equal(await page.locator("#status").isVisible(),false);
                const row=await page.evaluate(n=>{
                    const d=JSON.parse(document.getElementById("surface").textContent);
                    const e=document.getElementById("row");
                    const desired=({0:6,6:16.1,10:2.5})[n];
                    e.value=String(Math.round((desired-d.y)/d.pitch));
                    e.dispatchEvent(new Event("input",{bubbles:true}));return e.valueAsNumber;
                },n);
                await wait();
                if(fallback){await capture("fallback");continue}
                await capture(pathName);await click("viewB");await click("delta");await click("top");
                await capture(pathName+"_delta");
                await click("viewA");await click("walls");await click("cut");
                await capture(pathName+"_walls");
                const ready=page.waitForEvent("download");await click("export");
                const f=await ready;await f.saveAs(path.join(output,pathName+".csv"));
                summary.checked.push({sample:n,row,mode});
            }
            if(!fallback){
                await page.setViewportSize({width:395,height:850});await capture("phone");
                assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
            }
        }finally{await browser.close()}
    }
    assert.equal(summary.errors.length,0);assert.equal(summary.remote.length,0);
    fs.writeFileSync(path.join(output,"result.json"),JSON.stringify(summary,null,2)+"\n");console.log(summary);
}
main().catch(e=>{console.error(e);process.exitCode=1});
