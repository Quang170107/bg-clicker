# BG Clicker

[![Latest Release](https://img.shields.io/github/v/release/Quang170107/bg-clicker)](https://github.com/Quang170107/bg-clicker/releases/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Platform: Windows 10/11](https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011-0078D6.svg)](#y%C3%AAu-c%E1%BA%A7u)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](#c%C3%A1ch-2--ch%E1%BA%A1y-t%E1%BB%AB-m%C3%A3-ngu%E1%BB%93n-python)

Ứng dụng desktop gọn nhẹ trên **Windows** viết bằng Python thuần (**không dùng thư viện ngoài** — chỉ dùng `tkinter`, `ctypes`, `threading`) để tự động hóa thao tác click chuột nền (*background UI automation*) vào một cửa sổ chỉ định bằng Win32 API mà không chiếm con trỏ chuột vật lý.

## Tính năng chính

- **Chế độ 1 bước (Di chuột → Bấm `F8` chạy ngay):**
  - Chỉ cần đặt con trỏ chuột tại vị trí cần click trên cửa sổ mục tiêu và nhấn **`F8`** — app tự ghi nhớ `HWND` + tọa độ `(x, y)` và bắt đầu click nền ngay lập tức, bạn có thể **di chuột sang app khác làm việc tự do**.
  - Vẫn hỗ trợ ghim cố định trước bằng **`F7`** hoặc nút **`Ghim (3s)`** đếm ngược (hoặc tắt checkbox tự ghi nhớ khi bấm `F8`).
- **Click nền qua Win32 API (`user32.dll`, an toàn 64-bit):**
  - Bật **Per-Monitor V2 DPI awareness** để khớp tọa độ pixel vật lý trên màn hình có scale (125%, 150%, ...).
  - Xác định đúng `HWND` (kèm toàn bộ chuỗi ancestor từ child sâu nhất đến root) bằng `GetCursorPos` → `WindowFromPoint` → `ChildWindowFromPointEx` → `ScreenToClient`.
  - Hỗ trợ duyệt qua **từng tầng cửa sổ (`[Tầng 1/N ⇄]` / `[Child ⇄]` / `[Root ⇄]`)** ngay trên giao diện — hữu ích với app Electron, trình duyệt và giả lập.
  - Chọn nút chuột **Trái / Phải / Đúp (Double-click)** và tùy chỉnh **Giữ nút (`Hold ms`, 5–500 ms)**.
  - Gửi lệnh click nền bằng `PostMessageW` và luôn đảm bảo gửi `WM_*BUTTONUP` khi dừng giữa chừng để tránh kẹt nút chuột ảo.
  - Tùy chọn gửi kèm **`WM_MOUSEMOVE` + `WM_SETCURSOR`** (bật sẵn) để giữ trạng thái hover khi di chuột thật ra ngoài cửa sổ mục tiêu, và **`Giả lập Active (WM_ACTIVATE + WM_SETFOCUS)`** cho các app bỏ qua click lúc mất focus (không nhảy cửa sổ lên trên).
  - Tạm dùng `winmm.timeBeginPeriod(1)` trong lúc đang chạy để giữ nhịp click chính xác.
- **Giao diện Dark mode gọn nhẹ & Chế độ Thu gọn (Mini mode):**
  - Thanh tiêu đề tối (DWM immersive dark mode trên Windows 10/11), **Always on Top**, nút **`Thu gọn` / `Mở rộng`** về thanh mini một dòng.
  - **Vòng ngắm xuyên chuột (click-through overlay):** nháy nhanh tại đúng tọa độ màn hình mỗi khi ghim, bắt đầu chạy (xanh lá) hoặc **`Test 1`** (xanh dương) mà không cướp focus.
  - **Tự lưu cấu hình (`%APPDATA%\BGClicker\config.json`):** nhớ Interval, Jitter, Hold ms, nút chuột, tùy chọn click nền, phím tắt và vị trí cửa sổ.
  - Hiển thị tên cửa sổ (`GetWindowTextW`), class name, mã `HWND`, và tọa độ client `(x, y)`.
  - Tùy chỉnh **Interval (ms)** (mặc định `100`, tối thiểu `20`) và **Random jitter (±ms)** để nhịp click tự nhiên hơn.
- **Phím tắt toàn cục (có thể đổi trực tiếp trên UI):**
  - **`F8`** *(mặc định)*: Tự ghi nhớ vị trí con trỏ & Bật / Tắt vòng lặp auto click nền trên thread riêng.
  - **`F7`** *(mặc định)*: Chỉ ghim cố định `HWND` và tọa độ `(x, y)` tại vị trí con trỏ chuột (không chạy ngay).
  - Bắt phím kép đồng thời (`RegisterHotKey` + `GetAsyncKeyState` polling `15 ms` có lọc phím modifier `Ctrl/Alt/Shift/Win` + local Tkinter fallback), debounce `250 ms`, tạm giải phóng hotkey khi đổi phím và tự cảnh báo phím Media khi bật `Fn` lock trên laptop.
- **Xử lý an toàn:**
  - Tự động dừng và báo trạng thái nếu cửa sổ mục tiêu bị đóng (`IsWindow`).
  - Phát hiện lỗi chặn quyền **UIPI (`ERROR_ACCESS_DENIED = 5`)** và hiện nút **`Mở lại BG Clicker với quyền Administrator`** để nâng quyền nhanh chỉ với 1 click.

## Yêu cầu

- Windows 10 / 11
- Python 3.10+ (kèm sẵn `tkinter`, chỉ cần khi chạy từ mã nguồn)

## Tải về & Cách chạy

### Cách 1 — Bản đóng gói `.exe` (Khuyên dùng, không cần cài Python)

1. Tải **`BGClicker.exe`** hoặc **`BGClicker-win64-v1.1.0.zip`** từ [GitHub Releases](https://github.com/Quang170107/bg-clicker/releases/latest) và mở trực tiếp.
2. Di chuột tới vị trí cần click trên cửa sổ mục tiêu rồi nhấn **`F8`** — app tự ghi nhớ vị trí và bắt đầu click nền ngay, sau đó bạn có thể di chuột sang app khác tự do.
   - Hoặc ghim trước bằng **`F7`** / nút **`Ghim (3s)`**, bấm **`Test 1`** để kiểm tra, rồi nhấn **`F8`** để chạy.
3. Nhấn **`F8`** (hoặc nút **`Stop`**) lần nữa để dừng.

### Cách 2 — Chạy từ mã nguồn Python

1. Bấm đúp **`run.bat`** để chạy không hiện cửa sổ console (dùng `pythonw`).
   - Hoặc chạy từ terminal:
     ```bat
     pythonw bg_clicker.py
     ```
2. Di chuột tới vị trí cần click trên cửa sổ mục tiêu rồi nhấn **`F8`** — app tự ghi nhớ vị trí và bắt đầu click nền ngay, sau đó bạn có thể di chuột sang app khác tự do.
   - Hoặc ghim trước bằng **`F7`** / nút **`Ghim (3s)`**, bấm **`Test 1`** để kiểm tra, rồi nhấn **`F8`** để chạy.
3. Nhấn **`F8`** (hoặc nút **`Stop`**) lần nữa để dừng.

## Kiểm tra toàn vẹn (SHA-256)

Mỗi bản phát hành trên GitHub Releases đều đi kèm tệp **`SHA256SUMS.txt`** chứa mã băm SHA-256 của các tệp tải về. Bạn có thể đối chiếu trên Windows PowerShell bằng lệnh:

```powershell
Get-FileHash .\BGClicker.exe -Algorithm SHA256
```

## Lưu ý

- **App chạy quyền Admin:** Chuột phải `BGClicker.exe` hoặc `run.bat` → **Run as administrator** để tránh Windows UIPI chặn `PostMessageW`.
- **Không thu nhỏ (Minimize):** Giữ cửa sổ mục tiêu mở ở phía sau cửa sổ bạn đang làm việc thay vì thu nhỏ xuống taskbar.
- **Laptop có `Fn` lock:** Nếu bấm `F7`/`F8` kích hoạt phím Media, hãy dùng `Fn + F7`/`Fn + F8`, bấm vào ô `F7`/`F8` ở góc dưới để đổi phím, hoặc dùng nút **`Ghim (3s)`**.
- **Giới hạn của `PostMessageW`:** Một số game/ứng dụng đọc trực tiếp `GetCursorPos()`, Raw Input (`WM_INPUT`) hoặc DirectInput có thể bỏ qua click nền khi con trỏ thật ở ngoài cửa sổ.

## Giấy phép (License)

Phát hành theo giấy phép [MIT License](LICENSE).
