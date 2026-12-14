export type Session = {
  conversation_id: string;
  session_token: string;
  expires_at: string;
  state: string;
};
export type Message = {
  id: number;
  sender: "customer" | "assistant" | "employee" | "system";
  client_message_id?: string;
  delivery?: "stored" | "answered" | "pending";
  processing_status?: string;
  content: string;
  created_at: string;
  sources?: Source[];
  in_reply_to_client_message_id?: string;
  action?: string;
  feedback_case?: { case_id: string | null; revision: number | null; saved: boolean } | null;
};
export type Source = {
  id: string; title: string; content: string; source: string;
  document_id: string; record_id?: string; kind: string;
  locator: Record<string, number | string>; as_of: string;
};
export type PollResult = {
  pending_receipt?: { client_message_id: string; processing_status: string; delivery: string } | null;
  messages: Message[];
  next_after_id: number;
  has_more: boolean;
  state: string;
};

export class ApiError extends Error {
  status: number;
  code?: string;
  constructor(status: number, message: string, code?: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  session?: Session,
): Promise<T> {
  const response = await fetch(`/api/v1/conversations${path}`, {
    ...options,
    cache: "no-store",
    headers: {
      "Content-Type": "application/json",
      ...(session ? { Authorization: `Bearer ${session.session_token}` } : {}),
    },
    signal: options.signal ?? AbortSignal.timeout(10000),
  });
  const body = await response.json();
  if (!response.ok)
    throw new ApiError(
      response.status,
      typeof body.detail?.message === "string"
        ? body.detail.message
        : `Yêu cầu không thành công (${response.status}).`,
      body.detail?.code,
    );
  return body as T;
}

export const createSession = () => request<Session>("", { method: "POST" });
export const requestHumanHandoff = (session: Session, id: string) => request<{ state: string; duplicate: boolean }>(
  `/${session.conversation_id}/handoff`, { method: 'POST', body: JSON.stringify({ client_message_id: id }) }, session,
);
export const pollMessages = (
  session: Session,
  cursor: number,
  signal: AbortSignal,
  pendingId?: string,
) =>
  request<PollResult>(
    `/${session.conversation_id}/messages?after_id=${cursor}${pendingId ? `&pending_client_message_id=${encodeURIComponent(pendingId)}` : ''}`,
    { signal },
    session,
  );
export const sendMessage = (session: Session, id: string, content: string, signal?: AbortSignal) =>
  request<{ duplicate: boolean; delivery?: string; state?: string }>(
    `/${session.conversation_id}/messages`,
    { method: 'POST', body: JSON.stringify({ client_message_id: id, content }), signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(150000)]) : AbortSignal.timeout(150000) },
    session,
  );

export type FeedbackReport = {
  case_id: string; revision: number; receipt: string; status: string;
  submitted_information: { label: string; value: string }[]; original_message: string | null;
};
export async function readFeedbackCase(session: Session, caseId: string): Promise<FeedbackReport> {
  const response = await fetch(`/api/v1/feedbacks/${encodeURIComponent(caseId)}`, {
    cache: 'no-store', headers: { Authorization: `Bearer ${session.session_token}` }, signal: AbortSignal.timeout(10000),
  });
  const body = await response.json();
  if (!response.ok) throw new ApiError(response.status, body.detail?.message ?? 'Chưa tải được hồ sơ phản hồi.');
  return body as FeedbackReport;
}
