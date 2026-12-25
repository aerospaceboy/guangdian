const {chromium}=require("playwright-core"),{pathToFileURL}=require('url');
(async()=>{
const b=await chromium.launch({channel:'chrome',headless:true,args:['--enable-unsafe-swiftshader']});
try{const page=await b.newPage({viewport:{width:1440,height:890}});page.on('pageerror',e=>console.log('error',e.message));
await page.goto(pathToFileURL(process.cwd()+'/coverage.html').href);
for(const [v,n,p] of [['slot','偏心方槽',1],['slot2','偏心方槽',2],['hole','偏心圆孔',1],['hole2','偏心圆孔',2],['test','试块方槽',4]]){
 await page.getByText(n,{exact:true}).click();await page.selectOption('#passes',String(p));await page.waitForTimeout(120);
 console.log(v,await page.locator('.card strong').allTextContents());await page.screenshot({path:'evidence/'+v+'.png',fullPage:true});}
}finally{await b.close()}
})();