/* node scripts/verify_sections.cjs DEMOS NEW_OUTPUT [CHROME]. Offline, synthetic pages only. */
const { chromium }=require("playwright");
const assert=require("node:assert/strict");
const fs=require("node:fs");
const path=require("node:path");
const {pathToFileURL}=require("node:url");

async function run(){
    const [input,output,executablePath]=process.argv.slice(2);
    if(!input||!output)throw Error("Pass demo and output paths");
    fs.mkdirSync(output);
    const browser=await chromium.launch({headless:true,executablePath,
        args:["--disable-background-networking","--disable-gpu"]});
    const errors=[],external=[],screens=[],checks={};
    try {
        const ctx=await browser.newContext({offline:true,acceptDownloads:true,
            viewport:{width:1366,height:768},deviceScaleFactor:1});
        const page=await ctx.newPage();
        const text=id=>page.locator("#"+id).innerText();
        const click=id=>page.locator("#"+id).click();
        const choose=(id,v)=>page.locator("#"+id).selectOption(v);
        page.on("pageerror",e=>errors.push(e.message));
        page.on("request",r=>{if(/^https?:/.test(r.url()))external.push(r.url())});
        async function visit(n){
            const file=fs.readdirSync(input).find(x=>x.startsWith(n+"_")&&x.endsWith(".html"));
            assert(file);
            await page.goto(pathToFileURL(path.resolve(input,file)).href);
            await page.evaluate(()=>document.fonts.ready);
            assert(await page.locator("#map").isVisible());
            assert.match(await text("status"),/模拟/);
            assert(!await page.locator("#readError").isVisible());
        }
        async function capture(tag){
            await page.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))));
            const stats=await page.evaluate(()=>({
                overflow:document.documentElement.scrollWidth>innerWidth+1,
                pixels:["map","plotX","plotY"].map(id=>{
                    const c=document.getElementById(id);
                    const a=c.getContext("2d").getImageData(0,0,c.width,c.height).data;
                    let n=0;
                    for(let i=3;i<a.length;i+=4)if(a[i])n++;
                    return n;
                })
            }));
            assert(!stats.overflow && Math.min(...stats.pixels)>500);
            await page.screenshot({path:path.join(output,tag+".png"),fullPage:true});
            screens.push(tag);
        }
        async function csv(name){
            const event=page.waitForEvent("download");
            await click("export");
            const file=await event;
            const dst=path.resolve(output,name+".csv");
            await file.saveAs(dst);
            const rows=fs.readFileSync(dst,"utf8").trimEnd().split(/\r?\n/);
            assert.match(rows[0],/原始状态/);
            assert(rows.slice(1).every(s=>s.startsWith("模拟,")));
            return rows;
        }
        await visit("01");
        await capture("pockets");
        assert.match(await text("pointDetails"),/深度/);
        const bottom=Number(await text("z"));
        assert(Math.abs(bottom-65)<.2);
        const p=await page.locator("#map").boundingBox();
        await click("pin");
        await page.mouse.click(p.x+p.width*.50,p.y+p.height*.50);
        assert.match(await text("pointDetails"),/高差/);
        const measured=Number(await text("z"))-bottom;
        assert(Math.abs(measured-5)<.2);
        await click("pin");
        await choose("pick","1");
        assert(Number(await text("x"))>14);
        const start=Number(await text("x"));
        await page.locator("#map").press("ArrowRight");
        assert(Math.abs(Number(await text("x"))-start-.2)<.001);
        await click("plus");await click("minus");await click("fit");
        assert.equal(await text("zoomText"),"1.0×");
        await page.mouse.move(p.x+p.width/2,p.y+p.height/2);
        await page.mouse.wheel(0,-100);
        await page.waitForFunction(()=>document.querySelector("#zoomText").textContent!=="1.0×");
        await click("focus");await choose("range","full");
        const pocketCSV=await csv("pockets");
        assert(pocketCSV.length===1801 && pocketCSV[0].split(",").length===6);
        checks.sampled_difference_mm=measured;
        await visit("02");
        assert.equal(await text("z"),"0.000");
        const holes=await csv("through");
        assert(holes.some(line=>line.includes(",实测零面,0")));
        await capture("through");
        await visit("03");
        assert.equal(await text("z"),"缺测");
        assert(await page.locator("#pin").isDisabled());
        const gaps=await csv("gap");
        assert(gaps.some(line=>line.endsWith(",缺测,")));
        assert(!gaps.some(line=>line.includes(",缺测,0")));
        await capture("gap");
        await visit("04");
        const primary=await text("volume");
        const initial=Number(await text("z"));
        await capture("echo");
        await choose("mode","other");
        const other=Number(await text("z"));
        await choose("mode","diff");
        const difference=Number(await text("z"));
        assert(Math.abs(difference)>1 && Math.abs(other-initial-difference)<.003);
        assert.equal(await text("volume"),primary);
        const echo=await csv("echo");
        assert(echo[0].split(",").length===9);
        checks.echo_difference_mm=difference;
        checks.exported_rows=[pocketCSV.length,holes.length,gaps.length,echo.length].map(n=>n-1);
        await capture("difference");
        await page.setViewportSize({width:390,height:844});
        await visit("02");
        await capture("mobile");
        await page.setViewportSize({width:1024,height:720});
        await visit("04");
        await capture("small");
        assert.deepEqual(errors,[]);
        assert.deepEqual(external,[]);
        const evidence={browser:browser.version(),physical_io:false,offline:true,synthetic:true,checks,screens,errors,external};
        fs.writeFileSync(path.join(output,"browser.json"),JSON.stringify(evidence,null,2)+"\n");
        console.log(evidence);
    } finally {
        await browser.close();
    }
}
run().catch(e=>{console.error(e);process.exitCode=1});
