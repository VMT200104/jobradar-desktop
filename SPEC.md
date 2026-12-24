# SPEC.md — JobRadar (Desktop IT Job Scanner & Analytics — TP.HCM)

> **Vai trò của file này**: Nguồn sự thật duy nhất (Single Source of Truth) về yêu cầu, luồng dữ liệu, tiêu chí nghiệm thu, ranh giới **KHÔNG LÀM** và quy tắc phối hợp với AI + Git. Mọi phiên chat mới phải đọc `SPEC.md` trước khi đề xuất hay sửa code.

---

## 1. Mục tiêu sản phẩm

Xây dựng ứng dụng desktop (**Python 3.12 + PySide6 + MySQL 8.0 thuần**) giúp:
1. **Quét job IT tại TP.HCM** theo danh sách Role được chọn (nguồn Bản 1: **ITviec**, thiết kế mở `core/sources/` cho Bản 2).
2. **Lọc & xem lướt nhanh** theo bố cục Split-View (bảng trái / chi tiết phải) với bộ lọc nhiều tiêu chí.
3. **Tổng hợp thống kê thị trường**: biểu đồ **Top kỹ năng / công cụ hot nhất theo Role** (click cột kỹ năng lọc ngược về danh sách job).
4. **Theo dõi ứng tuyển**: mở link Apply trên trình duyệt, tự tick Đã nộp, cập nhật trạng thái, ghi chú & lưu lịch sử.
5. **Xuất báo cáo Excel chuẩn (`.xlsx`)**: xuất đúng danh sách đang lọc, có cột `Experience`, hyperlink bấm được và định dạng rich-text (in đậm/tô màu kinh nghiệm, kỹ năng, tiêu đề mục).

### Bộ 8 Role IT hỗ trợ ở Bản 1
| Role hiển thị | Slug ITviec | Ghi chú nhận diện |
| :--- | :--- | :--- |
| `QA/QC` | `qa-qc` | Ưu tiên khớp theo `Title` để tránh lẫn BA/PM gắn tag phụ `QA QC` |
| `Backend` | `backend` | Java, Python, Go, Node.js, .NET, PHP... |
| `Frontend` | `frontend` | React, Vue, Angular, TypeScript... |
| `Fullstack` | `fullstack` | Fullstack / Full-stack |
| `Mobile` | `mobile` | iOS, Android, Flutter, React Native |
| `Data` | `data` | Data Engineer, Data Analyst, BI, Data Scientist |
| `DevOps` | `devops` | DevOps, SRE, Cloud, Infrastructure |
| `BA/PM` | `business-analyst` | Business Analyst, Product Manager, Project Manager |

---

## 2. Những gì KHÔNG LÀM (Non-Goals & Ranh giới cứng)

Tuyệt đối **KHÔNG** thực hiện các mục sau trong phạm vi SPEC này:
- **Không làm Upload CV PDF** (`cv_parser.py`, `cv_import.py`).
- **Không làm tính năng chấm điểm job** (`scorer.py`, không dùng AI/LLM chấm điểm).
- **Không dùng ORM nặng** (không dùng SQLAlchemy, Tortoise, Django ORM...) — chỉ dùng **`PyMySQL` với SQL thuần**.
- **Không hardcode mật khẩu MySQL trong code** — thông tin kết nối bắt buộc đọc từ file **`.env`** (`python-dotenv`), và `.env` phải nằm trong `.gitignore`.
- **Không tự ý thêm thư viện** ngoài `requirements.txt` khi chưa hỏi và được người dùng đồng ý.
- **Không cài thư viện vào Python global** — toàn bộ thư viện phải nằm trong môi trường ảo **`.venv`** (`JobRadar\.venv`).
- **Không đăng nhập ITviec**, không tự động vượt CAPTCHA / Cloudflare / anti-bot (nếu bị chặn, chỉ mở Playwright hiển thị để người dùng tự xác minh).
- **Không tự ý refactor** các module đang chạy ổn nằm ngoài phạm vi Feature Slice đang làm.
- **Không dựng backend web server hay cloud database** — ứng dụng kết nối trực tiếp MySQL 8.0 local (`localhost:3306`).

---

## 3. Quy tắc làm việc với AI & Git (Working Rules)

1. **Đọc `SPEC.md` trước**: Khi mở chat mới, luôn đọc `SPEC.md` và `git status` / `git log -n 5` để nắm đúng trạng thái hiện tại.
2. **Mỗi lần chỉ 1 Feature Slice → xong là `git commit`**: Không gộp nhiều tính năng trong cùng một đợt sửa. Chỉ commit khi đạt đủ tiêu chí nghiệm thu của slice đó.
3. **Đưa kế hoạch trước khi sửa nhiều file**: Trước khi tạo/sửa từ 2 file trở lên, phải liệt kê ngắn gọn file nào sẽ sửa và sửa gì để người dùng duyệt.
4. **Quy tắc dừng sau 2–3 lần sửa lỗi thất bại**:
   - Nếu vá một lỗi quá **2–3 lần** vẫn không chạy đúng → **DỪNG NGAY**, không vá chồng lên nhau.
   - Quay về commit sạch gần nhất (`git checkout -- .` hoặc `git reset --hard HEAD`).
   - Mở phiên chat mới, dán rõ **lỗi + log + tên slice đang làm** để xử lý sạch từ đầu.
5. **Luôn giữ môi trường ảo `.venv`**: Mọi lệnh chạy và test đều thực thi qua `.venv\Scripts\python.exe`.

---

## 4. Luồng dữ liệu chính (Main Data Flow)

Hiểu luồng đi của dữ liệu từ nguồn tới giao diện & file xuất:

```text
[ITviec / TopDev / VietnamWorks / ...]
    │  (1) HTTP GET (delay lịch sự; fallback Playwright hiển thị nếu bị chặn)
    ▼
[core/sources/base.py -> itviec.py, ...]  ──▶  [core/scanner.py]
    (Plugin BaseJobSource + SOURCE_REGISTRY)    (phân trang, skip URL trùng trong job_source_links, hỗ trợ Hủy)
                                                      │
                                                      ▼
                                             [core/normalizer.py]
                                             (lọc TP.HCM, cảnh báo [Hanoi], rút Experience/Level,
                                              tạo dedup_key khử trùng chéo nguồn)
                                                      │
                                                      ▼
                                         [MySQL 8.0 local: jobradar]
                                         (PyMySQL + .env | 6 bảng: jobs, job_source_links,
                                          applications, application_history, settings, scan_logs)
                                        ┌─────────────┼──────────────┐
                                        ▼             ▼              ▼
                             [ui/job_list.py &   [core/statistics.py [core/exporter.py]
                              ui/job_detail.py]   -> ui/stats.py]    (Xuất .xlsx rich-text
                             (Split-View, lọc,   (Top skills chart    đúng bộ lọc hiện tại)
                              Apply, tick nộp)    + click drill-down)
```

### Hành vi UX chuẩn
- **Mở app (`main.py`)**: Kết nối MySQL local qua `.env`, mở thẳng tab **Danh sách Job** và load ngay dữ liệu có sẵn (không tự quét khi khởi động). Nếu MySQL service chưa bật, báo lỗi rõ ràng.
- **Quét ngầm (`ui/scan_worker.py`)**: Chọn nguồn qua checkbox (tự động đọc từ `SOURCE_REGISTRY`, Bản 1 mặc định `[x] ITviec`) + Role + số trang. Chạy trên `QThread`, có thanh tiến trình và nút **Hủy**. Gặp URL đã có trong `job_source_links` → **bỏ qua tải lại chi tiết**, chỉ cập nhật `last_seen_at` & `scanned_at`, giữ nguyên trạng thái đã nộp/ghi chú. Nếu job mới trùng `dedup_key` với job từ nguồn khác → gộp vào cùng dòng `jobs` (ưu tiên giữ JD/lương đầy đủ hơn) và lưu thêm link vào `job_source_links`.
- **Lọc dữ liệu**: 6 tiêu chí (**Nguồn `Source`**, **Role**, **Cấp bậc/Kinh nghiệm**, **Work Mode**, **Kỹ năng/Từ khóa**, **Trạng thái đã nộp**) + **Thời gian (`7 ngày` / `30 ngày` / `Tất cả`)**. Giữ lịch sử job cũ trong DB để thống kê không bị hụt.
- **Xem & Apply**: Split-View (bảng trái, panel chi tiết phải hiển thị đủ link của các nguồn có đăng job). Bấm **Apply** chỉ mở link trên trình duyệt mặc định; người dùng tự tick **Đã nộp** sau khi nộp xong.
- **Thống kê tương tác**: Biểu đồ **Top kỹ năng hot nhất theo Role** — click vào 1 cột kỹ năng sẽ nhảy về tab **Danh sách Job** lọc sẵn kỹ năng đó.
- **Xuất Excel**: Xuất **đúng danh sách đang lọc** trên màn hình.

---

## 5. Thiết kế Database MySQL 8.0 (`core/db.py` — `PyMySQL`, SQL thuần)

- Kết nối qua biến môi trường trong `.env`: `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_USER`, `MYSQL_PASSWORD`, `MYSQL_DATABASE` (mặc định `jobradar`).
- `core/db.py` tự động chạy `CREATE DATABASE IF NOT EXISTS jobradar CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci` và `CREATE TABLE IF NOT EXISTS` cho **6 bảng** (engine `InnoDB`):

1. **`jobs`**: `id` (`BIGINT UNSIGNED AUTO_INCREMENT PK`), `source` (nguồn chính), `sources_json` (`JSON`, VD: `["itviec", "topdev"]`), `dedup_key` (`VARCHAR(255) INDEX`, từ `normalized_title + normalized_company`), `external_id`, `url` (`VARCHAR(512) UNIQUE`), `title`, `company`, `role`, `location_raw`, `is_hcmc` (`TINYINT(1)`), `district`, `work_mode`, `level`, `experience_summary`, `salary_min`, `salary_max`, `salary_raw`, `posted_raw`, `description` (`MEDIUMTEXT`), `requirements` (`MEDIUMTEXT`), `skills_json` (`JSON`), `first_seen_at`, `scanned_at` + index `(role, is_hcmc, work_mode, scanned_at)`.
2. **`job_source_links`**: `id` (`BIGINT UNSIGNED AUTO_INCREMENT PK`), `job_id` (`BIGINT UNSIGNED FK -> jobs.id ON DELETE CASCADE`), `source` (`VARCHAR(32)`), `url` (`VARCHAR(512) UNIQUE`), `first_seen_at`, `last_seen_at` *(dùng để skip URL trùng cực nhanh và lưu đủ link Apply của mọi trang)*.
3. **`applications`**: `id` (`BIGINT UNSIGNED AUTO_INCREMENT PK`), `job_id` (`BIGINT UNSIGNED UNIQUE FK -> jobs.id ON DELETE CASCADE`), `is_applied` (`TINYINT(1)`), `applied_at`, `status` (`saved` | `applied` | `interview` | `offer` | `rejected`), `notes`, `follow_up_date`, `updated_at`.
4. **`application_history`**: `id` (`BIGINT UNSIGNED AUTO_INCREMENT PK`), `application_id` (`BIGINT UNSIGNED FK -> applications.id ON DELETE CASCADE`), `old_status`, `new_status`, `note`, `changed_at`.
5. **`settings`**: `setting_key` (`VARCHAR(64) PK`), `setting_value` (`TEXT`).
6. **`scan_logs`**: `id` (`BIGINT UNSIGNED AUTO_INCREMENT PK`), `started_at`, `finished_at`, `sources_json` (`JSON`), `roles_json` (`JSON`), `pages_scanned`, `total_found`, `total_new`, `status`, `error_message`.

---

## 6. Chuẩn xuất Excel (`core/exporter.py`)

- **13 cột**: `STT`, `Source`, `Title`, `Company`, `Location`, `Work Mode`, `Experience`, `Salary`, `Skills`, `Posted`, `Job Description`, `Requirements`, `URL` (hyperlink).
- **Rich-Text (`CellRichText`) trong 2 cột `Job Description` & `Requirements`**:
  - **Đỏ đậm (`#C00000`, Bold)**: Số năm/tháng kinh nghiệm (`3+ years`, `2-4 years`, `at least 1 year`, `several years`, `2 năm`...) + cấp bậc (`Intern`, `Fresher`, `Junior`, `Middle`, `Senior`, `Lead`, `Principal`, `Manager`).
  - **Xanh dương đậm (`#1F4E78`, Bold)**: Keyword kỹ năng (gộp cột `Skills` của từng job + bộ từ khóa IT/QA chuẩn).
  - **Đen đậm (`#000000`, Bold)**: Tiêu đề mục nhỏ (`RESPONSIBILITIES`, `REQUIREMENTS`, `Must-have`, `Nice to have`, `Preferred`, `What you'll do`...).
- **Trình bày**: Header xanh đậm chữ trắng, `freeze_panes = "A2"`, `AutoFilter`, kẻ viền mảnh (`#D9D9D9`), zebra striping (`#F7FAFC`), tự tính chiều cao dòng có giới hạn tối đa.

---

## 7. Danh sách Feature Slice & Tiêu chí nghiệm thu (1 Slice = 1 Commit)

### Slice 0 — Khởi tạo Git, `.venv`, `.env.example` & Excel Rich-Text chuẩn
- **Phạm vi**: `git init`, `.gitignore`, `.env.example`, `.venv`, `requirements.txt` (bao gồm `pymysql`, `python-dotenv`), nâng cấp `core/exporter.py` chuẩn rich-text + hàm format lại `output/itviec_qa_qc_hcm.xlsx`.
- **Tiêu chí nghiệm thu**:
  - [ ] `.venv\Scripts\python.exe` chạy được đầy đủ thư viện trong `requirements.txt`.
  - [ ] `git status` sạch, `.venv/`, `.env` và `output/` bị ignore đúng.
  - [ ] Mở `output/itviec_qa_qc_hcm.xlsx` thấy đủ 13 cột (có `Source` và `Experience`), chữ đỏ đậm cho kinh nghiệm/cấp bậc, xanh đậm cho kỹ năng, đen đậm cho tiêu đề mục, hyperlink bấm được.
- **Commit gợi ý**: `chore: init git, venv, mysql env template and rich-text excel exporter`

### Slice 1 — MySQL 8.0 Database, Roles & Normalizer
- **Phạm vi**: `core/db.py` (`PyMySQL` + `.env`), `core/roles.py` (8 Role IT), `core/normalizer.py` (lọc TP.HCM, cảnh báo `[Hanoi]`, rút `Experience`/Level, tạo `dedup_key` khử trùng chéo nguồn) + unit test (`tests/test_core_slice1.py`).
- **Tiêu chí nghiệm thu**:
  - [ ] Kết nối MySQL 8.0 local thành công qua `.env`, tự tạo database `jobradar` (`utf8mb4`) và đủ **6 bảng** (gồm `job_source_links`).
  - [ ] `roles.py` map đủ 8 Role IT và ưu tiên phân loại theo `Title`.
  - [ ] `normalizer.py` nhận diện đúng TP.HCM, gắn cờ cảnh báo job `[Hanoi]`, rút được `experience_summary` & `level`, tạo `dedup_key` chuẩn hóa.
  - [ ] Unit tests chạy pass 100% trong `.venv`.
- **Commit gợi ý**: `feat(core): add mysql db, 8 IT roles mapping and job normalizer`

### Slice 2 — Kiến trúc Plugin Đa nguồn, Scanner & Phân trang ITviec
- **Phạm vi**: `core/sources/base.py` (`BaseJobSource` + `SOURCE_REGISTRY`), `core/scanner.py` + cập nhật `core/sources/itviec.py` kế thừa `BaseJobSource` (phân trang `1`/`3`/`Tất cả`, skip URL trùng trong `job_source_links`, gộp trùng chéo nguồn theo `dedup_key`, hỗ trợ `cancel_event`).
- **Tiêu chí nghiệm thu**:
  - [ ] `SOURCE_REGISTRY` đăng ký `itviec`; thêm nguồn mới chỉ cần 1 file kế thừa `BaseJobSource`.
  - [ ] Quét 1 Role nhiều trang tự dừng ở trang cuối và lưu vào MySQL (`jobs`, `job_source_links`, `scan_logs`).
  - [ ] Quét lần 2 cùng Role chạy nhanh vì bỏ qua tải chi tiết các URL đã có trong `job_source_links`.
  - [ ] Kích hoạt `cancel_event` dừng sạch không lỗi DB.
- **Commit gợi ý**: `feat(scanner): add multi-source plugin base, scanner with dedup and cancel`

### Slice 3 — Desktop UI Split-View, Bộ lọc, Quét ngầm & Xuất Excel
- **Phạm vi**: `main.py`, `ui/main_window.py`, `ui/job_list.py`, `ui/job_detail.py`, `ui/scan_worker.py`.
- **Tiêu chí nghiệm thu**:
  - [ ] Chạy `.venv\Scripts\python.exe main.py` mở thẳng tab Danh sách Job, load ngay dữ liệu MySQL (hoặc báo lỗi rõ ràng nếu MySQL chưa bật).
  - [ ] Thanh quét hiện checkbox nguồn từ `SOURCE_REGISTRY`, bấm **Quét ngay** chạy ngầm trên `QThread` không đơ UI, có progress bar & nút **Hủy**.
  - [ ] Lọc hoạt động đúng cả 6 tiêu chí (`Source`, `Role`, `Experience/Level`, `Work Mode`, `Skills`, `Đã nộp`) + thời gian (`7 ngày` / `30 ngày` / `Tất cả`).
  - [ ] Click dòng bên trái hiện ngay Chi tiết job bên phải (JD, Requirements rõ ràng và đủ link các nguồn).
  - [ ] Bấm **Xuất Excel** xuất đúng danh sách đang lọc theo chuẩn rich-text.
- **Commit gợi ý**: `feat(ui): add split-view job list, detail panel, qthread scanner and export`

### Slice 4 — Theo dõi Ứng tuyển (Apply & Application History)
- **Phạm vi**: `core/applications.py` + tích hợp nút Apply, checkbox Đã nộp, chọn trạng thái, ghi chú vào `ui/job_list.py` & `ui/job_detail.py`.
- **Tiêu chí nghiệm thu**:
  - [ ] Bấm **Apply** mở đúng link job trên trình duyệt mặc định, KHÔNG tự tick Đã nộp.
  - [ ] Tick **Đã nộp** / đổi trạng thái / nhập ghi chú được lưu bền vững trong MySQL sau khi tắt & mở lại app, đồng thời ghi log vào `application_history`.
- **Commit gợi ý**: `feat(applications): add apply tracking, status history and notes`

### Slice 5 — Thống kê Top kỹ năng & Click Drill-down
- **Phạm vi**: `core/statistics.py`, `ui/stats.py` + kết nối chuyển tab về `ui/job_list.py`.
- **Tiêu chí nghiệm thu**:
  - [ ] Tab Thống kê hiển thị thẻ KPI và biểu đồ cột ngang Top kỹ năng hot nhất theo Role & khoảng thời gian.
  - [ ] Click vào 1 thanh kỹ năng trên biểu đồ tự động nhảy sang tab Danh sách Job và điền sẵn bộ lọc kỹ năng đó.
- **Commit gợi ý**: `feat(stats): add top skills analytics chart with click drill-down`

### Slice 6 — Màn hình Cài đặt (Hoàn thiện Bản 1)
- **Phạm vi**: `ui/settings.py` (lưu/đọc bảng `settings`: Role mặc định, số trang quét mặc định, giờ tự quét).
- **Tiêu chí nghiệm thu**:
  - [ ] Thay đổi cài đặt và lưu được giữ nguyên sau khi khởi động lại app và áp dụng làm mặc định trên thanh quét.
- **Commit gợi ý**: `feat(settings): add persistent app settings screen`

### Bản 2 (Sau khi hoàn tất Bản 1)
- **Slice 7 — Tự quét hằng ngày & Theme QSS**: `scan.py` (CLI chạy qua Windows Task Scheduler bằng `.venv\Scripts\python.exe`) + `ui/theme.qss`.
- **Slice 8+ — Mở rộng từng website tìm job IT (1 Website = 1 Feature Slice độc lập)**:
  - Quy trình bắt buộc cho mỗi trang mới: test kiểm chứng HTTP trước → viết 1 file `core/sources/<site>.py` kế thừa `BaseJobSource` → đăng ký vào `SOURCE_REGISTRY` → test khử trùng chéo nguồn với ITviec → `git commit`.
  - Thứ tự ưu tiên từ dễ → khó: **`TopDev`** → **`VietnamWorks`** → **`TopCV`** → **`Glints` / `CareerViet`** *(không vượt CAPTCHA/anti-bot trái phép)*.
