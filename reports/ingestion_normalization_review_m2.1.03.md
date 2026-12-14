# M2.1.03 — Bản hiển thị và bản tách từ

Mẫu lấy từ lần chạy thực tế trên bộ M1.3. Bản hiển thị dùng cho trích dẫn; bản tách từ dùng cho pipeline embedding, không hiển thị như câu trả lời.

242 nguồn, 337 block, 100 bản ghi giữ nguyên, 0 lỗi. Corpus đã ở NFC nên không có block cần đổi Unicode; unit tests riêng xác nhận tiếng Việt decomposed được chuyển NFC.

## CSV-BRANCHES

Nguồn: `structured_data/branches.csv`; locator: `{"record_number": 1, "physical_line_end": 2}`.

Bản hiển thị NFC:

```text
{"branch_id": "BR001", "name": "Trung Tâm", "address": "Lô mô phỏng A1, khu Trung Tâm, thành phố giả lập An Minh", "phone": ""}
```

Bản tách từ PyVi:

```text
{ " branch_id " : " BR001 " , " name " : " Trung_Tâm " , " address " : " Lô mô_phỏng A1 , khu Trung_Tâm , thành_phố giả lập An_Minh " , " phone " : " " }
```

Tất cả kiểm tra bảo toàn đạt: `True`.

## CSV-SERVICE_PRICES

Nguồn: `structured_data/service_prices.csv`; locator: `{"record_number": 1, "physical_line_end": 2}`.

Bản hiển thị NFC:

```text
{"price_id": "PRI001", "service_id": "SVC001", "branch_id": "BR001", "price": "180000", "currency": "VND", "effective_from": "2026-12-01", "effective_to": ""}
```

Bản tách từ PyVi:

```text
{ " price_id " : " PRI001 " , " service_id " : " SVC001 " , " branch_id " : " BR001 " , " price " : " 180000 " , " currency " : " VND " , " effective_from " : " 2026 - 12 - 01 " , " effective_to " : " " }
```

Tất cả kiểm tra bảo toàn đạt: `True`.

## DOC-POL-001

Nguồn: `knowledge_base/policies/pol001.md`; locator: `{"line_start": 19, "line_end": 42}`.

Bản hiển thị NFC:

```text
# Đặt lịch

> Dữ liệu hoàn toàn giả lập của CareConnect Clinic, chỉ dùng phát triển và đánh giá.

## Phạm vi

Yêu cầu đặt lịch cho toàn bộ dịch vụ và chi nhánh trong danh mục. Chính sách chỉ áp dụng trong bộ dữ liệu giả lập, từ ngày 01/12/2026.

## confirmation — Gửi yêu cầu qua chat có nghĩa là lịch đã được xác nhận chưa?

Chưa. Chat hoặc email chỉ ghi nhận yêu cầu. Lịch chỉ được xác nhận khi nhân viên gửi mã hẹn, chi nhánh, dịch vụ và thời gian cụ thể; không suy ra xác nhận từ phản hồi tự động.

## required_fields — Tôi cần cung cấp gì để nhờ đặt lịch?

Cung cấp tên gọi, dịch vụ, chi nhánh và thời gian mong muốn. Kênh liên hệ bổ sung là tự nguyện khi cần trao đổi ngoài phiên chat. Không yêu cầu ảnh giấy tờ hoặc bệnh án để ghi nhận yêu cầu hành chính.

## channels — CareConnect Clinic nhận yêu cầu đặt lịch bằng cách nào?

Dùng cửa sổ chat hoặc email chi nhánh trên tên miền careconnect.example. Đây là kênh mô phỏng, không gửi được yêu cầu khám thật; không có số điện thoại hay tài khoản mạng xã hội đặt lịch trong bộ dữ liệu.

## Truy vết xử lý

Khi chuyển nhân viên, giữ nội dung khách đã cung cấp, thông tin còn thiếu và lý do chuyển. Không ghi thông tin chưa được xác minh thành kết luận thực tế.
```

Bản tách từ PyVi:

```text
# Đặt lịch > Dữ_liệu hoàn_toàn giả lập của CareConnect Clinic , chỉ dùng phát_triển và đánh_giá . # # Phạm_vi Yêu_cầu đặt lịch cho toàn_bộ dịch_vụ và chi_nhánh trong danh_mục . Chính_sách chỉ áp_dụng trong bộ dữ_liệu giả lập , từ ngày 01 / 12 / 2026 . # # confirmation — Gửi yêu_cầu qua chat có_nghĩa_là lịch đã được xác_nhận chưa ? Chưa . Chat hoặc email chỉ ghi_nhận yêu_cầu . Lịch chỉ được xác_nhận khi nhân_viên gửi mã hẹn , chi_nhánh , dịch_vụ và thời_gian cụ_thể ; không suy ra xác_nhận từ phản_hồi tự_động . # # required_fields — Tôi cần cung_cấp gì để nhờ đặt lịch ? Cung_cấp tên gọi , dịch_vụ , chi_nhánh và thời_gian mong_muốn . Kênh liên_hệ bổ_sung là tự_nguyện khi cần trao_đổi ngoài phiên_chat . Không yêu_cầu ảnh giấy_tờ hoặc bệnh_án để ghi_nhận yêu_cầu hành_chính . # # channels — CareConnect Clinic nhận yêu_cầu đặt lịch bằng cách nào ? Dùng cửa_sổ chat hoặc email chi_nhánh trên tên_miền careconnect . example . Đây là kênh mô_phỏng , không gửi được yêu_cầu khám thật ; không có số điện_thoại hay tài_khoản mạng xã_hội đặt lịch trong bộ dữ_liệu . # # Truy vết xử_lý Khi chuyển nhân_viên , giữ nội_dung khách đã cung_cấp , thông_tin còn thiếu và lý_do chuyển . Không ghi thông_tin chưa được xác_minh thành kết_luận thực_tế .
```

Tất cả kiểm tra bảo toàn đạt: `True`.

## DOC-SVC001

Nguồn: `knowledge_base/services/svc001.md`; locator: `{"line_start": 41, "line_end": 65}`.

Bản hiển thị NFC:

```text
# Khám tổng quát ban đầu

> Dữ liệu hoàn toàn giả lập của CareConnect Clinic, chỉ dùng phát triển và đánh giá.

## Dịch vụ

Buổi tiếp nhận nhu cầu và trao đổi thông tin sức khỏe tổng quát theo lịch hẹn. Thời lượng dự kiến: 30 phút. Trao đổi trong buổi hẹn; thông tin phát sinh được nhân viên xác nhận.

## Bảng giá có hiệu lực

Giá theo VND, áp dụng từ 01/12/2026; không mặc định mọi dịch vụ đều có ở mọi chi nhánh.

| Mã giá | Chi nhánh | Giá |
| --- | --- | --- |
| PRI001 | Trung Tâm | 180.000 đồng |
| PRI002 | Ven Sông | 190.000 đồng |

## Đặt lịch và thông tin phát sinh

Yêu cầu gửi qua chat/email chưa phải lịch đã xác nhận. Mức giá áp dụng cho đúng dịch vụ trong danh mục; dịch vụ ngoài gói hoặc phát sinh phải được nhân viên báo và xác nhận riêng.

## Phạm vi hỗ trợ

Chatbot không đưa ra chỉ định, hướng dẫn chuẩn bị chuyên môn, chẩn đoán hoặc diễn giải kết quả cá nhân. Khi cần thông tin chuyên môn, nhờ nhân viên phù hợp xác nhận.
```

Bản tách từ PyVi:

```text
# Khám tổng_quát ban_đầu > Dữ_liệu hoàn_toàn giả lập của CareConnect Clinic , chỉ dùng phát_triển và đánh_giá . # # Dịch_vụ Buổi tiếp_nhận nhu_cầu và trao_đổi thông_tin sức_khỏe tổng_quát theo lịch hẹn . Thời_lượng dự_kiến : 30 phút . Trao_đổi trong buổi hẹn ; thông_tin phát_sinh được nhân_viên xác_nhận . # # Bảng giá có hiệu_lực Giá theo VND , áp_dụng từ 01 / 12 / 2026 ; không mặc_định mọi dịch_vụ đều có ở mọi chi_nhánh . | Mã giá | Chi_nhánh | Giá | | - - - | - - - | - - - | | PRI001 | Trung_Tâm | 180.000 đồng | | PRI002 | Ven Sông | 190.000 đồng | # # Đặt lịch và thông_tin phát_sinh Yêu_cầu gửi qua chat / email chưa phải lịch đã xác_nhận . Mức giá áp_dụng cho đúng dịch_vụ trong danh_mục ; dịch_vụ ngoài gói hoặc phát_sinh phải được nhân_viên báo và xác_nhận riêng . # # Phạm_vi hỗ_trợ Chatbot không đưa ra chỉ_định , hướng_dẫn chuẩn_bị chuyên_môn , chẩn_đoán hoặc diễn_giải kết_quả cá_nhân . Khi cần thông_tin chuyên_môn , nhờ nhân_viên phù_hợp xác_nhận .
```

Tất cả kiểm tra bảo toàn đạt: `True`.

Lưu ý: PyVi có thể tách dấu câu trong giờ/ngày/URL; nội dung hiển thị và record gốc vẫn giữ nguyên. Bản tách từ chưa phải chunk, chưa encode thành vector và không được tách từ lần nữa.
