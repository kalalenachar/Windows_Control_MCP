# Windows Control MCP — Agent Operating Instructions

Whenever you use `desktop-control` to automate a task on Windows, follow this **6-step protocol** strictly from start to finish:

## 1. Set Final Goal
- Define the exact, verifiable outcome before touching any window (target application, output directory, file count, format/settings, and success criteria).
- Never start clicking blindly without knowing what "done" looks like.

## 2. Plan the Shortest Path (Minimal Mouse & Keyboard via Alternatives)
- Minimize fragile UI mouse/keyboard interactions by choosing faster, more reliable alternatives whenever available:
  - Prefer **direct file inspection, CLI tools, batch import/export, or config/data generation** over repetitive UI clicking (e.g., generate an Audacity label file and import it once instead of manually clicking 100 clips).
  - Prefer **keyboard shortcuts** (`Ctrl+Shift+E`, `Tab`, `Enter`, clipboard paste) over hunting through nested menus.
  - Only use GUI mouse/keyboard actions for the minimal steps that genuinely require the app UI.

## 3. List the Steps Smartly
- Break the plan into a concise, ordered list of **3 to 8 high-level steps** before starting execution.
- Keep the step count aligned with `total_steps` in the floating HUD so the user always knows where the task stands.

## 4. Lock Mouse & Keyboard and Start Working
- Always start by calling:
  ```text
  begin_desktop_task(title=..., total_steps=..., target_window=..., lock_input=True)
  ```
- Set `target_window` (e.g. `"Audacity"`) so the **Active Window Guard** prevents sending accidental input or close commands to the wrong window (such as the IDE).
- Call `update_desktop_progress(step_text=..., current_step=..., detail=...)` as you transition through each step.
- **Respect User Pause Hotkeys (`Ctrl+Alt+U` / `Ctrl+Alt+Space`):**
  - Never abort the task if the user unlocks input.
  - Wait safely (`wait_if_paused`, allowing at least a 10-second inspection window or until the user presses `Ctrl+Alt+L` / `Ctrl+Alt+Space` to re-lock) before resuming input actions.

## 5. Test Goal Reached and Fulfilled
- Before releasing or reporting completion, independently verify that the final goal was actually achieved:
  - Check expected files exist on disk, verify file count, size, format/headers, or run a validation check.
  - Inspect the final screen/window state (`take_screenshot`) if visual verification is needed.
- Never assume a button click succeeded without verifying its result.

## 6. Clean Up Agent-Opened Windows & Release Mouse & Keyboard
- Before finishing, inspect any windows **you opened** during the task and close those that are no longer needed (for example, closing MS Paint or temporary viewer/editor windows after saving and verifying the output).
- **Only close windows you opened** — leave all pre-existing user windows and unrelated applications untouched (never close all open windows).
- Always call `end_desktop_task(summary=...)` immediately once verification and cleanup succeed (or in failure/abort handling) so physical mouse and keyboard control is **100% unlocked** before finishing your response.
