// Controlled transport faults, separate from native PostgreSQL/API acceptance.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {chromium}=require('playwright');
const delay=ms=>new Promise(r=>setTimeout(r,ms));
const id='11111111-1111-4111-8111-111111111111';
async function main(){
 const browser=await chromium.launch({channel:'chrome',headless:true}),checks=[],errors=[];
 const customer=await browser.newContext(),staff=await browser.newContext();
 try{
  const page=await customer.newPage();page.on('pageerror',e=>errors.push(e.message));
  const state={mode:'AI_HANDLING',messages:[],posts:[],handoffs:0,ai:0,active:new Set(),max:0,expire:false,dropStored:true};
  await page.route('**/api/v1/public/catalog',r=>r.fulfill({status:503,json:{}}));
  await page.route('**/api/v1/conversations',r=>r.fulfill({status:201,json:{conversation_id:id,session_token:'CONTROLLED_FIXTURE_NOT_A_CREDENTIAL',expires_at:'2035-01-01T00:00:00Z',state:'AI_HANDLING'}}));
  await page.route('**/messages?*',async r=>{
   if(state.expire)return r.fulfill({status:410,json:{detail:{code:'session_expired',message:'Expired'}}});
   const req=r.request();state.active.add(req);state.max=Math.max(state.max,state.active.size);
   try{await delay(150);const u=new URL(req.url()),cursor=Number(u.searchParams.get('after_id')),rows=state.messages.filter(m=>m.id>cursor);
    const receipt=state.messages.find(m=>m.client_message_id===u.searchParams.get('pending_client_message_id'));
    await r.fulfill({json:{state:state.mode,messages:rows,next_after_id:rows.at(-1)?.id??cursor,has_more:false,pending_receipt:receipt??null}});
   }catch{}finally{state.active.delete(req);}
  });
  page.on('requestfailed',r=>state.active.delete(r));
  let releaseAI;const aiFinished=new Promise(r=>{releaseAI=r;});
  await page.route('**/api/v1/conversations/*/messages',async r=>{
   const body=r.request().postDataJSON();state.posts.push(body);const seq=state.messages.length+1;
   const row={id:seq,sender:'customer',content:body.content,client_message_id:body.client_message_id,created_at:'2026-12-11T00:00:00Z',processing_status:'processing',delivery:'pending'};state.messages.push(row);
   if(state.mode==='AI_HANDLING'){state.ai++;await aiFinished;try{await r.fulfill({status:409,json:{detail:{code:'lease_lost',message:'Old AI stopped'}}});}catch{}return;}
   row.processing_status='completed';row.delivery='stored';if(state.dropStored){state.dropStored=false;return r.abort();}
   await r.fulfill({json:{state:state.mode,delivery:'stored',duplicate:false}});
  });
  await page.route('**/handoff',async r=>{
   state.handoffs++;state.mode='WAITING_FOR_AGENT';for(const row of state.messages)if(row.processing_status==='processing')row.processing_status='failed';
   const body=r.request().postDataJSON();state.messages.push({id:state.messages.length+1,sender:'customer',content:'Tôi muốn gặp nhân viên hỗ trợ.',client_message_id:body.client_message_id,created_at:'2026-12-11T00:00:01Z',processing_status:'completed',delivery:'stored'});
   return r.abort(); // Commit succeeded; handoff ACK lost.
  });
  await page.goto('http://127.0.0.1:5173');await page.getByRole('button',{name:'Mở cửa sổ chat',exact:true}).click();await page.getByRole('button',{name:'Tạo phiên',exact:true}).click();
  await page.getByRole('textbox',{name:'Tin nhắn',exact:true}).fill('Câu hỏi đang chờ AI');await page.getByRole('button',{name:'Gửi',exact:true}).click();
  await page.waitForFunction(()=>document.querySelector('.thinking'));assert(await page.getByRole('button',{name:'Yêu cầu gặp nhân viên',exact:true}).isEnabled());
  await page.getByRole('button',{name:'Yêu cầu gặp nhân viên',exact:true}).evaluate(el=>{el.click();el.click();});
  await page.getByRole('button',{name:'Đang chờ nhân viên tiếp nhận',exact:true}).waitFor();assert.equal(state.handoffs,1);checks.push('customer_can_request_human_during_AI_and_double_click_sends_once');
  await page.waitForFunction(()=>!document.querySelector('#chat-message')?.disabled);assert.equal(state.ai,1);releaseAI();checks.push('lost_handoff_ack_recovers_from_state_and_cancels_old_client_wait');
  await page.getByRole('textbox',{name:'Tin nhắn',exact:true}).fill('Bổ sung khi đang chờ');await page.getByRole('button',{name:'Gửi',exact:true}).click();
  await page.waitForFunction(()=>document.querySelector('#chat-message')?.value===''&&!document.querySelector('#chat-message')?.disabled);
  assert.equal(state.posts.filter(p=>p.content==='Bổ sung khi đang chờ').length,1);assert.equal(state.ai,1);checks.push('queued_customer_lost_ack_does_not_clear_early_or_generate_AI');
  await page.reload();await page.getByRole('button',{name:'Đang chờ nhân viên tiếp nhận',exact:true}).waitFor();await page.getByText('Bổ sung khi đang chờ',{exact:true}).waitFor();checks.push('customer_reload_restores_waiting_state_and_history');
  const postsBefore=state.posts.length;await customer.setOffline(true);await delay(300);await customer.setOffline(false);await page.getByText('Đã kết nối · Đang chờ nhân viên',{exact:true}).waitFor();assert.equal(state.posts.length,postsBefore);await delay(400);state.active.clear();state.max=0;await page.evaluate(()=>{window.dispatchEvent(new Event('online'));window.dispatchEvent(new Event('online'));});await delay(3200);assert.equal(state.max,1);checks.push('customer_offline_resume_does_not_resend_or_overlap_polls');
  state.expire=true;await page.evaluate(()=>window.dispatchEvent(new Event('online')));await page.getByRole('button',{name:'Tạo phiên',exact:true}).waitFor();assert.equal(await page.locator('.message').count(),0);checks.push('customer_expiry_clears_transcript_after_handoff');

  const employeePage=await staff.newPage();employeePage.on('pageerror',e=>errors.push(e.message));
  const employee={employee_id:'22222222-2222-4222-8222-222222222222',full_name:'Nhân viên thử transport',email:'fixture@example.invalid',csrf_token:'CONTROLLED_CSRF_NOT_A_CREDENTIAL'};
  const rows=[],staffState={expire:false,mode:'HUMAN_HANDLING',posts:[],polls:new Set(),max:0,blockPoll:false,drop:true};
  await employeePage.route('**/api/v1/employees/me',r=>r.fulfill({json:employee}));
  await employeePage.route('**/api/v1/employees/conversations?*',r=>staffState.expire?r.fulfill({status:401,json:{detail:{message:'Expired'}}}):r.fulfill({json:{items:[{conversation_id:id,state:staffState.mode,employee_id:employee.employee_id,updated_at:'2026-12-11T00:00:00Z',can_open:true}],has_more:false,next_offset:1}}));
  await employeePage.route('**/api/v1/employees/conversations/*',r=>r.fulfill({json:{conversation_id:id,state:staffState.mode,employee_id:employee.employee_id,handoff:{reason:'customer_requested',summary:'<img src=x onerror="window.injected=true">',collected_information:{slots:{}},missing_information:['description'],relevant_sources:[{title:'Nguồn thử',content:'Nguồn đã lưu'}]},feedback_case:null}}));
  await employeePage.route('**/messages?*',async r=>{
   const req=r.request();staffState.polls.add(req);staffState.max=Math.max(staffState.max,staffState.polls.size);
   try{if(staffState.blockPoll)return await r.abort();await delay(300);const u=new URL(req.url()),cursor=Number(u.searchParams.get('after_id'));const pageRows=rows.filter(row=>row.id>cursor);
    await r.fulfill({json:{state:staffState.mode,messages:pageRows,next_after_id:pageRows.at(-1)?.id??cursor,has_more:false,pending_receipt:rows.find(m=>m.client_message_id===u.searchParams.get('pending_client_message_id'))??null}});
   }catch{}finally{staffState.polls.delete(req);}
  });
  await employeePage.route('**/api/v1/conversations/*/messages',async r=>{
   const body=r.request().postDataJSON();staffState.posts.push(body);
   if(!rows.some(m=>m.client_message_id===body.client_message_id))rows.push({id:rows.length+1,sender:'employee',content:body.content,client_message_id:body.client_message_id,processing_status:'completed',created_at:'2026-12-11T00:00:00Z'});
   if(staffState.drop){staffState.drop=false;return r.abort();}await r.fulfill({json:{duplicate:true,state:staffState.mode,delivery:'stored'}});
  });
  await employeePage.goto('http://127.0.0.1:5173/#/employee');await employeePage.getByRole('button',{name:/Khách 11111111/}).click();await employeePage.getByText('<img src=x onerror="window.injected=true">',{exact:true}).waitFor();assert.equal(await employeePage.locator('.employee-case img').count(),0);assert.equal(await employeePage.evaluate(()=>window.injected),undefined);checks.push('staff_summary_untrusted_text_is_never_HTML');
  staffState.blockPoll=true;await employeePage.getByRole('textbox',{name:'Trả lời khách hàng',exact:true}).fill('Tin cần thử lại');await employeePage.getByRole('button',{name:'Gửi phản hồi',exact:true}).click();await employeePage.getByRole('button',{name:'Gửi lại cùng mã tin',exact:true}).waitFor();
  await employeePage.getByRole('button',{name:'Gửi lại cùng mã tin',exact:true}).click();await employeePage.waitForFunction(()=>document.querySelector('#employee-message')?.value==='');
  assert.equal(staffState.posts.length,2);assert.equal(staffState.posts[0].client_message_id,staffState.posts[1].client_message_id);assert.equal(rows.length,1);checks.push('staff_explicit_retry_after_lost_ack_reuses_same_id');
  staffState.blockPoll=false;staffState.drop=true;
  await employeePage.getByRole('textbox',{name:'Trả lời khách hàng',exact:true}).fill('Tin cần khôi phục khi tải lại');staffState.blockPoll=true;
  await employeePage.getByRole('button',{name:'Gửi phản hồi',exact:true}).click();await employeePage.getByRole('button',{name:'Gửi lại cùng mã tin',exact:true}).waitFor();staffState.blockPoll=false;
  await employeePage.reload();await employeePage.getByText('Tin cần khôi phục khi tải lại',{exact:true}).waitFor();await employeePage.waitForFunction(()=>document.querySelector('#employee-message')?.value==='');assert.equal(staffState.posts.length,3);checks.push('staff_reload_recovers_pending_receipt_without_resend');
  await employeePage.evaluate(()=>{window.dispatchEvent(new Event('online'));window.dispatchEvent(new Event('online'));});await delay(3600);assert.equal(staffState.max,1);checks.push('staff_slow_poll_requests_never_overlap');
  staffState.expire=true;await employeePage.evaluate(()=>window.dispatchEvent(new Event('online')));await employeePage.getByRole('heading',{name:'Tiếp nối cuộc trò chuyện.'}).waitFor();assert.equal(await employeePage.locator('.employee-message').count(),0);assert.equal(await employeePage.evaluate(()=>sessionStorage.getItem('careconnect.employee.pending')),null);checks.push('staff_expiry_clears_private_case_messages_and_pending_storage');
  assert.deepEqual(errors,[]);fs.writeFileSync(path.resolve('../reports/employee_handoff_m6.3_m6.4/transport.json'),JSON.stringify({stage:'M6.3-M6.4',status:'passed',scope:'controlled_browser_transport_no_model',checks,browser_errors:errors},null,2)+'\n');process.stdout.write(JSON.stringify({status:'passed',checks:checks.length})+'\n');
 }finally{await customer.close();await staff.close();await browser.close();}
}
main().catch(e=>{process.stderr.write(e.stack+'\n');process.exitCode=1;});
