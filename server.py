"""Local Windows desktop mouse, keyboard, window, and screenshot MCP server."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import io
from typing import Any

from mcp.server.mcpserver import Image, MCPServer
import pyautogui
import pygetwindow as gw

from guard_hud import DesktopGuardHUD, activate_window_by_substring


def _enable_dpi_awareness() -> None:
    """Ensure coordinates and screenshots share physical screen pixels on Windows."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


_enable_dpi_awareness()

pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.05

VALID_MOUSE_BUTTONS = {"left", "right", "middle"}

_INSTRUCTIONS = (
    "Follow this 6-step protocol for every desktop automation task: "
    "1) Set Final Goal (exact measurable outcome). "
    "2) Plan Shortest Path with minimal mouse/keyboard activity (prefer CLI/file/batch alternatives and shortcuts over repetitive clicks). "
    "3) List Steps Smartly (3-8 ordered steps). "
    "4) Lock Mouse & Keyboard via begin_desktop_task(title, total_steps, target_window, lock_input=True) and update progress with update_desktop_progress; if user unlocks via Ctrl+Alt+U/Space, pause safely (>=10s or until Ctrl+Alt+L) without aborting. "
    "5) Test Goal Reached and Fulfilled (verify outputs on disk/screen independently). "
    "6) Clean Up & Release Mouse & Keyboard: inspect windows you opened during the task and close any that are no longer needed (never close pre-existing user windows), then call end_desktop_task(summary) before finishing."
)

mcp = MCPServer(
    "desktop-control",
    title="Windows Control MCP",
    description="Guarded Windows desktop automation with floating HUD, input lock, and hotkey pause/resume.",
    instructions=_INSTRUCTIONS,
)
_guard: DesktopGuardHUD | None = None


def _get_guard() -> DesktopGuardHUD:
    global _guard
    if _guard is None:
        _guard = DesktopGuardHUD()
    return _guard


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", _MOUSEINPUT),
        ("ki", _KEYBDINPUT),
        ("hi", _HARDWAREINPUT),
    ]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("union", _INPUT_UNION)]


def _send_unicode_char(char: str) -> None:
    """Send a single Unicode character on Windows via SendInput (UTF-16 code units)."""
    keyeventf_unicode = 0x0004
    keyeventf_keyup = 0x0002
    input_keyboard = 1
    utf16 = char.encode("utf-16-le")
    events: list[_INPUT] = []
    for i in range(0, len(utf16), 2):
        code_unit = int.from_bytes(utf16[i : i + 2], "little")
        events.append(
            _INPUT(
                type=input_keyboard,
                union=_INPUT_UNION(
                    ki=_KEYBDINPUT(
                        wVk=0, wScan=code_unit, dwFlags=keyeventf_unicode, time=0, dwExtraInfo=None
                    )
                ),
            )
        )
        events.append(
            _INPUT(
                type=input_keyboard,
                union=_INPUT_UNION(
                    ki=_KEYBDINPUT(
                        wVk=0,
                        wScan=code_unit,
                        dwFlags=keyeventf_unicode | keyeventf_keyup,
                        time=0,
                        dwExtraInfo=None,
                    )
                ),
            )
        )
    arr = (_INPUT * len(events))(*events)
    sent = ctypes.windll.user32.SendInput(len(events), arr, ctypes.sizeof(_INPUT))
    if sent != len(events):
        raise RuntimeError(f"SendInput sent {sent}/{len(events)} events (error={ctypes.GetLastError()})")


def _validate_button(button: str) -> str:
    normalized = button.lower().strip()
    if normalized not in VALID_MOUSE_BUTTONS:
        raise ValueError(f"Unsupported mouse button {button!r}; expected one of {sorted(VALID_MOUSE_BUTTONS)}")
    return normalized


def _validate_keys(keys: list[str]) -> list[str]:
    normalized = [k.lower().strip() for k in keys]
    invalid = [k for k in normalized if k not in pyautogui.KEYBOARD_KEYS]
    if invalid:
        raise ValueError(f"Unsupported key name(s): {invalid}")
    return normalized


@mcp.tool()
def begin_desktop_task(
    title: str,
    total_steps: int = 0,
    target_window: str | None = None,
    lock_input: bool = True,
    idle_timeout_seconds: float = 60.0,
) -> dict[str, Any]:
    """Start a guarded desktop automation session: shows the floating progress HUD, locks user mouse/keyboard (unlock with Ctrl+Alt+U or Ctrl+Alt+Space; re-lock with Ctrl+Alt+L), and guards against acting on the wrong window if target_window is set. Always call end_desktop_task when finished."""
    return _get_guard().begin_task(
        title=title,
        total_steps=total_steps,
        target_window=target_window,
        lock_input=lock_input,
        idle_timeout_seconds=idle_timeout_seconds,
    )


@mcp.tool()
def update_desktop_progress(
    step_text: str,
    current_step: int = 0,
    total_steps: int = 0,
    detail: str = "",
) -> dict[str, Any]:
    """Update the floating progress HUD text/step counter and refresh the lock watchdog."""
    return _get_guard().update_progress(
        step_text=step_text,
        current_step=current_step,
        total_steps=total_steps,
        detail=detail,
    )


@mcp.tool()
def get_control_status() -> dict[str, Any]:
    """Return the current lock/pause state (IDLE, LOCKED, PAUSED, DONE), progress info, and active foreground window."""
    return _get_guard().get_status()


@mcp.tool()
def wait_if_paused(min_gap_seconds: float = 10.0, max_wait_seconds: float = 50.0) -> dict[str, Any]:
    """If the user unlocked input with the hotkey (PAUSED state), wait safely without sending input until the user re-locks (or max_wait_seconds elapses after at least min_gap_seconds)."""
    return _get_guard().wait_if_paused(
        min_gap_seconds=min_gap_seconds, max_wait_seconds=max_wait_seconds
    )


@mcp.tool()
def end_desktop_task(summary: str = "Completed") -> dict[str, Any]:
    """Finish the desktop automation session, immediately unlock user mouse/keyboard, and mark the HUD completed."""
    return _get_guard().end_task(summary=summary)


@mcp.tool()
def get_screen_info() -> dict[str, Any]:
    """Return the primary screen dimensions (width, height), current mouse position, and lock state."""
    guard = _get_guard()
    guard.touch_activity()
    width, height = pyautogui.size()
    pos = pyautogui.position()
    return {
        "width": width,
        "height": height,
        "cursor_x": pos.x,
        "cursor_y": pos.y,
        "lock_state": guard.get_status()["state"],
    }


@mcp.tool()
def take_screenshot(
    left: int | None = None,
    top: int | None = None,
    width: int | None = None,
    height: int | None = None,
) -> Image:
    """Capture the screen (or a specific [left, top, width, height] region) as a PNG image. Safe to call even while paused."""
    _get_guard().touch_activity()
    region_parts = (left, top, width, height)
    if any(p is not None for p in region_parts):
        if any(p is None for p in region_parts):
            raise ValueError("Provide all four of left, top, width, height for a regional screenshot.")
        shot = pyautogui.screenshot(region=(left, top, width, height))
    else:
        shot = pyautogui.screenshot()

    buf = io.BytesIO()
    shot.save(buf, format="PNG")
    return Image(data=buf.getvalue(), format="png")


@mcp.tool()
def mouse_move(x: int, y: int, duration: float = 0.1) -> str:
    """Move the mouse cursor to physical screen coordinates (x, y)."""
    _get_guard().before_input_action(f"Moving mouse to ({x}, {y})")
    pyautogui.moveTo(x, y, duration=max(0.0, duration))
    return f"Moved mouse to ({x}, {y})."


@mcp.tool()
def mouse_click(
    x: int | None = None,
    y: int | None = None,
    button: str = "left",
    clicks: int = 1,
    interval: float = 0.1,
) -> str:
    """Click the mouse at (x, y) or at the current cursor position if x/y are omitted."""
    btn = _validate_button(button)
    if (x is None) != (y is None):
        raise ValueError("Provide both x and y, or omit both to click at the current position.")
    _get_guard().before_input_action(f"Clicking {btn} at ({x}, {y})" if x is not None else f"Clicking {btn}")
    pyautogui.click(x=x, y=y, clicks=max(1, clicks), interval=max(0.0, interval), button=btn)
    pos = pyautogui.position()
    return f"Clicked {btn} button {max(1, clicks)}x at ({pos.x}, {pos.y})."


@mcp.tool()
def mouse_drag(
    start_x: int,
    start_y: int,
    end_x: int,
    end_y: int,
    duration: float = 0.3,
    button: str = "left",
) -> str:
    """Drag the mouse from (start_x, start_y) to (end_x, end_y)."""
    btn = _validate_button(button)
    _get_guard().before_input_action(f"Dragging {btn} to ({end_x}, {end_y})")
    pyautogui.moveTo(start_x, start_y)
    pyautogui.dragTo(end_x, end_y, duration=max(0.05, duration), button=btn)
    return f"Dragged {btn} button from ({start_x}, {start_y}) to ({end_x}, {end_y})."


@mcp.tool()
def mouse_scroll(clicks: int, x: int | None = None, y: int | None = None) -> str:
    """Scroll vertically (positive scrolls up, negative scrolls down), optionally moving to (x, y) first."""
    if (x is None) != (y is None):
        raise ValueError("Provide both x and y, or omit both.")
    _get_guard().before_input_action(f"Scrolling {clicks}")
    pyautogui.scroll(clicks, x=x, y=y)
    return f"Scrolled {clicks} clicks."


@mcp.tool()
def keyboard_type(text: str, interval: float = 0.01) -> str:
    """Type text at the current focus. Supports ASCII and Unicode characters."""
    _get_guard().before_input_action(f"Typing {len(text)} chars")
    if text.isascii():
        pyautogui.write(text, interval=max(0.0, interval))
    else:
        for ch in text:
            if ch == "\n":
                pyautogui.press("enter")
            elif ch == "\t":
                pyautogui.press("tab")
            else:
                _send_unicode_char(ch)
    return f"Typed {len(text)} character(s)."


@mcp.tool()
def keyboard_press(key: str, presses: int = 1, interval: float = 0.05) -> str:
    """Press a single key (e.g. 'enter', 'tab', 'esc', 'backspace', 'win', 'f5')."""
    normalized = _validate_keys([key])[0]
    _get_guard().before_input_action(f"Pressing {normalized}")
    pyautogui.press(normalized, presses=max(1, presses), interval=max(0.0, interval))
    return f"Pressed '{normalized}' {max(1, presses)}x."


@mcp.tool()
def keyboard_hotkey(keys: list[str]) -> str:
    """Press a key combination simultaneously (e.g. ['ctrl', 'c'], ['alt', 'tab'], ['win', 'r'])."""
    if not keys:
        raise ValueError("Provide at least one key for keyboard_hotkey.")
    normalized = _validate_keys(keys)
    _get_guard().before_input_action(f"Hotkey {'+'.join(normalized)}")
    pyautogui.hotkey(*normalized)
    return f"Triggered hotkey: {'+'.join(normalized)}."


@mcp.tool()
def list_windows(include_empty: bool = False) -> list[dict[str, Any]]:
    """List open desktop windows with their titles and bounding rectangles."""
    _get_guard().touch_activity()
    active = gw.getActiveWindow()
    active_hwnd = getattr(active, "_hWnd", None)
    results: list[dict[str, Any]] = []
    for win in gw.getAllWindows():
        title = (win.title or "").strip()
        if not include_empty and not title:
            continue
        results.append(
            {
                "title": title,
                "left": win.left,
                "top": win.top,
                "width": win.width,
                "height": win.height,
                "minimized": bool(win.isMinimized),
                "active": getattr(win, "_hWnd", None) == active_hwnd,
            }
        )
    return results


@mcp.tool()
def focus_window(title_substring: str) -> str:
    """Bring the first open window whose title contains title_substring to the foreground."""
    guard = _get_guard()
    guard.touch_activity()
    status = guard.wait_if_paused(min_gap_seconds=10.0, max_wait_seconds=45.0)
    if status["state"] == "PAUSED":
        raise RuntimeError(
            f"PAUSED_BY_USER: Input is unlocked by user ({status['paused_seconds']}s elapsed). "
            "Do not steal focus while user is inspecting."
        )
    title = activate_window_by_substring(title_substring)
    guard.set_target_window(title_substring)
    return f"Focused window: {title!r}."


if __name__ == "__main__":
    mcp.run(transport="stdio")
