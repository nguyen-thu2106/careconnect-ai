import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { employeeRequest } from './employeeApi';
import type { Employee, Inbox, Detail, StaffMessages } from './employeeApi';
import { ApiError } from './conversationApi';
import type { Message } from './conversationApi';
import './EmployeeDashboard.css';

type Pending = { employee_id: string; conversation_id: string; id: string; content: string };
const KEY = 'careconnect.employee.pending';
const names: Record<string, string> = { WAITING_FOR_AGENT: 'Chờ tiếp nhận', HUMAN_HANDLING: 'Đang xử lý', RESOLVED: 'Đã kết thúc' };
const labels: Record<string, string> = { branch: 'Chi nhánh', service: 'Dịch vụ', description: 'Nội dung phản hồi', incident_time: 'Thời điểm', waiting_duration: 'Thời gian chờ', contact: 'Liên hệ', customer_name: 'Tên khách' };
const errorText = (e: unknown) => e instanceof ApiError ? e.message : 'Mất kết nối. Dữ liệu sẽ được tải lại khi kết nối trở lại.';
function restore(employeeId: string): Pending | null {
 try { const p = JSON.parse(sessionStorage.getItem(KEY) ?? 'null');return p?.employee_id === employeeId && typeof p?.id === 'string' && typeof p?.content === 'string' && typeof p?.conversation_id === 'string' ? p : null; } catch { return null; }
}
function save(p: Pending | null) { try { if (p) sessionStorage.setItem(KEY, JSON.stringify(p));else sessionStorage.removeItem(KEY); } catch { /* Same-ID retry continues in memory. */ } }

export default function EmployeeDashboard() {
 const [employee, setEmployee] = useState<Employee | null>(null), [initializing, setInitializing] = useState(true);
 const [email, setEmail] = useState(''), [password, setPassword] = useState(''), [error, setError] = useState('');
 const [status, setStatus] = useState('WAITING_FOR_AGENT'), [mine, setMine] = useState(false), [offset, setOffset] = useState(0);
 const [inbox, setInbox] = useState<Inbox>({ items: [], has_more: false, next_offset: 0 }), [selected, setSelected] = useState('');
 const [detail, setDetail] = useState<Detail | null>(null), [messages, setMessages] = useState<Message[]>([]), [draft, setDraft] = useState('');
 const [pending, setPending] = useState<Pending | null>(null), [busy, setBusy] = useState(false), [connection, setConnection] = useState('Đang kết nối');
 const [refresh, setRefresh] = useState(0), [inboxConnection, setInboxConnection] = useState('Đang tải hàng chờ');
 const pendingRef = useRef<Pending | null>(null), actionBusy = useRef(false), mounted = useRef(true), activeEmployee = useRef('');
 const selectedRef = useRef(''), log = useRef<HTMLDivElement>(null), inboxGeneration = useRef(0);
 const authLost = () => { activeEmployee.current = '';selectedRef.current = '';setEmployee(null);setSelected('');setDetail(null);setMessages([]);setDraft('');pendingRef.current = null;setPending(null);save(null);setInbox({ items: [], has_more: false, next_offset: 0 });setError('Phiên nhân viên đã hết hạn. Vui lòng đăng nhập lại.'); };
 const signedIn = (value: Employee) => { activeEmployee.current = value.employee_id;setEmployee(value);const p = restore(value.employee_id);pendingRef.current = p;setPending(p);if (p) { setSelected(p.conversation_id);selectedRef.current = p.conversation_id;setDraft(p.content); }setError(''); };
 const failure = (e: unknown) => { if (e instanceof ApiError && e.status === 401) authLost();else setError(errorText(e)); };
 useEffect(() => { mounted.current = true;const controller = new AbortController();employeeRequest<Employee>('/employees/me', { signal: controller.signal }).then(value => { if (mounted.current) signedIn(value); }).catch(e => { if (mounted.current && !(e instanceof ApiError && e.status === 401) && !controller.signal.aborted) setError(errorText(e)); }).finally(() => { if (mounted.current) setInitializing(false); });return () => { mounted.current = false;controller.abort(); }; }, []);
 useEffect(() => { if (log.current) log.current.scrollTop = log.current.scrollHeight; }, [messages]);

 // One request batch at a time; polling pauses while hidden/offline and resumes immediately.
 useEffect(() => {
  if (!employee) return;
  let stopped = false, running = false, failures = 0, timer: ReturnType<typeof setTimeout> | undefined, controller: AbortController | undefined;
  const generation = ++inboxGeneration.current;
  const available = () => document.visibilityState === 'visible' && navigator.onLine;
  async function poll() {
   if (stopped || running || !available()) return;running = true;controller = new AbortController();const timeout = setTimeout(() => controller?.abort(), 10000);
   try {
    const value = await employeeRequest<Inbox>(`/employees/conversations?status=${status}&mine=${mine && status !== 'WAITING_FOR_AGENT'}&offset=${offset}`, { signal: controller.signal });
    if (stopped || generation !== inboxGeneration.current) return;setInbox(value);setInboxConnection('Hàng chờ đã cập nhật');failures = 0;
   } catch (e) { if (!stopped && available()) { failures++;if (e instanceof ApiError && e.status === 401) authLost();else setInboxConnection('Chưa cập nhật được hàng chờ · đang thử lại'); } }
   finally { clearTimeout(timeout);running = false;if (!stopped && available()) timer = setTimeout(poll, Math.min(2500 * 2 ** failures, 15000)); }
  }
  const changed = () => { clearTimeout(timer);if (!available()) { controller?.abort();setInboxConnection('Tạm dừng cập nhật'); } else void poll(); };
  void poll();window.addEventListener('online', changed);window.addEventListener('offline', changed);document.addEventListener('visibilitychange', changed);
  return () => { stopped = true;clearTimeout(timer);controller?.abort();window.removeEventListener('online', changed);window.removeEventListener('offline', changed);document.removeEventListener('visibilitychange', changed); };
 }, [employee, status, mine, offset, refresh]);

 useEffect(() => {
  if (!employee || !selected) return;
  let stopped = false, running = false, cursor = 0, failures = 0, timer: ReturnType<typeof setTimeout> | undefined, controller: AbortController | undefined;
  const available = () => document.visibilityState === 'visible' && navigator.onLine;
  async function poll() {
   if (stopped || running || !available()) return;running = true;controller = new AbortController();let more = false;const timeout = setTimeout(() => controller?.abort(), 10000);
   try {
    const p = pendingRef.current?.conversation_id === selected ? pendingRef.current : null;
    const [d, r] = await Promise.all([
     employeeRequest<Detail>(`/employees/conversations/${selected}`, { signal: controller.signal }),
     employeeRequest<StaffMessages>(`/conversations/${selected}/messages?after_id=${cursor}${p ? `&pending_client_message_id=${p.id}` : ''}`, { signal: controller.signal }),
    ]);
    if (stopped) return;
    if (!Number.isInteger(r.next_after_id) || r.next_after_id < cursor || (r.has_more && r.next_after_id === cursor)) throw new Error('Invalid cursor');
    cursor = r.next_after_id;more = r.has_more;setDetail({ ...d, state: r.state });
    setMessages(old => [...new Map([...old, ...r.messages].map(m => [m.id, m])).values()].sort((a, b) => a.id - b.id));
    if (p && pendingRef.current?.id === p.id && (r.pending_receipt?.client_message_id === p.id && r.pending_receipt.processing_status === 'completed' || r.messages.some(m => m.sender === 'employee' && m.client_message_id === p.id))) {
     pendingRef.current = null;setPending(null);save(null);setDraft(value => value === p.content ? '' : value);setError('');
    }
    failures = 0;setConnection('Đã kết nối');
   } catch (e) {
    if (stopped || !available()) return;failures++;setConnection('Mất kết nối · đang thử lại');
    if (e instanceof ApiError && e.status === 401) authLost();
    else if (e instanceof ApiError && [403, 404].includes(e.status)) { setSelected('');selectedRef.current = '';setDetail(null);setMessages([]);setError(errorText(e)); }
   } finally { clearTimeout(timeout);running = false;if (!stopped && available()) timer = setTimeout(poll, more ? 0 : Math.min(2500 * 2 ** failures, 15000)); }
  }
  const changed = () => { clearTimeout(timer);if (!available()) { controller?.abort();setConnection('Tạm dừng cập nhật'); } else void poll(); };
  void poll();window.addEventListener('online', changed);window.addEventListener('offline', changed);document.addEventListener('visibilitychange', changed);
  return () => { stopped = true;clearTimeout(timer);controller?.abort();window.removeEventListener('online', changed);window.removeEventListener('offline', changed);document.removeEventListener('visibilitychange', changed); };
 }, [employee, selected, refresh]);

 async function login(e: FormEvent) {
  e.preventDefault();if (actionBusy.current) return;actionBusy.current = true;setBusy(true);setError('');
  try { signedIn(await employeeRequest<Employee>('/employees/login', { method: 'POST', body: JSON.stringify({ email, password }) }));setPassword(''); }
  catch (e) { setPassword('');failure(e); } finally { actionBusy.current = false;setBusy(false); }
 }
 async function logout() {
  if (!employee || actionBusy.current) return;actionBusy.current = true;setBusy(true);
  try { await employeeRequest('/employees/logout', { method: 'POST' }, employee.csrf_token);authLost();setError(''); }
  catch (e) { failure(e); } finally { actionBusy.current = false;setBusy(false); }
 }
 function choose(id: string) { if (actionBusy.current) return;setMessages([]);setDetail(null);setSelected(id);selectedRef.current = id;setError('');setDraft(pendingRef.current?.conversation_id === id ? pendingRef.current.content : ''); }
 async function action(kind: 'accept' | 'resolve') {
  if (!employee || !selected || actionBusy.current) return;actionBusy.current = true;setBusy(true);setError('');
  try { await employeeRequest(`/employees/conversations/${selected}/${kind}`, { method: 'POST' }, employee.csrf_token);setRefresh(n => n + 1); }
  catch (e) { failure(e);setRefresh(n => n + 1); } finally { actionBusy.current = false;setBusy(false); }
 }
 async function send(e: FormEvent) {
  e.preventDefault();if (!employee || !selected || actionBusy.current || (!draft.trim() && !pendingRef.current)) return;
  if (pendingRef.current && pendingRef.current.conversation_id !== selected) { setError('Hãy xác nhận tin đang chờ ở hội thoại trước.');return; }
  const p = pendingRef.current ?? { employee_id: employee.employee_id, conversation_id: selected, id: crypto.randomUUID(), content: draft.trim() };
  actionBusy.current = true;setBusy(true);pendingRef.current = p;setPending(p);save(p);setError('');
  try {
   await employeeRequest(`/conversations/${selected}/messages`, { method: 'POST', body: JSON.stringify({ client_message_id: p.id, content: p.content }) }, employee.csrf_token);
   if (activeEmployee.current === p.employee_id && pendingRef.current?.id === p.id) { pendingRef.current = null;setPending(null);save(null);if (selectedRef.current === p.conversation_id) setDraft(''); }
  } catch (e) {
   failure(e);
   if (e instanceof ApiError && [409, 422].includes(e.status)) { pendingRef.current = null;setPending(null);save(null); }
  } finally { actionBusy.current = false;setBusy(false);setRefresh(n => n + 1); }
 }

 if (initializing) return <main className="employee-login"><p role="status">Đang kiểm tra phiên nhân viên…</p></main>;
 if (!employee) return <main className="employee-login"><a href="#/home">← Website CareConnect</a><div className="employee-login-card"><span className="eyebrow">KHÔNG GIAN NHÂN VIÊN</span><h1>Tiếp nối cuộc trò chuyện.</h1><p>Đăng nhập để xem hàng chờ và hỗ trợ khách hàng.</p><form onSubmit={login}><label>Email<input type="email" autoComplete="username" required value={email} onChange={e => setEmail(e.target.value)} maxLength={254} /></label><label>Mật khẩu<input type="password" autoComplete="current-password" required value={password} onChange={e => setPassword(e.target.value)} maxLength={128} /></label>{error && <p role="alert" className="employee-error">{error}</p>}<button className="button" disabled={busy}>{busy ? 'Đang đăng nhập…' : 'Đăng nhập'}</button></form><small>Tài khoản nội bộ do người quản lý dự án tạo.</small></div></main>;
 const own = detail?.employee_id === employee.employee_id;
 return <div className="employee-app"><header className="employee-header"><a href="#/home" className="brand"><span className="brand-mark">+</span>CareConnect <small>NHÂN VIÊN</small></a><div><span>{employee.full_name}</span><a href="#/knowledge">Quản lý tri thức</a>{employee.role === "admin" && <a href="#/admin">Quản trị</a>}<button onClick={logout} disabled={busy}>Đăng xuất</button></div></header>
  <main className="employee-layout"><aside className="employee-inbox"><p className="eyebrow">HỖ TRỢ KHÁCH HÀNG</p><h1>Hộp hội thoại</h1><div className="employee-tabs" role="group" aria-label="Trạng thái hội thoại">{Object.entries(names).map(([key, label]) => <button key={key} aria-pressed={status === key} onClick={() => { setStatus(key);setOffset(0); }}>{label}</button>)}</div>{status === 'HUMAN_HANDLING' && <label className="employee-mine"><input type="checkbox" checked={mine} onChange={e => { setMine(e.target.checked);setOffset(0); }} /> Chỉ ca của tôi</label>}<small role="status">{inboxConnection}</small><div className="employee-conversation-list">{inbox.items.length ? inbox.items.map(row => <button className={selected === row.conversation_id ? 'selected' : ''} key={row.conversation_id} onClick={() => choose(row.conversation_id)} disabled={!row.can_open || busy}><b>Khách {row.conversation_id.slice(0, 8)}</b><span>{names[row.state]}{row.employee_id === employee.employee_id ? ' · Của tôi' : row.employee_id ? ' · Nhân viên khác' : ''}</span><time>{new Date(row.updated_at).toLocaleString('vi-VN')}</time></button>) : <p className="employee-empty">Chưa có hội thoại trong nhóm này.</p>}</div><div className="employee-pagination"><button disabled={!offset} onClick={() => setOffset(Math.max(0, offset - 30))}>Trước</button><button disabled={!inbox.has_more} onClick={() => setOffset(inbox.next_offset)}>Tiếp</button></div></aside>
  <section className="employee-chat" aria-label="Hội thoại nhân viên"><header><div><h2>{selected ? `Hội thoại ${selected.slice(0, 8)}` : 'Chọn một hội thoại'}</h2><small role="status">{selected ? `${connection} · ${names[detail?.state ?? ''] ?? 'Đang tải'}` : 'Tiếp nhận để bắt đầu hỗ trợ'}</small></div>{detail?.state === 'WAITING_FOR_AGENT' && <button className="button" onClick={() => action('accept')} disabled={busy}>Tiếp nhận</button>}{detail?.state === 'HUMAN_HANDLING' && own && <button onClick={() => action('resolve')} disabled={busy || !!pending}>Kết thúc hội thoại</button>}</header>
   {error && <div role="alert" className="employee-error">{error}</div>}<div className="employee-log" role="log" aria-label="Tin nhắn hội thoại" ref={log}>{!selected && <div className="employee-welcome"><span>✦</span><h3>Mỗi cuộc trò chuyện cần một người lắng nghe.</h3><p>Chọn ca chờ tiếp nhận hoặc tiếp tục ca bạn đang phụ trách.</p></div>}{messages.map(m => <article key={m.id} className={`employee-message ${m.sender}`}><small>{({ customer: 'Khách hàng', assistant: 'CareConnect AI', employee: 'Nhân viên', system: 'Thông báo' })[m.sender]}</small><p>{m.content}</p>{m.sender === 'customer' && own && <button disabled={busy} onClick={async () => { if (actionBusy.current) return;actionBusy.current = true;setBusy(true);try { const r = await employeeRequest<{ gap_id: string }>('/knowledge/gaps', { method: 'POST', body: JSON.stringify({ conversation_id: selected, sequence: m.id }) }, employee.csrf_token);location.hash = `#/knowledge/${r.gap_id}`; } catch (e) { failure(e); } finally { actionBusy.current = false;setBusy(false); } }}>Ghi nhận vấn đề tri thức</button>}<time>{new Date(m.created_at).toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' })}</time></article>)}</div>
   {pending && pending.conversation_id !== selected && <button onClick={() => choose(pending.conversation_id)}>Mở hội thoại có tin chưa xác nhận</button>}
   <form className="employee-composer" onSubmit={send}><label className="sr-only" htmlFor="employee-message">Trả lời khách hàng</label><textarea id="employee-message" rows={3} placeholder={detail?.state === 'WAITING_FOR_AGENT' ? 'Tiếp nhận hội thoại để trả lời khách…' : detail?.state === 'RESOLVED' ? 'Hội thoại đã kết thúc' : 'Nhập phản hồi cho khách hàng…'} value={draft} onChange={e => setDraft(e.target.value)} maxLength={2000} disabled={busy || !!pending || !own || detail?.state !== 'HUMAN_HANDLING'} /><button className="button" disabled={busy || !own || detail?.state !== 'HUMAN_HANDLING' || (!draft.trim() && !pending)}>{busy ? 'Đang gửi…' : pending?.conversation_id === selected ? 'Gửi lại cùng mã tin' : 'Gửi phản hồi'}</button></form>
  </section>
  <aside className="employee-case"><p className="eyebrow">HỒ SƠ NỘI BỘ</p><h2>Thông tin chuyển giao</h2>{detail?.handoff ? <><span className="employee-unverified">Thông tin khách cung cấp · Chưa xác minh</span><h3>Lý do chuyển giao</h3><p>{({ customer_requested: 'Khách yêu cầu gặp nhân viên', ai_requested_human_review: 'AI cần nhân viên hỗ trợ' } as Record<string, string>)[detail.handoff.reason] ?? detail.handoff.reason}</p><h3>Tóm tắt tình huống</h3><p className="employee-summary">{detail.handoff.summary}</p><h3>Thông tin đã thu thập</h3><dl>{Object.entries(detail.handoff.collected_information.slots ?? {}).map(([key, value]) => <div key={key}><dt>{labels[key] ?? key}</dt><dd>{value.value?.text ?? value.quote ?? 'Chưa có'}</dd></div>)}</dl>{!Object.keys(detail.handoff.collected_information.slots ?? {}).length && <p>Chưa có trường thông tin có cấu trúc. Xem tin khách trong hội thoại.</p>}<h3>Thông tin còn thiếu</h3>{detail.handoff.missing_information.length ? <ul>{detail.handoff.missing_information.map((v, i) => <li key={i}>{typeof v === 'string' ? labels[v] ?? v : 'Cần kiểm tra thêm trong hội thoại'}</li>)}</ul> : <p>Chưa ghi nhận trường thiếu; nhân viên đối chiếu nội dung thực tế.</p>}<h3>Nguồn liên quan</h3>{detail.handoff.relevant_sources.length ? detail.handoff.relevant_sources.map((s, i) => <details key={`${s.id}-${i}`}><summary>{s.title ?? s.id ?? 'Nguồn tham chiếu'}</summary><p>{s.content}</p><small>{s.source}</small></details>) : <p>Chưa có nguồn đã kiểm chứng trong hồ sơ.</p>}{!!detail.feedback_case?.report.suggested_actions?.length && <><h3>Gợi ý bước xử lý</h3><ul>{detail.feedback_case.report.suggested_actions.map((text, i) => <li key={i}>{text}</li>)}</ul></>}</> : <p>Chọn hội thoại để xem hồ sơ và nguồn liên quan.</p>}</aside>
  </main><footer className="employee-footer">CareConnect · Dữ liệu phòng khám giả lập</footer></div>;
}
