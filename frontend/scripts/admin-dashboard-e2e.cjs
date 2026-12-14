// Synthetic UI transport coverage; real cookie/RBAC/SQL checked in test_admin_dashboard.py.
const assert=require('node:assert/strict');
const fs=require('node:fs');const path=require('node:path');
const {chromium}=require('playwright');
const output=path.resolve(__dirname,'../../reports/admin_dashboard_m7.7');
const id='11111111-1111-4111-8111-111111111111',now='2026-12-13T08:00:00Z';
const employee={employee_id:id,full_name:'Quản trị CareConnect',email:'test@fixture.local',role:'admin',csrf_token:'CONTROLLED_FIXTURE'};
const document={document_id:'POLICY-01',version:2,title:'Chính sách hỗ trợ khách hàng',category:'policy',source:'policy.md',approval_status:'approved',branch_id:null,effective_from:'2026-01-01',effective_to:null,last_verified_at:now};
const feedback={feedback_id:id,conversation_id:id,categories:['service'],summary:'Khách phản ánh thời gian chờ',status:'open',revision:1,updated_at:now};
const gap={gap_id:id,question:'Cần bổ sung thông tin quy trình tiếp nhận',gap_type:'MISSING_KNOWLEDGE',status:'open',revision:1,created_at:now};
const overview={as_of:now,timezone:'Asia/Ho_Chi_Minh',conversations:{AI_HANDLING:84,WAITING_FOR_AGENT:12,HUMAN_HANDLING:8,RESOLVED:142},feedback:{open:18,closed:24},gaps:{open:9,investigating:5,closed:12},approvals:{draft:7,approved:18},publications:{completed:16},document_versions:48,document_chunks:216,messages:1248,corpus:{active_job_id:'kb-active-fixture',updated_at:now},daily_conversations:[13,27,19,34,22,39,28].map((count,i)=>({date:`2026-12-${String(7+i).padStart(2,'0')}`,count}))};
const pack=items=>({items,has_more:false,next_offset:items.length});
async function main(){
 fs.mkdirSync(output,{recursive:true});const browser=await chromium.launch({channel:'chrome',headless:true});const checks=[],errors=[],calls=[];
 let role='admin',expired=false,offline=false,slow=false,release;
 try{
  const page=await browser.newPage({viewport:{width:1440,height:1000}});page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/api/v1/**',async r=>{
   const url=new URL(r.request().url()),p=url.pathname;calls.push({path:p,method:r.request().method()});
   if(p.endsWith('/employees/me')||p.endsWith('/employees/login'))return r.fulfill({json:{...employee,role}});
   if(p.endsWith('/employees/logout'))return r.fulfill({json:{logged_out:true}});
   if(expired)return r.fulfill({status:401,json:{detail:{message:'Phiên đã hết hạn'}}});
   if(offline)return r.fulfill({status:503,json:{detail:{message:'Dữ liệu tạm thời không sẵn sàng'}}});
   if(p.endsWith('/overview'))return r.fulfill({json:overview});
   if(p.endsWith('/documents')){
    if(slow)await new Promise(resolve=>{release=resolve;});
    const offset=Number(url.searchParams.get('offset'));const searched=url.searchParams.get('q');
    return r.fulfill({json:searched==='không tồn tại'?pack([]):{...pack(offset?[{...document,document_id:'LAST',title:'Tài liệu trang sau'}]:[document]),has_more:!offset&&!searched,next_offset:offset+20}}).catch(()=>{});
   }
   if(p.includes('/documents/'))return r.fulfill({json:{...document,chunks:[{chunk_id:'chunk-1',chunk_index:0,content:'<script>window.__unsafe=1</script> Nội dung chính sách đã duyệt.'}],versions:[2,1],truncated:false,indexed_in_active_corpus:true}});
   if(p.endsWith('/feedbacks'))return r.fulfill({json:pack([feedback])});
   if(p.includes('/feedbacks/'))return r.fulfill({json:{...feedback,conversation_state:'WAITING_FOR_AGENT',verification_status:'customer_reported_unverified',completeness:{score:0,missing_required:['branch']},decision:'HUMAN_REVIEW',suggested_actions:['Xác minh thông tin với khách'],slots:[{slot:'description',status:'provided',value_text:'Phản ánh thời gian chờ',quote:'Tôi đã chờ lâu',verified:false}],policy_sources:[{document_id:'POLICY-01',title:'Quy trình hỗ trợ'}]}});
   if(p.endsWith('/gaps'))return r.fulfill({json:pack([gap])});
   if(p.endsWith('/approvals'))return r.fulfill({json:pack([{candidate_id:id,gap_id:id,revision:2,approval_status:'draft',title:'Đề xuất quy trình hỗ trợ',category:'policy',preview:'Nội dung đề xuất cần rà soát nguồn',publication_status:null,publication_revision:null}])});
   if(p.endsWith('/evaluations'))return r.fulfill({json:{items:['dataset','embedding','rag','confidence','feedback'].map((key,i)=>({id:key,title:['M7.2 · Bộ dữ liệu','M7.3 · Embedding','M7.4 · RAG','M7.5 · Confidence','M7.6 · Feedback'][i],run:'Fixture',updated_at:now,status:i>1?'blocked_provider':'completed',notes:['Báo cáo giả lập dùng kiểm tra giao diện'],progress:[{label:'Hội thoại Gemini',value:0,total:120}],metrics:[{name:'slot_completion_rate_micro',value:null,variant:'proposed',split:'',scope:'Gemini thực',unit:'ratio',denominator:0},{name:'agent_additional_questions',value:null,variant:'proposed',split:'',scope:'Kiểm soát · oracle/template, không phải Gemini',unit:'count',denominator:118}]}))}});
   return r.fulfill({status:404,json:{}});
  });
  const nav=async(id,text)=>{await page.locator(`nav a[href="#/admin/${id}"]`).click();await page.getByText(text,{exact:false}).first().waitFor();};
  await page.goto('http://127.0.0.1:5173/#/admin');await page.getByText('246',{exact:true}).waitFor();
  await page.screenshot({path:path.join(output,'overview-desktop.png'),fullPage:true});checks.push('overview actual counts and seven-day chart');
  await nav('knowledge','Chính sách hỗ trợ khách hàng');await page.getByRole('button',{name:'Trang sau'}).click();await page.getByText('Tài liệu trang sau',{exact:true}).waitFor();await page.getByRole('button',{name:'Trang trước'}).click();
  await page.getByRole('link',{name:'Xem tài liệu'}).click();await page.getByText('<script>window.__unsafe=1</script>',{exact:false}).waitFor();assert.equal(await page.evaluate(()=>window.__unsafe),undefined);checks.push('document pagination, detail, safe plain text');
  await page.getByRole('link',{name:'← Danh sách tài liệu'}).click();await page.getByRole('textbox',{name:'Tìm kiếm',exact:true}).fill('không tồn tại');await page.getByRole('button',{name:'Tìm kiếm',exact:true}).click();await page.getByText('Chưa có dữ liệu phù hợp với bộ lọc.').waitFor();checks.push('search empty state');
  await nav('feedback','Khách phản ánh thời gian chờ');await page.getByRole('link',{name:'Xem hồ sơ'}).click();await page.getByText('0.0%',{exact:true}).waitFor();await page.getByText('Tôi đã chờ lâu',{exact:true}).waitFor();checks.push('feedback zero ICS, provenance, sources');
  await nav('gaps',gap.question);assert.equal(await page.getByRole('link',{name:'Mở hồ sơ tri thức'}).getAttribute('href'),`#/knowledge/${id}`);checks.push('knowledge gaps linked to existing workflow');
  await nav('approval','Đề xuất quy trình hỗ trợ');assert.equal(await page.getByRole('link',{name:'Rà soát / duyệt'}).getAttribute('href'),`#/knowledge/${id}`);await page.getByText('Xuất bản phiên bản này: Chưa có tác vụ').waitFor();checks.push('approval queue revision and safe workflow link');
  await nav('evaluation','M7.6 · Feedback');await page.locator('details[open]').getByText('Kiểm soát · oracle/template, không phải Gemini',{exact:false}).first().waitFor();assert.ok(await page.getByText('N/A',{exact:true}).count()>0);await page.screenshot({path:path.join(output,'evaluation-desktop.png'),fullPage:true});checks.push('evaluation blocked, live/control separation, null is N/A');
  offline=true;await page.getByRole('button',{name:'Làm mới',exact:false}).click();await page.getByRole('alert').waitFor();offline=false;await page.getByRole('button',{name:'Thử lại'}).click();await page.getByText('M7.6 · Feedback',{exact:true}).waitFor();checks.push('failed request and retry');
  await page.setViewportSize({width:390,height:844});await nav('overview','246');assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);await page.screenshot({path:path.join(output,'overview-mobile.png'),fullPage:true});checks.push('390px responsive overview');
  await nav('knowledge',document.title);slow=true;await page.getByRole('button',{name:'Làm mới',exact:false}).click();await page.waitForFunction(()=>document.body.textContent.includes('Đang tải dữ liệu'));await page.getByRole('button',{name:'Đăng xuất',exact:true}).click();await page.getByRole('heading',{name:'Đăng nhập quản trị'}).waitFor();release?.();await page.waitForTimeout(150);assert.equal(await page.getByText(document.title,{exact:true}).count(),0);slow=false;checks.push('logout aborts late private responses');
  role='employee';await page.reload();await page.getByRole('heading',{name:'Cần quyền quản trị viên'}).waitFor();assert.equal(await page.locator('table').count(),0);checks.push('employee role denied');
  role='admin';await page.goto('http://127.0.0.1:5173/#/admin/overview');await page.reload();await page.getByText('246',{exact:true}).waitFor();expired=true;await page.getByRole('button',{name:'Làm mới',exact:false}).click();await page.getByRole('heading',{name:'Đăng nhập quản trị'}).waitFor();assert.equal(await page.getByText('246',{exact:true}).count(),0);checks.push('expired session clears private data');
  assert.deepEqual(errors,[]);assert.ok(calls.every(c=>c.method==='GET'||['/api/v1/employees/logout','/api/v1/employees/login'].includes(c.path)));checks.push('no provider calls, no admin mutations, no browser exceptions');
  fs.writeFileSync(path.join(output,'browser.json'),JSON.stringify({status:'passed',scope:'controlled transport, synthetic fixtures; real SQL and auth tested separately',checks,errors},null,2));console.log(JSON.stringify({status:'passed',checks:checks.length}));
 }finally{await browser.close();}
}
module.exports={employee,document,feedback,gap,overview,pack};
if(require.main===module)main().catch(e=>{console.error(e);process.exitCode=1;});
