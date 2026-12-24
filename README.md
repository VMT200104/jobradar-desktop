# JobRadar — Desktop IT Job Scanner & Analytics (TP.HCM)

Ứng dụng desktop Windows (**PySide6 + Microsoft Fluent 2 + MySQL 8.0**) giúp quét job IT tại TP.HCM theo bộ lọc, tổng hợp thống kê Top kỹ năng hot theo Role, theo dõi ứng tuyển và xuất báo cáo Excel chuẩn rich-text.

---

## Tải về cho Windows (Không cần cài Python)

> **Tải trực tiếp bản đóng gói mới nhất (Windows 64-bit):**
>
> **[⬇️ Tải JobRadar-win64.zip (Bản mới nhất)](https://github.com/VMT200104/jobradar-desktop/releases/latest/download/JobRadar-win64.zip)**
>
> *(Hoặc xem tất cả phiên bản tại [GitHub Releases](https://github.com/VMT200104/jobradar-desktop/releases/latest))*

### Hướng dẫn chạy sau khi tải về (Không cần cài MySQL)
1. Giải nén `JobRadar-win64.zip` vào một thư mục bất kỳ.
2. Double-click **`JobRadar.exe`** để khởi chạy ngay!
   - **Mặc định (Zero-setup)**: App tự động dùng database **SQLite cục bộ (`data/jobradar.db`)** — không cần cài đặt thêm bất cứ phần mềm nào.
   - *(Tùy chọn cho máy có MySQL 8.0)*: Copy `.env.example` → `.env` và điền thông tin MySQL để dùng MySQL 8.0.
3. Nếu Windows SmartScreen hiện cảnh báo lần đầu mở (*"Windows protected your PC"*), bấm **More info → Run anyway** (chỉ cần 1 lần đầu).

---

## Tính năng nổi bật
- **Quét ngầm không đơ app (`QThread`)**: Chọn nguồn, 8 Role IT (`QA/QC`, `Backend`, `Frontend`, `Fullstack`, `Mobile`, `Data`, `DevOps`, `BA/PM`), phân trang `1 / 3 / Tất cả trang`, tự bỏ qua URL đã có trong MySQL và hỗ trợ nút **Hủy**.
- **Giao diện Microsoft Fluent 2 Responsive**: Hỗ trợ đầy đủ **Sáng / Tối / Hệ thống / Tương phản cao** (chuyển 1-click bằng nút ở Sidebar hoặc phím tắt `Ctrl+T`), tự chuyển Sidebar trái ↔ Top Bar khi thu nhỏ cửa sổ.
- **Lọc & Xem lướt Split-View**: 6 tiêu chí lọc + khoảng thời gian (`7 ngày` / `30 ngày` / `Tất cả`), highlight màu cho kinh nghiệm & kỹ năng trong JD/Requirements.
- **Thống kê Top kỹ năng & Click Drill-down**: Click vào bất kỳ thanh kỹ năng nào trên biểu đồ để nhảy về danh sách job lọc sẵn kỹ năng đó.
- **Xuất Excel chuẩn rich-text 13 cột**: Có cột `Source`, `Experience`, hyperlink bấm mở trực tiếp và in đậm/tô màu kinh nghiệm, kỹ năng, tiêu đề mục.

---

## Chạy từ mã nguồn (Dành cho Developer)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe main.py
```

Đóng gói lại bản Windows `.exe`:
```powershell
.\build_exe.ps1
```
