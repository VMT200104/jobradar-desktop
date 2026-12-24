# Kế hoạch xây dựng Desktop App: JobRadar

Ứng dụng desktop (**PySide6 + MySQL 8.0**) dùng để **quét job IT tại TP.HCM theo bộ lọc, tổng hợp thống kê thị trường (Top kỹ năng hot theo Role), theo dõi trạng thái ứng tuyển và xuất báo cáo Excel chuẩn**.

---

## 0. Môi trường ảo (`.venv`) & Cấu hình MySQL — BẮT BUỘC

> [!IMPORTANT]
> Toàn bộ thư viện của dự án **phải được cài đặt và quản lý bên trong môi trường ảo `.venv`** tại thư mục gốc `JobRadar\.venv` (không cài lẫn vào Python global). Thông tin kết nối MySQL lưu trong file `.env` (không commit lên Git).

Các lệnh khởi tạo & sử dụng trên Windows PowerShell:

```powershell
# 1. Tạo môi trường ảo
python -m venv .venv

# 2. Kích hoạt môi trường ảo
.\.venv\Scripts\Activate.ps1

# 3. Cài đặt toàn bộ thư viện vào .venv
pip install --upgrade pip
pip install -r requirements.txt

# 4. Tạo file cấu hình MySQL từ file mẫu và điền mật khẩu local
Copy-Item .env.example .env

# 5. (Tùy chọn) Nếu dùng Playwright fallback khi nguồn chặn HTTP
playwright install chromium
```

Mẫu file `.env.example`:

```dotenv
MYSQL_HOST=127.0.0.1
MYSQL_PORT=3306
MYSQL_USER=root
MYSQL_PASSWORD=your_password_here
MYSQL_DATABASE=jobradar
```

- Đưa `.venv/`, `.env` và `output/` vào `.gitignore`.
- Mọi lệnh chạy (`main.py`, `scan.py`, `test_crawl_itviec.py`) đều dùng interpreter trong `.venv\Scripts\python.exe`.

---

## 1. Luồng chạy ứng dụng Desktop

```text
Mở app (kết nối MySQL) → Chọn Role & số trang → Quét ngầm ITviec TP.HCM (bỏ qua job trùng URL)
→ Lọc & xem Split-View (bảng trái / chi tiết phải) → Apply & tự tick Đã nộp
→ Thống kê Top kỹ năng hot (click kỹ năng lọc ngược về danh sách) → Xuất Excel chuẩn theo bộ lọc
```

```mermaid
flowchart TD
    Start([Mở app: .venv -> main.py]) --> InitDB[Kết nối MySQL 8.0 qua .env -> Tạo DB/bảng nếu chưa có]
    InitDB --> Home[Mở thẳng tab Danh sách Job - Split-View]
    Home --> CheckEmpty{MySQL đã có job chưa?}
    CheckEmpty -- Chưa --> EmptyState[Hiện hướng dẫn ngắn + nút Quét ngay nổi bật]
    CheckEmpty -- Rồi --> RenderList[Hiển thị bảng job + bộ lọc 5 tiêu chí + lọc thời gian]

    EmptyState --> ClickScan[Chọn 1 hoặc nhiều Role + Số trang -> Bấm Quét ngay]
    RenderList --> ClickScan

    ClickScan --> Worker[scan_worker.py chạy QThread nền - có Progress Bar & nút Hủy]
    Worker --> ListPage[Quét trang danh sách ITviec TP.HCM]
    ListPage --> CheckDup{URL đã có trong MySQL?}
    CheckDup -- Đã có --> TouchDB[Bỏ qua tải chi tiết -> chỉ cập nhật scanned_at & giữ nguyên Đã nộp/ghi chú]
    CheckDup -- Job mới --> FetchDetail[Tải trang chi tiết JD/Requirements/Skills]
    FetchDetail --> Normalize[normalizer.py: Lọc TP.HCM, cảnh báo Hanoi, rút Experience/Level]
    Normalize --> SaveDB[Lưu job mới vào MySQL + phát tín hiệu cập nhật bảng]
    TouchDB --> NextJob{Còn job / trang?}
    SaveDB --> NextJob
    NextJob -- Còn --> ListPage
    NextJob -- Xong / Bấm Hủy --> ScanDone[Ghi scan_logs + báo tổng số job mới]

    RenderList --> ClickRow[Click 1 dòng trong bảng trái]
    ClickRow --> DetailPanel[Panel phải hiện ngay Chi tiết Job: JD & Requirements highlight]
    DetailPanel --> ApplyBtn[Bấm Apply -> Mở link trên trình duyệt mặc định]
    DetailPanel --> TickApplied[Người dùng tự tick Đã nộp + đổi trạng thái + ghi chú -> Lưu applications & history]

    RenderList --> ExportBtn[Bấm Xuất Excel -> Xuất đúng danh sách đang lọc theo chuẩn rich-text]
    RenderList --> StatsTab[Chuyển sang tab Thống kê]
    StatsTab --> TopSkills[Xem KPI + Biểu đồ Top kỹ năng hot theo Role + lọc thời gian]
    TopSkills --> DrillDown[Click vào 1 cột kỹ năng trên biểu đồ -> Nhảy về Danh sách Job lọc sẵn kỹ năng đó]
```

### Quy ước hành vi chính
1. **Khởi động nhanh**: Mở app kết nối MySQL local (`localhost:3306`), vào thẳng tab **Danh sách Job** và load dữ liệu có sẵn (không tự quét gây chờ). Nếu MySQL service chưa chạy, hiện thông báo hướng dẫn bật service rõ ràng.
2. **Quét ngầm thông minh**: Chạy trên `QThread`, có thanh tiến trình và nút **Hủy**. Job trùng `URL` sẽ **bỏ qua tải lại chi tiết** để quét cực nhanh và giữ nguyên trạng thái đã nộp/ghi chú.
3. **Xem lướt Split-View**: Trái là bảng danh sách, phải là panel **Chi tiết Job** hiện ngay khi click dòng.
4. **Bộ lọc đầy đủ + giữ lịch sử**: Lọc theo **Role**, **Cấp bậc/Kinh nghiệm**, **Work Mode** (`Hybrid`/`At office`/`Remote`), **Kỹ năng/Từ khóa**, **Trạng thái đã nộp** và **Thời gian (`7 ngày` / `30 ngày` / `Tất cả`)** — giữ lịch sử job trong MySQL để thống kê thị trường không bị hụt.
5. **Apply chủ động**: Bấm **Apply** chỉ mở link trên trình duyệt mặc định; người dùng tự tick **Đã nộp** sau khi nộp xong.
6. **Thống kê tương tác (Drill-down)**: Click vào 1 cột kỹ năng trên biểu đồ Top kỹ năng (VD: `Playwright`) sẽ nhảy sang tab **Danh sách Job** lọc sẵn kỹ năng đó.
7. **Xuất Excel theo bộ lọc**: Bấm **Xuất Excel** xuất đúng danh sách đang lọc trên màn hình theo chuẩn rich-text.

---

## 2. Danh sách 14 Module

### Xử lý (`core/`)

| # | Module | File | Nhiệm vụ | Bản | Trạng thái |
| :-: | :--- | :--- | :--- | :-: | :--- |
| 1 | Database | `core/db.py` | Kết nối MySQL 8.0 qua `PyMySQL` + `.env` (SQL thuần), lưu job, role, ứng tuyển, lịch sử, cài đặt, log quét | 1 | Chưa làm |
| 2 | Role | `core/roles.py` | Mapping 8 Role IT (QA/QC, Backend, Frontend, Fullstack, Mobile, Data, DevOps, BA/PM) & slug nguồn | 1 | Chưa làm |
| 3 | Quét job | `core/scanner.py`, `core/sources/base.py`, `core/sources/itviec.py` | Kiến trúc plugin `BaseJobSource` + `SOURCE_REGISTRY`; điều phối quét đa nguồn (1 / 3 / tất cả trang TP.HCM), skip URL trùng | 1 | `itviec.py` đã kiểm chứng OK (20/20); `base.py` & `scanner.py` chưa làm |
| 4 | Làm sạch dữ liệu | `core/normalizer.py` | Chuẩn hóa địa chỉ TP.HCM (cảnh báo/lọc `[Hanoi]`), rút `Experience`/cấp bậc, chuẩn hóa lương & lọc trùng | 1 | Chưa làm |
| 5 | Ứng tuyển | `core/applications.py` | Lưu tick đã nộp, ngày nộp, trạng thái, ghi chú & lịch sử trạng thái | 1 | Chưa làm |
| 6 | Tính thống kê | `core/statistics.py` | Tổng hợp **Top kỹ năng/công cụ hot nhất theo Role**, đếm job đã quét & đã nộp theo thời gian/role | 1 | Chưa làm |
| 7 | Xuất Excel | `core/exporter.py` | Xuất `.xlsx` chuẩn: cột `Experience`, rich-text in đậm/tô màu kinh nghiệm & keyword, hyperlink Apply | 1 | Bản cơ bản xong; chuẩn bị nâng cấp rich-text |

### Giao diện (`ui/`)

| # | Module | File | Nhiệm vụ | Bản | Trạng thái |
| :-: | :--- | :--- | :--- | :-: | :--- |
| 8 | Cửa sổ chính | `ui/main_window.py` | Sidebar menu, chuyển màn hình (`Danh sách Job`, `Thống kê`, `Cài đặt`) | 1 | Chưa làm |
| 9 | Danh sách job | `ui/job_list.py` | Split-view: chọn Role & số trang, nút Quét/Hủy/Xuất Excel, bộ lọc 5 tiêu chí + thời gian, bảng job + tick đã nộp | 1 | Chưa làm |
| 10 | Chi tiết job | `ui/job_detail.py` | Panel phải hiển thị JD & Requirements (highlight keyword & kinh nghiệm), ghi chú ứng tuyển, link Apply | 1 | Chưa làm |
| 11 | Quét ngầm | `ui/scan_worker.py` | `QThread` quét ngầm nhiều trang không làm đơ UI, hỗ trợ hủy giữa chừng | 1 | Chưa làm |
| 12 | Màn hình thống kê | `ui/stats.py` | Thẻ KPI, biểu đồ **Top kỹ năng hot theo Role** (click lọc ngược về danh sách), nút Xuất Excel | 1 | Chưa làm |
| 13 | Cài đặt | `ui/settings.py` | Cấu hình Role mặc định, số trang quét mặc định, khu vực TP.HCM, giờ tự quét | 1 | Chưa làm |
| 14 | Theme | `ui/theme.qss` | Bảng màu, font, kiểu nút, badge kỹ năng hoàn chỉnh | 2 | Chưa làm |

### File chạy
- `main.py`: Mở ứng dụng desktop (Bản 1).
- `scan.py`: Tự quét hằng ngày không cần mở GUI qua Windows Task Scheduler (Bản 2).
- `test_crawl_itviec.py`: Script kiểm chứng crawl ITviec QA/QC TP.HCM & xuất `.xlsx` (đã chạy thành công).

---

## 3. Tech Stack

| Thành phần | Công nghệ | Lý do chọn |
| :--- | :--- | :--- |
| **Ngôn ngữ & Môi trường** | Python 3.12 + **`.venv`** | Cô lập toàn bộ thư viện trong dự án, tránh xung đột hệ thống |
| **Desktop UI** | **PySide6** (Qt for Python) | Hỗ trợ `QSS` (`theme.qss`), `QThread` (`scan_worker.py`), Split-View (`QSplitter`), giấy phép LGPL |
| **Database** | **MySQL Server 8.0** + **`PyMySQL`** + **`python-dotenv`** | Đã cài sẵn trên máy, SQL thuần không ORM, lưu trữ bền vững chuẩn `utf8mb4`, dễ truy vấn thống kê & mở rộng |
| **Quét job** | `requests` + `beautifulsoup4` + `lxml` (dự phòng `playwright`) | Đã kiểm chứng thực tế trên ITviec: HTTP thuần đạt 20/20 job kèm chi tiết JD, chưa bị chặn |
| **Xuất Excel chuẩn** | `openpyxl` (`CellRichText`, `TextBlock`, `InlineFont`) | Xuất `.xlsx` có hyperlink, AutoFilter, zebra striping và in đậm/tô màu từng cụm từ trong ô |
| **Biểu đồ thống kê** | `matplotlib` (`FigureCanvasQTAgg`) | Nhúng biểu đồ Top kỹ năng/công cụ hot vào `ui/stats.py`, hỗ trợ bắt sự kiện click (`pick_event`) |
| **Tự chạy hằng ngày** | Windows Task Scheduler gọi `.venv\Scripts\python.exe scan.py` | Ổn định trên Windows, không cần app luôn mở |

---

## 4. Cấu trúc thư mục dự án

```text
JobRadar/
├── .venv/                      # Môi trường ảo chứa toàn bộ thư viện (KHÔNG commit)
├── .env                        # Thông tin kết nối MySQL local (KHÔNG commit)
├── .env.example                # File mẫu cấu hình MySQL
├── .gitignore
├── requirements.txt
├── SPEC.md                     # Nguồn sự thật duy nhất (yêu cầu, nghiệm thu, quy tắc)
├── PLAN.md
├── main.py                     # Entry point mở app desktop (Bản 1)
├── scan.py                     # CLI tự quét hằng ngày (Bản 2)
├── test_crawl_itviec.py        # Script kiểm chứng crawl & xuất Excel ITviec
├── output/
│   └── itviec_qa_qc_hcm.xlsx   # File Excel xuất ra
├── core/
│   ├── __init__.py
│   ├── db.py                   # [1] Kết nối MySQL 8.0 (PyMySQL), tạo schema & CRUD
│   ├── roles.py                # [2] Mapping 8 Role IT & slug nguồn
│   ├── scanner.py              # [3] Điều phối quét job theo filter
│   ├── sources/
│   │   ├── __init__.py
│   │   ├── base.py             # [3] Interface BaseJobSource & SOURCE_REGISTRY (plugin đa nguồn)
│   │   └── itviec.py           # [3] Plugin ITviec (Bản 2 thêm topdev.py, vietnamworks.py, topcv.py...)
│   ├── normalizer.py           # [4] Lọc TP.HCM, rút kinh nghiệm/cấp bậc, lọc trùng
│   ├── applications.py         # [5] Quản lý trạng thái ứng tuyển & lịch sử
│   ├── statistics.py           # [6] Thống kê Top kỹ năng hot theo Role & tiến độ nộp
│   └── exporter.py             # [7] Xuất Excel chuẩn (rich-text + hyperlink)
├── ui/
│   ├── __init__.py
│   ├── main_window.py          # [8] Cửa sổ chính, sidebar menu
│   ├── job_list.py             # [9] Split-view: bộ lọc, chọn Role/trang, bảng job, tick đã nộp
│   ├── job_detail.py           # [10] Panel chi tiết job, JD/Requirements, Apply
│   ├── scan_worker.py          # [11] QThread quét ngầm không đơ UI
│   ├── stats.py                # [12] Dashboard thống kê Top kỹ năng (click drill-down) & xuất Excel
│   ├── settings.py             # [13] Cài đặt Role mặc định, khu vực, giờ quét
│   └── theme.qss               # [14] Stylesheet giao diện (Bản 2)
└── tests/                      # Unit tests cho core/
```

---

## 5. Chuẩn format file Excel (`core/exporter.py`)

Quy cách xuất `.xlsx` chuẩn để đọc nhanh & lọc trực tiếp trên Excel:

1. **Cột dữ liệu (13 cột)**:
   `STT`, **`Source`**, `Title`, `Company`, `Location`, `Work Mode`, **`Experience`** *(tóm tắt nhanh VD: `7+ years`, `3+ years`, `1+ year`, `Fresher`)*, `Salary`, `Skills`, `Posted`, `Job Description`, `Requirements`, `URL` *(hyperlink bấm mở trực tiếp)*.
2. **Rich-Text Highlighting** (áp dụng trong 2 cột `Job Description` và `Requirements` bằng `openpyxl.cell.rich_text.CellRichText`):
   - **Đỏ đậm (`#C00000`, Bold)**: Số năm/tháng kinh nghiệm (`3+ years`, `2-4 years`, `at least 1 year`, `several years`, `2 năm`...) và cấp bậc (`Fresher`, `Intern`, `Junior`, `Middle`, `Senior`, `Lead`, `Principal`, `Manager`).
   - **Xanh dương đậm (`#1F4E78`, Bold)**: Keyword kỹ năng — tự động gộp từ cột `Skills` của từng job **+** bộ từ khóa chuẩn IT/QA (Playwright, Selenium, Cypress, Appium, Postman, API, SQL, Jira, CI/CD, Agile/Scrum, Manual, Automation, English/IELTS/TOEIC, ISTQB...).
   - **Đen đậm (`#000000`, Bold)**: Các tiêu đề mục nhỏ (`RESPONSIBILITIES`, `REQUIREMENTS`, `Must-have`, `Nice to have`, `Preferred`, `What you'll do`...).
3. **Trình bày bảng**:
   - Header xanh đậm (`#1F4E78`), chữ trắng đậm, cố định dòng tiêu đề (`freeze_panes = "A2"`), bật `AutoFilter`.
   - Kẻ viền mảnh toàn bảng (`#D9D9D9`), tô màu xen kẽ dòng chẵn/lẻ (`#F7FAFC`).
   - Tự tính chiều cao dòng hợp lý (có giới hạn tối đa để không tràn màn hình).

---

## 6. Thiết kế Database MySQL 8.0 (`core/db.py` — InnoDB, `utf8mb4`)

Database `jobradar` (`CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci`) gồm **6 bảng cốt lõi**:

1. **`jobs`**:
   - `id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY`
   - `source VARCHAR(32)`, `sources_json JSON`, `dedup_key VARCHAR(255)` *(INDEX — chuẩn hóa từ `title + company` để gộp trùng chéo nguồn)*
   - `external_id VARCHAR(128)`, `url VARCHAR(512) UNIQUE NOT NULL`
   - `title VARCHAR(255)`, `company VARCHAR(255)`, `role VARCHAR(64)`
   - `location_raw TEXT`, `is_hcmc TINYINT(1) DEFAULT 1`, `district VARCHAR(100)`, `work_mode VARCHAR(64)`
   - `level VARCHAR(64)`, `experience_summary VARCHAR(64)`
   - `salary_min INT NULL`, `salary_max INT NULL`, `salary_raw VARCHAR(128)`, `posted_raw VARCHAR(64)`
   - `description MEDIUMTEXT`, `requirements MEDIUMTEXT`, `skills_json JSON`
   - `first_seen_at DATETIME DEFAULT CURRENT_TIMESTAMP`, `scanned_at DATETIME DEFAULT CURRENT_TIMESTAMP`
   - Index trên `(role, is_hcmc, work_mode, scanned_at)` và `(dedup_key)`.
2. **`job_source_links`**:
   - `id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY`
   - `job_id BIGINT UNSIGNED NOT NULL` (`FOREIGN KEY REFERENCES jobs(id) ON DELETE CASCADE`)
   - `source VARCHAR(32) NOT NULL`, `url VARCHAR(512) UNIQUE NOT NULL`
   - `first_seen_at DATETIME DEFAULT CURRENT_TIMESTAMP`, `last_seen_at DATETIME DEFAULT CURRENT_TIMESTAMP`
3. **`applications`**:
   - `id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY`
   - `job_id BIGINT UNSIGNED UNIQUE NOT NULL` (`FOREIGN KEY REFERENCES jobs(id) ON DELETE CASCADE`)
   - `is_applied TINYINT(1) DEFAULT 0`, `applied_at DATETIME NULL`
   - `status VARCHAR(32) DEFAULT 'saved'` (`saved`, `applied`, `interview`, `offer`, `rejected`)
   - `notes TEXT`, `follow_up_date DATE NULL`, `updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP`
4. **`application_history`**:
   - `id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY`
   - `application_id BIGINT UNSIGNED NOT NULL` (`FOREIGN KEY REFERENCES applications(id) ON DELETE CASCADE`)
   - `old_status VARCHAR(32)`, `new_status VARCHAR(32)`, `note TEXT`, `changed_at DATETIME DEFAULT CURRENT_TIMESTAMP`
5. **`settings`**:
   - `setting_key VARCHAR(64) PRIMARY KEY`, `setting_value TEXT`
6. **`scan_logs`**:
   - `id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY`
   - `started_at DATETIME`, `finished_at DATETIME NULL`, `sources_json JSON`, `roles_json JSON`, `pages_scanned INT`, `total_found INT`, `total_new INT`, `status VARCHAR(32)`, `error_message TEXT`

---

## 7. Lộ trình triển khai (theo Feature Slice trong `SPEC.md`)

### Phase 0 (Slice 0): Khởi tạo Git, `.venv`, `.env.example` & Excel Rich-Text chuẩn
- [x] Kiểm chứng crawl ITviec QA/QC TP.HCM bằng HTTP (`core/sources/itviec.py`) — đạt **20/20 job** kèm đầy đủ địa chỉ, work mode, kỹ năng, JD, Requirements.
- [x] Tạo bản đầu `core/exporter.py` và xuất thử `output/itviec_qa_qc_hcm.xlsx`.
- [ ] Khởi tạo `git init`, `.gitignore` (ignore `.venv/`, `.env`, `output/`, `__pycache__/`), `.env.example`, tạo `.venv` + `requirements.txt` (gồm `pymysql`, `python-dotenv`, `PySide6`, `openpyxl`, `matplotlib`, `requests`, `beautifulsoup4`, `lxml`, `playwright`).
- [ ] Nâng cấp `core/exporter.py` theo chuẩn **Rich-Text** (in đậm/tô màu kinh nghiệm & keyword, thêm cột `Experience`, viền bảng, zebra striping) và format lại `output/itviec_qa_qc_hcm.xlsx`.

---

### Giai đoạn A — Bản 1 (MVP: Quét, Lọc, Tổng hợp Thống kê & Xuất Excel)

#### Phase 1 (Slice 1 & Slice 2): Nền tảng MySQL & Xử lý Core
- [ ] **Slice 1**: `core/db.py` (kết nối MySQL 8.0 qua `PyMySQL` + `.env`, tự tạo DB & **6 bảng** gồm `job_source_links`, CRUD), `core/roles.py` (8 Role IT, ưu tiên `Title`), `core/normalizer.py` (lọc TP.HCM, cảnh báo `[Hanoi]`, rút `Experience`/Level, tạo `dedup_key` khử trùng chéo nguồn) + unit test.
- [ ] **Slice 2**: `core/sources/base.py` (`BaseJobSource` + `SOURCE_REGISTRY`), `core/scanner.py` + nâng cấp `core/sources/itviec.py` kế thừa `BaseJobSource` (phân trang `1`/`3`/`Tất cả`, skip URL trùng trong `job_source_links`, hỗ trợ `cancel_event`).

#### Phase 2 (Slice 3, 4, 5, 6): Giao diện Desktop PySide6 & Quét ngầm
- [ ] **Slice 3**: `main.py`, `ui/main_window.py`, `ui/job_list.py`, `ui/job_detail.py`, `ui/scan_worker.py` (Split-View, checkbox chọn nguồn từ `SOURCE_REGISTRY`, bộ lọc 6 tiêu chí + thời gian, quét ngầm `QThread`, Xuất Excel đúng bộ lọc).
- [ ] **Slice 4**: `core/applications.py` + tích hợp nút Apply, checkbox Đã nộp, đổi trạng thái, ghi chú & lịch sử trong UI.
- [ ] **Slice 5**: `core/statistics.py`, `ui/stats.py` (KPI + biểu đồ Top kỹ năng hot theo Role + click cột kỹ năng lọc ngược về Danh sách Job).
- [ ] **Slice 6**: `ui/settings.py` (lưu/đọc cài đặt Role mặc định, số trang quét mặc định, giờ tự quét).

---

### Giai đoạn B — Bản 2 (Tự động hóa, Thẩm mỹ & Mở rộng nguồn)

- [ ] **Slice 7**: `scan.py` (tự quét hằng ngày qua Windows Task Scheduler gọi `.venv\Scripts\python.exe scan.py`) + `ui/theme.qss`.
- [ ] **Slice 8+**: Mở rộng lần lượt từng website tìm job IT (**1 Website = 1 Feature Slice độc lập**): test điều kiện HTTP → viết 1 file `core/sources/<site>.py` kế thừa `BaseJobSource` → đăng ký vào `SOURCE_REGISTRY` → test khử trùng chéo nguồn. Thứ tự ưu tiên: **`TopDev` → `VietnamWorks` → `TopCV` → `Glints` / `CareerViet`**.

---

## 8. Rủi ro kỹ thuật & Cách phòng tránh

| Rủi ro | Giải pháp |
| :--- | :--- |
| **MySQL service chưa bật hoặc sai mật khẩu trong `.env`** | `core/db.py` bắt lỗi kết nối rõ ràng và hiển thị thông báo dễ hiểu trên UI; có file `.env.example` hướng dẫn. |
| **Lộ mật khẩu MySQL lên Git** | Đưa `.env` vào `.gitignore` ngay từ Slice 0, tuyệt đối không hardcode credential trong code. |
| **Nguồn ITviec đổi HTML hoặc chặn bot sau này** | Tách riêng `core/sources/itviec.py`; dùng HTTP nhẹ + delay lịch sự; sẵn fallback Playwright mở cửa sổ để người dùng tự xác minh nếu bị chặn. |
| **Lệch role hoặc lệch địa điểm từ filter web** | `roles.py` ưu tiên nhận diện theo `Title`; `normalizer.py` kiểm tra prefix `[Hanoi]` / văn phòng đa địa điểm. |
| **App bị treo khi quét nhiều trang** | Luôn chạy quét trong `scan_worker.py` (`QThread`), bỏ qua tải lại chi tiết job trùng URL, có nút Hủy giữa chừng. |
| **Xung đột thư viện Python trên máy** | Cô lập toàn bộ dependency trong `.venv` và khóa danh sách trong `requirements.txt`. |
