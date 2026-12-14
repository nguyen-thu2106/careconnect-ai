# M7 — thí nghiệm thu gọn theo quota

Người dùng đã duyệt phương án 60 QA (M7.4/M7.5), 40 hội thoại (M7.6), chạy tuần tự trên Free tier. Ảnh AI Studio của **AI Clinic Project / Gemini 3.5 Flash Lite** cho thấy 15 RPM, 250.000 TPM, 500 RPD. Mức 497/500 là peak trong 28 ngày, không phải số đã dùng hôm nay. Ban đầu chưa có usage ngày hiện tại nên live bị khóa. Sau đó đã đọc trực tiếp trang Usage trong Brave: tổng 4 request ở khoảng một ngày bao phủ ngày Pacific hiện tại; dùng 4 làm upper bound bảo thủ thay cho số 0 trên rate-limit chart. Xem `usage_observation.json`. Độ trễ monitoring 15 phút vẫn được tính bằng phần dự phòng.

## Phạm vi và dữ liệu

- Run mới: `reports/m7_quota_recovery/v1`, không sửa run cũ hay đổi trạng thái hoàn tất của các bộ đầy đủ.
- QA: 30 development / 15 validation / 15 test, chọn nguyên nhóm bằng seed cố định và coverage category; không chọn theo output/điểm mô hình.
- Feedback: 20 development / 10 validation / 10 test, 20 nhóm nguyên vẹn.
- Giữ model, nguồn, corpus, prompt/rubric, bốn phương pháp confidence và năm kiến trúc. Các nhãn test tổng hợp đã từng được dùng: không tuyên bố blind holdout mới.
- M7.5 tái sử dụng draft/context có binding đúng và cùng environment khi đủ điều kiện; các draft V5 mới lấy trực tiếp từ M7.4, không sinh lần nữa.
- Agent Additional Questions cần quan sát nhân viên thật. Chưa có quan sát thì N/A, không thay bằng proxy.

## Bộ điều phối

Ledger chung theo project/model tại ignored `.local/m7-quota/ledger.sqlite`; đổi API key không làm mới quota. Worker lock ngăn hai worker mới chạy song song. Những script legacy không dùng ledger này: không chạy chúng hoặc dùng cùng project cho chat/demo trong lúc benchmark.

- Tối đa 5 HTTP request trong cửa sổ 65 giây, cách nhau ít nhất 12 giây.
- Giữ chỗ input bằng số byte UTF-8 của body + 1.024, tối đa 100.000 trong cửa sổ. Đây là ước lượng bảo thủ, không phải token count chính thức. Usage thực được cập nhật nếu có.
- Trần nghiên cứu 300 HTTP/ngày, đồng thời giữ 100 request của quota 500. Ngân sách = min(300 trừ ledger đã tính, 500 trừ usage AI Studio đã xác nhận trừ request mới sau xác nhận trừ 100), chặn dưới ở 0.
- Mọi request đã dự trù/không rõ kết quả đều tính bảo thủ. Crash không hoàn lại ngân sách; gửi lại grant không xóa mức 300/ngày.
- Ngày quota theo `America/Los_Angeles`, xử lý DST; sang ngày mới cần xác nhận usage mới. Không dựa vào nửa đêm Việt Nam.
- Chưa biết usage, không đủ budget cho đơn vị kế tiếp, model đổi, 429 hoặc transport không rõ kết quả: nghỉ có checkpoint. Không tự bật billing, xoay key/project hay gọi probe liên tục.
- 429 theo ngày chặn đến ngày quota tiếp; lỗi ngắn hạn lưu cooldown. Worker không retry vô hạn; tiếp tục bằng lệnh drive sau khi điều kiện cho phép.

## Checkpoint và latency

HTTP response tape gắn với operation + ordinal + URL + body, có checksum envelope. Không chia cache giữa case/variant. Lần tiếp tục chỉ dùng response đã lưu của chính operation; dữ liệu khác hoặc tape bị đổi sẽ bị chặn. Header/API key không được ghi vào tape. Request bị timeout có thể đã được provider xử lý: ledger vẫn tính một lượt; nếu tiếp tục khi không có response, có thể cần gửi lại và tính thêm một lượt. Không tuyên bố exactly-once ở phía provider.

Pacing giữa các request có thể làm thuật toán hết deadline giả. Vì vậy child worker dùng active clock riêng, trừ thời gian chờ quota và cộng lại duration của HTTP đã replay; không thay clock của HTTP/socket. Deadline retrieval vẫn dùng active time. Report lưu wall time, quota waits và replay duration riêng. **Không coi p95 này là latency phục vụ realtime hoặc so trực tiếp với run cũ.**

## Chạy

Từ project root, không cần Docker:

```powershell
# Đã chuẩn bị run v1; xem trạng thái, không gọi Gemini
& .\backend\.venv\Scripts\python.exe scripts/m7_quota_recovery.py status

# Chỉ khi đã đọc mức used thực tế của ngày hiện tại trong AI Studio
$usedToday = [int](Read-Host 'So request Gemini 3.5 Flash Lite da dung hom nay (AI Studio)')
& .\backend\.venv\Scripts\python.exe scripts/m7_quota_recovery.py grant --used-today $usedToday --confirmed-ai-studio-current-day --no-other-project-callers

# Pilot trước: một QA × năm kiến trúc + grouped review + một cặp feedback
# Trần pilot 60 HTTP thực, vẫn nằm trong ngân sách ngày
& .\backend\.venv\Scripts\python.exe scripts/m7_quota_recovery.py pilot

# Drive chỉ đi tiếp sau pilot hợp lệ, đủ quota và khóa selection trước test
& .\backend\.venv\Scripts\python.exe scripts/m7_quota_recovery.py drive

# Hoặc giám sát job hiện tại: tự chờ cooldown cho 500/502/503/504 rồi tiếp tục
& .\backend\.venv\Scripts\python.exe scripts/m7_quota_supervise.py
```

Chỉ dùng cờ `--no-other-project-callers` khi đã ngừng các job Gemini khác của cùng project. Đừng đoán usage=0. Grant là dữ liệu xác nhận của người vận hành, không phải API tự truy vấn Google.

Drive xử lý development → validation của cả ba nghiên cứu; sau đó khóa chọn kiến trúc/ngưỡng và feedback validation trước test. Không có ngưỡng khả thi vẫn được ghi nhận trung thực. Review sai schema/witness được giữ nguyên trong history, tối đa ba lần tổng cộng và nhận bản đầu tiên hợp lệ; không chọn theo điểm cao. Đủ attempts không đồng nghĩa chất lượng tốt.

Mã thoát 2 là nghỉ an toàn, đọc `paused.json` và `status.json`. Hết ngày hoặc usage chưa rõ thì không để job tự suy đoán quota. Không cần duyệt lại kế hoạch; chỉ cần cung cấp usage đúng để tiếp tục.

Bộ giám sát CLI được bổ sung riêng sau khi pilot ghi nhận lỗi 503. Sidecar `supervision_policy.json` khóa hash của bộ giám sát trước khi dùng; không thay các source/protocol engine đã khóa. Tối đa ba HTTP 5xx lỗi trong một operation (lần đầu + tối đa hai khôi phục), tối đa 20 cooldown recoveries mỗi invocation. Chỉ 500/502/503/504 được tự chờ và tiếp tục; 429, thiếu usage, hết budget, lỗi schema/selection hoặc model đổi đều dừng. Đây là theo dõi job hiện tại, không tự chạy qua ngày quota mới hay thiết lập lịch nền định kỳ.

## Kiểm thử

```powershell
& .\backend\.venv\Scripts\python.exe -m unittest discover -s scripts -p test_m7_quota_recovery.py -v
# Controlled replay không gọi Gemini, không đo chất lượng Gemini
& .\backend\.venv\Scripts\python.exe scripts/m7_quota_recovery.py controlled
```

Các worker patch chỉ tồn tại trong child process, không sửa app đang chạy, corpus, policy production hoặc báo cáo cũ. Run protocol khóa source hashes; nếu đổi code/config/cohort sau freeze thì tạo run riêng, không vá protocol đã khóa.

## Diễn giải kết quả sau recovery

Các output cuối cùng được thu sau các lần nghỉ/tiếp tục có kiểm soát. Lỗi HTTP trước khi một operation hoàn tất luôn nằm trong ledger, không biến mất khi output cuối thành công. Task success của các case hoàn tất là eventual completion theo chính sách recovery này; không được trình bày như first-attempt availability của run cũ. Các HTTP error/uncertain, số lần gửi lại và wall time phải được báo riêng. Model/schema failures đã tạo case error không tự chạy lại để chọn điểm tốt hơn.

## Checkpoint sau đợt live đầu

Xem [báo cáo đợt chạy](../reports/m7_quota_recovery/v1/RUN_PROGRESS.md). Supervisor đã dừng vì cùng operation hậu kiểm QA223 nhận ba HTTP 503, chưa phải vì hết quota. Không tự khởi động lại supervisor chỉ vì cooldown hết: trạng thái quota `ready` không có nghĩa sự cố provider đã được xử lý. Đợt này không còn worker Gemini chạy nền. Cần xử lý checkpoint giới hạn retry theo một phiên sự cố riêng trước khi mở thêm HTTP; giữ nguyên lịch sử và chính sách cũ.

12 review trả mảng JSON trực tiếp đã được phục hồi offline bằng `scripts/normalize_m74_reviews.py`, công cụ có sẵn của dự án. Chính sách riêng `review_normalization_policy.json` khóa hash công cụ trước khi dùng; `review_normalization_batch_1.json` ghi các ca đã xử lý. Công cụ kiểm tra binding, ID, thang điểm, trích dẫn nguyên văn (chỉ cho phép chuẩn hóa Unicode/khoảng trắng), cùng action guards của runner; không tạo đánh giá mới hoặc chọn theo điểm cao. Raw JSON và bản review gốc được giữ trong `m74/review_format_originals`. Số HTTP thêm cho bước này bằng 0.

M7.5 đã harvest bản nháp development và đo các feature cục bộ trong lúc live tạm dừng. Chưa có self-estimate/nhãn judge đầy đủ nên không chọn ngưỡng, fit logistic hay mở test. Các tập validation/test vẫn đóng.
