# M7.2 — Bàn giao Evaluation Dataset v1

Hoàn tất phần chuẩn bị dữ liệu và kiểm tra tự động ngày **12/12/2026**.
Bộ dữ liệu và cách sử dụng nằm tại [evaluation/m7.2/v1](../../evaluation/m7.2/v1/README.md).

| Bộ | Số case/spec | Nhóm tình huống | Development / Validation / Test |
|---|---:|---:|---|
| QA/Retrieval | 300 | 173 | 150 / 75 / 75 |
| Feedback conversations | 120 | 60 | 60 / 30 / 30 |
| Knowledge Gap | 60 | 51 | 30 / 15 / 15 |
| Integration specifications | 20 | Không dùng làm mẫu thống kê | 20 / 0 / 0 |

Sau khi gộp chồng lặp, ba bộ dữ liệu có **248 nhóm**. Có **45 gap dẫn xuất từ QA**;
không cộng các trường hợp liên quan thành mẫu độc lập. Integration mới là 20 đặc tả
với 47 bước đã kiểm tra cấu trúc, **chưa chạy 20 kịch bản tích hợp**.

## Kết quả kiểm tra

- [validation.json](validation.json): PASS; 558 tham chiếu nguồn, 334 dữ kiện gold,
  340 customer spans; kiểm tra version/hash/hiệu lực/nhánh, state replay, quyết định,
  provenance và chia tập. Có 230 QA đủ điều kiện chấm retrieval và 70 QA không đưa vào
  mẫu số Recall vì chưa có bộ nguồn đủ trả lời.
- [validator_tests.txt](validator_tests.txt): **30/30 tests đạt**. Bao gồm 28 lỗi dữ liệu
  có chủ đích, một bản phát hành hợp lệ và một kiểm tra phát hiện tệp bị đổi hash.
  Đây là tests cho dữ liệu/validator, không phải 30 phép đo chất lượng model.
- [preservation.json](preservation.json): 453 tệp gốc giữ nguyên hash, bộ đánh giá cũ
  giữ nguyên, corpus live khớp snapshot; kiểm tra chỉ đọc, không ghi dữ liệu nghiệp vụ.
- [reproducibility.json](reproducibility.json): đối chiếu từng tệp tạo lại từ snapshot
  đã khóa; không cần chạy model để tái tạo nhãn.
- [release.json](release.json): hash từng tệp bàn giao, archive và giới hạn của bản v1.

Các lệnh kiểm tra được ghi trong dataset README. Không cần cài thêm pytest: tests dùng
`unittest` có sẵn trong Python và Pydantic của backend. Chỉ `--check-live` cần database
native đang chạy. Frontend và backend tiếp tục chạy riêng, không dùng Docker.

## Nguồn gốc và giới hạn

20 QA tái dùng ví dụ cũ nằm trong development với tham chiếu lineage. Bộ cũ, bao gồm
holdout từng chạy, không được đổi nhãn thành holdout mới. Các nhóm test mới vẫn dùng
chung corpus giả lập; kiểm tra key/chuỗi không chứng minh chưa từng gặp ý nghĩa tương tự.

Validator giữ lại **406 cặp QA khác split có độ giống chuỗi ≥0,90** và **77 lần trùng
chuỗi chuẩn hóa trong cùng split**, tính cả QA phụ của hội thoại mixed. Đây phần lớn
là các mẫu hỏi chung thay dịch vụ/chi nhánh hoặc biến thể không dấu. Các nhóm tình huống
được tách theo mục tiêu gán nhãn; không diễn giải các con số này thành bằng chứng độc
lập hay kết quả tổng quát hóa. Chi tiết từng cặp ở validation.json để rà soát thêm.

Nhãn được soạn và kiểm tra với nguồn bởi một tác giả; chưa có đánh giá viên độc lập
hoặc chuyên gia duyệt. Feedback là kịch bản giả lập, không phải dữ liệu khách thật.
Nguồn hết hạn/mâu thuẫn và lỗi truy xuất/provider là tình huống sandbox có khai báo;
không khẳng định môi trường đang phục vụ có các lỗi đó. Các nhãn chính sách và điểm
completeness không xác minh nội dung phản ánh của khách.

**Không gọi Gemini, không chạy so sánh model, không thay đổi live KB trong M7.2.**
Chuẩn bị và kiểm tra bộ dữ liệu đã hoàn tất; đánh giá chất lượng mô hình thuộc các
phần đánh giá tiếp theo, cần thiết kế runner và chốt cấu hình trước khi mở test.
