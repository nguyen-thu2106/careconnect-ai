// Controlled browser transport faults; separate from native API/model results.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright');
const delay = ms => new Promise(r => setTimeout(r, ms));
async function main() {
 const browser = await chromium.launch({ headless: true, channel: 'chrome' });const checks = [], errors = [];
 async function setup(blockStorage = false) {
  const context = await browser.newContext({ viewport: { width: 1100, height: 850 } });
  if (blockStorage) await context.addInitScript(() => Object.defineProperty(window, 'sessionStorage', { get() { throw new DOMException('Blocked', 'SecurityError'); } }));
  const page = await context.newPage();page.on('pageerror', e => errors.push(e.message));
  const state = { messages: [], posts: [], expire: false, failModel: false, slow: false, mode: 'AI_HANDLING', active: new Set(), max: 0, starts: [], ends: [], cursors: [] };
  page.on('requestfailed', r => state.active.delete(r));
  await page.route('**/api/v1/conversations', r => r.fulfill({ status: 201, json: { conversation_id: '11111111-1111-4111-8111-111111111111', session_token: 'CONTROLLED_FIXTURE_NOT_A_CREDENTIAL', expires_at: '2035-01-01T00:00:00Z', state: 'AI_HANDLING' } }));
  await page.route('**/messages?*', async r => {
   if (state.expire) return r.fulfill({ status: 410, json: { detail: { code: 'session_expired', message: 'Expired' } } });
   const req = r.request();state.active.add(req);state.max = Math.max(state.max, state.active.size);state.starts.push(Date.now());
   try {
    if (state.slow) await delay(1400);
    const after = Number(new URL(req.url()).searchParams.get('after_id'));state.cursors.push(after);
    const rows = state.messages.filter(m => m.id > after);
    await r.fulfill({ json: { state: state.mode, pending_receipt: state.messages.find(m => m.client_message_id === new URL(req.url()).searchParams.get('pending_client_message_id')), messages: rows, next_after_id: rows.at(-1)?.id ?? after, has_more: false } });
   } catch { /* Requests aborted when the widget closes are expected. */ }
   finally { state.active.delete(req);state.ends.push(Date.now()); }
  });
  await page.route('**/api/v1/conversations/*/messages', async r => {
   const body = r.request().postDataJSON();state.posts.push(body);
   if (state.failModel && body.content !== 'Tôi muốn gặp nhân viên hỗ trợ.') return r.fulfill({ status: 503, json: { detail: { code: 'gemini_quota', message: 'Dịch vụ tạm thời gián đoạn.' } } });
   await delay(250);const id = state.messages.length + 1;
   if (state.mode !== 'AI_HANDLING') {
    state.messages.push({ id, sender: 'customer', content: body.content, client_message_id: body.client_message_id, delivery: 'stored', processing_status: 'completed', created_at: '2026-12-11T00:00:00Z' });
    return r.abort(); // Stored, ACK lost; recovery must come from polling.
   }
   state.messages.push({ id, sender: 'customer', content: body.content, created_at: '2026-12-10T00:00:00Z' }, { id: id + 1, sender: 'assistant', content: body.content.includes('<img') ? body.content : 'Đã nhận nội dung trong môi trường kiểm thử.', created_at: '2026-12-10T00:00:01Z', in_reply_to_client_message_id: body.client_message_id });
   await r.fulfill({ json: { duplicate: false } });
  });
  await page.goto('http://127.0.0.1:5173');await page.getByRole('button', { name: 'Mở cửa sổ chat', exact: true }).click();await page.getByRole('button', { name: 'Tạo phiên', exact: true }).click();await page.getByRole('heading', { name: 'Kết nối đã sẵn sàng' }).waitFor();
  return { context, page, state };
 }
 try {
  const { context, page, state } = await setup();
  await page.getByText('Đã kết nối · Trợ lý AI', { exact: true }).waitFor();state.starts = [];state.ends = [];state.max = 0;state.slow = true;
  await page.evaluate(() => { window.dispatchEvent(new Event('online'));window.dispatchEvent(new Event('online'));window.dispatchEvent(new Event('online')); });
  await delay(6000);assert.equal(state.max, 1);assert(state.starts.length >= 2);const gap = state.starts[1] - state.ends[0];assert(gap >= 2200 && gap < 3500, `poll gap ${gap}`);checks.push('slow_poll_no_overlap_and_healthy_2500ms_gap');
  state.slow = false;state.failModel = true;
  await page.getByRole('textbox', { name: 'Tin nhắn', exact: true }).fill('Giá khám bao nhiêu?');await page.getByRole('button', { name: 'Gửi', exact: true }).click();await page.getByRole('button', { name: 'Gửi lại', exact: true }).waitFor();
  assert(await page.getByRole('button', { name: 'Yêu cầu gặp nhân viên', exact: true }).isEnabled());
  await page.getByRole('button', { name: 'Yêu cầu gặp nhân viên', exact: true }).evaluate(el => { el.click();el.click(); });
  await page.getByRole('button', { name: 'Đã ghi nhận yêu cầu nhân viên', exact: true }).waitFor();assert.equal(state.posts.filter(p => p.content === 'Tôi muốn gặp nhân viên hỗ trợ.').length, 1);
  assert.equal(await page.getByRole('textbox', { name: 'Tin nhắn', exact: true }).inputValue(), 'Giá khám bao nhiêu?');checks.push('known_model_failure_can_request_human_once_without_losing_draft');
  state.expire = true;await page.evaluate(() => window.dispatchEvent(new Event('online')));await page.getByRole('button', { name: 'Tạo phiên', exact: true }).waitFor();
  assert.equal(await page.locator('.message').count(), 0);assert.equal(await page.evaluate(() => sessionStorage.getItem('careconnect.scm.session')), null);checks.push('expired_session_clears_private_history_and_token');
  state.expire = false;state.failModel = false;state.messages = [];
  await page.getByRole('button', { name: 'Tạo phiên', exact: true }).click();await page.getByRole('heading', { name: 'Kết nối đã sẵn sàng' }).waitFor();
  const text = '<img src=x onerror="window.injected=true">';await page.getByRole('textbox', { name: 'Tin nhắn', exact: true }).fill(text);
  await page.getByRole('button', { name: 'Gửi', exact: true }).click();await page.waitForFunction(() => document.querySelectorAll('.message').length === 2);
  assert.equal(await page.locator('.message img').count(), 0);assert.equal(await page.evaluate(() => window.injected), undefined);checks.push('untrusted_message_rendered_as_text');
  await delay(2800);assert(state.cursors.includes(2));checks.push('subsequent_poll_uses_after_id_cursor');
  state.mode = 'WAITING_FOR_AGENT';await page.evaluate(() => window.dispatchEvent(new Event('online')));await page.getByText('Đã kết nối · Đang chờ nhân viên', { exact: true }).waitFor();checks.push('waiting_badge_only_follows_backend_state');
  const assistantCount = await page.locator('.message.assistant').count();
  await page.getByRole('textbox', { name: 'Tin nhắn', exact: true }).fill('Bổ sung trong khi chờ nhân viên');
  await page.getByRole('button', { name: 'Gửi', exact: true }).click();
  await page.waitForFunction(() => document.querySelector('#chat-message')?.value === '' && !document.querySelector('#chat-message')?.disabled);
  assert.equal(await page.locator('.message.assistant').count(), assistantCount);
  assert.equal(state.posts.filter(p => p.content === 'Bổ sung trong khi chờ nhân viên').length, 1);
  checks.push('waiting_stored_only_lost_ack_recovered_without_fake_AI_or_resend');
  await page.reload();await page.getByText('Đã kết nối · Đang chờ nhân viên', { exact: true }).waitFor();
  await page.getByText('Bổ sung trong khi chờ nhân viên', { exact: true }).waitFor();
  assert.equal(await page.getByRole('textbox', { name: 'Tin nhắn', exact: true }).inputValue(), '');
  checks.push('waiting_history_and_receipt_survive_reload');
  state.mode = 'RESOLVED';await page.evaluate(() => window.dispatchEvent(new Event('online')));
  await page.getByText('Đã kết nối · Đã kết thúc', { exact: true }).waitFor();
  assert(await page.getByRole('textbox', { name: 'Tin nhắn', exact: true }).isDisabled());checks.push('resolved_disables_composer');
  await context.close();
  const blocked = await setup(true);await blocked.page.getByRole('textbox', { name: 'Tin nhắn', exact: true }).fill('Xin chào');await blocked.page.getByRole('button', { name: 'Gửi', exact: true }).click();await blocked.page.waitForFunction(() => document.querySelectorAll('.message').length === 2);await blocked.context.close();checks.push('storage_unavailable_chat_works_in_memory');
  assert.deepEqual(errors, []);fs.writeFileSync(path.resolve('../reports/conversation_backend_m6.2/transport.json'), JSON.stringify({ stage: 'M6.2', status: 'passed', scope: 'controlled_browser_transport_no_Gemini', checks, browser_errors: errors }, null, 2) + '\n');
  process.stdout.write(JSON.stringify({ status: 'passed', checks: checks.length }) + '\n');
 } finally { await browser.close(); }
}
main().catch(e => { process.stderr.write(e.stack + '\n');process.exitCode = 1; });
