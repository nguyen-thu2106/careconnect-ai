import { useState } from 'react';
import { readFeedbackCase } from './conversationApi';
import type { FeedbackReport as Report, Session } from './conversationApi';

export default function FeedbackReport({ session, caseId }: { session: Session; caseId: string }) {
  const [report, setReport] = useState<Report | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  async function load() {
    setLoading(true); setError('');
    try { setReport(await readFeedbackCase(session, caseId)); }
    catch (e) { setError(e instanceof Error ? e.message : 'Chưa tải được hồ sơ.'); }
    finally { setLoading(false); }
  }
  return <div className="feedback-report">
    <button type="button" onClick={load} disabled={loading}>{loading ? 'Đang tải…' : 'Thông tin phản hồi đã gửi'}</button>
    {error && <small role="alert">{error}</small>}
    {report && <div aria-label="Thông tin phản hồi của bạn">
      <strong>Mã tiếp nhận {report.case_id.slice(0, 8)}</strong>
      <p>{report.receipt}</p>
      {report.submitted_information.map((item) => <p key={item.label}><b>{item.label}:</b> {item.value}</p>)}
      {report.original_message && <p>Nội dung bạn gửi: {report.original_message}</p>}
    </div>}
  </div>;
}
