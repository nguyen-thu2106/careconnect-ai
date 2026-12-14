"""Read recorded artifacts only; render honest progress/comparison without model calls."""
import argparse,json,collections
from pathlib import Path
from m74_runtime import ROOT,read,write

def main():
    p=argparse.ArgumentParser();p.add_argument('--run-dir',default='reports/rag_experiments_m7.4/run2');args=p.parse_args();folder=(ROOT/args.run_dir).resolve()
    rows=[]
    for path in sorted((folder/'cases').glob('*/*.json')):
        try:rows.append(read(path))
        except json.JSONDecodeError:continue
    by=collections.defaultdict(list)
    for r in rows:by[r['variant']].append(r)
    reviews=[];review_errors=[]
    for path in (folder/'reviews').glob('QA*.json'):
        r=read(path)
        if r['status']=='reviewed':reviews+=r['reviews']
        else:review_errors.append(path.stem)
    complete=len(rows)==1500 and len(reviews)==sum(r['status']=='completed' for r in rows) and (folder/'validation_selection.json').exists()
    stop=read(folder/'provider_stop.json') if (folder/'provider_stop.json').exists() else None
    pacing_files=sorted(folder.glob('pacing_*.json'),key=lambda p:p.stat().st_mtime)
    previous_stop=stop
    if pacing_files and read(pacing_files[-1]).get('exit_code') in [None,0]:stop=None
    status='complete' if complete else 'blocked_provider' if stop else 'in_progress'
    progress={'status':status,'attempted':len(rows),'completed':sum(r['status']=='completed' for r in rows),'errors':sum(r['status']=='error' for r in rows),'planned':1500,'reviewed_outputs':len(reviews),'review_errors':review_errors,'test_attempts':sum(r['split']=='test' for r in rows),'stop':stop,'previous_stop':previous_stop}
    write(folder/'progress.json',progress)
    lines=['# M7.4 — RAG Experiments','',f'Trạng thái: **{status}**. Lượt đo: `{folder.relative_to(ROOT).as_posix()}`.','',
        f'Đã có {len(rows)}/1.500 attempts; {progress["completed"]} outputs hoàn tất, {progress["errors"]} lỗi; {len(reviews)} outputs đã được hậu kiểm.','',
        '| Phiên bản | Attempts | Completed | Errors | HTTP pipeline |', '|---|---:|---:|---:|---:|']
    for variant in ['V1','V2','V3','V4','V5']:
        r=by[variant];lines.append(f'| {variant} | {len(r)} | {sum(x["status"]=="completed" for x in r)} | {sum(x["status"]=="error" for x in r)} | {sum(len(x["http"]) for x in r)} |')
    if stop:lines+=['',f'Provider đã dừng lượt gửi mới: `{stop.get("reason")}` tại `{stop.get("id")}`. Các case chưa chạy không có điểm chất lượng.']
    if stop and (folder/'daily_quota_block.json').exists():
        daily=read(folder/'daily_quota_block.json')
        quota_detail=daily.get('quota_detail_file','quota_detail_pipeline_development_1.json')
        lines+=['',f'Gemini trả quota ID `{daily["quota_id"]}`, giới hạn **{daily["quota_limit"]} request/ngày/model/project**. Dự kiến được thử lại lúc `{daily["estimated_retry_at_Asia_Saigon"]}` theo RetryInfo tại thời điểm dừng. Chưa gửi thêm request sau daily quota block.',
            f'Chi tiết: [daily quota](daily_quota_block.json), [phản hồi quota đã lọc thông tin nhạy cảm]({quota_detail}).']
    if not complete:lines+=['','**Chưa hoàn tất M7.4; chưa kết luận kiến trúc thắng.** Không lấy số case còn thiếu hoặc provider errors làm điểm correctness/faithfulness bằng 0.']
    summary=read(folder/'summary.json') if (folder/'summary.json').exists() else None
    if summary:
        lines+=['','## Kết quả theo split','','Điểm dựa trên outputs đã hậu kiểm; mẫu số chất lượng và vận hành tách riêng.','',
            '| Split | Variant | Completed / Scheduled | Reviewed | Recall@5 | Correctness | Faithfulness | p95 ms |','|---|---|---:|---:|---:|---:|---:|---:|']
        fmt=lambda value:'—' if value is None else f'{value:.4f}'
        for split,variants in summary['splits'].items():
            for variant,r in variants.items():lines.append(f'| {split} | {variant} | {r["completed"]}/{r["scheduled"]} | {r["reviewed"]} | {fmt(r["recall_at_5"])} | {fmt(r["correctness"])} | {fmt(r["faithfulness"])} | {fmt(r["latency_p95_ms"])} |')
    lines+=['','## Phạm vi và giới hạn','',
        '- V1 dense; V2 dense+BM25/RRF; V3 adaptive SQL/hybrid; V4 corrective; V5 confidence/decision. BGE-M3 và Gemini model chung, reranker tắt.',
        '- Snapshot M7.2 cố định, 150/75/75 QA cho mỗi kiến trúc; 230 QA có gold cho Recall, 70 QA không đủ nguồn không có mẫu số Recall.',
        '- Cần đọc panel dense 100 câu và toàn bộ 300 câu riêng; SQL lookup không có ở V1/V2. Strict source-ID gold chưa liệt kê mọi nguồn thay thế hợp lệ.',
        '- Hậu kiểm là LLM judge cùng họ Gemini, không phải người đánh giá độc lập; không dùng confidence/verdict V5 làm ground truth. Witness được kiểm tra nguyên văn nhưng không tự chứng minh entailment.',
        '- 300 case giả lập có nhóm/biến thể gần nhau; test đã dùng một phần ở M7.3. Không gọi là fresh blind test hay bằng chứng tổng quát hóa ngoài corpus.',
        '- Pipeline errors gồm provider errors và output-validation rejection; không mặc định mọi lỗi là lỗi mạng. Có thể có output HUMAN_HANDOFF hợp lệ do verifier bị quota: đó là fallback an toàn có ảnh hưởng provider, không phải bằng chứng confidence thấp của kiến thức.',
        '- Selection dùng operational full-success trên toàn validation được lên lịch; không thay lỗi provider thành lỗi tri thức.',
        '- Requests qua wrapper masking dùng mã fixture trung tính trên wire, nội dung facts không đổi. Xem test logs và actual request journals để kiểm toán; các development fixtures của lượt cũ dùng ID có tên loại tình huống chỉ là diagnostics, không được gọi là blind.',
        '- Primary artifacts giữ first attempt. Hai pilot lỗi adapter và lượt key cũ được giữ riêng, không cộng vào bảng chính.',
        '- [Protocol](protocol.json), [progress](progress.json), [HTTP journals](http/), [kết quả từng case](cases/).',
        '- Hướng dẫn: [docs/m7.4-setup.md](/D:/careconnect-ai/docs/m7.4-setup.md).']
    if (folder/'qualitative_findings.md').exists():lines+=['','[Quan sát định tính trên development](qualitative_findings.md). Không dùng để sửa pipeline hoặc chọn lại từ test.']
    if (folder/'coverage.png').exists():lines+=['','## Coverage tại lần xuất biểu đồ gần nhất','','![Measurement and review coverage](coverage.png)','','[Số liệu nguồn của biểu đồ](coverage_counts.json). Đây là số lượng case, không phải điểm chất lượng; đối chiếu progress mới nhất ở đầu báo cáo.']
    (folder/'README.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    root=ROOT/'reports/rag_experiments_m7.4'
    if folder!=root:
        name=folder.name
        (root/'README.md').write_text(f'# M7.4 — RAG Experiments\n\nLượt đang thực hiện: [{name}]({name}/README.md).\n\nCác lượt trước được giữ nguyên trong thư mục riêng; không trộn outputs hoặc credential configurations giữa các lượt. Thay đổi cấu hình chỉ lưu hash, không lưu API key.\n\n[Hướng dẫn tiếp tục](../../docs/m7.4-setup.md). Trạng thái, mức độ hoàn tất và kết luận của lượt hiện tại nằm trong báo cáo được liên kết ở trên.\n',encoding='utf-8')
    print(json.dumps(progress))
if __name__=='__main__':main()
