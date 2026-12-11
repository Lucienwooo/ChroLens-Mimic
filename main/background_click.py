"""Run one semantic Windows button action with the bundled Agent Desktop CLI."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


COMMAND = "背景按鈕"
COMMAND_NAMES = {"繁體中文": COMMAND, "English": "BackgroundButton", "日本語": "バックグラウンドボタン"}
_PREFIX = re.compile(r"^>(?:" + "|".join(map(re.escape, COMMAND_NAMES.values())) + r")(?=>|\s|\(|$)")
_PARAMETERS = re.compile(
    r'\s*>\s*\(\s*(?P<target>"(?:[^"\\]|\\.)*"\s*,\s*"(?:[^"\\]|\\.)*")\s*\)'
    r'(?:\s*,\s*延遲(?P<delay>\d+)ms)?(?:\s*,\s*T=(?P<time>(?:\d+m)?\d+s\d{3}))?\s*'
)


def background_command_prefix(line):
    return _PREFIX.match(line)


def parse_background_command(line):
    prefix = background_command_prefix(line)
    match = _PARAMETERS.fullmatch(line[prefix.end():]) if prefix else None
    if not match:
        raise ValueError('背景按鈕格式：>背景按鈕>("完整視窗標題", "完整按鈕名稱"), T=0s000')
    title, button = json.loads(f'[{match["target"]}]')
    if any(not value.strip() or any(ord(ch) < 32 for ch in value) for value in (title, button)):
        raise ValueError("視窗標題與按鈕名稱必須是非空的單行文字")
    return title, button, int(match["delay"] or 0), match["time"] or "0s000"


def is_background_only(events):
    kinds = {event.get("type") for event in events}
    return "background_button" in kinds and kinds <= {
        "background_button", "delay", "comment", "separator", "label", "script_end",
    }


class BackgroundCancelled(RuntimeError):
    pass


def desktop(executable, state_dir, *args):
    environment = os.environ.copy()
    environment["AGENT_DESKTOP_HOME"] = os.path.join(state_dir, "state")
    environment.pop("AGENT_DESKTOP_AGENT_ID", None)
    try:
        result = subprocess.run(
            [str(executable), *args],
            capture_output=True,
            encoding="utf-8",
            env=environment,
            timeout=15,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except OSError as exc:
        raise RuntimeError(f"無法啟動 Agent Desktop：{exc}") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Agent Desktop 回應逾時。若正在按鈕操作，請先檢查結果再決定是否重試。") from exc
    try:
        payload = json.loads(result.stdout)
    except ValueError as exc:
        raise RuntimeError(f"Agent Desktop 未回傳有效結果（結束碼 {result.returncode}）。") from exc
    if result.returncode != 0 or not payload.get("ok"):
        error = payload.get("error") or {}
        code = error.get("code", f"exit {result.returncode}")
        raise RuntimeError(f"Agent Desktop 無法完成 {args[0]}（{code}）。")
    return payload["data"]


def click_button(executable, state_dir, title, button, *, can_act=lambda: True, dispatch=None):
    if not can_act():
        raise BackgroundCancelled()
    windows = desktop(executable, state_dir, "list-windows")
    targets = [
        window for window in windows
        if window.get("title") == title and window.get("visible")
    ]
    if len(targets) != 1:
        raise RuntimeError("找不到指定視窗，或有同名視窗。請確認完整標題且只留下唯一的目標視窗。")
    target = targets[0]
    if target.get("minimized") or not target.get("accessible"):
        raise RuntimeError("目標視窗已最小化或未提供可操作的控制項。")
    if not can_act():
        raise BackgroundCancelled()
    matches = desktop(
        executable, state_dir, "find", "--window-id", target["id"], "--role", "button",
        f"--name={button}", "--exact", "--limit", "2",
    )
    if matches.get("total_matches") != 1 or matches.get("truncated") or len(matches["matches"]) != 1:
        raise RuntimeError("找不到唯一的按鈕。請確認完整按鈕名稱，且視窗內只有一個同名按鈕。")
    control = matches["matches"][0]
    if not control.get("interactive") or not control.get("ref_id"):
        raise RuntimeError("目標按鈕目前無法操作。")
    if not can_act():
        raise BackgroundCancelled()
    if dispatch is not None:
        return dispatch(target, button, can_act)
    return desktop(executable, state_dir, "click", control["ref_id"])


def notify_win32_button(target, button, can_act):
    import win32con
    import win32gui
    import win32process

    window_id = target["id"]
    if not re.fullmatch(r"w-\d+", window_id):
        raise RuntimeError("無法確認目標視窗的 Windows 識別碼。")
    hwnd = int(window_id[2:])

    def same_window():
        return (win32gui.IsWindow(hwnd) and not win32gui.IsIconic(hwnd)
                and win32gui.IsWindowEnabled(hwnd)
                and win32process.GetWindowThreadProcessId(hwnd)[1] == target["pid"]
                and win32gui.GetWindowText(hwnd) == target["title"])

    if not same_window():
        raise RuntimeError("目標視窗已變更或無法接收操作。")
    buttons = []

    def collect(child, unused):
        if (win32gui.GetClassName(child).casefold() == "button"
                and win32gui.GetWindowText(child).casefold() == button.casefold()
                and win32gui.IsWindowVisible(child)
                and win32gui.IsWindowEnabled(child)
                and (win32gui.GetWindowLong(child, win32con.GWL_STYLE) & 0x0F)
                in (win32con.BS_PUSHBUTTON, win32con.BS_DEFPUSHBUTTON)):
            buttons.append(child)
        return True

    win32gui.EnumChildWindows(hwnd, collect, None)
    if len(buttons) != 1:
        raise RuntimeError("目前背景模式需要唯一且可用的標準 Win32 按鈕。")
    child = buttons[0]
    parent = win32gui.GetParent(child)
    control_id = win32gui.GetDlgCtrlID(child)
    if (not 1 <= control_id <= 0xFFFF or not parent or not same_window()
            or not win32gui.IsChild(hwnd, child) or not win32gui.IsWindowEnabled(parent)
            or not win32gui.IsWindowEnabled(child) or win32gui.GetWindowText(child).casefold() != button.casefold()):
        raise RuntimeError("目標按鈕已變更或無法安全派送。")
    if not can_act():
        raise BackgroundCancelled()
    # BN_CLICKED is zero. The parent receives the control ID and button HWND without focusing the control.
    win32gui.SendMessageTimeout(
        parent, win32con.WM_COMMAND, control_id, child, win32con.SMTO_ABORTIFHUNG | win32con.SMTO_BLOCK, 2500,
    )


def run_background_button(title, button, *, can_act):
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    executable = root / "agent-desktop" / "agent-desktop.exe"
    if not executable.is_file():
        raise RuntimeError("找不到 Agent Desktop，請使用包含背景按鈕功能的完整測試包。")
    if not all(isinstance(value, str) and value.strip() and all(ord(ch) >= 32 for ch in value)
               for value in (title, button)):
        raise RuntimeError("背景按鈕指令需要完整視窗標題和按鈕名稱。")
    with tempfile.TemporaryDirectory(prefix="mimic-background-") as state_dir:
        try:
            click_button(executable, state_dir, title, button, can_act=can_act, dispatch=notify_win32_button)
        except (OSError, RuntimeError):
            raise
        except Exception as exc:
            raise RuntimeError(f"Windows 按鈕事件未能確認：{exc}") from exc


def main():
    parser = argparse.ArgumentParser(description="透過 Windows UI Automation 按下背景視窗的標準按鈕。")
    parser.add_argument("--list", action="store_true", help="列出可用的視窗標題")
    parser.add_argument("--window", help="完整視窗標題")
    parser.add_argument("--button", help="完整按鈕名稱")
    args = parser.parse_args()
    if args.list and (args.window is not None or args.button is not None):
        parser.error("--list 請單獨使用")
    if not args.list and not (args.window and args.window.strip() and args.button and args.button.strip()):
        parser.error("請同時指定 --window 和 --button")
    directory = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
    executable = directory / "agent-desktop" / "agent-desktop.exe"
    if not executable.is_file():
        parser.exit(1, "找不到附帶的 agent-desktop\\agent-desktop.exe，請完整解壓縮。\n")
    try:
        with tempfile.TemporaryDirectory(prefix="mimic-background-") as state_dir:
            if args.list:
                for window in desktop(executable, state_dir, "list-windows"):
                    if window.get("accessible") and window.get("visible") and not window.get("minimized") and window.get("title"):
                        print(window["title"])
            else:
                result = click_button(executable, state_dir, args.window, args.button)
                if result.get("disposition", {}).get("delivery") == "delivered_unverified":
                    print("已送出按鈕操作。請確認目標程式的結果，再決定是否重試。")
                else:
                    print("Agent Desktop 已回報按鈕操作完成。")
    except RuntimeError as exc:
        parser.exit(1, f"{exc}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
