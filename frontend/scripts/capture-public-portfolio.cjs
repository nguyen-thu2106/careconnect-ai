const {chromium}=require('playwright');const path=require('node:path');const fs=require('node:fs');
async function main(){
 fs.mkdirSync(path.resolve(__dirname,'../../.run/portfolio'),{recursive:true});
 const browser=await chromium.launch({channel:'chrome',headless:true});
 try{
  const page=await browser.newPage({viewport:{width:1440,height:1000}});
  await Promise.all([page.waitForResponse(r=>r.url().endsWith('/api/v1/public/catalog')&&r.status()===200),page.goto('http://127.0.0.1:5173/')]);
  await page.locator('main').waitFor();await page.screenshot({path:path.resolve(__dirname,'../../.run/portfolio/customer-website.png'),fullPage:true});
  await page.goto('http://127.0.0.1:5173/#/employee');await page.getByRole('heading',{name:'Tiếp nối cuộc trò chuyện.'}).waitFor();
  await page.screenshot({path:path.resolve(__dirname,'../../.run/portfolio/employee-login.png'),fullPage:true});
  console.log('Native public website and employee login captured; no model calls.');
 }finally{await browser.close();}
}
main().catch(e=>{console.error(e);process.exitCode=1;});
