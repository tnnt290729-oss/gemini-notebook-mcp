# gemini-notebook-mcp

**Local MCP Server (stdio)**, **CLI**, và **Antigravity Plugin** cho **Gemini Notebook (NotebookLM) API** chính thức của Google (`notebook.googleapis.com`).

> Giải quyết 2 bất tiện lớn nhất khi dùng Remote MCP Server mặc định của Google:
> 1. **Tự động refresh OAuth 2.0 token** — không phải chạy `print-access-token` rồi dán lại vào file cấu hình mỗi 1 giờ.
> 2. **Upload file local lên tới 200 MiB & đồng bộ cả thư mục** — vượt giới hạn 4 MiB base64 của remote MCP tool bằng REST multipart & resumable upload.

---

## Mục lục

1. [Cài đặt nhanh (2 lệnh — khuyên dùng)](#1-cài-đặt-nhanh-2-lệnh--khuyên-dùng)
2. [Yêu cầu trước khi cài đặt](#2-yêu-cầu-trước-khi-cài-đặt)
3. [Cài đặt thủ công (tùy chọn)](#3-cài-đặt-thủ-công-tùy-chọn)
4. [Tích hợp vào Antigravity, Cursor, Claude Code](#4-tích-hợp-vào-antigravity-cursor-claude-code)
5. [Danh sách 10 MCP Tools & ví dụ prompt](#5-danh-sách-10-mcp-tools--ví-dụ-prompt)
6. [Hướng dẫn dùng CLI](#6-hướng-dẫn-dùng-cli)
7. [Định dạng file hỗ trợ](#7-định-dạng-file-hỗ-trợ)
8. [Xử lý lỗi thường gặp](#8-xử-lý-lỗi-thường-gặp)
9. [Phạm vi API hiện tại & phát triển](#9-phạm-vi-api-hiện-tại--phát-triển)

---

## 1. Cài đặt nhanh (2 lệnh — khuyên dùng)

Chạy giống hệt nhau trên **Windows PowerShell, macOS và Linux** (không cần `git clone`, không cần sửa `PATH`, không cần copy/sửa tay file JSON):

```bash
pip install "git+https://github.com/tnnt290729-oss/gemini-notebook-mcp.git"
python -m gemini_notebook_mcp init --project YOUR_PROJECT_ID
```

Lệnh `init` tự động làm trọn gói 4 việc:
1. Bật `notebook.googleapis.com` trên Google Cloud Project của bạn.
2. Kiểm tra OAuth ADC; nếu chưa đăng nhập hoặc thiếu scope `notebook`, tự mở trình duyệt chạy `gcloud auth application-default login`.
3. Tự cài **Antigravity Plugin** (`plugin.json`, `SKILL.md` và `mcp_config.json`) vào `~/.gemini/config/plugins/gemini-notebook/` dùng sẵn đường dẫn Python tuyệt đối (tránh 100% lỗi `command not found` / `NOT IN PATH` trên Windows và virtualenv).
4. Tự kiểm tra kết nối trực tiếp tới NotebookLM API và in kết quả `"status": "ok"`.

**Tùy chọn mở rộng cho lệnh `init`:**
```bash
# Cài cho Cursor (tự gộp vào ~/.cursor/mcp.json)
python -m gemini_notebook_mcp init --project YOUR_PROJECT_ID --client cursor

# Cài cho Claude Code (tự gọi `claude mcp add`)
python -m gemini_notebook_mcp init --project YOUR_PROJECT_ID --client claude

# Chỉ cài trong thư mục project hiện tại thay vì toàn cục
python -m gemini_notebook_mcp init --project YOUR_PROJECT_ID --scope project

# Đã thiết lập gcloud sẵn, chỉ muốn tạo lại file cấu hình
python -m gemini_notebook_mcp init --project YOUR_PROJECT_ID --skip-gcloud
```

---

## 2. Yêu cầu trước khi cài đặt

- **Tài khoản Google cá nhân** (Free, Google AI Plus, Pro hoặc Ultra).
  - *Lưu ý:* Trong giai đoạn Public Preview, Gemini Notebook API **chưa hỗ trợ tài khoản Google Workspace**.
- Đã đăng nhập [notebook.google.com](https://notebook.google.com) **ít nhất 1 lần** bằng tài khoản Google đó.
- **Python 3.10+** (không yêu cầu cài thêm thư viện ngoài bắt buộc).
- **Google Cloud CLI (`gcloud`)** đã cài trên máy và một **Google Cloud Project** (tạo miễn phí trên Google Cloud Console; Public Preview hiện miễn phí sử dụng theo quota tài khoản).

---

## 3. Cài đặt thủ công (tùy chọn)

Nếu bạn không dùng lệnh `init` ở Mục 1 hoặc muốn clone repo về để phát triển:

### Bước A — Bật API & cấp quyền OAuth (chạy được trên cả PowerShell và Bash)

```bash
# Bước 1: Bật Gemini Notebook API trên Google Cloud Project
gcloud services enable notebook.googleapis.com --project=YOUR_PROJECT_ID

# Bước 2: Cấp quyền OAuth Application Default Credentials (ADC) có kèm scope `notebook`
gcloud auth application-default login --scopes="https://www.googleapis.com/auth/cloud-platform,https://www.googleapis.com/auth/notebook"
```

> **Quan trọng:** Bạn bắt buộc phải có `--scopes="...,https://www.googleapis.com/auth/notebook"`. Lệnh `gcloud auth login` thông thường không có scope này.

### Bước B — Clone & cài editable

```bash
git clone https://github.com/tnnt290729-oss/gemini-notebook-mcp.git
cd gemini-notebook-mcp
pip install -e .

# (Tùy chọn) Cài thêm google-auth để refresh token trực tiếp bằng thư viện Python
# mà không cần gọi subprocess `gcloud`:
pip install -e ".[google-auth]"
```

### Kiểm tra kết nối ngay sau khi cài

```bash
python -m gemini_notebook_mcp --project YOUR_PROJECT_ID check
```

Nếu thành công, kết quả sẽ tương tự:
```json
{
  "status": "ok",
  "project_id": "YOUR_PROJECT_ID",
  "sample_notebooks_count": 3
}
```

---

## 4. Tích hợp vào Antigravity, Cursor, Claude Code

### A. Dùng với Antigravity

#### Cách A1 — Cài như một Antigravity Plugin (gồm cả MCP Server + Skill hướng dẫn cho AI)
1. Copy thư mục `.agents/plugins/gemini-notebook/` từ repo này vào một trong 2 vị trí:
   - **Dùng cho 1 project:** `<thư-mục-project>/.agents/plugins/gemini-notebook/`
   - **Dùng toàn cục cho mọi project:** `~/.gemini/config/plugins/gemini-notebook/`
2. Mở file `mcp_config.json` bên trong thư mục plugin đó và thay `YOUR_PROJECT_ID` bằng Google Cloud Project ID của bạn:
   ```json
   {
     "mcpServers": {
       "gemini-notebook": {
         "command": "gemini-notebook-mcp",
         "args": [],
         "env": {
           "GEMINI_NOTEBOOK_PROJECT_ID": "YOUR_PROJECT_ID"
         }
       }
     }
   }
   ```

#### Cách A2 — Cấu hình thẳng MCP Server toàn cục
Mở `~/.gemini/config/mcp_config.json` (hoặc vào **Plugins → Installed → MCP Servers → Copy Config File Path** trên Antigravity App) và thêm mục `"gemini-notebook"` như JSON ở trên.

> **Mẹo khi dùng virtualenv (`venv` / `conda`):** Nếu `gemini-notebook-mcp` không nằm trong `PATH` hệ thống, hãy điền đường dẫn tuyệt đối tới file thực thi trong `"command"` (ví dụ `/Users/tenban/.venv/bin/gemini-notebook-mcp` trên macOS/Linux hoặc `C:\\path\\to\\venv\\Scripts\\gemini-notebook-mcp.exe` trên Windows).

---

### B. Dùng với Cursor

Thêm vào `.cursor/mcp.json` (trong project) hoặc `~/.cursor/mcp.json` (toàn cục):

```json
{
  "mcpServers": {
    "gemini-notebook": {
      "command": "gemini-notebook-mcp",
      "args": [],
      "env": {
        "GEMINI_NOTEBOOK_PROJECT_ID": "YOUR_PROJECT_ID"
      }
    }
  }
}
```

### C. Dùng với Claude Code

```bash
claude mcp add gemini-notebook \
  -e GEMINI_NOTEBOOK_PROJECT_ID="YOUR_PROJECT_ID" \
  -- gemini-notebook-mcp
```

---

## 5. Danh sách 10 MCP Tools & ví dụ prompt

Khi đã cấu hình xong, AI agent của bạn có thể tự động gọi 10 tool sau:

| Tool | Mô tả | Tham số chính |
| :--- | :--- | :--- |
| `list_notebooks` | Liệt kê các notebook bạn sở hữu hoặc được chia sẻ | `page_size`, `page_token`, `filter` |
| `get_notebook` | Lấy thông tin chi tiết 1 notebook | `notebook` |
| `create_notebook` | Tạo notebook mới | `display_name` |
| `update_notebook` | Đổi tên notebook | `notebook`, `display_name` |
| `list_sources` | Liệt kê tất cả nguồn trong 1 notebook | `notebook`, `page_size`, `page_token` |
| `get_source` | Kiểm tra trạng thái xử lý (`PROCESSING`, `ACTIVE`, `FAILED`) | `source_name` |
| `add_web_source` | Thêm URL web công khai hoặc video YouTube | `notebook`, `url`, `display_name`, `wait` |
| `add_text_source` | Thêm trực tiếp ghi chú Markdown / plain text (≤ 1 MB) | `notebook`, `content`, `display_name`, `mime_type`, `wait` |
| `upload_file_source` | Upload 1 file local lên tới 200 MiB | `notebook`, `file_path`, `display_name`, `mime_type`, `wait` |
| `sync_folder_to_notebook` | Quét và upload hàng loạt file hợp lệ trong thư mục | `notebook`, `folder_path`, `recursive`, `wait` |

### Ví dụ câu lệnh tự nhiên khi chat với AI
- *"Liệt kê các notebook hiện có trong NotebookLM của tôi."*
- *"Tạo một notebook mới tên `Tài liệu Dự án Q4`, rồi upload toàn bộ file trong thư mục `./docs` vào đó và chờ xử lý xong."*
- *"Tóm tắt kiến trúc repo này thành Markdown rồi đẩy thẳng thành một source vào notebook `notebooks/<ID>`."*
- *"Thêm link YouTube `https://www.youtube.com/watch?v=...` và trang docs `https://...` vào notebook nghiên cứu của tôi."*

---

## 6. Hướng dẫn dùng CLI

Mọi lệnh đều xuất JSON chuẩn (dễ kết hợp với `jq`) và hỗ trợ `--project <PROJECT_ID>` nếu không đặt biến môi trường `GEMINI_NOTEBOOK_PROJECT_ID`.

```bash
# Kiểm tra phiên bản & kết nối
gemini-notebook --version
gemini-notebook check

# Quản lý notebook
gemini-notebook notebooks list
gemini-notebook notebooks list --filter "notebook.is_owner = true"
gemini-notebook notebooks create "Nghiên cứu AI 2026"
gemini-notebook notebooks get notebooks/<NOTEBOOK_ID>
gemini-notebook notebooks rename notebooks/<NOTEBOOK_ID> "Tên mới"

# Quản lý nguồn (sources)
gemini-notebook sources list notebooks/<NOTEBOOK_ID>
gemini-notebook sources get notebooks/<NOTEBOOK_ID>/sources/<SOURCE_ID>

# Thêm trang web hoặc video YouTube (--wait để chờ tới ACTIVE/FAILED)
gemini-notebook sources add-url notebooks/<NOTEBOOK_ID> "https://ai.google.dev/gemini-api/docs" --wait
gemini-notebook sources add-url notebooks/<NOTEBOOK_ID> "https://www.youtube.com/watch?v=VIDEO_ID" --wait

# Thêm nội dung Markdown trực tiếp hoặc từ stdin
gemini-notebook sources add-text notebooks/<NOTEBOOK_ID> --name "Ghi chú họp" --text "# Kết luận\n- Mục 1"
cat notes.md | gemini-notebook sources add-text notebooks/<NOTEBOOK_ID> --name "Notes" --wait

# Upload 1 file local (tự chọn multipart nếu <= 10 MiB, resumable nếu > 10 MiB, tối đa 200 MiB)
gemini-notebook sources upload notebooks/<NOTEBOOK_ID> ./bao-cao.pdf --wait

# Đồng bộ toàn bộ tài liệu hợp lệ trong một thư mục (tự bỏ qua file ẩn như .git và định dạng không hỗ trợ)
gemini-notebook sources sync-folder notebooks/<NOTEBOOK_ID> ./docs --wait

# Chạy MCP stdio server thủ công
gemini-notebook mcp
```

### Biến môi trường hỗ trợ

| Biến môi trường | Ý nghĩa |
| :--- | :--- |
| `GEMINI_NOTEBOOK_PROJECT_ID` | Google Cloud Project ID gửi qua header `x-goog-user-project` (ưu tiên cao nhất; fallback sang `GOOGLE_CLOUD_PROJECT`, `CLOUDSDK_CORE_PROJECT`, `gcloud config`). |
| `GEMINI_NOTEBOOK_ACCESS_TOKEN` | (Tùy chọn) Ghi đè token tĩnh dùng cho debug/CI; nếu bỏ trống, tool tự động refresh qua ADC/`gcloud`. |

---

## 7. Định dạng file hỗ trợ

Theo đặc tả chính thức của Gemini Notebook API (tối đa **200 MiB** và **500.000 từ** mỗi file):

- **Tài liệu:** `.pdf`, `.docx`, `.pptx`, `.odt`, `.epub`, `.rtf`, `.hwp`
- **Văn bản / Dữ liệu:** `.md`, `.markdown`, `.txt`, `.csv`
- **Âm thanh:** `.mp3`, `.wav`, `.m4a`, `.ogg`, `.flac`, `.aac` (các định dạng `audio/*`)
- **Video:** `.3gp`, `.3g2`
- **Hình ảnh:** `.png`, `.jpg`, `.jpeg`, `.webp`, `.gif`, `.bmp`, `.tif`, `.tiff`, `.avif`, `.heic`, `.heif`, `.jp2`, `.ico`

---

## 8. Xử lý lỗi thường gặp

| Lỗi gặp phải | Nguyên nhân & Cách khắc phục |
| :--- | :--- |
| `403 PERMISSION_DENIED` (`WORKSPACE_ACCOUNT_NOT_SUPPORTED`) | Bạn đang đăng nhập bằng tài khoản Google Workspace. Public Preview chỉ hỗ trợ **tài khoản Google cá nhân** (`@gmail.com`). Chạy lại `gcloud auth application-default login` bằng tài khoản cá nhân. |
| `404 NOT_FOUND` (`Account not found for user.`) | Tài khoản Google chưa từng mở Gemini Notebook lần nào. Hãy mở [notebook.google.com](https://notebook.google.com), đăng nhập 1 lần rồi chạy lại. |
| `401 UNAUTHENTICATED` hoặc `403` thiếu scope | Thiếu scope `notebook` hoặc chưa bật API. Chạy lại 2 lệnh ở [Mục 2](#2-thiết-lập-google-cloud--oauth-chỉ-làm-1-lần). |
| `Missing Google Cloud project ID` | Chưa đặt `GEMINI_NOTEBOOK_PROJECT_ID` (hoặc `gcloud config set project`). Thêm vào `env` trong `mcp_config.json` hoặc truyền `--project`. |
| `429 RESOURCE_EXHAUSTED` | Vượt giới hạn gọi API (tối đa 20 lượt tạo/upload source mỗi phút/user). Client đã tích hợp **tự động chờ theo `RetryInfo` và thử lại** (tối đa 3 lần). |
| `Unsupported file extension` | Định dạng file (ví dụ `.zip`, `.py`) chưa được API hỗ trợ trực tiếp. Với mã nguồn, hãy xuất/gộp sang `.md` hoặc `.txt` trước khi upload. |

---

## 9. Phạm vi API hiện tại & phát triển

- **Chính thức hỗ trợ hiện tại:** Tạo/sửa/liệt kê notebook, thêm/upload/kiểm tra/liệt kê nguồn.
- **Chưa có trong Public Preview API:** Chat/hỏi đáp trực tiếp vào notebook, xóa notebook/source, tạo Audio/Video Overview/Slide qua API. Sau khi tool tự động nạp tài liệu xong, mở [notebook.google.com](https://notebook.google.com) để hỏi đáp và tạo nội dung Studio.

### Chạy unit test

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

### Giấy phép

Phát hành theo giấy phép [MIT](LICENSE).
