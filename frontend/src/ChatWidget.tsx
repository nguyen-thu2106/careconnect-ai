import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { ApiError, createSession, pollMessages, sendMessage, requestHumanHandoff } from './conversationApi';
import type { Message, Session } from './conversationApi';
import FeedbackReport from './FeedbackReport';
import './ChatWidget.css';

const SESSION = 'careconnect.scm.session', PENDING = 'careconnect.rag.pending', OPEN = 'careconnect.widget.open', HUMAN_ACK = 'careconnect.human.requested';
const HUMAN = 'Tôi muốn gặp nhân viên hỗ trợ.';
type Pending = { id: string; content: string; kind: 'message' | 'human' };
function restore(): Session | null {
  try { const s = JSON.parse(sessionStorage.getItem(SESSION) ?? 'null');return s && typeof s.conversation_id === 'string' && typeof s.session_token === 'string' && Date.parse(s.expires_at) > Date.now() ? s as Session : null; } catch { return null; }
}
function restorePending(): Pending | null {
  try { const p = JSON.parse(sessionStorage.getItem(PENDING) ?? 'null');return p && p.conversation_id === restore()?.conversation_id && typeof p.id === 'string' && typeof p.content === 'string' ? { id: p.id, content: p.content, kind: p.kind === 'human' ? 'human' : 'message' } : null; } catch { return null; }
}
export type ChatHandle = { open: (text?: string) => void };
const ChatWidget = forwardRef<ChatHandle>(function ChatWidget(_props, ref) {
  const [session, setSession] = useState<Session | null>(restore);
  const [open, setOpen] = useState(() => { try { return sessionStorage.getItem(OPEN) === 'true' || !!restorePending(); } catch { return false; } });
  const [messages, setMessages] = useState<Message[]>([]), [pending, setPending] = useState<Pending | null>(restorePending);
  const [draft, setDraft] = useState(() => restorePending()?.kind === 'message' ? restorePending()!.content : '');
  const [sending, setSending] = useState(false), [creating, setCreating] = useState(false), [error, setError] = useState('');
  const [humanSending, setHumanSending] = useState(false);
  const humanBusy = useRef(false), humanId = useRef<string | null>(null);
  const sendController = useRef<AbortController | null>(null), sendVersion = useRef(0);
  const [humanAcknowledged, setHumanAcknowledged] = useState(() => { try { return sessionStorage.getItem(HUMAN_ACK) === restore()?.conversation_id; } catch { return false; } });
  const [connection, setConnection] = useState('Chưa có phiên'), [mode, setMode] = useState(session?.state ?? 'AI_HANDLING');
  const cursor = useRef(0), pendingRef = useRef(pending), busy = useRef(false), creatingRef = useRef(false);
  const log = useRef<HTMLDivElement>(null), panel = useRef<HTMLElement>(null), launcher = useRef<HTMLButtonElement>(null);
  const complete = (item: Pending) => { pendingRef.current = null;setPending(null);setError('');if (item.kind === 'human') setHumanAcknowledged(true);else setDraft(value => value === item.content ? '' : value); };

  useEffect(() => { try { sessionStorage.setItem(OPEN, String(open)); } catch { /* Optional storage. */ } }, [open]);
  useEffect(() => { try { if (session) sessionStorage.setItem(SESSION, JSON.stringify(session));else sessionStorage.removeItem(SESSION); } catch { /* Continue in memory. */ } }, [session]);
  useEffect(() => { try { if (humanAcknowledged && session) sessionStorage.setItem(HUMAN_ACK, session.conversation_id);else sessionStorage.removeItem(HUMAN_ACK); } catch { /* Optional receipt marker. */ } }, [humanAcknowledged, session]);
  useEffect(() => { pendingRef.current = pending;try { if (pending && session) sessionStorage.setItem(PENDING, JSON.stringify({ ...pending, conversation_id: session.conversation_id }));else sessionStorage.removeItem(PENDING); } catch { /* Same-ID retry still works in memory. */ } }, [pending, session]);
  useImperativeHandle(ref, () => ({ open(text?: string) { setOpen(true);if (text) setDraft(value => value || pendingRef.current ? value : text);panel.current?.focus({ preventScroll: true }); } }), []);
  useEffect(() => { if (open) panel.current?.focus({ preventScroll: true }); }, [open]);
  useEffect(() => { if (log.current) log.current.scrollTop = log.current.scrollHeight; }, [messages, open]);
  useEffect(() => {
    if (!session || !open) return;
    let stopped = false, running = false, failures = 0, timer: ReturnType<typeof setTimeout> | undefined, controller: AbortController | undefined;
    const available = () => document.visibilityState === 'visible' && navigator.onLine;
    const schedule = (delay: number) => { clearTimeout(timer);if (!stopped && available()) timer = setTimeout(poll, delay); };
    async function poll() {
      if (stopped || running || !available()) return;
      running = true;controller = new AbortController();const timeout = setTimeout(() => controller?.abort(), 10000);let more = false;
      try {
        const r = await pollMessages(session!, cursor.current, controller.signal, pendingRef.current?.id);if (stopped) return;
        if (!Number.isInteger(r.next_after_id) || r.next_after_id < cursor.current || r.has_more && r.next_after_id === cursor.current) throw new Error('Invalid cursor');
        cursor.current = r.next_after_id;more = r.has_more;
        setMessages(previous => [...new Map([...previous, ...r.messages].map(m => [m.id, m])).values()].sort((a, b) => a.id - b.id));
        const item = pendingRef.current, receipt = r.pending_receipt;
        if (item && (r.messages.some(m => m.in_reply_to_client_message_id === item.id || (m.sender === 'customer' && m.client_message_id === item.id && m.processing_status === 'completed' && ['stored', 'answered'].includes(m.delivery ?? ''))) || (receipt?.client_message_id === item.id && receipt.processing_status === 'completed' && ['stored', 'answered'].includes(receipt.delivery)))) complete(item);
        if (['WAITING_FOR_AGENT','HUMAN_HANDLING','RESOLVED'].includes(r.state)) {
          setHumanAcknowledged(true);humanId.current = null;
          try { sessionStorage.removeItem('careconnect.handoff.pending'); } catch { /* Optional storage. */ }
          const current = pendingRef.current;
          if (current && r.pending_receipt?.client_message_id === current.id && r.pending_receipt.processing_status === 'failed') { pendingRef.current = null;setPending(null);if (current.kind === 'message') setDraft(current.content);sendVersion.current++;sendController.current?.abort();busy.current = false;setSending(false); }
        }
        setMode(r.state);setConnection('Đã kết nối');failures = 0;
      } catch (e) {
        if (stopped || !available()) return;
        if (e instanceof ApiError && [401, 403, 404, 410].includes(e.status)) {
          const item = pendingRef.current;if (item?.kind === 'message') setDraft(item.content);
          setError('Phiên đã hết hạn hoặc không còn truy cập được. Hãy tạo phiên mới.');setSession(null);pendingRef.current = null;setPending(null);setMessages([]);cursor.current = 0;setConnection('Cần tạo phiên mới');return;
        }
        failures++;setConnection('Mất kết nối · đang thử lại');
      } finally { clearTimeout(timeout);running = false;schedule(more ? 0 : Math.min(2500 * 2 ** Math.min(failures, 3), 15000)); }
    }
    const changed = () => { clearTimeout(timer);if (!available()) { controller?.abort();setConnection(navigator.onLine ? 'Tạm dừng khi ẩn trang' : 'Đang ngoại tuyến'); } else void poll(); };
    void poll();document.addEventListener('visibilitychange', changed);window.addEventListener('online', changed);window.addEventListener('offline', changed);
    return () => { stopped = true;clearTimeout(timer);controller?.abort();document.removeEventListener('visibilitychange', changed);window.removeEventListener('online', changed);window.removeEventListener('offline', changed); };
  }, [session, open]);

  async function newSession() {
    if (creatingRef.current || busy.current) return;
    creatingRef.current = true;setCreating(true);setError('');pendingRef.current = null;setPending(null);setSession(null);setHumanAcknowledged(false);setMessages([]);cursor.current = 0;
    try { const s = await createSession();setSession(s);setMode(s.state);setConnection('Đang kết nối'); }
    catch { setError('Chưa tạo được phiên. Bạn vui lòng thử lại.'); }
    finally { creatingRef.current = false;setCreating(false); }
  }
  async function dispatch(item: Pending) {
    if (!session || busy.current) return;busy.current = true;pendingRef.current = item;setPending(item);setSending(true);setError('');
    const version = ++sendVersion.current;const controller = new AbortController();sendController.current = controller;
    try { const receipt = await sendMessage(session, item.id, item.content, controller.signal);if (receipt.state) setMode(receipt.state);if (pendingRef.current?.id === item.id) complete(item); }
    catch (e) {
      if (pendingRef.current?.id !== item.id) return;
      setError(e instanceof ApiError ? e.message : 'Chưa xác nhận đã gửi. Bạn có thể gửi lại với cùng mã tin.');
      if (e instanceof ApiError && (e.status === 422 || ['idempotency_conflict', 'retry_limit', 'stale_turn'].includes(e.code ?? ''))) { pendingRef.current = null;setPending(null);if (item.kind === 'message') setDraft(item.content); }
      if (e instanceof ApiError && [401, 403, 404, 410].includes(e.status)) { setSession(null);setMessages([]);cursor.current = 0;pendingRef.current = null;setPending(null);setConnection('Cần tạo phiên mới'); }
    } finally { if (sendVersion.current === version) { busy.current = false;setSending(false); } }
  }
  function submit(e: FormEvent) { e.preventDefault();if (draft.trim() || pendingRef.current) void dispatch(pendingRef.current ?? { id: crypto.randomUUID(), content: draft.trim(), kind: 'message' }); }
  async function requestHuman() {
    if (!session || humanBusy.current || requested || mode !== 'AI_HANDLING') return;
    humanBusy.current = true;setHumanSending(true);setError('');
    const currentSession = session;
    try {
      if (!humanId.current) { try { const saved = JSON.parse(sessionStorage.getItem('careconnect.handoff.pending') ?? 'null');if (saved?.conversation_id === session.conversation_id && typeof saved.id === 'string') humanId.current = saved.id; } catch { /* Continue in memory. */ } }
      const id = humanId.current ?? crypto.randomUUID();humanId.current = id;
      try { sessionStorage.setItem('careconnect.handoff.pending', JSON.stringify({ conversation_id: session.conversation_id, id })); } catch { /* Continue in memory. */ }
      const receipt = await requestHumanHandoff(session, id);sendVersion.current++;sendController.current?.abort();busy.current = false;setSending(false);setMode(receipt.state);setHumanAcknowledged(true);humanId.current = null;
      try { sessionStorage.removeItem('careconnect.handoff.pending'); } catch { /* Optional storage. */ }
      const item = pendingRef.current;if (item) { pendingRef.current = null;setPending(null);if (item.kind === 'message') setDraft(item.content); }
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Chưa xác nhận chuyển giao. Bạn có thể thử lại yêu cầu nhân viên.');
      if (e instanceof ApiError && [401,403,404,410].includes(e.status) && currentSession.conversation_id === session.conversation_id) { setSession(null);setMessages([]);cursor.current = 0; }
    } finally { humanBusy.current = false;setHumanSending(false); }
  }
  function close() { setOpen(false);requestAnimationFrame(() => launcher.current?.focus()); }
  const requested = mode !== 'AI_HANDLING' && (humanAcknowledged || messages.some(m => m.sender === 'customer' && m.content === HUMAN));
  const stateLabel = ({ AI_HANDLING: 'Trợ lý AI', WAITING_FOR_AGENT: 'Đang chờ nhân viên', HUMAN_HANDLING: 'Nhân viên đang hỗ trợ', RESOLVED: 'Đã kết thúc' } as Record<string, string>)[mode] ?? 'Cuộc trò chuyện';
  return <div className="widget-root">
    {!open && <button className="chat-launcher" ref={launcher} onClick={() => setOpen(true)} aria-label="Mở cửa sổ chat"><span aria-hidden="true">✦</span> Trò chuyện với CareConnect</button>}
    {open && <section className="chat-panel" role="dialog" aria-label="Trò chuyện với CareConnect" aria-modal="false" tabIndex={-1} ref={panel} onKeyDown={e => { if (e.key === 'Escape') close(); }}>
      <header className="chat-header"><div className="avatar" aria-hidden="true">+</div><div><h2>CareConnect Assistant</h2><p>{connection} · {stateLabel}</p></div><button className="icon-button" aria-label="Đóng cửa sổ chat" onClick={close}>−</button></header>
      <div className="session-bar"><span>{session ? `Phiên ${session.conversation_id.slice(0, 8)}` : 'Bắt đầu cuộc trò chuyện'}</span><button onClick={newSession} disabled={creating || sending || humanSending}>{creating ? 'Đang tạo…' : session ? 'Phiên mới' : 'Tạo phiên'}</button></div>
      <div className="transcript" role="log" aria-label="Lịch sử tin nhắn" aria-live="polite" ref={log}>
        {!messages.length ? <div className="empty-state"><span aria-hidden="true">✦</span><h3>{session ? 'Kết nối đã sẵn sàng' : 'Chào bạn, CareConnect có thể giúp gì?'}</h3><p>Hỏi về dịch vụ, bảng giá, giờ hoạt động hoặc chia sẻ phản hồi. Thông tin phòng khám hoàn toàn giả lập.</p></div> : messages.map(m => <article key={m.id} className={`message ${m.sender}`}><small className="sender-name">{({ customer: 'Bạn', assistant: 'CareConnect Assistant', employee: 'Nhân viên hỗ trợ', system: 'Thông báo' })[m.sender]}</small><p>{m.content}</p>{m.action && m.action !== 'ANSWER' && <small className="action-note">{({ HUMAN_HANDOFF: 'Cần nhân viên hỗ trợ', ASK_FOLLOW_UP: 'Cần thêm thông tin', OUT_OF_SCOPE: 'Ngoài phạm vi hỗ trợ' } as Record<string, string>)[m.action]}</small>}{!!m.sources?.length && <div className="sources" aria-label="Nguồn tham chiếu">{m.sources.map(s => <details key={s.id}><summary>[{s.id}] {s.title}</summary><p>{s.content}</p><small>Đối chiếu ngày {s.as_of}</small></details>)}</div>}{m.feedback_case?.case_id && session && <FeedbackReport session={session} caseId={m.feedback_case.case_id} />}<time dateTime={m.created_at}>{new Date(m.created_at).toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' })}</time></article>)}
      </div>
      {sending && <small className="thinking" role="status">Đang gửi và kiểm tra thông tin…</small>}
      {error && <div className="chat-error" role="alert">{error}</div>}
      <div className="human-request"><button onClick={requestHuman} disabled={!session || humanSending || requested || mode !== 'AI_HANDLING'}>{humanSending ? 'Đang chuyển yêu cầu…' : requested ? mode === 'HUMAN_HANDLING' ? 'Nhân viên đã tiếp nhận' : mode === 'RESOLVED' ? 'Hội thoại đã kết thúc' : 'Đang chờ nhân viên tiếp nhận' : 'Yêu cầu gặp nhân viên'}</button>{requested && mode === 'WAITING_FOR_AGENT' && <small>Bạn có thể gửi thêm thông tin trong lúc chờ.</small>}</div>
      <form className="composer" onSubmit={submit}><label className="sr-only" htmlFor="chat-message">Tin nhắn</label><textarea id="chat-message" rows={2} value={draft} onChange={e => setDraft(e.target.value)} onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault();if (draft.trim() || pendingRef.current) void dispatch(pendingRef.current ?? { id: crypto.randomUUID(), content: draft.trim(), kind: 'message' }); } }} placeholder="Bạn cần tìm thông tin gì?" maxLength={2000} disabled={!session || sending || !!pending || mode === 'RESOLVED'} /><button type="submit" disabled={!session || sending || (!draft.trim() && !pending) || mode === 'RESOLVED'}>{pending && !sending ? 'Gửi lại' : 'Gửi'} <span aria-hidden="true">↗</span></button></form>
      <footer className="chat-footer">Dữ liệu giả lập · Hỗ trợ thông tin hành chính</footer>
    </section>}
  </div>;
});
export default ChatWidget;
