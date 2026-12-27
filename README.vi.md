<div align="center">

# gemini-notebook-mcp

**Local MCP Server (stdio)**, **CLI**, và **Antigravity Plugin** cho **Gemini Notebook (NotebookLM) API** chính thức của Google (`notebook.googleapis.com`).

[![Version](https://img.shields.io/badge/version-v0.2.0-blue?style=flat-square)](https://github.com/tnnt290729-oss/gemini-notebook-mcp/releases)
[![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green?style=flat-square)](LICENSE)

[English](README.md) | **Tiếng Việt**

</div>

---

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

# (Tùy chọn) Cài thêm google-auth để refresh token trực tiếp bằng thư viện Python:
pip install -e ".[google-auth]"
```

### Kiểm tra kết nối ngay sau khi cài

```bash
python -m gemini_notebook_mcp --project YOUR_PROJECT_ID check
```

---

## 4. Tích hợp vào Antigravity, Cursor, Claude Code

Khuyên dùng lệnh `init` ở [Mục 1](#1-cài-đặt-nhanh-2-lệnh--khuyên-dùng) để tự động sinh cấu hình. Nếu muốn cấu hình thủ công:

- **Antigravity Plugin:** Copy `.agents/plugins/gemini-notebook/` vào `~/.gemini/config/plugins/gemini-notebook/` và thay `YOUR_PROJECT_ID` trong `mcp_config.json`.
- **Cursor:** Thêm mục `"gemini-notebook"` vào `~/.cursor/mcp.json`.
- **Claude Code:**
  ```bash
  claude mcp add gemini-notebook -e GEMINI_NOTEBOOK_PROJECT_ID="YOUR_PROJECT_ID" -- python -m gemini_notebook_mcp mcp
  ```

---

## 5. Danh sách 10 MCP Tools & ví dụ prompt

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

---

## 6. Hướng dẫn dùng CLI

```bash
python -m gemini_notebook_mcp --version
python -m gemini_notebook_mcp check
python -m gemini_notebook_mcp notebooks list
python -m gemini_notebook_mcp notebooks create "Nghiên cứu AI 2026"
python -m gemini_notebook_mcp sources add-url notebooks/<NOTEBOOK_ID> "https://ai.google.dev/gemini-api/docs" --wait
python -m gemini_notebook_mcp sources upload notebooks/<NOTEBOOK_ID> ./bao-cao.pdf --wait
python -m gemini_notebook_mcp sources sync-folder notebooks/<NOTEBOOK_ID> ./docs --wait
```

---

## 7. Định dạng file hỗ trợ

Theo đặc tả chính thức của Gemini Notebook API (tối đa **200 MiB** và **500.000 từ** mỗi file):

- **Tài liệu:** `.pdf`, `.docx`, `.pptx`, `.odt`, `.epub`, `.rtf`, `.hwp`
- **Văn bản / Dữ liệu:** `.md`, `.markdown`, `.txt`, `.csv`
- **Âm thanh:** `.mp3`, `.wav`, `.m4a`, `.ogg`, `.flac`, `.aac`
- **Video:** `.3gp`, `.3g2`
- **Hình ảnh:** `.png`, `.jpg`, `.jpeg`, `.webp`, `.gif`, `.bmp`, `.tif`, `.tiff`, `.avif`, `.heic`, `.heif`, `.jp2`, `.ico`

---

## 8. Xử lý lỗi thường gặp

| Lỗi gặp phải | Nguyên nhân & Cách khắc phục |
| :--- | :--- |
| `403 PERMISSION_DENIED` (`WORKSPACE_ACCOUNT_NOT_SUPPORTED`) | Public Preview chỉ hỗ trợ **tài khoản Google cá nhân** (`@gmail.com`). Chạy lại `init --force-login` bằng tài khoản cá nhân. |
| `404 NOT_FOUND` (`Account not found for user.`) | Hãy mở [notebook.google.com](https://notebook.google.com), đăng nhập 1 lần rồi chạy lại. |
| `401 UNAUTHENTICATED` hoặc `403` thiếu scope | Thiếu scope `notebook` hoặc chưa bật API. Chạy lại `python -m gemini_notebook_mcp init --project YOUR_PROJECT_ID --force-login` (hoặc xem [Mục 3](#3-cài-đặt-thủ-công-tùy-chọn)). |
| `429 RESOURCE_EXHAUSTED` | Vượt giới hạn gọi API (tối đa 20 lượt/phút). Client tự động chờ theo `RetryInfo` và thử lại tối đa 3 lần. |

---

## 9. Phạm vi API hiện tại & phát triển

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

Phát hành theo giấy phép [MIT](LICENSE).
