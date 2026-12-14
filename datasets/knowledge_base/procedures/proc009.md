---
{
  "document_id": "DOC-PROC-009",
  "version": 1,
  "title": "Tiếp nhận yêu cầu riêng tư",
  "category": "procedure",
  "source": "knowledge_base/procedures/proc009.md",
  "branch_id": null,
  "related_service_ids": [],
  "approval_status": "approved",
  "approval_kind": "synthetic_fixture",
  "is_synthetic": true,
  "effective_from": "2026-12-01",
  "effective_to": null,
  "last_verified_at": "2026-12-08",
  "references": [
    "DOC-POL-008",
    "DOC-POL-011"
  ]
}
---

# Tiếp nhận yêu cầu riêng tư

> Dữ liệu hoàn toàn giả lập của CareConnect Clinic, chỉ dùng phát triển và đánh giá.

## Điều kiện bắt đầu

Áp dụng khi khách đưa ra nhu cầu tương ứng trong phiên hội thoại giả lập. Không thay thế quy trình chuyên môn y tế.

## Các bước

1. Ghi nhận khách muốn xem, sửa hoặc đề nghị xóa thông tin nào trong phạm vi hội thoại.
2. Không yêu cầu ảnh giấy tờ, mật khẩu hoặc thông tin ngân hàng trong chat.
3. Chuyển nhân viên có quyền xác minh và xử lý; không gửi ghi chú nội bộ qua API công khai.
4. Chỉ thông báo thao tác hoàn tất sau khi có xác nhận thành công, không mô phỏng việc xóa thật.

## Kết quả cần ghi nhận

Lưu yêu cầu, nguồn thông tin khách cung cấp, trường còn thiếu và trạng thái đã được nhân viên xác nhận. Nếu chưa có xác nhận, không báo tác vụ đã hoàn tất.

## Chính sách liên quan

DOC-POL-008, DOC-POL-011
