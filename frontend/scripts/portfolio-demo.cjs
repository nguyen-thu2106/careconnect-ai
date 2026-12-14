// Explicitly labeled fixture tour of the production build; no provider calls or live mutations.
const {chromium}=require('playwright');const fs=require('node:fs'),path=require('node:path');
const {employee,document,feedback,gap,overview,pack}=require('./admin-dashboard-e2e.cjs');
const output=path.resolve(__dirname,'../../.run/portfolio');
async function main(){
 fs.mkdirSync(output,{recursive:true});const browser=await chromium.launch({channel:'chrome',headless:true});
 const context=await browser.newContext({viewport:{width:1280,height:800},recordVideo:{dir:output,size:{width:1280,height:800}}});const page=await context.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
 try{
  await page.addInitScript(()=>{window.addEventListener('DOMContentLoaded',()=>{const banner=document.createElement('div');banner.textContent='DEMO · Dữ liệu minh họa · Không gọi Gemini';banner.style.cssText='position:fixed;bottom:12px;right:18px;background:#153e37;color:white;padding:10px 18px;border:1px solid #b7d7bf;border-radius:8px;z-index:99999;font:12px system-ui;box-shadow:0 4px 15px #0002';document.body.append(banner);});});
  await page.route('**/api/v1/**',async r=>{
   const p=new URL(r.request().url()).pathname;
   if(p.endsWith('/employees/me'))return r.fulfill({json:employee});
   if(p.endsWith('/admin/overview'))return r.fulfill({json:overview});
   if(p.endsWith('/admin/documents'))return r.fulfill({json:pack([document])});
   if(p.endsWith('/admin/feedbacks'))return r.fulfill({json:pack([feedback])});
   if(p.endsWith('/admin/gaps'))return r.fulfill({json:pack([gap])});
   if(p.endsWith('/admin/approvals'))return r.fulfill({json:pack([{candidate_id:gap.gap_id,gap_id:gap.gap_id,revision:2,approval_status:'draft',title:'Quy trình tiếp nhận phản hồi',category:'policy',preview:'Bản đề xuất chờ rà soát nguồn và thông tin cá nhân',publication_status:null}])});
   if(p.endsWith('/admin/evaluations')){const {execFileSync}=require('node:child_process');const backend=path.resolve(__dirname,'../../backend');const python=path.join(backend,'.venv','Scripts','python.exe');const items=JSON.parse(execFileSync(python,['-c','import json; from app.admin.evaluations import evaluations; print(json.dumps(evaluations(), ensure_ascii=True))'],{cwd:backend,encoding:'utf8'}));return r.fulfill({json:{items}});}
   return r.fulfill({status:404,json:{}});
  });
  await page.goto('http://127.0.0.1:5173/#/admin');await page.getByText('246',{exact:true}).waitFor();await page.waitForTimeout(1800);
  await page.screenshot({path:path.join(output,'admin-overview.png'),fullPage:true});
  for(const [id,text] of [['knowledge','Chính sách hỗ trợ khách hàng'],['feedback','Khách phản ánh thời gian chờ'],['gaps',gap.question],['evaluation','M7.6 · Feedback'],['approval','Quy trình tiếp nhận phản hồi']]){
   await page.locator(`nav a[href="#/admin/${id}"]`).click();await page.getByText(text,{exact:true}).waitFor();await page.waitForTimeout(1800);await page.screenshot({path:path.join(output,`${id}.png`),fullPage:true});
  }
  await page.setViewportSize({width:390,height:844});await page.locator('nav a[href="#/admin/overview"]').click();await page.getByText('246',{exact:true}).waitFor();await page.screenshot({path:path.join(output,'admin-mobile.png'),fullPage:true});await page.waitForTimeout(1800);
  if(errors.length)throw new Error('Browser errors in tour');
 }finally{const video=page.video();await context.close();await video.saveAs(path.join(output,'careconnect-admin-tour.webm'));const original=await video.path();if(path.resolve(original)!==path.join(output,'careconnect-admin-tour.webm'))fs.unlinkSync(original);await browser.close();}
 fs.writeFileSync(path.join(output,'manifest.json'),JSON.stringify({status:'passed',scope:'labeled controlled UI tour of native production frontend; operational counts synthetic, evaluation metrics from stored partial reports; no Gemini calls',video:'careconnect-admin-tour.webm',browser_errors:errors},null,2));console.log('Portfolio screenshots and labeled WebM tour saved.');
}
main().catch(e=>{console.error(e);process.exitCode=1;});
