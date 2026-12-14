// M6.2 native website + transport fault injection. No Gemini-dependent messages.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright');
const delay = ms => new Promise(r => setTimeout(r, ms));
async function main() {
 const browser = await chromium.launch({ headless: true, channel: 'chrome' });
 const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
 const page = await context.newPage(), checks = [], errors = [], replies = [];
 const folder = path.resolve('../reports/conversation_backend_m6.2');
 page.on('pageerror', e => errors.push(e.message));
 async function nav(target, name) { await target.getByRole('navigation', { name: 'Điều hướng chính' }).getByRole('link', { name, exact: true }).click(); }
 async function open(target) { await target.getByRole('button', { name: 'Mở cửa sổ chat', exact: true }).click(); }
 async function start(target) { await open(target);await target.getByRole('button', { name: 'Tạo phiên', exact: true }).click();await target.getByRole('heading', { name: 'Kết nối đã sẵn sàng' }).waitFor(); }
 async function send(target, text, count) {
  await target.getByRole('textbox', { name: 'Tin nhắn', exact: true }).fill(text);
  const pending = target.waitForResponse(r => new URL(r.url()).pathname.endsWith('/messages') && r.request().method() === 'POST', { timeout: 30000 });
  await target.getByRole('button', { name: 'Gửi', exact: true }).click();const response = await pending;assert.equal(response.status(), 200);
  const r = await response.json();replies.push(r);assert(!('diagnostics' in r));assert(!('confidence' in r));
  await target.waitForFunction(n => document.querySelectorAll('.message').length === n, count, { timeout: 20000 });return r;
 }
 try {
  await page.goto('http://127.0.0.1:5173');await page.locator('.service-card').first().waitFor();
  assert.equal(await page.locator('.service-card').count(), 3);assert.equal(await page.getByRole('dialog').count(), 0);
  await page.screenshot({ path: path.join(folder, 'home-desktop.png'), fullPage: true });
  const catalog = await (await context.request.get('http://127.0.0.1:5173/api/v1/public/catalog')).json();
  await nav(page, 'Dịch vụ');await page.waitForFunction(n => document.querySelectorAll('.service-card').length === n, catalog.services.length);
  await page.getByRole('textbox', { name: 'Tìm dịch vụ', exact: true }).fill('dinh dưỡng');assert(await page.locator('.service-card').count() > 0);
  await page.getByRole('textbox', { name: 'Tìm dịch vụ', exact: true }).fill('zzzz-no-service');await page.getByText('Không tìm thấy dịch vụ phù hợp.', { exact: false }).waitFor();
  await page.getByRole('textbox', { name: 'Tìm dịch vụ', exact: true }).fill('');checks.push('services_from_catalog_search_and_empty_state');
  await nav(page, 'Bảng giá');await page.locator('tbody tr').first().waitFor();assert.equal(await page.locator('tbody tr').count(), catalog.prices.length);
  await page.getByRole('combobox', { name: 'Chọn chi nhánh' }).selectOption('BR001');assert.equal(await page.locator('tbody tr').count(), catalog.prices.filter(p => p.branch_id === 'BR001').length);
  assert.match(await page.locator('tbody').textContent(), /180\.000/);await page.screenshot({ path: path.join(folder, 'pricing-desktop.png'), fullPage: true });checks.push('effective_prices_and_branch_filter_match_backend');
  await nav(page, 'Liên hệ');await page.locator('.branch-card').first().waitFor();assert.equal(await page.locator('.branch-card').count(), catalog.branches.length);assert.equal(await page.locator('.hours-row').count(), 21);checks.push('branches_and_weekly_hours_match_backend');
  await nav(page, 'Hỏi đáp');await page.locator('.faq-list details').first().waitFor();assert.equal(await page.locator('.faq-list details').count(), catalog.faq.length);await page.locator('.faq-list summary').first().click();checks.push('curated_faq_expandable');
  await nav(page, 'Giới thiệu');await page.getByRole('heading', { name: 'Bắt đầu bằng việc lắng nghe.' }).waitFor();
  await nav(page, 'Trang chủ');await start(page);await send(page, 'Xin chào', 2);
  const sessionText = await page.locator('.session-bar').textContent();await nav(page, 'Bảng giá');assert.equal(await page.locator('.session-bar').textContent(), sessionText);assert.equal(await page.locator('.message').count(), 2);checks.push('single_widget_and_session_survive_navigation');
  await page.getByRole('textbox', { name: 'Tin nhắn', exact: true }).fill('Nội dung đang soạn');
  const human = page.waitForResponse(r => new URL(r.url()).pathname.endsWith('/messages') && r.request().method() === 'POST');
  await page.getByRole('button', { name: 'Yêu cầu gặp nhân viên', exact: true }).click();assert.equal((await human).status(), 200);
  await page.waitForFunction(() => document.querySelectorAll('.message').length === 4);assert.equal(await page.getByRole('textbox', { name: 'Tin nhắn', exact: true }).inputValue(), 'Nội dung đang soạn');
  assert(await page.getByRole('button', { name: 'Đã ghi nhận yêu cầu nhân viên', exact: true }).isDisabled());assert.match(await page.locator('.chat-header').textContent(), /Trợ lý AI/);assert(!/Đang chờ nhân viên/.test(await page.locator('.chat-header').textContent()));checks.push('human_button_one_request_preserves_draft_and_truthful_state');
  await send(page, 'Tôi chờ quá lâu. Tôi muốn gặp nhân viên ngay', 6);
  await page.getByRole('button', { name: 'Thông tin phản hồi đã gửi', exact: true }).click();await page.getByLabel('Thông tin phản hồi của bạn', { exact: true }).waitFor();
  assert(!/completeness|ICS|suggested_actions|độ đầy đủ/i.test(await page.getByLabel('Thông tin phản hồi của bạn', { exact: true }).textContent()));checks.push('customer_receipt_without_internal_report');
  let polls = 0;const countPolls = r => { if (/\/messages\?/.test(r.url()) && r.method() === 'GET') polls++; };page.on('request', countPolls);
  await page.getByRole('button', { name: 'Đóng cửa sổ chat', exact: true }).click();await delay(300);const atClose = polls;await delay(3100);assert.equal(polls, atClose);checks.push('closed_widget_stops_polling');
  await open(page);await page.waitForFunction(() => document.querySelectorAll('.message').length === 6);await page.reload();await page.waitForFunction(() => document.querySelectorAll('.message').length === 6);
  assert(await page.getByRole('button', { name: 'Đã ghi nhận yêu cầu nhân viên', exact: true }).isDisabled());checks.push('reload_restores_session_cursor_history_and_human_receipt');
  // Hide and resume without remounting the widget.
  await page.evaluate(() => { Object.defineProperty(document, 'visibilityState', { value: 'hidden', configurable: true });document.dispatchEvent(new Event('visibilitychange')); });
  await delay(250);const hiddenPolls = polls;await delay(3100);assert.equal(polls, hiddenPolls);
  await page.evaluate(() => { Object.defineProperty(document, 'visibilityState', { value: 'visible', configurable: true });document.dispatchEvent(new Event('visibilitychange')); });
  await page.getByText('Đã kết nối · Trợ lý AI', { exact: true }).waitFor();checks.push('hidden_tab_pauses_and_visible_tab_resumes');
  await context.setOffline(true);await page.getByText('Đang ngoại tuyến · Trợ lý AI', { exact: true }).waitFor();await context.setOffline(false);await page.getByText('Đã kết nối · Trợ lý AI', { exact: true }).waitFor();checks.push('offline_online_recovery');
  await page.getByRole('button', { name: 'Đóng cửa sổ chat', exact: true }).click();
  await page.route('**/api/v1/public/catalog', route => route.fulfill({ status: 503, contentType: 'application/json', body: '{}' }));await nav(page, 'Dịch vụ');await page.getByRole('button', { name: 'Thử lại', exact: true }).waitFor();assert.equal(await page.locator('.service-card').count(), 0);
  await page.unroute('**/api/v1/public/catalog');await page.getByRole('button', { name: 'Thử lại', exact: true }).click();await page.locator('.service-card').first().waitFor();checks.push('catalog_failure_no_stale_prices_and_retry');
  await page.locator('.service-card').first().getByRole('button', { name: /^Hỏi thêm/ }).click();await page.getByRole('dialog').waitFor();assert.match(await page.getByRole('textbox', { name: 'Tin nhắn', exact: true }).inputValue(), /Tôi muốn biết thêm/);checks.push('service_cta_prefills_without_automatic_send');
  await page.getByRole('textbox', { name: 'Tin nhắn', exact: true }).press('Escape');assert.equal(await page.getByRole('dialog').count(), 0);assert(await page.getByRole('button', { name: 'Mở cửa sổ chat', exact: true }).evaluate(el => el === document.activeElement));checks.push('keyboard_escape_returns_focus');
  // A real completed POST loses its ACK; retry must reuse the same ID while polling is unavailable.
  const other = await context.newPage();await other.goto('http://127.0.0.1:5173');await start(other);let blockPoll = true, dropAck = true;const ids = [];
  await other.route('**/messages?*', async route => { if (blockPoll) await route.abort();else await route.continue(); });
  await other.route('**/api/v1/conversations/*/messages', async route => { ids.push(route.request().postDataJSON().client_message_id);if (dropAck) { dropAck = false;const result = await route.fetch();assert.equal(result.status(), 200);await route.abort(); } else await route.continue(); });
  await other.getByRole('textbox', { name: 'Tin nhắn', exact: true }).fill('Xin chào');await other.getByRole('button', { name: 'Gửi', exact: true }).click();await other.getByRole('button', { name: 'Gửi lại', exact: true }).waitFor();
  await other.getByRole('button', { name: 'Gửi lại', exact: true }).click();await other.getByRole('button', { name: 'Gửi', exact: true }).waitFor();assert.equal(ids.length, 2);assert.equal(ids[0], ids[1]);blockPoll = false;
  await other.evaluate(() => window.dispatchEvent(new Event('online')));await other.waitForFunction(() => document.querySelectorAll('.message').length === 2);await other.close();checks.push('lost_ack_same_id_retry_without_duplicate_message');
  // All six routes at mobile/tablet widths; table scrolling stays inside the table wrapper.
  for (const width of [320, 390, 768]) {
   await page.setViewportSize({ width, height: 900 });
   for (const slug of ['home', 'services', 'pricing', 'about', 'contact', 'faq']) {
    await page.goto(`http://127.0.0.1:5173/#/${slug}`);await page.waitForFunction(s => document.querySelector('nav [aria-current]')?.getAttribute('href') === '#/' + s, slug);await page.waitForFunction(() => !document.querySelector('.data-status[role="status"]'));await delay(150);
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `overflow ${width}/${slug}`);
   }
  }
  await page.setViewportSize({ width: 390, height: 844 });await page.goto('http://127.0.0.1:5173/#/home');await page.locator('.service-card').first().waitFor();await page.screenshot({ path: path.join(folder, 'home-mobile.png'), fullPage: true });
  await page.getByRole('button', { name: 'Mở điều hướng', exact: true }).click();await nav(page, 'Liên hệ');await page.locator('.branch-card').first().waitFor();checks.push('mobile_menu_and_all_routes_without_overflow');
  await open(page);await page.waitForFunction(() => document.querySelectorAll('.message').length === 6);await page.screenshot({ path: path.join(folder, 'chat-mobile.png'), fullPage: true });checks.push('mobile_chat_fits_viewport');
  assert.deepEqual(errors, []);fs.writeFileSync(path.join(folder, 'browser.json'), JSON.stringify({ stage: 'M6.2', status: 'passed', checks, browser_errors: errors, replies, gemini_dependent_messages: 0 }, null, 2) + '\n');
  process.stdout.write(JSON.stringify({ status: 'passed', checks: checks.length }) + '\n');
 } catch (e) { await page.screenshot({ path: path.join(folder, 'browser-failure.png'), fullPage: true });fs.writeFileSync(path.join(folder, 'browser-failure.json'), JSON.stringify({ url: page.url(), heading: await page.locator('h1').allTextContents(), status: await page.locator('.data-status').allTextContents(), error: e.message }, null, 2));throw e; }
 finally { await browser.close(); }
}
main().catch(e => { process.stderr.write(e.stack + '\n');process.exitCode = 1; });
