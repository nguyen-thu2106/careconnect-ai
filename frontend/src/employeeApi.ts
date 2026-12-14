import { ApiError } from './conversationApi';
import type { Message } from './conversationApi';
export type Employee = { employee_id: string; full_name: string; email: string; role?: 'employee' | 'admin'; csrf_token: string };
export type InboxRow = { conversation_id: string; state: string; employee_id: string | null; updated_at: string; can_open: boolean };
export type Inbox = { items: InboxRow[]; has_more: boolean; next_offset: number };
export type Detail = {
 conversation_id: string; state: string; employee_id: string | null;
 handoff: null | { reason: string; summary: string; status: string; confidence_score: number | null;
 collected_information: { slots?: Record<string, { value?: { text?: string }; quote?: string }>; verification_status?: string };
 missing_information: unknown[]; relevant_sources: { id?: string; title?: string; content?: string; source?: string }[] };
 feedback_case: null | { case_id: string; revision: number; report: { suggested_actions?: string[]; completeness?: { score?: number }; summary?: { text?: string } } };
};
export type StaffMessages = { state: string; messages: Message[]; next_after_id: number; has_more: boolean;
 pending_receipt?: { client_message_id: string; processing_status: string } | null };

export async function employeeRequest<T>(path: string, options: RequestInit = {}, csrf?: string): Promise<T> {
 const response = await fetch(`/api/v1${path}`, { ...options, credentials: 'same-origin', cache: 'no-store',
  signal: options.signal ?? AbortSignal.timeout(10000),
  headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'CareConnect', ...(csrf ? { 'X-CSRF-Token': csrf } : {}) } });
 const body = await response.json();
 if (!response.ok) throw new ApiError(response.status, body.detail?.message ?? `Yêu cầu không thành công (${response.status}).`, body.detail?.code);
 return body as T;
}
