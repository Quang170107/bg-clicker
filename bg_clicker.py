"""
BG Clicker — Lightweight Windows Background Auto-Clicker (UI Automation Tool)

Uses only Python built-in libraries (tkinter, ctypes, threading) and Win32 API
(user32.dll) to send background left-click messages (PostMessageW) to a locked
window/child window without seizing focus or moving the physical mouse cursor.

Default Global Hotkeys (customizable in UI):
    F7 : Lock the window (HWND) and client coordinates (x, y) under the cursor.
    F8 : Start / Stop background auto-click loop.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import os
import queue
import random
import sys
import threading
import time
import tkinter as tk
from typing import Callable, Optional


if sys.platform != "win32":
    raise SystemExit("Ứng dụng này chỉ hỗ trợ hệ điều hành Windows.")


__version__ = "1.0.0"


# ============================================================================
# Win32 Constants & Bindings (64-bit safe)
# ============================================================================
WM_ACTIVATE = 0x0006
WA_ACTIVE = 1
WM_SETCURSOR = 0x0020
WM_MOUSEACTIVATE = 0x0021
HTCLIENT = 1

WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
MK_LBUTTON = 0x0001

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
PM_REMOVE = 0x0001

MOD_NOREPEAT = 0x4000
VK_ESCAPE = 0x1B
VK_F7 = 0x76
VK_F8 = 0x77

GA_ROOT = 2
CWP_SKIPINVISIBLE = 0x0001
CWP_SKIPDISABLED = 0x0002
CWP_SKIPTRANSPARENT = 0x0004

ERROR_ACCESS_DENIED = 5
ERROR_INVALID_FLAGS = 1004
TIMERR_NOERROR = 0

DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_USE_IMMERSIVE_DARK_MODE_OLD = 19
DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = ctypes.c_void_p(-4)

HOTKEY_ID_PICK = 1
HOTKEY_ID_TOGGLE = 2
HOTKEY_POLL_SEC = 0.015  # 15 ms async key poll
HOTKEY_DEBOUNCE_SEC = 0.25

HOLD_MIN_SEC = 0.015  # 15 ms
HOLD_MAX_SEC = 0.020  # 20 ms
HOVER_SETTLE_SEC = 0.002  # 2 ms after WM_MOUSEMOVE before WM_LBUTTONDOWN

DEFAULT_INTERVAL_MS = 100
DEFAULT_JITTER_MS = 15
MIN_INTERVAL_MS = 20
MAX_INTERVAL_MS = 3_600_000
PICK_COUNTDOWN_SEC = 3.0

# Virtual-key codes blocked from hotkey rebinding (pure modifiers / editing keys)
DISALLOWED_HOTKEY_VKS = {
    0x00, 0x08, 0x09, 0x0D, 0x10, 0x11, 0x12, 0x14, 0x1B, 0x20,
    0x5B, 0x5C, 0x5D, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5,
}
MEDIA_KEY_RANGE = range(0xA6, 0xB8)

VK_LABEL_MAP: dict[int, str] = {
    **{0x70 + i: f"F{i + 1}" for i in range(24)},
    **{0x60 + i: f"Num{i}" for i in range(10)},
    0x13: "Pause",
    0x21: "PgUp",
    0x22: "PgDn",
    0x23: "End",
    0x24: "Home",
    0x25: "Left",
    0x26: "Up",
    0x27: "Right",
    0x28: "Down",
    0x2C: "PrtSc",
    0x2D: "Insert",
    0x2E: "Delete",
    0x90: "NumLock",
    0x91: "ScrLock",
    0xBA: ";",
    0xBB: "=",
    0xBC: ",",
    0xBD: "-",
    0xBE: ".",
    0xBF: "/",
    0xC0: "`",
    0xDB: "[",
    0xDC: "\\",
    0xDD: "]",
    0xDE: "'",
}


def format_vk_name(vk: int) -> str:
    """Return a clean short display label for a Win32 Virtual-Key code."""
    if vk in VK_LABEL_MAP:
        return VK_LABEL_MAP[vk]
    if 0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x5A:
        return chr(vk)
    return f"VK_{vk:02X}"


user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

# Cursor & Window lookup
user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.GetCursorPos.restype = wintypes.BOOL

user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.WindowFromPoint.restype = wintypes.HWND

user32.ChildWindowFromPointEx.argtypes = [wintypes.HWND, wintypes.POINT, wintypes.UINT]
user32.ChildWindowFromPointEx.restype = wintypes.HWND

user32.ScreenToClient.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
user32.ScreenToClient.restype = wintypes.BOOL

user32.IsWindow.argtypes = [wintypes.HWND]
user32.IsWindow.restype = wintypes.BOOL

user32.IsIconic.argtypes = [wintypes.HWND]
user32.IsIconic.restype = wintypes.BOOL

user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetWindowTextLengthW.restype = ctypes.c_int

user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int

user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.restype = ctypes.c_int

user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetAncestor.restype = wintypes.HWND

user32.GetParent.argtypes = [wintypes.HWND]
user32.GetParent.restype = wintypes.HWND

user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD

# Messaging
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostMessageW.restype = wintypes.BOOL

# Hotkeys & Message loop
user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
user32.RegisterHotKey.restype = wintypes.BOOL

user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
user32.UnregisterHotKey.restype = wintypes.BOOL

user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short

user32.PeekMessageW.argtypes = [
    ctypes.POINTER(wintypes.MSG),
    wintypes.HWND,
    wintypes.UINT,
    wintypes.UINT,
    wintypes.UINT,
]
user32.PeekMessageW.restype = wintypes.BOOL

user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostThreadMessageW.restype = wintypes.BOOL

kernel32.GetCurrentThreadId.argtypes = []
kernel32.GetCurrentThreadId.restype = wintypes.DWORD


# ============================================================================
# Win32 Helper Functions
# ============================================================================
def enable_dpi_awareness() -> None:
    """Enable Per-Monitor V2 DPI awareness so cursor/client coordinates match physical pixels."""
    try:
        fn = user32.SetProcessDpiAwarenessContext
        fn.argtypes = [ctypes.c_void_p]
        fn.restype = wintypes.BOOL
        if fn(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2):
            return
    except (AttributeError, OSError):
        pass

    try:
        shcore = ctypes.WinDLL("shcore")
        shcore.SetProcessDpiAwareness.argtypes = [ctypes.c_int]
        shcore.SetProcessDpiAwareness.restype = ctypes.c_long
        if shcore.SetProcessDpiAwareness(2) == 0:
            return
    except (AttributeError, OSError):
        pass

    try:
        user32.SetProcessDPIAware.argtypes = []
        user32.SetProcessDPIAware.restype = wintypes.BOOL
        user32.SetProcessDPIAware()
    except (AttributeError, OSError):
        pass


def enable_dark_title_bar(window: tk.Tk) -> None:
    """Request Windows 10/11 immersive dark title bar via DWM (best-effort)."""
    try:
        window.update_idletasks()
        hwnd = user32.GetParent(window.winfo_id()) or window.winfo_id()
        dwmapi = ctypes.WinDLL("dwmapi")
        dwmapi.DwmSetWindowAttribute.argtypes = [
            wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD
        ]
        dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long
        enabled = ctypes.c_int(1)
        size = ctypes.sizeof(enabled)
        if dwmapi.DwmSetWindowAttribute(
            hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(enabled), size
        ) != 0:
            dwmapi.DwmSetWindowAttribute(
                hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE_OLD, ctypes.byref(enabled), size
            )
    except (AttributeError, OSError, tk.TclError):
        pass


def is_running_as_admin() -> bool:
    """Return True if the current process holds Administrator privileges."""
    try:
        shell32 = ctypes.WinDLL("shell32")
        shell32.IsUserAnAdmin.argtypes = []
        shell32.IsUserAnAdmin.restype = wintypes.BOOL
        return bool(shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return False


def make_lparam(x: int, y: int) -> int:
    """Pack client (x, y) coordinates into Win32 LPARAM: (y << 16) | (x & 0xFFFF)."""
    return ((y & 0xFFFF) << 16) | (x & 0xFFFF)


def is_window_valid(hwnd: int) -> bool:
    """Return True if hwnd refers to an existing window."""
    return bool(hwnd and user32.IsWindow(hwnd))


def is_window_minimized(hwnd: int) -> bool:
    """Return True if the given top-level window is currently minimized."""
    return bool(hwnd and user32.IsWindow(hwnd) and user32.IsIconic(hwnd))


def get_window_text(hwnd: int) -> str:
    """Read a window's caption via GetWindowTextW."""
    if not is_window_valid(hwnd):
        return ""
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value.strip()


def get_class_name(hwnd: int) -> str:
    """Read a window's Win32 class name via GetClassNameW."""
    if not is_window_valid(hwnd):
        return ""
    buf = ctypes.create_unicode_buffer(256)
    copied = user32.GetClassNameW(hwnd, buf, 256)
    return buf.value[:copied].strip() if copied > 0 else ""


def get_window_pid(hwnd: int) -> int:
    """Return the owner process ID of hwnd."""
    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value)


def _find_deepest_child(hwnd: int, screen_x: int, screen_y: int) -> int:
    """Walk nested visible enabled child windows beneath (screen_x, screen_y)."""
    flags = CWP_SKIPINVISIBLE | CWP_SKIPDISABLED | CWP_SKIPTRANSPARENT
    current = hwnd
    for _ in range(16):
        pt = wintypes.POINT(screen_x, screen_y)
        if not user32.ScreenToClient(current, ctypes.byref(pt)):
            break
        child = user32.ChildWindowFromPointEx(current, pt, flags)
        if not child or int(child) == current or not is_window_valid(child):
            break
        current = int(child)
    return current


@dataclass(frozen=True)
class TargetInfo:
    hwnd: int
    title: str
    class_name: str
    client_x: int
    client_y: int
    root_hwnd: int
    root_title: str
    root_class_name: str
    root_client_x: int
    root_client_y: int
    screen_x: int
    screen_y: int
    pid: int
    use_root: bool = False

    @property
    def is_child(self) -> bool:
        return bool(self.root_hwnd and self.root_hwnd != self.hwnd)

    @property
    def active_hwnd(self) -> int:
        return self.root_hwnd if (self.use_root and self.is_child) else self.hwnd

    @property
    def active_x(self) -> int:
        return self.root_client_x if (self.use_root and self.is_child) else self.client_x

    @property
    def active_y(self) -> int:
        return self.root_client_y if (self.use_root and self.is_child) else self.client_y

    @property
    def active_class(self) -> str:
        return self.root_class_name if (self.use_root and self.is_child) else self.class_name

    @property
    def display_title(self) -> str:
        if self.use_root and self.root_title:
            return self.root_title
        if self.title and self.is_child and self.root_title and self.root_title != self.title:
            return f"{self.root_title}  ›  {self.title}"
        if self.title:
            return self.title
        if self.root_title:
            return self.root_title
        if self.active_class:
            return f"<{self.active_class}>"
        return "(Không có tiêu đề)"

    @property
    def detail_line(self) -> str:
        if self.is_child:
            kind = "Root" if self.use_root else "Child"
        else:
            kind = "Window"
        cls = self.active_class or "Unknown"
        return f"{kind}: {cls}  •  Screen ({self.screen_x}, {self.screen_y})"

    def with_use_root(self, use_root: bool) -> "TargetInfo":
        return TargetInfo(
            hwnd=self.hwnd,
            title=self.title,
            class_name=self.class_name,
            client_x=self.client_x,
            client_y=self.client_y,
            root_hwnd=self.root_hwnd,
            root_title=self.root_title,
            root_class_name=self.root_class_name,
            root_client_x=self.root_client_x,
            root_client_y=self.root_client_y,
            screen_x=self.screen_x,
            screen_y=self.screen_y,
            pid=self.pid,
            use_root=use_root and self.is_child,
        )


def capture_target_under_cursor(
    ignore_pid: Optional[int] = None,
) -> tuple[Optional[TargetInfo], Optional[str]]:
    """Capture deepest HWND (and root HWND fallback) plus client (x, y) under the cursor."""
    screen_pt = wintypes.POINT()
    ctypes.set_last_error(0)
    if not user32.GetCursorPos(ctypes.byref(screen_pt)):
        err = ctypes.get_last_error()
        return None, f"Không đọc được vị trí con trỏ (Win32 error {err})."

    raw_hwnd = user32.WindowFromPoint(screen_pt)
    if not raw_hwnd or not is_window_valid(raw_hwnd):
        return None, "Không tìm thấy cửa sổ hợp lệ tại vị trí con trỏ."

    hwnd = _find_deepest_child(int(raw_hwnd), int(screen_pt.x), int(screen_pt.y))

    pid = get_window_pid(hwnd)
    if ignore_pid is not None and pid == ignore_pid:
        return None, "Hãy di chuột sang cửa sổ mục tiêu khác (không ghim vào BG Clicker)."

    client_pt = wintypes.POINT(screen_pt.x, screen_pt.y)
    ctypes.set_last_error(0)
    if not user32.ScreenToClient(hwnd, ctypes.byref(client_pt)):
        err = ctypes.get_last_error()
        return None, f"Lỗi chuyển tọa độ ScreenToClient (Win32 error {err})."

    root_hwnd = int(user32.GetAncestor(hwnd, GA_ROOT) or hwnd)
    root_pt = wintypes.POINT(screen_pt.x, screen_pt.y)
    if root_hwnd != hwnd and user32.ScreenToClient(root_hwnd, ctypes.byref(root_pt)):
        rx, ry = int(root_pt.x), int(root_pt.y)
    else:
        rx, ry = int(client_pt.x), int(client_pt.y)

    title = get_window_text(hwnd)
    class_name = get_class_name(hwnd)
    root_title = get_window_text(root_hwnd) if root_hwnd != hwnd else title
    root_class = get_class_name(root_hwnd) if root_hwnd != hwnd else class_name

    target = TargetInfo(
        hwnd=hwnd,
        title=title,
        class_name=class_name,
        client_x=int(client_pt.x),
        client_y=int(client_pt.y),
        root_hwnd=root_hwnd,
        root_title=root_title,
        root_class_name=root_class,
        root_client_x=rx,
        root_client_y=ry,
        screen_x=int(screen_pt.x),
        screen_y=int(screen_pt.y),
        pid=pid,
    )
    return target, None


def _post_checked(hwnd: int, msg: int, wparam: int, lparam: int) -> tuple[bool, Optional[str]]:
    ctypes.set_last_error(0)
    if user32.PostMessageW(hwnd, msg, wparam, lparam):
        return True, None
    err = ctypes.get_last_error()
    if not is_window_valid(hwnd):
        return False, "closed"
    if err == ERROR_ACCESS_DENIED:
        return False, "access_denied"
    return False, f"win32:{err}"


def post_background_click(
    hwnd: int,
    x: int,
    y: int,
    stop_event: Optional[threading.Event] = None,
    *,
    send_mousemove: bool = True,
    simulate_active: bool = False,
    root_hwnd: int = 0,
) -> tuple[bool, Optional[str]]:
    """
    Send a background left mouse click via PostMessageW without stealing focus
    or moving the physical cursor.

    - send_mousemove: posts WM_MOUSEMOVE + WM_SETCURSOR beforehand so apps that
      reset hover state on WM_MOUSELEAVE still recognize (x, y) while the real
      cursor is working elsewhere.
    - simulate_active: posts WM_ACTIVATE(WA_ACTIVE) / WM_MOUSEACTIVATE so apps
      that ignore clicks while unfocused still accept them without popping up.
    """
    if not is_window_valid(hwnd):
        return False, "closed"

    lparam = make_lparam(x, y)

    if simulate_active:
        top = root_hwnd if (root_hwnd and is_window_valid(root_hwnd)) else hwnd
        ok, reason = _post_checked(top, WM_ACTIVATE, WA_ACTIVE, 0)
        if not ok:
            return False, reason
        if top != hwnd:
            _post_checked(hwnd, WM_ACTIVATE, WA_ACTIVE, 0)
        _post_checked(hwnd, WM_MOUSEACTIVATE, top, (WM_LBUTTONDOWN << 16) | HTCLIENT)

    if send_mousemove:
        ok, reason = _post_checked(hwnd, WM_MOUSEMOVE, 0, lparam)
        if not ok:
            return False, reason
        _post_checked(hwnd, WM_SETCURSOR, hwnd, (WM_LBUTTONDOWN << 16) | HTCLIENT)
        if stop_event is not None:
            if stop_event.wait(HOVER_SETTLE_SEC):
                return True, "aborted"
        else:
            time.sleep(HOVER_SETTLE_SEC)
        if not is_window_valid(hwnd):
            return False, "closed"

    ok, reason = _post_checked(hwnd, WM_LBUTTONDOWN, MK_LBUTTON, lparam)
    if not ok:
        return False, reason

    hold_sec = random.uniform(HOLD_MIN_SEC, HOLD_MAX_SEC)
    if stop_event is not None:
        stop_event.wait(hold_sec)
    else:
        time.sleep(hold_sec)

    # Always release the virtual button while the target window still exists.
    if not is_window_valid(hwnd):
        return False, "closed"

    ok, reason = _post_checked(hwnd, WM_LBUTTONUP, 0, lparam)
    if not ok:
        return False, reason

    return True, None


class _HighResTimer:
    """Temporarily requests 1 ms Windows timer resolution while clicking."""

    def __init__(self) -> None:
        self._winmm = None
        self._active = False

    def __enter__(self) -> "_HighResTimer":
        try:
            winmm = ctypes.WinDLL("winmm")
            winmm.timeBeginPeriod.argtypes = [wintypes.UINT]
            winmm.timeBeginPeriod.restype = wintypes.UINT
            winmm.timeEndPeriod.argtypes = [wintypes.UINT]
            winmm.timeEndPeriod.restype = wintypes.UINT
            if winmm.timeBeginPeriod(1) == TIMERR_NOERROR:
                self._winmm = winmm
                self._active = True
        except (AttributeError, OSError):
            pass
        return self

    def __exit__(self, *_exc: object) -> None:
        if self._active and self._winmm is not None:
            try:
                self._winmm.timeEndPeriod(1)
            except (AttributeError, OSError):
                pass
            self._active = False


# ============================================================================
# Background Click Engine
# ============================================================================
class BackgroundClickEngine:
    """Runs background PostMessageW clicks on a dedicated daemon thread."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._running = False
        self._run_id = 0
        self._click_count = 0
        self._stop_event: Optional[threading.Event] = None
        self._thread: Optional[threading.Thread] = None

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._running

    @property
    def click_count(self) -> int:
        with self._lock:
            return self._click_count

    def increment_click_count(self) -> int:
        with self._lock:
            self._click_count += 1
            return self._click_count

    def reset_click_count(self) -> None:
        with self._lock:
            self._click_count = 0

    def start(
        self,
        target: TargetInfo,
        interval_ms: int,
        jitter_enabled: bool,
        jitter_ms: int,
        send_mousemove: bool,
        simulate_active: bool,
        on_stopped: Callable[[str], None],
    ) -> bool:
        if not is_window_valid(target.active_hwnd):
            return False

        with self._lock:
            if self._stop_event is not None:
                self._stop_event.set()
            self._run_id += 1
            run_id = self._run_id
            stop_event = threading.Event()
            self._stop_event = stop_event
            self._running = True
            thread = threading.Thread(
                target=self._worker,
                args=(
                    run_id, stop_event, target, interval_ms, jitter_enabled,
                    jitter_ms, send_mousemove, simulate_active, on_stopped,
                ),
                name="BGClickerWorker",
                daemon=True,
            )
            self._thread = thread

        thread.start()
        return True

    def stop(self, join_timeout: float = 0.0) -> None:
        with self._lock:
            stop_event = self._stop_event
            thread = self._thread
            self._running = False
            if stop_event is not None:
                stop_event.set()

        if join_timeout > 0 and thread is not None and thread.is_alive():
            thread.join(timeout=join_timeout)

    def _worker(
        self,
        run_id: int,
        stop_event: threading.Event,
        target: TargetInfo,
        interval_ms: int,
        jitter_enabled: bool,
        jitter_ms: int,
        send_mousemove: bool,
        simulate_active: bool,
        on_stopped: Callable[[str], None],
    ) -> None:
        hwnd = target.active_hwnd
        x = target.active_x
        y = target.active_y
        root_hwnd = target.root_hwnd
        stop_reason = "manual"
        try:
            with _HighResTimer():
                while not stop_event.is_set():
                    cycle_start = time.perf_counter()

                    ok, reason = post_background_click(
                        hwnd,
                        x,
                        y,
                        stop_event,
                        send_mousemove=send_mousemove,
                        simulate_active=simulate_active,
                        root_hwnd=root_hwnd,
                    )
                    if not ok:
                        stop_reason = reason or "error"
                        break
                    if reason == "aborted":
                        break

                    with self._lock:
                        if self._run_id != run_id:
                            return
                        self._click_count += 1

                    if stop_event.is_set():
                        break

                    if jitter_enabled and jitter_ms > 0:
                        target_ms = interval_ms + random.uniform(-jitter_ms, jitter_ms)
                        target_ms = max(float(MIN_INTERVAL_MS), target_ms)
                    else:
                        target_ms = float(interval_ms)

                    elapsed_sec = time.perf_counter() - cycle_start
                    remaining_sec = (target_ms / 1000.0) - elapsed_sec
                    if remaining_sec > 0:
                        stop_event.wait(remaining_sec)
        except Exception as exc:  # pragma: no cover
            stop_reason = f"exception:{exc}"
        finally:
            should_notify = False
            with self._lock:
                if self._run_id == run_id:
                    self._running = False
                    should_notify = True
            if should_notify:
                on_stopped(stop_reason)


# ============================================================================
# Global Hotkey Manager (Dual RegisterHotKey + GetAsyncKeyState with debounce)
# ============================================================================
class GlobalHotkeyManager:
    """
    Listens globally for Pick (default F7) and Toggle (default F8).

    Combines BOTH mechanisms simultaneously for maximum reliability:
      1. RegisterHotKey (prevents keys like F7 from triggering Chrome Caret Browsing).
      2. GetAsyncKeyState 15 ms polling (catches keypresses even if another app
         claimed the hotkey, a modifier key is held, or WM_HOTKEY is blocked).
    A shared debounce prevents double-firing when both report the same press.
    """

    def __init__(
        self,
        pick_vk: int,
        toggle_vk: int,
        on_pick: Callable[[], None],
        on_toggle: Callable[[], None],
        on_status: Optional[Callable[[bool, bool], None]] = None,
        on_error: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.pick_vk = pick_vk
        self.toggle_vk = toggle_vk
        self._on_pick = on_pick
        self._on_toggle = on_toggle
        self._on_status = on_status
        self._on_error = on_error
        self._paused = False
        self._stop_event = threading.Event()
        self._ready_event = threading.Event()
        self._thread_id: int = 0
        self._thread = threading.Thread(
            target=self._run, name="BGClickerHotkeys", daemon=True
        )

    def start(self) -> None:
        self._thread.start()

    def set_paused(self, paused: bool) -> None:
        self._paused = paused

    def stop(self, join_timeout: float = 0.5) -> None:
        self._stop_event.set()
        self._ready_event.wait(timeout=0.3)
        if self._thread_id:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        if self._thread.is_alive():
            self._thread.join(timeout=join_timeout)

    @staticmethod
    def _try_register(hk_id: int, vk: int) -> bool:
        ctypes.set_last_error(0)
        if user32.RegisterHotKey(None, hk_id, MOD_NOREPEAT, vk):
            return True
        if ctypes.get_last_error() == ERROR_INVALID_FLAGS:
            return bool(user32.RegisterHotKey(None, hk_id, 0, vk))
        return False

    def _safe_invoke(self, cb: Callable[[], None]) -> None:
        if self._paused or self._stop_event.is_set():
            return
        try:
            cb()
        except Exception as exc:  # pragma: no cover
            if self._on_error is not None:
                self._on_error(f"Lỗi xử lý phím tắt: {exc}")

    def _run(self) -> None:
        msg = wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)
        self._thread_id = int(kernel32.GetCurrentThreadId())
        self._ready_event.set()

        registered: list[int] = []
        pick_reg = self._try_register(HOTKEY_ID_PICK, self.pick_vk)
        if pick_reg:
            registered.append(HOTKEY_ID_PICK)

        toggle_reg = False
        if self.toggle_vk != self.pick_vk:
            toggle_reg = self._try_register(HOTKEY_ID_TOGGLE, self.toggle_vk)
            if toggle_reg:
                registered.append(HOTKEY_ID_TOGGLE)

        if self._on_status is not None:
            self._on_status(pick_reg, toggle_reg)

        watched = [
            (self.pick_vk, self._on_pick),
            (self.toggle_vk, self._on_toggle),
        ]
        # Flush any stale 0x0001 "pressed since last call" bits before entering loop.
        prev_down = {
            vk: bool(user32.GetAsyncKeyState(vk) & 0x8000) for vk, _ in watched
        }

        try:
            while not self._stop_event.is_set():
                if registered:
                    while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, PM_REMOVE):
                        if msg.message == WM_QUIT:
                            return
                        if msg.message == WM_HOTKEY:
                            if msg.wParam == HOTKEY_ID_PICK:
                                self._safe_invoke(self._on_pick)
                            elif msg.wParam == HOTKEY_ID_TOGGLE:
                                self._safe_invoke(self._on_toggle)

                for vk, cb in watched:
                    state = user32.GetAsyncKeyState(vk)
                    is_down = bool(state & 0x8000)
                    was_tapped = bool(state & 0x0001)
                    if (is_down and not prev_down[vk]) or (
                        was_tapped and not is_down and not prev_down[vk]
                    ):
                        self._safe_invoke(cb)
                    prev_down[vk] = is_down

                self._stop_event.wait(HOTKEY_POLL_SEC)
        finally:
            for hk_id in registered:
                user32.UnregisterHotKey(None, hk_id)


# ============================================================================
# Dark Mode Desktop UI
# ============================================================================
COLORS = {
    "bg": "#111319",
    "card": "#191c25",
    "card_border": "#262b38",
    "subcard": "#13161e",
    "input_bg": "#0e1016",
    "input_bg_disabled": "#151821",
    "input_border": "#2e3546",
    "input_focus": "#4f8cff",
    "text": "#edf0f7",
    "text_muted": "#8b93a7",
    "text_dim": "#5f677a",
    "accent": "#3b82f6",
    "accent_hover": "#2563eb",
    "accent_bg": "#15233d",
    "success": "#22c55e",
    "success_bg": "#12291c",
    "danger": "#ef4444",
    "danger_hover": "#dc2626",
    "danger_bg": "#2c1518",
    "warning": "#f59e0b",
    "warning_bg": "#2b2111",
    "idle_bg": "#212634",
    "btn_secondary": "#232836",
    "btn_secondary_hover": "#2d3345",
}


def _truncate(text: str, max_chars: int = 44) -> str:
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 1].rstrip() + "…"


class BGClickerApp:
    """Compact dark-mode Tkinter GUI for BG Clicker."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.own_pid = os.getpid()
        self.is_admin = is_running_as_admin()
        self.engine = BackgroundClickEngine()
        self.target: Optional[TargetInfo] = None
        self._target_closed = False
        self._ui_queue: queue.Queue[tuple] = queue.Queue()
        self._closing = False
        self._last_count_shown = -1
        self._last_validity_check = 0.0

        self.pick_vk = VK_F7
        self.toggle_vk = VK_F8
        self._rebind_role: Optional[str] = None
        self._debounce_lock = threading.Lock()
        self._last_trigger: dict[str, float] = {"pick": 0.0, "toggle": 0.0}
        self._hotkey_status: tuple[bool, bool] = (True, True)

        self._countdown_active = False
        self._countdown_end = 0.0
        self._flash_after_id: Optional[str] = None
        self.hotkeys: Optional[GlobalHotkeyManager] = None

        self._setup_window()
        self._build_ui()
        self._bind_events()
        self._refresh_timing_preview()
        self._update_controls_state()
        self._start_hotkey_manager()

        self.root.after(25, self._poll_loop)

    # ------------------------------------------------------------------
    # Window & Layout
    # ------------------------------------------------------------------
    def _setup_window(self) -> None:
        self.root.title(f"BG Clicker v{__version__}")
        self.root.configure(bg=COLORS["bg"])
        self.root.resizable(False, False)

        self.topmost_var = tk.BooleanVar(value=True)
        self.root.attributes("-topmost", True)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        enable_dark_title_bar(self.root)

    def _make_card(
        self, parent: tk.Widget, title: str, badge_text: str = ""
    ) -> tuple[tk.Frame, tk.Frame, tk.Frame, Optional[tk.Label]]:
        outer = tk.Frame(
            parent,
            bg=COLORS["card"],
            highlightbackground=COLORS["card_border"],
            highlightthickness=1,
            bd=0,
        )
        outer.pack(fill="x", pady=(0, 10))

        inner = tk.Frame(outer, bg=COLORS["card"], padx=14, pady=11)
        inner.pack(fill="x")

        header = tk.Frame(inner, bg=COLORS["card"])
        header.pack(fill="x", pady=(0, 7))

        tk.Label(
            header,
            text=title.upper(),
            bg=COLORS["card"],
            fg=COLORS["text_muted"],
            font=("Segoe UI", 8, "bold"),
        ).pack(side="left")

        badge: Optional[tk.Label] = None
        if badge_text:
            badge = tk.Label(
                header,
                text=badge_text,
                bg=COLORS["idle_bg"],
                fg=COLORS["text_muted"],
                font=("Segoe UI", 8),
                padx=7,
                pady=1,
            )
            badge.pack(side="right")

        return outer, inner, header, badge

    def _add_hover(
        self, btn: tk.Button, normal_fn: Callable[[], str], hover_fn: Callable[[], str]
    ) -> None:
        def on_enter(_e: tk.Event) -> None:
            if str(btn["state"]) != "disabled":
                btn.configure(bg=hover_fn())

        def on_leave(_e: tk.Event) -> None:
            btn.configure(bg=normal_fn())

        btn.bind("<Enter>", on_enter)
        btn.bind("<Leave>", on_leave)

    def _build_ui(self) -> None:
        container = tk.Frame(self.root, bg=COLORS["bg"], padx=16, pady=13)
        container.pack(fill="both", expand=True)

        # ---- Header ----
        header = tk.Frame(container, bg=COLORS["bg"])
        header.pack(fill="x", pady=(0, 10))

        title_row = tk.Frame(header, bg=COLORS["bg"])
        title_row.pack(side="left")

        tk.Label(
            title_row,
            text="BG Clicker",
            bg=COLORS["bg"],
            fg=COLORS["text"],
            font=("Segoe UI", 13, "bold"),
        ).pack(side="left")

        self.status_pill = tk.Label(
            title_row,
            text="● Đang dừng",
            bg=COLORS["idle_bg"],
            fg=COLORS["text_muted"],
            font=("Segoe UI", 8, "bold"),
            padx=8,
            pady=2,
        )
        self.status_pill.pack(side="left", padx=(10, 0))

        self.topmost_cb = tk.Checkbutton(
            header,
            text="Always on Top",
            variable=self.topmost_var,
            command=self._toggle_topmost,
            bg=COLORS["bg"],
            fg=COLORS["text_muted"],
            activebackground=COLORS["bg"],
            activeforeground=COLORS["text"],
            selectcolor=COLORS["input_bg"],
            font=("Segoe UI", 8),
            bd=0,
            highlightthickness=0,
            cursor="hand2",
        )
        self.topmost_cb.pack(side="right")

        # ---- Target Window Card ----
        (
            self.target_card_outer,
            target_card,
            target_header,
            self.target_badge,
        ) = self._make_card(container, "Cửa sổ mục tiêu", badge_text="Chờ ghim")

        self.btn_pick_timer = tk.Button(
            target_header,
            text="Ghim (3s)",
            command=self._toggle_pick_countdown,
            bg=COLORS["accent_bg"],
            fg=COLORS["accent"],
            activebackground=COLORS["accent"],
            activeforeground="#ffffff",
            disabledforeground=COLORS["text_dim"],
            relief="flat",
            bd=0,
            font=("Segoe UI", 8, "bold"),
            padx=8,
            pady=1,
            cursor="hand2",
        )
        self.btn_pick_timer.pack(side="right", padx=(0, 6))

        self.lbl_win_title = tk.Label(
            target_card,
            text="Chưa ghim cửa sổ nào",
            bg=COLORS["card"],
            fg=COLORS["text_dim"],
            font=("Segoe UI", 10, "bold"),
            anchor="w",
            justify="left",
        )
        self.lbl_win_title.pack(fill="x")

        self.lbl_win_detail = tk.Label(
            target_card,
            text="Di chuột đến app cần click rồi nhấn F7 (hoặc bấm Ghim 3s)",
            bg=COLORS["card"],
            fg=COLORS["text_muted"],
            font=("Segoe UI", 8),
            anchor="w",
        )
        self.lbl_win_detail.pack(fill="x", pady=(2, 9))

        # Two-column metric strip: HWND (with Child/Root toggle) & Client (x, y)
        metrics = tk.Frame(target_card, bg=COLORS["card"])
        metrics.pack(fill="x")
        metrics.columnconfigure(0, weight=1, uniform="m")
        metrics.columnconfigure(1, weight=1, uniform="m")

        hwnd_box = tk.Frame(
            metrics,
            bg=COLORS["subcard"],
            highlightbackground=COLORS["card_border"],
            highlightthickness=1,
            padx=10,
            pady=6,
        )
        hwnd_box.grid(row=0, column=0, sticky="ew", padx=(0, 5))

        hwnd_top = tk.Frame(hwnd_box, bg=COLORS["subcard"])
        hwnd_top.pack(fill="x")

        tk.Label(
            hwnd_top,
            text="HWND",
            bg=COLORS["subcard"],
            fg=COLORS["text_dim"],
            font=("Segoe UI", 7, "bold"),
            anchor="w",
        ).pack(side="left")

        self.btn_hwnd_level = tk.Label(
            hwnd_top,
            text="",
            bg=COLORS["subcard"],
            fg=COLORS["text_dim"],
            font=("Segoe UI", 7, "bold"),
            cursor="hand2",
        )
        self.btn_hwnd_level.pack(side="right")
        self.btn_hwnd_level.bind("<Button-1>", lambda _e: self._toggle_child_root())

        self.lbl_hwnd = tk.Label(
            hwnd_box,
            text="—",
            bg=COLORS["subcard"],
            fg=COLORS["text"],
            font=("Consolas", 10, "bold"),
            anchor="w",
        )
        self.lbl_hwnd.pack(fill="x", pady=(1, 0))

        coord_box = tk.Frame(
            metrics,
            bg=COLORS["subcard"],
            highlightbackground=COLORS["card_border"],
            highlightthickness=1,
            padx=10,
            pady=6,
        )
        coord_box.grid(row=0, column=1, sticky="ew", padx=(5, 0))

        tk.Label(
            coord_box,
            text="TỌA ĐỘ CLIENT (X, Y)",
            bg=COLORS["subcard"],
            fg=COLORS["text_dim"],
            font=("Segoe UI", 7, "bold"),
            anchor="w",
        ).pack(fill="x")

        self.lbl_coords = tk.Label(
            coord_box,
            text="—",
            bg=COLORS["subcard"],
            fg=COLORS["text"],
            font=("Consolas", 10, "bold"),
            anchor="w",
        )
        self.lbl_coords.pack(fill="x", pady=(1, 0))

        # ---- Timing & Background Mode Card ----
        _, timing_card, _, _ = self._make_card(container, "Cấu hình nhịp & click nền")

        timing_grid = tk.Frame(timing_card, bg=COLORS["card"])
        timing_grid.pack(fill="x")
        timing_grid.columnconfigure(2, weight=1)

        tk.Label(
            timing_grid,
            text="Interval (ms):",
            bg=COLORS["card"],
            fg=COLORS["text"],
            font=("Segoe UI", 9),
            anchor="w",
        ).grid(row=0, column=0, sticky="w", padx=(0, 10), pady=(0, 7))

        self.interval_var = tk.StringVar(value=str(DEFAULT_INTERVAL_MS))
        self.entry_interval = tk.Entry(
            timing_grid,
            textvariable=self.interval_var,
            width=9,
            bg=COLORS["input_bg"],
            fg=COLORS["text"],
            insertbackground=COLORS["text"],
            disabledbackground=COLORS["input_bg_disabled"],
            disabledforeground=COLORS["text_dim"],
            relief="flat",
            highlightbackground=COLORS["input_border"],
            highlightcolor=COLORS["input_focus"],
            highlightthickness=1,
            font=("Consolas", 10),
            justify="right",
        )
        self.entry_interval.grid(row=0, column=1, sticky="w", ipady=3, pady=(0, 7))

        self.lbl_cps = tk.Label(
            timing_grid,
            text="~10.0 click/s",
            bg=COLORS["card"],
            fg=COLORS["text_muted"],
            font=("Segoe UI", 8),
            anchor="w",
        )
        self.lbl_cps.grid(row=0, column=2, sticky="w", padx=(10, 0), pady=(0, 7))

        self.jitter_enabled_var = tk.BooleanVar(value=False)
        self.cb_jitter = tk.Checkbutton(
            timing_grid,
            text="Random jitter (±ms):",
            variable=self.jitter_enabled_var,
            command=self._on_jitter_toggle,
            bg=COLORS["card"],
            fg=COLORS["text"],
            activebackground=COLORS["card"],
            activeforeground=COLORS["text"],
            selectcolor=COLORS["input_bg"],
            disabledforeground=COLORS["text_dim"],
            font=("Segoe UI", 9),
            anchor="w",
            bd=0,
            highlightthickness=0,
            cursor="hand2",
        )
        self.cb_jitter.grid(row=1, column=0, sticky="w", padx=(0, 10))

        self.jitter_var = tk.StringVar(value=str(DEFAULT_JITTER_MS))
        self.entry_jitter = tk.Entry(
            timing_grid,
            textvariable=self.jitter_var,
            width=9,
            bg=COLORS["input_bg"],
            fg=COLORS["text"],
            insertbackground=COLORS["text"],
            disabledbackground=COLORS["input_bg_disabled"],
            disabledforeground=COLORS["text_dim"],
            relief="flat",
            highlightbackground=COLORS["input_border"],
            highlightcolor=COLORS["input_focus"],
            highlightthickness=1,
            font=("Consolas", 10),
            justify="right",
        )
        self.entry_jitter.grid(row=1, column=1, sticky="w", ipady=3)

        self.lbl_jitter_range = tk.Label(
            timing_grid,
            text="Tắt",
            bg=COLORS["card"],
            fg=COLORS["text_dim"],
            font=("Segoe UI", 8),
            anchor="w",
        )
        self.lbl_jitter_range.grid(row=1, column=2, sticky="w", padx=(10, 0))

        # Divider inside timing card
        tk.Frame(timing_card, bg=COLORS["card_border"], height=1).pack(
            fill="x", pady=(9, 7)
        )

        self.send_mousemove_var = tk.BooleanVar(value=True)
        self.cb_mousemove = tk.Checkbutton(
            timing_card,
            text="Gửi kèm WM_MOUSEMOVE (giữ hover khi chuột ở ngoài)",
            variable=self.send_mousemove_var,
            bg=COLORS["card"],
            fg=COLORS["text_muted"],
            activebackground=COLORS["card"],
            activeforeground=COLORS["text"],
            selectcolor=COLORS["input_bg"],
            disabledforeground=COLORS["text_dim"],
            font=("Segoe UI", 8),
            anchor="w",
            bd=0,
            highlightthickness=0,
            cursor="hand2",
        )
        self.cb_mousemove.pack(fill="x")

        self.simulate_active_var = tk.BooleanVar(value=False)
        self.cb_active = tk.Checkbutton(
            timing_card,
            text="Giả lập Active (WM_ACTIVATE — không nhảy cửa sổ)",
            variable=self.simulate_active_var,
            bg=COLORS["card"],
            fg=COLORS["text_muted"],
            activebackground=COLORS["card"],
            activeforeground=COLORS["text"],
            selectcolor=COLORS["input_bg"],
            disabledforeground=COLORS["text_dim"],
            font=("Segoe UI", 8),
            anchor="w",
            bd=0,
            highlightthickness=0,
            cursor="hand2",
        )
        self.cb_active.pack(fill="x", pady=(2, 0))

        # ---- Action Buttons ----
        actions = tk.Frame(container, bg=COLORS["bg"])
        actions.pack(fill="x", pady=(1, 9))
        actions.columnconfigure(0, weight=1)

        self.btn_toggle = tk.Button(
            actions,
            text="▶  Start (F8)",
            command=self.toggle_clicking,
            bg=COLORS["accent"],
            fg="#ffffff",
            activebackground=COLORS["accent_hover"],
            activeforeground="#ffffff",
            disabledforeground="#a5b4cf",
            relief="flat",
            bd=0,
            font=("Segoe UI", 10, "bold"),
            pady=9,
            cursor="hand2",
        )
        self.btn_toggle.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        self._add_hover(
            self.btn_toggle,
            lambda: COLORS["danger"] if self.engine.is_running else COLORS["accent"],
            lambda: COLORS["danger_hover"] if self.engine.is_running else COLORS["accent_hover"],
        )

        self.btn_test = tk.Button(
            actions,
            text="Test 1",
            command=self.send_single_test_click,
            bg=COLORS["btn_secondary"],
            fg=COLORS["text"],
            activebackground=COLORS["btn_secondary_hover"],
            activeforeground=COLORS["text"],
            disabledforeground=COLORS["text_dim"],
            relief="flat",
            bd=0,
            font=("Segoe UI", 9, "bold"),
            padx=14,
            pady=9,
            cursor="hand2",
        )
        self.btn_test.grid(row=0, column=1, sticky="ns")
        self._add_hover(
            self.btn_test,
            lambda: COLORS["btn_secondary"],
            lambda: COLORS["btn_secondary_hover"],
        )

        # ---- Status Bar ----
        self.lbl_message = tk.Label(
            container,
            text="Sẵn sàng — Di chuột tới mục tiêu rồi nhấn F7 hoặc bấm Ghim (3s).",
            bg=COLORS["subcard"],
            fg=COLORS["text_muted"],
            highlightbackground=COLORS["card_border"],
            highlightthickness=1,
            font=("Segoe UI", 8),
            anchor="w",
            padx=10,
            pady=5,
            height=2,
            wraplength=360,
            justify="left",
        )
        self.lbl_message.pack(fill="x", pady=(0, 8))

        # ---- Footer: Click counter + clickable Hotkey pills ----
        footer = tk.Frame(container, bg=COLORS["bg"])
        footer.pack(fill="x")

        count_group = tk.Frame(footer, bg=COLORS["bg"])
        count_group.pack(side="left")

        self.lbl_count = tk.Label(
            count_group,
            text="Đã click: 0",
            bg=COLORS["bg"],
            fg=COLORS["text_muted"],
            font=("Consolas", 9),
        )
        self.lbl_count.pack(side="left")

        self.btn_reset_count = tk.Label(
            count_group,
            text=" [Reset]",
            bg=COLORS["bg"],
            fg=COLORS["text_dim"],
            font=("Segoe UI", 8),
            cursor="hand2",
        )
        self.btn_reset_count.pack(side="left")
        self.btn_reset_count.bind("<Button-1>", lambda _e: self._reset_count())
        self.btn_reset_count.bind(
            "<Enter>", lambda _e: self.btn_reset_count.configure(fg=COLORS["text"])
        )
        self.btn_reset_count.bind(
            "<Leave>", lambda _e: self.btn_reset_count.configure(fg=COLORS["text_dim"])
        )

        hk_group = tk.Frame(footer, bg=COLORS["bg"])
        hk_group.pack(side="right")

        tk.Label(
            hk_group,
            text="Ghim:",
            bg=COLORS["bg"],
            fg=COLORS["text_dim"],
            font=("Segoe UI", 8),
        ).pack(side="left", padx=(0, 3))

        self.btn_hk_pick = tk.Label(
            hk_group,
            text=format_vk_name(self.pick_vk),
            bg=COLORS["btn_secondary"],
            fg=COLORS["text"],
            font=("Consolas", 8, "bold"),
            padx=6,
            pady=1,
            cursor="hand2",
        )
        self.btn_hk_pick.pack(side="left", padx=(0, 8))
        self.btn_hk_pick.bind("<Button-1>", lambda _e: self._begin_rebind("pick"))

        tk.Label(
            hk_group,
            text="Chạy:",
            bg=COLORS["bg"],
            fg=COLORS["text_dim"],
            font=("Segoe UI", 8),
        ).pack(side="left", padx=(0, 3))

        self.btn_hk_toggle = tk.Label(
            hk_group,
            text=format_vk_name(self.toggle_vk),
            bg=COLORS["btn_secondary"],
            fg=COLORS["text"],
            font=("Consolas", 8, "bold"),
            padx=6,
            pady=1,
            cursor="hand2",
        )
        self.btn_hk_toggle.pack(side="left")
        self.btn_hk_toggle.bind("<Button-1>", lambda _e: self._begin_rebind("toggle"))

        if self.is_admin:
            tk.Label(
                hk_group,
                text=" • Admin",
                bg=COLORS["bg"],
                fg=COLORS["success"],
                font=("Segoe UI", 8, "bold"),
            ).pack(side="left")

        # Auto-fit geometry cleanly across DPI scales
        self.root.update_idletasks()
        width = max(self.root.winfo_reqwidth() + 14, 436)
        self.lbl_message.configure(wraplength=width - 56)
        self.root.update_idletasks()
        height = self.root.winfo_reqheight()
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        pos_x = max(20, (screen_w - width) // 2)
        pos_y = max(20, (screen_h - height) // 3)
        self.root.geometry(f"{width}x{height}+{pos_x}+{pos_y}")

    def _bind_events(self) -> None:
        self.entry_interval.bind("<KeyRelease>", lambda _e: self._refresh_timing_preview())
        self.entry_jitter.bind("<KeyRelease>", lambda _e: self._refresh_timing_preview())
        self.root.bind_all("<KeyPress>", self._on_local_keypress)

    # ------------------------------------------------------------------
    # Hotkey Lifecycle, Debounce & Rebinding
    # ------------------------------------------------------------------
    def _allow_trigger(self, role: str) -> bool:
        now = time.monotonic()
        with self._debounce_lock:
            if (now - self._last_trigger[role]) < HOTKEY_DEBOUNCE_SEC:
                return False
            self._last_trigger[role] = now
            return True

    def _start_hotkey_manager(self) -> None:
        if self.hotkeys is not None:
            self.hotkeys.stop(join_timeout=0.3)
        self.hotkeys = GlobalHotkeyManager(
            pick_vk=self.pick_vk,
            toggle_vk=self.toggle_vk,
            on_pick=self._handle_hotkey_pick,
            on_toggle=self._handle_hotkey_toggle,
            on_status=lambda p, t: self._ui_queue.put(("hotkey_status", p, t)),
            on_error=lambda msg: self._ui_queue.put(("error", msg)),
        )
        self.hotkeys.start()

    def _handle_hotkey_pick(self) -> None:
        if not self._allow_trigger("pick"):
            return
        target, err = capture_target_under_cursor(ignore_pid=self.own_pid)
        self._ui_queue.put(("picked", target, err))

    def _handle_hotkey_toggle(self) -> None:
        if not self._allow_trigger("toggle"):
            return
        self._ui_queue.put(("toggle",))

    def _begin_rebind(self, role: str) -> None:
        if self.engine.is_running:
            self._set_message("Hãy dừng auto click trước khi đổi phím tắt.", "warning")
            return
        if self._rebind_role == role:
            self._cancel_rebind()
            return
        self._rebind_role = role
        if self.hotkeys is not None:
            self.hotkeys.set_paused(True)
        self._refresh_hotkey_pills()
        label = "Ghim mục tiêu" if role == "pick" else "Start / Stop"
        self._set_message(
            f"Nhấn phím mới cho '{label}' (Esc để hủy). Trên laptop có thể cần Fn + F7.",
            "info",
        )
        self.root.focus_force()

    def _cancel_rebind(self, silent: bool = False) -> None:
        self._rebind_role = None
        if self.hotkeys is not None:
            self.hotkeys.set_paused(False)
        self._refresh_hotkey_pills()
        if not silent:
            self._set_message("Đã hủy đổi phím tắt.", "muted")

    def _refresh_hotkey_pills(self) -> None:
        if self._rebind_role == "pick":
            self.btn_hk_pick.configure(text="...", bg=COLORS["accent"], fg="#ffffff")
        else:
            self.btn_hk_pick.configure(
                text=format_vk_name(self.pick_vk),
                bg=COLORS["btn_secondary"],
                fg=COLORS["text"],
            )

        if self._rebind_role == "toggle":
            self.btn_hk_toggle.configure(text="...", bg=COLORS["accent"], fg="#ffffff")
        else:
            self.btn_hk_toggle.configure(
                text=format_vk_name(self.toggle_vk),
                bg=COLORS["btn_secondary"],
                fg=COLORS["text"],
            )

    def _on_local_keypress(self, event: tk.Event) -> None:
        vk = int(getattr(event, "keycode", 0) or 0)

        # Cancel countdown with Esc
        if self._countdown_active and vk == VK_ESCAPE:
            self._cancel_pick_countdown()
            return

        # Rebinding flow
        if self._rebind_role is not None:
            if vk == VK_ESCAPE:
                self._cancel_rebind()
                return
            if vk in MEDIA_KEY_RANGE:
                self._set_message(
                    "Phím vừa bấm là phím Media (Fn lock laptop) — thử giữ Fn + F7 hoặc chọn phím khác!",
                    "warning",
                )
                return
            if vk in DISALLOWED_HOTKEY_VKS or vk <= 0:
                self._set_message(
                    "Hãy chọn phím khác (ví dụ F1–F12, Insert, Home, PgUp...).",
                    "warning",
                )
                return

            role = self._rebind_role
            other_vk = self.toggle_vk if role == "pick" else self.pick_vk
            if vk == other_vk:
                self._set_message(
                    f"Phím {format_vk_name(vk)} đang dùng cho chức năng còn lại.",
                    "warning",
                )
                return

            if role == "pick":
                self.pick_vk = vk
            else:
                self.toggle_vk = vk

            self._rebind_role = None
            self._refresh_hotkey_pills()
            self._update_controls_state()
            self._start_hotkey_manager()
            self._set_message(
                f"Đã đổi phím {'Ghim' if role == 'pick' else 'Bật/Tắt'} sang {format_vk_name(vk)}.",
                "success",
            )
            return

        # Local fallback when BG Clicker itself is focused
        focused = self.root.focus_get()
        is_entry = isinstance(focused, tk.Entry)
        is_fn_key = 0x70 <= vk <= 0x87
        if is_entry and not is_fn_key:
            return

        if vk == self.pick_vk and self._allow_trigger("pick"):
            target, err = capture_target_under_cursor(ignore_pid=self.own_pid)
            self._apply_picked_target(target, err)
        elif vk == self.toggle_vk and self._allow_trigger("toggle"):
            self.toggle_clicking()

    # ------------------------------------------------------------------
    # 3-second Countdown Target Picker (works without F7)
    # ------------------------------------------------------------------
    def _toggle_pick_countdown(self) -> None:
        if self._countdown_active:
            self._cancel_pick_countdown()
            return
        if self.engine.is_running:
            self.stop_clicking()
        self._countdown_active = True
        self._countdown_end = time.monotonic() + PICK_COUNTDOWN_SEC
        self.btn_pick_timer.configure(
            text="Hủy (3s)", bg=COLORS["warning_bg"], fg=COLORS["warning"]
        )
        if self.target_badge is not None:
            self.target_badge.configure(
                text="Đang chọn…", bg=COLORS["warning_bg"], fg=COLORS["warning"]
            )
        self._set_message(
            "Di chuột vào đúng vị trí cần click — tự động ghim sau 3 giây (Esc để hủy).",
            "info",
        )

    def _cancel_pick_countdown(self) -> None:
        self._countdown_active = False
        self.btn_pick_timer.configure(
            text="Ghim (3s)", bg=COLORS["accent_bg"], fg=COLORS["accent"]
        )
        self._render_target_card()
        self._set_message("Đã hủy chế độ ghim đếm ngược.", "muted")

    def _tick_pick_countdown(self) -> None:
        remaining = self._countdown_end - time.monotonic()
        if remaining <= 0:
            self._countdown_active = False
            self.btn_pick_timer.configure(
                text="Ghim (3s)", bg=COLORS["accent_bg"], fg=COLORS["accent"]
            )
            target, err = capture_target_under_cursor(ignore_pid=self.own_pid)
            if err or target is None:
                self._render_target_card()
            self._apply_picked_target(target, err)
            return

        sec_label = max(1, int(remaining + 0.99))
        self.btn_pick_timer.configure(text=f"Hủy ({sec_label}s)")

        preview, _ = capture_target_under_cursor(ignore_pid=self.own_pid)
        if preview is not None:
            self.lbl_win_title.configure(
                text=_truncate(preview.display_title, 44), fg=COLORS["warning"]
            )
            self.lbl_win_detail.configure(
                text=_truncate(preview.detail_line, 58), fg=COLORS["text_muted"]
            )
            self.lbl_hwnd.configure(
                text=f"0x{preview.active_hwnd:08X}", fg=COLORS["warning"]
            )
            self.lbl_coords.configure(
                text=f"({preview.active_x}, {preview.active_y})", fg=COLORS["warning"]
            )
            self.btn_hwnd_level.configure(text="")

    # ------------------------------------------------------------------
    # Main-thread Queue & Status Polling
    # ------------------------------------------------------------------
    def _poll_loop(self) -> None:
        if self._closing:
            return

        while True:
            try:
                event = self._ui_queue.get_nowait()
            except queue.Empty:
                break

            kind = event[0]
            if kind == "picked":
                if self._countdown_active:
                    self._countdown_active = False
                    self.btn_pick_timer.configure(
                        text="Ghim (3s)", bg=COLORS["accent_bg"], fg=COLORS["accent"]
                    )
                self._apply_picked_target(event[1], event[2])
            elif kind == "toggle":
                self.toggle_clicking()
            elif kind == "stopped":
                self._on_engine_stopped(event[1])
            elif kind == "hotkey_status":
                self._hotkey_status = (event[1], event[2])
                busy: list[str] = []
                if not event[1]:
                    busy.append(format_vk_name(self.pick_vk))
                if not event[2] and self.toggle_vk != self.pick_vk:
                    busy.append(format_vk_name(self.toggle_vk))
                if busy:
                    names = ", ".join(busy)
                    self._set_message(
                        f"Phím {names} trùng app khác — đã bật đọc phím trực tiếp (bấm vào tên phím ở dưới để đổi).",
                        "muted",
                    )
            elif kind == "error":
                self._set_message(event[1], "danger")

        if self._countdown_active:
            self._tick_pick_countdown()

        count = self.engine.click_count
        if count != self._last_count_shown:
            self._last_count_shown = count
            self.lbl_count.configure(text=f"Đã click: {count:,}")

        now = time.monotonic()
        if (
            self.target is not None
            and not self._target_closed
            and not self._countdown_active
            and not self.engine.is_running
            and (now - self._last_validity_check) >= 0.75
        ):
            self._last_validity_check = now
            if not is_window_valid(self.target.active_hwnd):
                self._mark_target_closed()
                self._set_message(
                    f"Cửa sổ mục tiêu đã bị đóng — Nhấn {format_vk_name(self.pick_vk)} hoặc Ghim (3s) để chọn lại.",
                    "warning",
                )

        self.root.after(25, self._poll_loop)

    # ------------------------------------------------------------------
    # Target Rendering & Actions
    # ------------------------------------------------------------------
    def _flash_target_card(self, color: str) -> None:
        if self._flash_after_id is not None:
            try:
                self.root.after_cancel(self._flash_after_id)
            except tk.TclError:
                pass
        self.target_card_outer.configure(highlightbackground=color)
        self._flash_after_id = self.root.after(
            320,
            lambda: self.target_card_outer.configure(
                highlightbackground=COLORS["card_border"]
            ),
        )

    def _render_target_card(self) -> None:
        pick_lbl = format_vk_name(self.pick_vk)
        if self.target is None:
            self.lbl_win_title.configure(
                text="Chưa ghim cửa sổ nào", fg=COLORS["text_dim"]
            )
            self.lbl_win_detail.configure(
                text=f"Di chuột đến app cần click rồi nhấn {pick_lbl} (hoặc bấm Ghim 3s)",
                fg=COLORS["text_muted"],
            )
            self.lbl_hwnd.configure(text="—", fg=COLORS["text"])
            self.lbl_coords.configure(text="—", fg=COLORS["text"])
            self.btn_hwnd_level.configure(text="")
            if self.target_badge is not None:
                self.target_badge.configure(
                    text="Chờ ghim", bg=COLORS["idle_bg"], fg=COLORS["text_muted"]
                )
            return

        t = self.target
        self.lbl_win_title.configure(
            text=_truncate(t.display_title, 44), fg=COLORS["text"]
        )
        self.lbl_win_detail.configure(
            text=_truncate(t.detail_line, 58), fg=COLORS["text_muted"]
        )
        self.lbl_hwnd.configure(
            text=f"0x{t.active_hwnd:08X}",
            fg=COLORS["text_dim"] if self._target_closed else COLORS["accent"],
        )
        self.lbl_coords.configure(
            text=f"({t.active_x}, {t.active_y})", fg=COLORS["text"]
        )
        if t.is_child:
            level_txt = "[Root ⇄]" if t.use_root else "[Child ⇄]"
            self.btn_hwnd_level.configure(text=level_txt, fg=COLORS["accent"])
        else:
            self.btn_hwnd_level.configure(text="")

        if self.target_badge is not None:
            if self._target_closed:
                self.target_badge.configure(
                    text="Đã đóng", bg=COLORS["danger_bg"], fg=COLORS["danger"]
                )
            else:
                self.target_badge.configure(
                    text="Đã ghim", bg=COLORS["success_bg"], fg=COLORS["success"]
                )

    def _toggle_child_root(self) -> None:
        if self.target is None or not self.target.is_child or self.engine.is_running:
            return
        self.target = self.target.with_use_root(not self.target.use_root)
        self._render_target_card()
        mode = "Root (cửa sổ cha)" if self.target.use_root else "Child (khung con)"
        self._set_message(
            f"Đã chuyển đích sang {mode}: 0x{self.target.active_hwnd:X} ({self.target.active_x}, {self.target.active_y}). Bấm Test 1 để thử.",
            "info",
        )

    def _toggle_topmost(self) -> None:
        self.root.attributes("-topmost", bool(self.topmost_var.get()))

    def _on_jitter_toggle(self) -> None:
        self._update_controls_state()
        self._refresh_timing_preview()

    def _reset_count(self) -> None:
        self.engine.reset_click_count()
        self._last_count_shown = 0
        self.lbl_count.configure(text="Đã click: 0")

    def _parse_timing(self) -> tuple[Optional[int], bool, Optional[int], Optional[str]]:
        raw_interval = self.interval_var.get().strip()
        try:
            interval_ms = int(raw_interval)
        except ValueError:
            return None, False, None, "Interval phải là số nguyên (ms)."

        if interval_ms < MIN_INTERVAL_MS:
            return (
                None,
                False,
                None,
                f"Interval tối thiểu là {MIN_INTERVAL_MS} ms (vì giữ nút 15–20 ms).",
            )
        if interval_ms > MAX_INTERVAL_MS:
            return None, False, None, f"Interval tối đa là {MAX_INTERVAL_MS:,} ms."

        jitter_on = bool(self.jitter_enabled_var.get())
        jitter_ms = 0
        if jitter_on:
            raw_jitter = self.jitter_var.get().strip()
            try:
                jitter_ms = int(raw_jitter)
            except ValueError:
                return None, jitter_on, None, "Random jitter phải là số nguyên ≥ 0 (ms)."
            if jitter_ms < 0:
                return None, jitter_on, None, "Random jitter không được âm."
            if jitter_ms > MAX_INTERVAL_MS:
                return None, jitter_on, None, "Random jitter quá lớn."

        return interval_ms, jitter_on, jitter_ms, None

    def _refresh_timing_preview(self) -> None:
        raw_interval = self.interval_var.get().strip()
        try:
            interval_ms = int(raw_interval)
        except ValueError:
            self.lbl_cps.configure(text="Không hợp lệ", fg=COLORS["danger"])
            self.lbl_jitter_range.configure(
                text="Tắt" if not self.jitter_enabled_var.get() else "—",
                fg=COLORS["text_dim"],
            )
            return

        if interval_ms < MIN_INTERVAL_MS or interval_ms > MAX_INTERVAL_MS:
            self.lbl_cps.configure(
                text=f"({MIN_INTERVAL_MS}–{MAX_INTERVAL_MS:,})", fg=COLORS["warning"]
            )
        else:
            cps = 1000.0 / interval_ms
            self.lbl_cps.configure(text=f"~{cps:.1f} click/s", fg=COLORS["text_muted"])

        if not self.jitter_enabled_var.get():
            self.lbl_jitter_range.configure(text="Tắt", fg=COLORS["text_dim"])
            return

        raw_jitter = self.jitter_var.get().strip()
        try:
            jitter_ms = int(raw_jitter)
            if jitter_ms < 0:
                raise ValueError
        except ValueError:
            self.lbl_jitter_range.configure(text="Không hợp lệ", fg=COLORS["danger"])
            return

        low = max(MIN_INTERVAL_MS, interval_ms - jitter_ms)
        high = interval_ms + jitter_ms
        self.lbl_jitter_range.configure(
            text=f"{low} – {high} ms", fg=COLORS["text_muted"]
        )

    def _apply_picked_target(
        self, target: Optional[TargetInfo], err: Optional[str]
    ) -> None:
        if err or target is None:
            self._flash_target_card(COLORS["warning"])
            self._set_message(err or "Không ghim được cửa sổ.", "warning")
            return

        was_running = self.engine.is_running
        if was_running:
            self.engine.stop()

        self.target = target
        self._target_closed = False
        self._last_validity_check = time.monotonic()
        self._render_target_card()
        self._flash_target_card(COLORS["success"])
        self._set_status_pill("stopped")
        self._update_controls_state()

        toggle_lbl = format_vk_name(self.toggle_vk)
        if was_running:
            self._set_message(
                f"Đã dừng & ghim mục tiêu mới 0x{target.active_hwnd:X}. Nhấn {toggle_lbl} để chạy.",
                "info",
            )
        else:
            self._set_message(
                f"Đã ghim 0x{target.active_hwnd:X} tại ({target.active_x}, {target.active_y}). Nhấn {toggle_lbl} hoặc Test 1.",
                "success",
            )

    def _mark_target_closed(self) -> None:
        self._target_closed = True
        self._render_target_card()
        self._set_status_pill("closed")

    def toggle_clicking(self) -> None:
        if self.engine.is_running:
            self.stop_clicking()
        else:
            self.start_clicking()

    def start_clicking(self) -> None:
        if self._countdown_active:
            self._cancel_pick_countdown()

        if self.target is None:
            self._set_message(
                f"Chưa có cửa sổ mục tiêu — Di chuột tới app rồi nhấn {format_vk_name(self.pick_vk)} hoặc bấm Ghim (3s).",
                "warning",
            )
            return

        if not is_window_valid(self.target.active_hwnd):
            self._mark_target_closed()
            self._set_message(
                f"Cửa sổ mục tiêu đã bị đóng — Nhấn {format_vk_name(self.pick_vk)} để ghim cửa sổ mới.",
                "warning",
            )
            return

        interval_ms, jitter_on, jitter_ms, err = self._parse_timing()
        if err or interval_ms is None or jitter_ms is None:
            self._set_message(err or "Thông số thời gian không hợp lệ.", "warning")
            return

        started = self.engine.start(
            target=self.target,
            interval_ms=interval_ms,
            jitter_enabled=jitter_on,
            jitter_ms=jitter_ms,
            send_mousemove=bool(self.send_mousemove_var.get()),
            simulate_active=bool(self.simulate_active_var.get()),
            on_stopped=lambda reason: self._ui_queue.put(("stopped", reason)),
        )
        if not started:
            self._mark_target_closed()
            self._set_message(
                "Không thể chạy — Cửa sổ mục tiêu không còn tồn tại.", "warning"
            )
            return

        self._set_status_pill("running")
        self._update_controls_state()
        jitter_txt = f" (±{jitter_ms} ms)" if (jitter_on and jitter_ms > 0) else ""
        if is_window_minimized(self.target.root_hwnd):
            self._set_message(
                f"Đang chạy ({interval_ms} ms{jitter_txt}) — Lưu ý: cửa sổ đang thu nhỏ, nên mở ở nền.",
                "warning",
            )
        else:
            self._set_message(
                f"Đang click nền mỗi {interval_ms} ms{jitter_txt} vào ({self.target.active_x}, {self.target.active_y}).",
                "success",
            )

    def stop_clicking(self) -> None:
        self.engine.stop()
        self._set_status_pill("stopped")
        self._update_controls_state()
        self._set_message("Đã dừng auto click.", "muted")

    def send_single_test_click(self) -> None:
        if self.engine.is_running:
            return
        if self.target is None:
            self._set_message(
                f"Hãy nhấn {format_vk_name(self.pick_vk)} hoặc Ghim (3s) trước khi Test.",
                "warning",
            )
            return
        if not is_window_valid(self.target.active_hwnd):
            self._mark_target_closed()
            self._set_message("Cửa sổ mục tiêu đã bị đóng.", "warning")
            return

        target = self.target
        send_mm = bool(self.send_mousemove_var.get())
        sim_act = bool(self.simulate_active_var.get())

        def _do_test() -> None:
            ok, reason = post_background_click(
                target.active_hwnd,
                target.active_x,
                target.active_y,
                send_mousemove=send_mm,
                simulate_active=sim_act,
                root_hwnd=target.root_hwnd,
            )
            if ok:
                self.engine.increment_click_count()
                self._ui_queue.put(("stopped", "test_ok"))
            else:
                self._ui_queue.put(("stopped", f"test_fail:{reason}"))

        threading.Thread(target=_do_test, name="BGClickerTest", daemon=True).start()

    def _on_engine_stopped(self, reason: str) -> None:
        if reason == "test_ok":
            if self.target is not None:
                self._set_message(
                    f"Đã gửi 1 click test tới 0x{self.target.active_hwnd:X} ({self.target.active_x}, {self.target.active_y}).",
                    "info",
                )
            return

        if reason.startswith("test_fail:"):
            reason = reason[len("test_fail:") :]

        if self.engine.is_running:
            return

        self._update_controls_state()

        if reason == "manual":
            if not self._target_closed:
                self._set_status_pill("stopped")
        elif reason == "closed":
            self._mark_target_closed()
            self._set_message(
                "Đã tự động dừng — Cửa sổ mục tiêu đã bị đóng!", "warning"
            )
        elif reason == "access_denied":
            self._set_status_pill("stopped")
            self._set_message(
                "Bị chặn quyền (UIPI, error 5) — Cửa sổ mục tiêu chạy quyền Admin. Hãy mở BG Clicker bằng Run as Administrator.",
                "danger",
            )
        else:
            self._set_status_pill("stopped")
            self._set_message(f"Đã dừng do lỗi gửi click ({reason}).", "danger")

    # ------------------------------------------------------------------
    # Visual State Helpers
    # ------------------------------------------------------------------
    def _set_status_pill(self, state: str) -> None:
        if state == "running":
            self.status_pill.configure(
                text="● Đang chạy", bg=COLORS["success_bg"], fg=COLORS["success"]
            )
        elif state == "closed":
            self.status_pill.configure(
                text="● Đã đóng", bg=COLORS["warning_bg"], fg=COLORS["warning"]
            )
        else:
            self.status_pill.configure(
                text="● Đang dừng", bg=COLORS["idle_bg"], fg=COLORS["text_muted"]
            )

    def _set_message(self, text: str, level: str = "muted") -> None:
        fg_map = {
            "muted": COLORS["text_muted"],
            "info": COLORS["text"],
            "success": COLORS["success"],
            "warning": COLORS["warning"],
            "danger": COLORS["danger"],
        }
        self.lbl_message.configure(text=text, fg=fg_map.get(level, COLORS["text_muted"]))

    def _update_controls_state(self) -> None:
        running = self.engine.is_running
        toggle_lbl = format_vk_name(self.toggle_vk)
        if running:
            self.btn_toggle.configure(
                text=f"■  Stop ({toggle_lbl})",
                bg=COLORS["danger"],
                activebackground=COLORS["danger_hover"],
            )
            self.btn_test.configure(state="disabled")
            self.btn_pick_timer.configure(state="disabled")
            self.entry_interval.configure(state="disabled")
            self.cb_jitter.configure(state="disabled")
            self.entry_jitter.configure(state="disabled")
            self.cb_mousemove.configure(state="disabled")
            self.cb_active.configure(state="disabled")
        else:
            self.btn_toggle.configure(
                text=f"▶  Start ({toggle_lbl})",
                bg=COLORS["accent"],
                activebackground=COLORS["accent_hover"],
            )
            self.btn_test.configure(state="normal")
            self.btn_pick_timer.configure(state="normal")
            self.entry_interval.configure(state="normal")
            self.cb_jitter.configure(state="normal")
            self.cb_mousemove.configure(state="normal")
            self.cb_active.configure(state="normal")
            jitter_state = "normal" if self.jitter_enabled_var.get() else "disabled"
            self.entry_jitter.configure(state=jitter_state)

    def on_close(self) -> None:
        if self._closing:
            return
        self._closing = True
        self._countdown_active = False
        self.engine.stop(join_timeout=0.3)
        if self.hotkeys is not None:
            self.hotkeys.stop(join_timeout=0.3)
        try:
            self.root.destroy()
        except tk.TclError:
            pass


def main() -> None:
    enable_dpi_awareness()
    root = tk.Tk()
    BGClickerApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
