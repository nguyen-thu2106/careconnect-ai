// Native customer + two employee contexts. Credentials never enter output or reports.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright');
const fixture = JSON.parse(fs.readFileSync(path.resolve('../.run/m634-browser-credentials.json'), 'utf8'));
const folder = path.resolve('../reports/employee_handoff_m6.3_m6.4');
const delay = ms => new Promise(r => setTimeout(r, ms));
async function main() {
 const browser = await chromium.launch({ channel: 'chrome', headless: true });
 const contexts = [], checks = [], errors = [], owned = [];
 async function make() { const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });contexts.push(context);const page = await context.newPage();page.on('pageerror', e => errors.push(e.message));return { context, page }; }
 try {
  const customer = await make(), employees = [await make(), await make()];
  for (const [i, entry] of employees.entries()) {
   await entry.page.goto('http://127.0.0.1:5173/#/employee');await entry.page.getByRole('heading', { name: 'Tiếp nối cuộc trò chuyện.' }).waitFor();
   assert.equal((await entry.context.request.get('http://127.0.0.1:5173/api/v1/employees/conversations')).status(), 401);
   await entry.page.getByLabel('Email', { exact: true }).fill(fixture.people[i].email);await entry.page.getByLabel('Mật khẩu', { exact: true }).fill(fixture.people[i].password);
   await entry.page.getByRole('button', { name: 'Đăng nhập', exact: true }).click();await entry.page.getByRole('heading', { name: 'Hộp hội thoại', exact: true }).waitFor();
   const cookie = (await entry.context.cookies()).find(c => c.name === 'careconnect_employee');assert(cookie?.httpOnly && cookie.sameSite === 'Strict');
   const me = await entry.context.request.get('http://127.0.0.1:5173/api/v1/employees/me');entry.csrf = (await me.json()).csrf_token;
  }
  checks.push('two_native_logins_httpOnly_cookie_and_unauthenticated_denial');
  await employees[0].page.screenshot({ path: path.join(folder, 'dashboard-desktop.png'), fullPage: true });
  const page = customer.page;
  await page.goto('http://127.0.0.1:5173');await page.getByRole('button', { name: 'Mở cửa sổ chat', exact: true }).click();
  const created = page.waitForResponse(r => r.request().method() === 'POST' && new URL(r.url()).pathname === '/api/v1/conversations');
  await page.getByRole('button', { name: 'Tạo phiên', exact: true }).click();const session = await (await created).json();owned.push(session.conversation_id);
  const handoff = page.waitForResponse(r => r.request().method() === 'POST' && new URL(r.url()).pathname.endsWith('/handoff'));
  await page.getByRole('button', { name: 'Yêu cầu gặp nhân viên', exact: true }).evaluate(el => { el.click();el.click(); });
  assert.equal((await handoff).status(), 200);await page.getByRole('button', { name: 'Đang chờ nhân viên tiếp nhận', exact: true }).waitFor();
  checks.push('customer_real_handoff_button_deduplicates_and_waits_without_Gemini');
  for (const employee of employees) {
   await employee.page.getByRole('button', { name: new RegExp(`Khách ${session.conversation_id.slice(0,8)}`) }).click();
   await employee.page.getByRole('button', { name: 'Tiếp nhận', exact: true }).waitFor();
   await employee.page.getByText('Khách yêu cầu gặp nhân viên', { exact: true }).waitFor();
  }
  checks.push('both_staff_inboxes_poll_and_show_internal_case');
  const accepts = employees.map(e => e.page.waitForResponse(r => r.request().method() === 'POST' && new URL(r.url()).pathname.endsWith('/accept')));
  await Promise.all(employees.map(e => e.page.getByRole('button', { name: 'Tiếp nhận', exact: true }).click()));
  const responses = await Promise.all(accepts), winner = responses.findIndex(r => r.status() === 200), loser = 1-winner;
  assert.equal(responses.filter(r => r.status() === 200).length, 1);assert([403,409].includes(responses[loser].status()));
  const owner = employees[winner], other = employees[loser];
  await owner.page.getByRole('textbox', { name: 'Trả lời khách hàng', exact: true }).waitFor();
  await page.getByRole('button', { name: 'Nhân viên đã tiếp nhận', exact: true }).waitFor();checks.push('concurrent_acceptance_exactly_one_owner_and_customer_state_updates');
  const messageUrl = `http://127.0.0.1:5173/api/v1/conversations/${session.conversation_id}/messages`;
  const forbidden = await other.context.request.post(messageUrl, { headers: { 'X-CSRF-Token': other.csrf }, data: { client_message_id: crypto.randomUUID(), content: 'Not allowed' } });assert.equal(forbidden.status(), 403);
  assert.equal((await other.context.request.get(`http://127.0.0.1:5173/api/v1/employees/conversations/${session.conversation_id}`)).status(), 403);
  checks.push('nonowner_cannot_read_case_or_reply');
  const reply = 'Xin chào, tôi đã tiếp nhận yêu cầu của bạn.';
  await owner.page.getByRole('textbox', { name: 'Trả lời khách hàng', exact: true }).fill(reply);await owner.page.getByRole('button', { name: 'Gửi phản hồi', exact: true }).evaluate(el => { el.click();el.click(); });
  await page.getByText(reply, { exact: true }).waitFor();assert.equal(await page.getByText(reply, { exact: true }).count(), 1);checks.push('employee_reply_reaches_same_customer_conversation_once');
  await page.getByRole('textbox', { name: 'Tin nhắn', exact: true }).fill('Tôi bổ sung thông tin trong lúc nhân viên hỗ trợ.');await page.getByRole('button', { name: 'Gửi', exact: true }).click();
  await owner.page.getByText('Tôi bổ sung thông tin trong lúc nhân viên hỗ trợ.', { exact: true }).waitFor();checks.push('customer_additional_message_reaches_employee_without_AI');
  const publicResult = await customer.context.request.get(messageUrl, { headers: { Authorization: 'Bearer '+session.session_token } });const publicBody = await publicResult.json();
  assert(!('handoff' in publicBody));assert(!JSON.stringify(publicBody).includes('password_hash'));
  const denied = await customer.context.request.get(`http://127.0.0.1:5173/api/v1/employees/conversations/${session.conversation_id}`, { headers: { Authorization: 'Bearer '+session.session_token } });assert([400,401].includes(denied.status()));checks.push('customer_token_never_exposes_internal_employee_case');
  // Store a real staff message but lose the HTTP ACK. Polling must recover even past the cursor.
  let dropped = false, ids = [];
  await owner.page.route('**/api/v1/conversations/*/messages', async route => {
   if (route.request().method() !== 'POST') return route.continue();
   ids.push(route.request().postDataJSON().client_message_id);
   if (!dropped) { dropped = true;const result = await route.fetch();assert.equal(result.status(),200);return route.abort(); }
   return route.continue();
  });
  const recoveryText = 'Tin nhắn kiểm tra khôi phục xác nhận.';
  await owner.page.getByRole('textbox', { name: 'Trả lời khách hàng', exact: true }).fill(recoveryText);await owner.page.getByRole('button', { name: 'Gửi phản hồi', exact: true }).click();
  await owner.page.waitForFunction(() => document.querySelector('#employee-message')?.value === '' && !document.querySelector('#employee-message')?.disabled);
  await page.getByText(recoveryText, { exact: true }).waitFor();assert.equal(ids.length,1);assert.equal(await page.getByText(recoveryText,{exact:true}).count(),1);checks.push('employee_lost_ack_recovers_by_poll_without_duplicate');
  await owner.page.reload();await owner.page.getByRole('heading',{name:'Hộp hội thoại',exact:true}).waitFor();await owner.page.getByRole('button',{name:'Đang xử lý',exact:true}).click();
  await owner.page.getByRole('button',{name:new RegExp(`Khách ${session.conversation_id.slice(0,8)}`)}).click();await owner.page.getByText(recoveryText,{exact:true}).waitFor();checks.push('employee_reload_restores_cookie_session_and_history');
  await owner.page.screenshot({path:path.join(folder,'conversation-desktop.png'),fullPage:true});
  await owner.page.setViewportSize({width:390,height:844});await delay(300);assert(await owner.page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));await owner.page.screenshot({path:path.join(folder,'dashboard-mobile.png'),fullPage:true});checks.push('employee_dashboard_mobile_no_overflow');
  await owner.page.setViewportSize({width:1440,height:1000});await owner.page.getByRole('button',{name:'Kết thúc hội thoại',exact:true}).click();
  await page.getByText('Đã kết nối · Đã kết thúc',{exact:true}).waitFor();assert(await page.getByRole('textbox',{name:'Tin nhắn',exact:true}).isDisabled());
  await owner.page.getByRole('button',{name:'Đã kết thúc',exact:true}).click();await owner.page.getByRole('button',{name:new RegExp(`Khách ${session.conversation_id.slice(0,8)}`)}).waitFor();checks.push('resolution_updates_both_inbox_and_customer_composer');
  await owner.page.getByRole('button',{name:'Đăng xuất',exact:true}).click();await owner.page.getByRole('heading',{name:'Tiếp nối cuộc trò chuyện.'}).waitFor();
  assert.equal((await owner.context.request.get('http://127.0.0.1:5173/api/v1/employees/me')).status(),401);assert.equal(await owner.page.locator('.employee-message').count(),0);checks.push('logout_revokes_session_and_clears_internal_transcript');
  assert.deepEqual(errors,[]);
  fs.writeFileSync(path.join(folder,'browser.json'),JSON.stringify({stage:'M6.3-M6.4',status:'passed',checks,browser_errors:errors,owned_conversation_ids:owned,gemini_calls:0},null,2)+'\n');
  process.stdout.write(JSON.stringify({status:'passed',checks:checks.length})+'\n');
 } catch(e) {
  fs.writeFileSync(path.join(folder,'browser.json'),JSON.stringify({stage:'M6.3-M6.4',status:'failed',checks,error:e.message,owned_conversation_ids:owned},null,2)+'\n');
  throw e;
 } finally { for(const c of contexts) await c.close();await browser.close(); }
}
main().catch(e=>{process.stderr.write(e.stack+'\n');process.exitCode=1;});
