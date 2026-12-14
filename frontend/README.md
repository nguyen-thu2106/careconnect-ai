# CareConnect AI — Customer Website M6.1

React + TypeScript + Vite, sáu trang hash-route và ChatWidget gắn một lần. Dữ liệu công khai đọc từ `/api/v1/public/catalog`; không có bảng giá hardcode. Đổi trang giữ phiên và draft. Chat dùng API authenticated, polling2,5 giây, nguồn tham chiếu và xác nhận tiếp nhận phản hồi.

```powershell
npm.cmd ci
npm.cmd run dev
npm.cmd run build
npm.cmd run lint
npm.cmd run test:e2e
npm.cmd run test:e2e:customer-transport
```

Backend cần chạy tại8000, Vite tại5173 proxy `/api` và `/health`. Không Docker. Widget mặc định thu gọn; mở từ nút nổi/CTA. SessionStorage chỉ nằm trong tab, khóa Gemini không đưa ra trình duyệt. Khi storage bị chặn, chat chạy trong bộ nhớ.

E2E mặc định là `scripts/customer-site-e2e.cjs`, dùng Chrome Windows và backend thật, gửi greeting/human/feedback+human không cần Gemini. Suite transport dùng phản hồi giả lập để kiểm fault/UI. Không ghi token vào báo cáo. Ảnh và JSON ở `reports/customer_website_m6.1/`.

Nút nhân viên ghi nhận yêu cầu, không giả trạng thái hàng chờ/tiếp quản. Receipt khách chỉ chứa thông tin đã gửi; report nội bộ và ICS để nối dashboard M6.3. Endpoint HTTP đã đổi projection nên các browser scripts cũ chỉ là mốc đối chiếu theo source snapshot tương ứng, không phải suite của giao diện mới.

Xem [setup M6.1](../docs/m6.1-setup.md), [checklist](../docs/m6.1-checklist.md), [báo cáo và giới hạn](../reports/customer_website_m6.1/README.md) và [hướng dẫn dự án](../README.md).
