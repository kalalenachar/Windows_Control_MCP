"""Floating status HUD, low-level user input lock, hotkey pause/resume, and window guard."""

from __future__ import annotations

import atexit
import ctypes
from ctypes import wintypes
import threading
import time
import tkinter as tk
from typing import Any

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

# Hook & window constants
WH_KEYBOARD_LL = 13
WH_MOUSE_LL = 14
WM_KEYDOWN = 0x0100
WM_SYSKEYDOWN = 0x0104
LLKHF_INJECTED = 0x10
LLKHF_LOWER_IL_INJECTED = 0x02
LLKHF_UP = 0x80
LLMHF_INJECTED = 0x01
LLMHF_LOWER_IL_INJECTED = 0x02

VK_CONTROL = 0x11
VK_MENU = 0x12
VK_SPACE = 0x20
MODIFIER_VKS = {0x10, 0x11, 0x12, 0x5B, 0x5C, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5}

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
WDA_EXCLUDEFROMCAPTURE = 0x00000011

SW_RESTORE = 9


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("pt", wintypes.POINT),
        ("mouseData", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)

user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
user32.SetWindowsHookExW.restype = wintypes.HHOOK
user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
user32.CallNextHookEx.restype = ctypes.c_ssize_t
user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
user32.UnhookWindowsHookEx.restype = wintypes.BOOL
user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
user32.SetWindowDisplayAffinity.restype = wintypes.BOOL


def get_foreground_window_title() -> str:
    """Return the title of the current foreground window."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return ""
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value


def activate_window_by_substring(title_substring: str) -> str:
    """Reliably bring the first visible matching window to the foreground."""
    needle = title_substring.strip().lower()
    if not needle:
        raise ValueError("title_substring must not be empty.")

    matched: list[tuple[int, str]] = []
    enum_proc_t = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

    def _enum_cb(hwnd: int, _lparam: int) -> bool:
        if user32.IsWindowVisible(hwnd):
            length = user32.GetWindowTextLengthW(hwnd)
            if length > 0:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                if needle in buf.value.lower():
                    matched.append((hwnd, buf.value))
        return True

    user32.EnumWindows(enum_proc_t(_enum_cb), 0)
    if not matched:
        raise ValueError(f"No visible window found matching {title_substring!r}.")

    hwnd, title = matched[0]
    fg = user32.GetForegroundWindow()
    fg_tid = user32.GetWindowThreadProcessId(fg, None) if fg else 0
    cur_tid = kernel32.GetCurrentThreadId()
    attached = False
    try:
        if fg_tid and fg_tid != cur_tid:
            attached = bool(user32.AttachThreadInput(cur_tid, fg_tid, True))
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)
        user32.SetForegroundWindow(hwnd)
        user32.BringWindowToTop(hwnd)
    finally:
        if attached:
            user32.AttachThreadInput(cur_tid, fg_tid, False)
    time.sleep(0.12)
    return title


class DesktopGuardHUD:
    """Manages floating status HUD, physical input lock hooks, hotkeys, and window safety."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._state = "IDLE"  # IDLE | LOCKED | PAUSED | DONE
        self._title = "Desktop Control"
        self._step_text = ""
        self._detail = ""
        self._current_step = 0
        self._total_steps = 0
        self._target_window: str | None = None
        self._implicit_session = False
        self._explicit_active = False
        self._idle_timeout = 90.0
        self._last_activity = time.monotonic()
        self._paused_at = 0.0
        self._done_until = 0.0
        self._visible = False
        self._stop_event = threading.Event()
        self._ready_event = threading.Event()
        self._state_changed = threading.Event()

        self._hk_kbd = None
        self._hk_mouse = None
        self._kbd_cb_ref = None
        self._mouse_cb_ref = None
        self._phys_ctrl = False
        self._phys_alt = False

        self._ui_thread = threading.Thread(target=self._run_ui_and_hooks, daemon=True)
        self._ui_thread.start()
        self._ready_event.wait(timeout=3.0)
        atexit.register(self.shutdown)

    def _run_ui_and_hooks(self) -> None:
        root = tk.Tk()
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.configure(bg="#141824")

        screen_w = root.winfo_screenwidth()
        screen_h = root.winfo_screenheight()
        box_w, box_h = 370, 134
        pos_x = max(12, screen_w - box_w - 18)
        pos_y = max(12, screen_h - box_h - 68)
        root.geometry(f"{box_w}x{box_h}+{pos_x}+{pos_y}")

        # Outer border frame
        border = tk.Frame(root, bg="#e11d48", bd=0, padx=2, pady=2)
        border.pack(fill="both", expand=True)
        panel = tk.Frame(border, bg="#141824", padx=12, pady=8)
        panel.pack(fill="both", expand=True)

        header_lbl = tk.Label(
            panel,
            text="🔒 AGENT WORKING — INPUT LOCKED",
            bg="#141824",
            fg="#fda4af",
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        )
        header_lbl.pack(fill="x")

        title_lbl = tk.Label(
            panel,
            text="Desktop Control",
            bg="#141824",
            fg="#f8fafc",
            font=("Segoe UI", 10, "bold"),
            anchor="w",
        )
        title_lbl.pack(fill="x", pady=(2, 0))

        step_lbl = tk.Label(
            panel,
            text="",
            bg="#141824",
            fg="#cbd5e1",
            font=("Segoe UI", 9),
            anchor="w",
        )
        step_lbl.pack(fill="x", pady=(2, 4))

        bar_bg = tk.Canvas(panel, height=6, bg="#262c3d", highlightthickness=0)
        bar_bg.pack(fill="x", pady=(0, 5))
        bar_fill = bar_bg.create_rectangle(0, 0, 0, 6, fill="#38bdf8", width=0)

        hint_lbl = tk.Label(
            panel,
            text="Unlock: Ctrl+Alt+U  |  Toggle: Ctrl+Alt+Space  |  Lock: Ctrl+Alt+L",
            bg="#141824",
            fg="#94a3b8",
            font=("Segoe UI", 8),
            anchor="w",
        )
        hint_lbl.pack(fill="x")

        root.update_idletasks()
        hwnd = user32.GetParent(root.winfo_id()) or root.winfo_id()
        ex_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        user32.SetWindowLongW(
            hwnd,
            GWL_EXSTYLE,
            ex_style | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
        )
        user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)
        root.withdraw()

        @HOOKPROC
        def _kbd_proc(n_code: int, w_param: int, l_param: int) -> int:
            if n_code >= 0:
                kb = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                is_injected = bool(kb.flags & (LLKHF_INJECTED | LLKHF_LOWER_IL_INJECTED))
                if not is_injected:
                    is_up = bool(kb.flags & LLKHF_UP)
                    vk = kb.vkCode
                    if vk in (0x11, 0xA2, 0xA3):  # Ctrl / LCtrl / RCtrl
                        self._phys_ctrl = not is_up
                    elif vk in (0x12, 0xA4, 0xA5):  # Alt / LAlt / RAlt
                        self._phys_alt = not is_up

                    is_keydown = (not is_up) and (w_param in (WM_KEYDOWN, WM_SYSKEYDOWN))
                    if is_keydown:
                        ctrl = self._phys_ctrl or bool(user32.GetAsyncKeyState(VK_CONTROL) & 0x8000)
                        alt = self._phys_alt or bool(user32.GetAsyncKeyState(VK_MENU) & 0x8000)
                        if ctrl and alt:
                            if vk == VK_SPACE:
                                self._toggle_pause_from_hook()
                                return 1
                            if vk == ord("U"):
                                self._set_paused_from_hook(True)
                                return 1
                            if vk == ord("L"):
                                self._set_paused_from_hook(False)
                                return 1
                    with self._lock:
                        locked = self._state == "LOCKED"
                    if locked:
                        # Never trap modifier key releases so Ctrl/Alt don't stick.
                        if is_up and vk in MODIFIER_VKS:
                            return user32.CallNextHookEx(self._hk_kbd, n_code, w_param, l_param)
                        return 1
            return user32.CallNextHookEx(self._hk_kbd, n_code, w_param, l_param)

        @HOOKPROC
        def _mouse_proc(n_code: int, w_param: int, l_param: int) -> int:
            if n_code >= 0:
                ms = ctypes.cast(l_param, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
                is_injected = bool(ms.flags & (LLMHF_INJECTED | LLMHF_LOWER_IL_INJECTED))
                if not is_injected:
                    with self._lock:
                        locked = self._state == "LOCKED"
                    if locked:
                        return 1
            return user32.CallNextHookEx(self._hk_mouse, n_code, w_param, l_param)

        self._kbd_cb_ref = _kbd_proc
        self._mouse_cb_ref = _mouse_proc
        self._hk_kbd = user32.SetWindowsHookExW(WH_KEYBOARD_LL, _kbd_proc, None, 0)
        self._hk_mouse = user32.SetWindowsHookExW(WH_MOUSE_LL, _mouse_proc, None, 0)
        self._ready_event.set()

        def _refresh() -> None:
            if self._stop_event.is_set():
                root.destroy()
                return

            now = time.monotonic()
            with self._lock:
                if self._state == "LOCKED" and (now - self._last_activity) > self._idle_timeout:
                    self._state = "DONE"
                    self._step_text = "Auto-unlocked (idle timeout)"
                    self._detail = ""
                    self._done_until = now + 2.5
                    self._state_changed.set()

                if self._state == "DONE" and now >= self._done_until:
                    self._state = "IDLE"

                state = self._state
                title = self._title
                step_text = self._step_text
                detail = self._detail
                cur = self._current_step
                tot = self._total_steps
                paused_secs = max(0, int(now - self._paused_at)) if state == "PAUSED" else 0

            if state == "IDLE":
                if self._visible:
                    root.withdraw()
                    self._visible = False
            else:
                if not self._visible:
                    root.deiconify()
                    root.attributes("-topmost", True)
                    self._visible = True

                if state == "LOCKED":
                    border.configure(bg="#e11d48")
                    header_lbl.configure(text="🔒 AGENT WORKING — INPUT LOCKED", fg="#fda4af")
                    fill_color = "#38bdf8"
                elif state == "PAUSED":
                    border.configure(bg="#f59e0b")
                    header_lbl.configure(
                        text=f"⏸ PAUSED ({paused_secs}s) — USER UNLOCKED", fg="#fcd34d"
                    )
                    fill_color = "#f59e0b"
                else:  # DONE
                    border.configure(bg="#10b981")
                    header_lbl.configure(text="✅ COMPLETED — INPUT UNLOCKED", fg="#6ee7b7")
                    fill_color = "#10b981"

                prefix = f"[{cur}/{tot}] " if tot > 0 and cur > 0 else ""
                line = f"{prefix}{step_text}".strip()
                if detail:
                    line = f"{line} — {detail}" if line else detail
                if len(line) > 54:
                    line = line[:51] + "..."
                title_lbl.configure(text=title[:44])
                step_lbl.configure(text=line or ("Working..." if state == "LOCKED" else ""))

                bar_w = bar_bg.winfo_width() or (box_w - 28)
                if tot > 0 and cur > 0:
                    pct = min(1.0, max(0.0, cur / tot))
                    bar_bg.coords(bar_fill, 0, 0, int(bar_w * pct), 6)
                elif state == "DONE":
                    bar_bg.coords(bar_fill, 0, 0, bar_w, 6)
                else:
                    # Subtle indeterminate pulse when total_steps is not set
                    pos = int(((now * 1.4) % 1.0) * (bar_w - 60))
                    bar_bg.coords(bar_fill, pos, 0, pos + 60, 6)
                bar_bg.itemconfig(bar_fill, fill=fill_color)

            root.after(100, _refresh)

        root.after(100, _refresh)
        root.mainloop()

        if self._hk_kbd:
            user32.UnhookWindowsHookEx(self._hk_kbd)
            self._hk_kbd = None
        if self._hk_mouse:
            user32.UnhookWindowsHookEx(self._hk_mouse)
            self._hk_mouse = None

    def _toggle_pause_from_hook(self) -> None:
        with self._lock:
            if self._state == "LOCKED":
                self._state = "PAUSED"
                self._paused_at = time.monotonic()
                self._state_changed.set()
            elif self._state == "PAUSED":
                self._state = "LOCKED"
                self._last_activity = time.monotonic()
                self._state_changed.set()

    def _set_paused_from_hook(self, pause: bool) -> None:
        with self._lock:
            if pause and self._state == "LOCKED":
                self._state = "PAUSED"
                self._paused_at = time.monotonic()
                self._state_changed.set()
            elif not pause and self._state == "PAUSED":
                self._state = "LOCKED"
                self._last_activity = time.monotonic()
                self._state_changed.set()

    def shutdown(self) -> None:
        with self._lock:
            self._state = "IDLE"
        self._stop_event.set()
        self._state_changed.set()

    def begin_task(
        self,
        title: str,
        total_steps: int = 0,
        target_window: str | None = None,
        lock_input: bool = True,
        idle_timeout_seconds: float = 90.0,
    ) -> dict[str, Any]:
        with self._lock:
            self._title = title.strip() or "Desktop Task"
            self._total_steps = max(0, total_steps)
            self._current_step = 0
            self._step_text = "Starting..."
            self._detail = ""
            self._target_window = target_window.strip() if target_window else None
            self._implicit_session = False
            self._explicit_active = True
            self._idle_timeout = max(10.0, min(300.0, idle_timeout_seconds))
            self._last_activity = time.monotonic()
            self._state = "LOCKED" if lock_input else "PAUSED"
            if not lock_input:
                self._paused_at = self._last_activity
            self._state_changed.set()
        return self.get_status()

    def update_progress(
        self,
        step_text: str,
        current_step: int = 0,
        total_steps: int = 0,
        detail: str = "",
    ) -> dict[str, Any]:
        with self._lock:
            self._last_activity = time.monotonic()
            if self._explicit_active and self._state in ("IDLE", "DONE"):
                # Re-arm lock if explicit session hit idle timeout between agent turns
                self._state = "LOCKED"
                self._state_changed.set()
            if step_text:
                self._step_text = step_text.strip()
            if current_step > 0:
                self._current_step = current_step
            if total_steps > 0:
                self._total_steps = total_steps
            self._detail = detail.strip()
        return self.get_status()

    def end_task(self, summary: str = "Completed") -> dict[str, Any]:
        with self._lock:
            self._state = "DONE"
            self._step_text = summary.strip() or "Completed"
            self._detail = ""
            self._target_window = None
            self._explicit_active = False
            self._implicit_session = False
            self._done_until = time.monotonic() + 2.5
            self._state_changed.set()
        return self.get_status()

    def set_target_window(self, title_substring: str | None) -> None:
        with self._lock:
            self._target_window = title_substring.strip() if title_substring else None

    def touch_activity(self) -> None:
        with self._lock:
            self._last_activity = time.monotonic()

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            now = time.monotonic()
            paused_for = round(now - self._paused_at, 2) if self._state == "PAUSED" else 0.0
            return {
                "state": self._state,
                "title": self._title,
                "step_text": self._step_text,
                "detail": self._detail,
                "current_step": self._current_step,
                "total_steps": self._total_steps,
                "target_window": self._target_window,
                "paused_seconds": paused_for,
                "foreground_window": get_foreground_window_title(),
            }

    def wait_if_paused(self, min_gap_seconds: float = 10.0, max_wait_seconds: float = 50.0) -> dict[str, Any]:
        """Block while user has unlocked input, giving them at least min_gap_seconds unless re-locked."""
        start_wait = time.monotonic()
        while True:
            with self._lock:
                state = self._state
                paused_at = self._paused_at
            if state != "PAUSED":
                return self.get_status()
            now = time.monotonic()
            elapsed_wait = now - start_wait
            elapsed_pause = now - paused_at
            # Keep waiting at least until min_gap_seconds or user re-locks, up to max_wait_seconds
            if elapsed_wait >= max_wait_seconds and elapsed_pause >= min_gap_seconds:
                return self.get_status()
            self._state_changed.wait(timeout=0.2)
            self._state_changed.clear()

    def before_input_action(self, action_desc: str) -> None:
        """Ensure session lock, pause-wait if user unlocked, and verify target window."""
        with self._lock:
            if self._state in ("IDLE", "DONE"):
                if not self._explicit_active:
                    # Implicit session safety net when agent uses mouse/keyboard directly
                    self._title = "Desktop Control"
                    self._step_text = action_desc
                    self._detail = ""
                    self._current_step = 0
                    self._total_steps = 0
                    self._implicit_session = True
                    self._idle_timeout = 20.0
                self._state = "LOCKED"
            self._last_activity = time.monotonic()
            if self._implicit_session:
                self._step_text = action_desc

        # If user unlocked, wait for re-lock (respecting at least 10s grace window unless re-locked sooner)
        status = self.wait_if_paused(min_gap_seconds=10.0, max_wait_seconds=45.0)
        if status["state"] == "PAUSED":
            raise RuntimeError(
                f"PAUSED_BY_USER: Input is unlocked by user ({status['paused_seconds']}s elapsed). "
                "Do not send input; call wait_if_paused() until the user re-locks with Ctrl+Alt+L."
            )

        with self._lock:
            self._last_activity = time.monotonic()
            target = self._target_window

        if target:
            fg = get_foreground_window_title()
            if target.lower() not in fg.lower():
                activate_window_by_substring(target)
                fg_after = get_foreground_window_title()
                if target.lower() not in fg_after.lower():
                    raise RuntimeError(
                        f"TARGET_WINDOW_MISMATCH: Foreground window is {fg_after!r}, "
                        f"expected {target!r}. Refused action {action_desc!r} for safety."
                    )
