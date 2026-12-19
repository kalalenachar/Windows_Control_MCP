# Windows Control MCP (`desktop-control`)

A complete, standalone Windows desktop automation **Model Context Protocol (MCP)** server with built-in user safety controls:

- **Floating Status & Progress HUD:** Always-on-top, click-through overlay box (`WS_EX_TRANSPARENT | WS_EX_NOACTIVATE`) excluded from screen capture (`WDA_EXCLUDEFROMCAPTURE`) so the user sees live progress while agent screenshots stay clean.
- **Physical Input Lock (`WH_KEYBOARD_LL` & `WH_MOUSE_LL`):** Blocks accidental physical mouse/keyboard input while the agent is automating, while allowing the agent's injected (`SendInput`) actions through.
- **Hotkey Pause / Resume:**
  - `Ctrl + Alt + U` — Unlock / Pause (gives user control without aborting the task)
  - `Ctrl + Alt + L` — Re-lock & Resume
  - `Ctrl + Alt + Space` — Toggle Lock / Unlock
- **10-Second Grace Window & Pause Guard:** When unlocked, input tools pause safely instead of clicking blindly, waiting for the user to inspect and re-lock.
- **Active Window Guard & Watchdog:** Prevents sending input to the wrong window (e.g., if you switch back to your IDE while checking progress) and automatically unlocks on task completion or idle timeout.

## Requirements

- Windows 10 / 11
- Python 3.10+ (tested on Python 3.12 with `tkinter` included)

## Quick Setup (One Command)

Clone the repository and run `setup.ps1` in PowerShell:

```powershell
git clone https://github.com/kalalenachar/Windows_Control_MCP.git
cd Windows_Control_MCP
.\setup.ps1
```

`setup.ps1` automatically:
1. Creates `.venv` and installs all dependencies from `requirements.txt`.
2. Verifies `server.py`, `guard_hud.py`, and `tkinter` imports.
3. Registers `desktop-control` inside `~/.gemini/config/mcp_config.json` (preserving any existing `mcpServers`).

Use `.\setup.ps1 -SkipConfig` if you want to set up `.venv` only and configure another MCP client manually using [mcp_config.example.json](./mcp_config.example.json).

Then in **Antigravity IDE**, open **Manage MCP Servers** (`Ctrl+Shift+P` → `Antigravity IDE: Manage MCP Servers`) and click **Refresh**.

## Manual Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Then add the configuration from [mcp_config.example.json](./mcp_config.example.json) to `~/.gemini/config/mcp_config.json` with your local path.

## Agent Workflow Protocol

See [INSTRUCTIONS.md](./INSTRUCTIONS.md) for the mandatory 6-step automation protocol (also embedded into the MCP server `instructions` handshake):

1. **Set Final Goal** — define exact measurable criteria before touching the UI.
2. **Plan Shortest Path** — minimize mouse/keyboard activity using batch/file/CLI alternatives and shortcuts.
3. **List Steps Smartly** — 3–8 concise ordered steps synced to the HUD.
4. **Lock M&K and Work** — `begin_desktop_task(..., target_window=..., lock_input=True)` + `update_desktop_progress(...)`.
5. **Test Goal Fulfilled** — independently verify outputs/state on disk or screen.
6. **Clean Up & Release M&K** — close any unnecessary windows *you opened* (leaving pre-existing windows untouched), then call `end_desktop_task(...)` as soon as verification completes.

## Available Tools (16)

### Session & Safety HUD
- `begin_desktop_task(title, total_steps=0, target_window=None, lock_input=True, idle_timeout_seconds=90.0)`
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
