const {chromium}=require("playwright-core"),{pathToFileURL}=require('url');
(async()=>{
const b=await chromium.launch({channel:'chrome',headless:true,args:['--enable-unsafe-swiftshader','--use-angle=swiftshader']});
try{const page=await b.newPage({viewport:{width:1360,height:920}});page.on('pageerror',e=>console.log('error',e.message));
await page.goto(pathToFileURL(process.cwd()+'/Fixed_V22.html').href);await page.waitForFunction(()=>window.ready,null,{timeout:8000});
for(const v of ['whole','head','drive','under','cover','top','side','cal','gauge']){
 await page.click('[data-view='+v+']');
 if(v==='table')await page.locator('#explode').fill('85');
 await page.waitForTimeout(140);await page.screenshot({path:'evidence/view_'+v+'.png'});
}
await page.locator('#turn').fill('95');console.log(await page.textContent('#deg'));await page.click('#reset');
await page.check('#alt');await page.check('#target');await page.waitForTimeout(180);await page.screenshot({path:'evidence/view_alt.png'});await page.mouse.click(530,605);console.log(await page.textContent('#code'));await page.goto(pathToFileURL(process.cwd()+'/optics.html').href);
 for(let [n,text] of [['bore','偏心盲孔'],['slot','偏心方槽'],['center','中心盲孔']]){
 await page.getByText(text,{exact:true}).click();console.log(n,await page.textContent('#frac0'),await page.textContent('#frac2'));await page.screenshot({path:'evidence/optics_'+n+'.png',fullPage:true})
 }}finally{await b.close()}
})();