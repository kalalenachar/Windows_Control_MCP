# Windows Control MCP (`desktop-control`)

A local Windows desktop automation **Model Context Protocol (MCP)** server with built-in user safety controls:

- **Floating Status & Progress HUD:** Always-on-top, click-through overlay box (`WS_EX_TRANSPARENT | WS_EX_NOACTIVATE`) excluded from screen capture (`WDA_EXCLUDEFROMCAPTURE`) so the user sees live progress while agent screenshots stay clean.
- **Physical Input Lock (`WH_KEYBOARD_LL` & `WH_MOUSE_LL`):** Blocks accidental physical mouse/keyboard input while the agent is automating, while allowing the agent's injected (`SendInput`) actions through.
- **Hotkey Pause / Resume:**
  - `Ctrl + Alt + U` — Unlock / Pause (gives user control without aborting the task)
  - `Ctrl + Alt + L` — Re-lock & Resume
  - `Ctrl + Alt + Space` — Toggle Lock / Unlock
- **10-Second Grace Window & Pause Guard:** When unlocked, input tools pause safely instead of clicking blindly, waiting for the user to inspect and re-lock.
- **Active Window Guard & Watchdog:** Prevents sending input to the wrong window (e.g., if you switch back to your IDE while checking progress) and automatically unlocks on task completion or idle timeout.

## Requirements

- Windows 10/11
- Python 3.12+ (with `tkinter` included)

## Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Antigravity / MCP Configuration (`mcp_config.json`)

Add to your global `~/.gemini/config/mcp_config.json`:

```json
{
  "mcpServers": {
    "desktop-control": {
      "command": "C:\\path\\to\\Windows_Control_MCP\\.venv\\Scripts\\python.exe",
      "args": [
        "C:\\path\\to\\Windows_Control_MCP\\server.py"
      ]
    }
  }
}
```

## Available Tools

### Session & Safety HUD
- `begin_desktop_task(title, total_steps=0, target_window=None, lock_input=True, idle_timeout_seconds=60.0)`
- `update_desktop_progress(step_text, current_step=0, total_steps=0, detail="")`
- `get_control_status()`
- `wait_if_paused(min_gap_seconds=10.0, max_wait_seconds=50.0)`
- `end_desktop_task(summary="Completed")`

### Screen, Window & Input
- `get_screen_info()`
- `take_screenshot(left=None, top=None, width=None, height=None)`
- `list_windows(include_empty=False)`
- `focus_window(title_substring)`
- `mouse_move(x, y, duration=0.1)`
- `mouse_click(x=None, y=None, button="left", clicks=1, interval=0.1)`
- `mouse_drag(start_x, start_y, end_x, end_y, duration=0.3, button="left")`
- `mouse_scroll(clicks, x=None, y=None)`
- `keyboard_type(text, interval=0.01)`
- `keyboard_press(key, presses=1, interval=0.05)`
- `keyboard_hotkey(keys)`
