
# ChroLens Studio - Lucienwooo
# python "C:\Users\Lucien\Documents\GitHub\ChroLens_Mimic\main\ChroLens_Mimic.py"
#
# ═══════════════════════════════════════════════════════════════════════════
# 【️ AI Agent 必讀】
# ═══════════════════════════════════════════════════════════════════════════
# 在對本專案進行任何修改前，請先閱讀 AI_AGENT_NOTES.py
# 該檔案包含所有開發規範、流程說明、版本管理規則和重要備註
# ═══════════════════════════════════════════════════════════════════════════

VERSION = "2.9.3"

import ttkbootstrap as tb
from ttkbootstrap.constants import *
import tkinter as tk
from tkinter import filedialog, messagebox
import threading, time, json, os, datetime, multiprocessing
import keyboard, mouse
import ctypes
import win32api
import win32gui
import win32con
from background_click import is_background_only
import pywintypes
import random  # 新增
import tkinter.font as tkfont
import sys
import traceback
import re
import ast
import os
from ui.window_layout import allow_toolbar_wrap, fit_window_to_work_area, flow_columns, grid_flow

# ════════════════════════════════════════════════════════════════════════════
# 應用程式根目錄解析（支援 .py 直接執行 & PyInstaller .exe 打包）
# ════════════════════════════════════════════════════════════════════════════
def get_app_dir():
    """
    回傳應用程式的根目錄路徑。
    - 直接執行 .py 時：回傳 .py 所在資料夾
    - PyInstaller 打包成 .exe 時：回傳 .exe 所在資料夾（而非暫存的 _MEIPASS）
    這確保 templates/、TTF/、modules/ 等資料夾在打包後仍能正確找到。
    """
    if getattr(sys, 'frozen', False):
        # PyInstaller 打包後的執行環境
        return os.path.dirname(sys.executable)
    else:
        # 一般 .py 執行環境
        return os.path.dirname(os.path.abspath(__file__))

# 加入模組路徑
_dir = get_app_dir()
_modules_dir = os.path.join(_dir, 'modules')
if os.path.exists(_modules_dir) and _modules_dir not in sys.path:
    sys.path.insert(0, _modules_dir)
# ----------------------------------------

from utils.utils import MIMIC_COLORS, set_window_icon, get_icon_path
# 🔧 快捷鍵修復：使用 pynput 替代 keyboard 模組（解決需要長按才能觸發的問題）
try:
    from utils import pynput_hotkey
    # 替換 keyboard.add_hotkey 和 keyboard.remove_hotkey
    _original_keyboard = keyboard
    keyboard.add_hotkey = pynput_hotkey.add_hotkey
    keyboard.remove_hotkey = pynput_hotkey.remove_hotkey
    print("[OK] 已啟用 Pynput 快捷鍵系統（按下立即觸發）")
except ImportError as e:
    print(f"[警告] 無法載入 Pynput 快捷鍵系統: {e}")
    print("[提示] 快捷鍵將使用原有的 keyboard 模組（可能需要長按）")

# 新增：系統匣支援
try:
    import pystray
    from PIL import Image as PILImage
    PYSTRAY_AVAILABLE = True
except ImportError:
    print("pystray 或 Pillow 未安裝，系統匣功能將停用")
    PYSTRAY_AVAILABLE = False

# ═══════════════════════════════════════════════════════════════════════════
# 【 Beta 新增 】視覺感知偵測套件
# ═══════════════════════════════════════════════════════════════════════════
cv2 = None
np = None
CV2_AVAILABLE = False
_mss_module = None
MSS_AVAILABLE = False
_YOLOModel = None
YOLO_AVAILABLE = False

OCR_AVAILABLE = False
OCR_ENGINE_TYPE = None
CNOCR_AVAILABLE = False
DDDDOCR_AVAILABLE = False
TESSERACT_AVAILABLE = False

def _bg_load_libraries(callback=None):
    global cv2, np, CV2_AVAILABLE, _mss_module, MSS_AVAILABLE, _YOLOModel, YOLO_AVAILABLE
    global OCR_AVAILABLE, OCR_ENGINE_TYPE, CNOCR_AVAILABLE, DDDDOCR_AVAILABLE, TESSERACT_AVAILABLE
    
    try:
        import cv2 as cv_mod
        import numpy as np_mod
        cv2 = cv_mod
        np = np_mod
        CV2_AVAILABLE = True
        print("[OK] OpenCV 已載入（視覺偵測啟用）")
    except ImportError:
        CV2_AVAILABLE = False
        np = None
        print("[提示] OpenCV 未安裝，視覺偵測功能停用。pip install opencv-python")

    try:
        import mss as mss_mod
        _mss_module = mss_mod
        MSS_AVAILABLE = True
        print("[OK] MSS 高速截圖已載入")
    except ImportError:
        MSS_AVAILABLE = False
        print("[提示] MSS 未安裝，將使用 PIL 截圖備援。pip install mss")

    try:
        from ultralytics import YOLO as yolo_mod
        _YOLOModel = yolo_mod
        YOLO_AVAILABLE = True
        print("[OK] YOLO 已載入")
    except ImportError:
        _YOLOModel = None
        YOLO_AVAILABLE = False
        print("[提示] YOLO 未安裝，使用 OpenCV 模板比對。pip install ultralytics")

    # OCR 模型會在首次使用時由 OCRTrigger 載入。這裡只檢查模組存在，避免
    # Torch/ONNX 模型初始化與主視窗、錄製器爭用 CPU，拖慢啟動與開窗速度。
    import importlib.util
    CNOCR_AVAILABLE = importlib.util.find_spec('cnocr') is not None
    DDDDOCR_AVAILABLE = importlib.util.find_spec('ddddocr') is not None
    TESSERACT_AVAILABLE = importlib.util.find_spec('pytesseract') is not None
    rapidocr_available = importlib.util.find_spec('rapidocr') is not None
    OCR_AVAILABLE = any((rapidocr_available, CNOCR_AVAILABLE, DDDDOCR_AVAILABLE, TESSERACT_AVAILABLE))
    OCR_ENGINE_TYPE = (
        'rapidocr' if rapidocr_available else
        'cnocr' if CNOCR_AVAILABLE else
        'ddddocr' if DDDDOCR_AVAILABLE else
        'tesseract' if TESSERACT_AVAILABLE else None
    )
    if OCR_AVAILABLE:
        print(f"[OK] OCR 後端已偵測：{OCR_ENGINE_TYPE}（首次使用時載入模型）")
    else:
        print("[提示] OCR 套件未安裝 (rapidocr、cnocr、ddddocr 或 pytesseract)，文字辨識功能將無法使用")

    if callback:
        callback()

# ==================== OCR 診斷懸浮窗 (v2.8.8) ====================
class OCRFloatWindow:
    def __init__(self, root):
        self.root = root
        self.window = tk.Toplevel(root)
        self.window.title("Mimic OCR 診斷")
        set_window_icon(self.window)
        self.window.overrideredirect(True)  # 無邊框
        self.window.attributes('-topmost', True)
        self.window.configure(bg="#1e1e1e")
        
        # 建立外框
        self.frame = tk.Frame(self.window, bg="#1e1e1e", highlightbackground="#00BCD4", highlightthickness=2)
        self.frame.pack(fill="both", expand=True)
        
        # 圖片標籤
        self.img_label = tk.Label(self.frame, bg="#2d2d2d")
        self.img_label.pack(padx=5, pady=5)
        
        # 文字標籤
        self.text_var = tk.StringVar(value="辨識中...")
        self.text_label = tk.Entry(self.frame, textvariable=self.text_var, font=("Arial", 14, "bold"), 
                                  bg="#1e1e1e", fg="#00BCD4", justify="center", bd=0)
        self.text_label.pack(fill="x", padx=5, pady=5)
        
        # 自動隱藏計時
        self._hide_timer = None

    def show_result(self, image_np, text, main_x, main_y):
        # 轉換影像
        from PIL import Image, ImageTk
        if len(image_np.shape) == 2:
            rgb_np = cv2.cvtColor(image_np, cv2.COLOR_GRAY2RGB)
        elif image_np.shape[2] == 4:
            rgb_np = cv2.cvtColor(image_np, cv2.COLOR_BGRA2RGB)
        else:
            rgb_np = cv2.cvtColor(image_np, cv2.COLOR_BGR2RGB)
        img = Image.fromarray(rgb_np)
        # 縮放到寬度 200
        w, h = img.size
        new_w = 200
        new_h = int(h * (new_w / w))
        img = img.resize((new_w, new_h), Image.Resampling.LANCZOS)
        
        tk_img = ImageTk.PhotoImage(img)
        self.img_label.config(image=tk_img)
        self.img_label.image = tk_img
        
        self.text_var.set(text)
        
        # 置放於主視窗左側 (使用者要求的綠色框位置)
        win_w, win_h = 220, new_h + 60
        pos_x = main_x - win_w - 10
        pos_y = main_y + 100
        
        # 螢幕邊界檢查：如果左邊放不下，就放到右邊
        if pos_x < 10:
            try:
                main_w = self.root.winfo_width()
                pos_x = main_x + main_w + 10
            except:
                pos_x = 10
                
        self.window.geometry(f"{win_w}x{win_h}+{int(pos_x)}+{int(pos_y)}")
        
        self.window.deiconify()
        
# ==================== AI 視覺高亮器 (v2.8.9) ====================
class ScreenHighlighter:
    """在螢幕上繪製半透明紅框，模擬 AI 追蹤效果"""
    def __init__(self, root):
        self.root = root
        self.win = tk.Toplevel(root)
        self.win.title("Mimic 視覺追蹤")
        set_window_icon(self.win)
        self.win.overrideredirect(True)
        self.win.attributes('-topmost', True)
        # 設定透明色為白色，並讓視窗完全穿透 (Click-through)
        self.win.attributes('-transparentcolor', 'white')
        self.win.attributes('-alpha', 0.8)
        
        # 讓視窗穿透滑鼠點擊 (Windows Only)
        try:
            import ctypes
            GWL_EXSTYLE = -20
            WS_EX_LAYERED = 0x80000
            WS_EX_TRANSPARENT = 0x20
            hwnd = ctypes.windll.user32.GetParent(self.win.winfo_id())
            style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            ctypes.windll.user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_LAYERED | WS_EX_TRANSPARENT)
        except:
            pass

        self.canvas = tk.Canvas(self.win, bg='white', highlightthickness=0)
        self.canvas.pack(fill='both', expand=True)
        self.win.withdraw()

    def highlight(self, x, y, w, h, color='red', duration=1.5):
        """在座標 (x,y) 處顯示寬 w 高 h 的框"""
        self.win.geometry(f"{w}x{h}+{int(x)}+{int(y)}")
        self.canvas.delete("all")
        # 繪製紅框 (AI 追蹤風格)
        self.canvas.create_rectangle(2, 2, w-2, h-2, outline=color, width=4)
        # 繪製四角 L 型增強 AI 感
        l_len = 20
        self.canvas.create_line(0,0, l_len,0, fill=color, width=6)
        self.canvas.create_line(0,0, 0,l_len, fill=color, width=6)
        self.win.deiconify()
        self.win.after(int(duration * 1000), self.win.withdraw)

# OCR 套件已於啟動時由背景執行緒進行載入




# 於功能首次使用時才載入核心錄製器與文字編輯器。
VisualScriptEditor = None


def _load_visual_script_editor():
    global VisualScriptEditor
    if VisualScriptEditor is None:
        from ui.text_script_editor import TextCommandEditor
        VisualScriptEditor = TextCommandEditor
        print("[OK] 已載入文字指令編輯器")
    return VisualScriptEditor
try:
    from utils.lang import LANG_MAP, get_lang_map, ui_text
except Exception as e:
    print(f"無法匯入 LANG_MAP: {e}")

# 先嘗試以常用命名匯入，若失敗則 import module 並檢查函式名稱，最後提供 fallback 實作
try:
    # 優先嘗試原先預期的命名匯入
    from utils.script_io import sio_auto_save_script, sio_load_script, sio_save_script_settings
except Exception as _e:
    try:
        from utils import script_io as _sio_mod
        sio_auto_save_script = getattr(_sio_mod, "sio_auto_save_script", getattr(_sio_mod, "auto_save_script", None))
        sio_load_script = getattr(_sio_mod, "sio_load_script", getattr(_sio_mod, "load_script", None))
        sio_save_script_settings = getattr(_sio_mod, "sio_save_script_settings", getattr(_sio_mod, "save_script_settings", None))
        if not (sio_auto_save_script and sio_load_script and sio_save_script_settings):
            raise ImportError("script_io 模組缺少預期函式")
    except Exception as e:
        print(f"無法匯入 script_io 函式: {e}")
        # 提供最小 fallback 實作，確保主程式能運作（會回傳/寫入基礎 JSON）
        def sio_auto_save_script(script_dir, events, settings):
            if not os.path.exists(script_dir):
                os.makedirs(script_dir)
            fname = f"autosave_{int(time.time())}.json"
            path = os.path.join(script_dir, fname)
            try:
                with open(path, "w", encoding="utf-8") as f:
                    json.dump({"events": events, "settings": settings}, f, ensure_ascii=False, indent=2)
                return fname
            except Exception as ex:
                print(f"autosave failed: {ex}")
                return ""

        def sio_load_script(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                return {"events": data.get("events", []), "settings": data.get("settings", {})}
            except Exception as ex:
                print(f"sio_load_script fallback failed: {ex}")
                return {"events": [], "settings": {}}

        def sio_save_script_settings(path, settings):
            try:
                data = {}
                if os.path.exists(path):
                    with open(path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                data["settings"] = settings
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
            except Exception as ex:
                print(f"sio_save_script_settings fallback failed: {ex}")

# 新增：匯入 about 模組
try:
    from ui import about
except Exception as e:
    print(f"無法匯入 about 模組: {e}")



# 新增：匯入 window_selector 模組
try:
    from ui.window_selector import WindowSelectorDialog
except Exception as e:
    print(f"無法匯入 window_selector 模組: {e}")
    WindowSelectorDialog = None

# 新增：註冊專案內的 LINESeedTW TTF（若存在），並提供通用 font_tuple() 幫助函式
_TTF_FILENAME = "LINESeedTW_TTF_Rg.ttf"
_TTF_SEARCH_DIRS = []
if getattr(sys, "_MEIPASS", None):
    _TTF_SEARCH_DIRS.append(os.path.join(sys._MEIPASS, "TTF"))
_TTF_SEARCH_DIRS.append(os.path.join(get_app_dir(), "TTF"))
TTF_PATH = next(
    (os.path.join(directory, _TTF_FILENAME) for directory in _TTF_SEARCH_DIRS
     if os.path.isfile(os.path.join(directory, _TTF_FILENAME))),
    os.path.join(_TTF_SEARCH_DIRS[0], _TTF_FILENAME),
)

def _register_private_ttf(ttf_path):
    try:
        if os.path.exists(ttf_path):
            FR_PRIVATE = 0x10
            ctypes.windll.gdi32.AddFontResourceExW(ttf_path, FR_PRIVATE, 0)
    except Exception as e:
        print(f"註冊字型失敗: {e}")

# 嘗試註冊（不會拋錯，失敗時程式仍可繼續）
_register_private_ttf(TTF_PATH)

def font_tuple(size, weight=None, monospace=False):
    """
    回傳 (family, size) 或 (family, size, weight) 的 tuple，
    優先選擇 LINESeedTW（若可用），否則回退到 Microsoft JhengHei。
    monospace=True 時使用 Consolas。
    """
    fam = "Consolas" if monospace else "LINESeedTW_TTF_Rg"
    try:
        # 若尚未建立 tk root，tkfont.families() 可能會失敗；以 try 防護
        fams = set(f.lower() for f in tkfont.families())
        # 嘗試找出任何以 lineseed 開頭的 family
        for f in tkfont.families():
            if f.lower().startswith("lineseed"):
                fam = f
                break
        else:
            # 若找不到 LINESEED，回退到 Microsoft JhengHei（若存在）
            if not monospace:
                for f in tkfont.families():
                    if f.lower().startswith("microsoft jhenghei") or f.lower().startswith("microsoft jhenghei ui"):
                        fam = f
                        break
    except Exception:
        # 若無法查詢 families，保留預設 fam（依前述值）
        pass
    if weight:
        return (fam, size, weight)
    return (fam, size)


def _events_to_script_text(data):
    """用編輯器的純格式化方法將事件轉成追蹤模式文字，不建立 Tk 視窗。"""
    editor_class = _load_visual_script_editor()

    class FormatContext:
        _format_time = editor_class._format_time
        _format_branch_action = editor_class._format_branch_action
        _format_generic_event = editor_class._format_generic_event

    return editor_class._json_to_text(FormatContext(), data)


def show_error_window(window_name):
    ctypes.windll.user32.MessageBoxW(
        0,
        f'找不到 "{window_name}" 視窗，請重試',
        '錯誤',
        0x10  # MB_ICONERROR
    )

# ====== 滑鼠控制函式放在這裡 ======
def move_mouse_abs(x, y):
    ctypes.windll.user32.SetCursorPos(int(x), int(y))

def mouse_event_win(event, x=0, y=0, button='left', delta=0):
    user32 = ctypes.windll.user32
    if not button:
        button = 'left'
    if event == 'down' or event == 'up':
        flags = {'left': (0x0002, 0x0004), 'right': (0x0008, 0x0010), 'middle': (0x0020, 0x0040)}
        flag = flags.get(button, (0x0002, 0x0004))[0 if event == 'down' else 1]
        class MOUSEINPUT(ctypes.Structure):
            _fields_ = [("dx", ctypes.c_long),
                        ("dy", ctypes.c_long),
                        ("mouseData", ctypes.c_ulong),
                        ("dwFlags", ctypes.c_ulong),
                        ("time", ctypes.c_ulong),
                        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]
        class INPUT(ctypes.Structure):
            _fields_ = [("type", ctypes.c_ulong),
                        ("mi", MOUSEINPUT)]
        inp = INPUT()
        inp.type = 0
        inp.mi = MOUSEINPUT(0, 0, 0, flag, 0, None)
        user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(inp))
    elif event == 'wheel':
        class MOUSEINPUT(ctypes.Structure):
            _fields_ = [("dx", ctypes.c_long),
                        ("dy", ctypes.c_long),
                        ("mouseData", ctypes.c_ulong),
                        ("dwFlags", ctypes.c_ulong),
                        ("time", ctypes.c_ulong),
                        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]
        class INPUT(ctypes.Structure):
            _fields_ = [("type", ctypes.c_ulong),
                        ("mi", MOUSEINPUT)]
        inp = INPUT()
        inp.type = 0
        inp.mi = MOUSEINPUT(0, 0, int(delta * 120), 0x0800, 0, None)
        user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(inp))


# ====== 排程管理器 ======
from core.scheduler import ScheduleManager

class VisualDetectionEngine:
    """
    視覺感知偵測引擎 - ChroLens Beta 核心元件

    功能：
    1. 螢幕截圖（MSS 高速 / PIL 備援）
    2. OpenCV 模板比對（TM_CCOEFF_NORMED）
    3. 非極大值抑制（NMS）去除重複偵測
    4. 空間錨點過濾（Spatial Anchoring）—解決多個相同目標的選擇困境
       - ROI 策略：先在錨點座標±roi_radius 內搜尋
       - 最近鄰策略：ROI 找不到時全螢幕搜尋並選距離最近者
       - 回退策略：完全找不到時回退到原始錄製座標
    5. YOLO 物件偵測（選用，需 ultralytics）
    """

    def __init__(self, logger=None):
        self.logger = logger or print
        self._sct = None
        self._yolo_model = None
        self._templates = {}  # {name: np_array}
        if MSS_AVAILABLE:
            try:
                self._sct = _mss_module.mss()
            except Exception as e:
                self.logger(f"[VDE] MSS 初始化失敗: {e}")

    # ------------------------------------------------------------------
    # 截圖
    # ------------------------------------------------------------------
    def capture_screen(self, region=None):
        """
        截取全螢幕或指定區域。
        region: (left, top, width, height) 或 None
        回傳: numpy BGR 陣列，失敗回傳 None
        """
        if not CV2_AVAILABLE:
            return None
        try:
            if MSS_AVAILABLE and not self._sct:
                try:
                    self._sct = _mss_module.mss()
                except Exception as e:
                    self.logger(f"[VDE] MSS 延遲初始化失敗: {e}")
            if MSS_AVAILABLE and self._sct:
                monitor = (
                    {"left": region[0], "top": region[1],
                     "width": region[2], "height": region[3]}
                    if region else self._sct.monitors[1]
                )
                shot = self._sct.grab(monitor)
                img = np.array(shot)
                return cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
            else:
                from PIL import ImageGrab
                bbox = (region[0], region[1],
                        region[0]+region[2], region[1]+region[3]) if region else None
                pil_img = ImageGrab.grab(bbox=bbox)
                img = np.array(pil_img)
                return cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
        except Exception as e:
            self.logger(f"[VDE] 截圖失敗: {e}")
            return None

    def capture_region_around(self, cx, cy, radius=80):
        """截取以 (cx,cy) 為中心、邊長 radius*2 的正方形區域，儲存為模板用。"""
        left = max(0, cx - radius)
        top  = max(0, cy - radius)
        w = h = radius * 2
        img = self.capture_screen(region=(left, top, w, h))
        return img  # 可能為 None

    # ------------------------------------------------------------------
    # 模板管理
    # ------------------------------------------------------------------
    def save_template_from_click(self, cx, cy, name, radius=50):
        """
        以錄製點擊位置為中心，截圖儲存為模板。
        回傳儲存路徑或 None。
        """
        if not CV2_AVAILABLE:
            return None
        img = self.capture_region_around(cx, cy, radius)
        if img is None:
            return None
        tmpl_dir = os.path.join(get_app_dir(), "templates")
        os.makedirs(tmpl_dir, exist_ok=True)
        path = os.path.join(tmpl_dir, f"{name}.png")
        cv2.imwrite(path, img)
        self._templates[name] = img
        self.logger(f"[VDE] 模板已儲存: {path}")
        return path

    def load_template(self, name, path):
        """從檔案載入模板。"""
        if not CV2_AVAILABLE or not os.path.exists(path):
            return False
        tmpl = cv2.imread(path)
        if tmpl is not None:
            self._templates[name] = tmpl
            return True
        return False

    # ------------------------------------------------------------------
    # 比對核心
    # ------------------------------------------------------------------
    def find_all_matches(self, screen_img, template_img, threshold=0.8):
        """
        在 screen_img 中找出所有與 template_img 相符的位置。
        回傳: [(center_x, center_y, confidence), ...]
        """
        if not CV2_AVAILABLE or screen_img is None or template_img is None:
            return []
        try:
            sg = cv2.cvtColor(screen_img,   cv2.COLOR_BGR2GRAY)
            tg = cv2.cvtColor(template_img, cv2.COLOR_BGR2GRAY)
            h, w = tg.shape
            if h > sg.shape[0] or w > sg.shape[1]:
                return []
            res = cv2.matchTemplate(sg, tg, cv2.TM_CCOEFF_NORMED)
            locs = np.where(res >= threshold)
            matches = []
            for pt in zip(*locs[::-1]):
                cx = pt[0] + w // 2
                cy = pt[1] + h // 2
                matches.append((cx, cy, float(res[pt[1], pt[0]])))
            return self._nms(matches, min_dist=w // 2)
        except Exception as e:
            self.logger(f"[VDE] 模板比對錯誤: {e}")
            return []

    def _nms(self, matches, min_dist=30):
        """非極大值抑制：去除距離過近的重複結果。"""
        if not matches:
            return []
        matches = sorted(matches, key=lambda x: x[2], reverse=True)
        kept = []
        for m in matches:
            if all(((m[0]-k[0])**2 + (m[1]-k[1])**2)**0.5 >= min_dist for k in kept):
                kept.append(m)
        return kept

    # ------------------------------------------------------------------
    # 空間錨點定位（核心特色）
    # ------------------------------------------------------------------
    def find_best_match_with_anchor(self, screen_img, template_img,
                                    anchor_x, anchor_y,
                                    threshold=0.8, roi_radius=150):
        """
        【空間錨點定位】解決「畫面多個相同按鈕，只點特定一個」的問題。

        策略 A - ROI 局部搜尋（最優先）
            在錨點±roi_radius 像素的小方塊內偵測，ROI 內通常只有一個目標。
        策略 B - 全螢幕最近鄰（備援）
            ROI 內沒找到時，全螢幕掃描，選距離錨點座標最近的那一個。
        策略 C - 回退錨點（最後手段）
            完全找不到時，直接用原始錄製座標（確保腳本不中斷）。

        回傳: (best_x, best_y, confidence, method_str)
        """
        if not CV2_AVAILABLE or screen_img is None:
            return (anchor_x, anchor_y, 0.0, "fallback_anchor")

        h_s, w_s = screen_img.shape[:2]

        # --- 策略 A: ROI ---
        rl = max(0, anchor_x - roi_radius)
        rt = max(0, anchor_y - roi_radius)
        rr = min(w_s, anchor_x + roi_radius)
        rb = min(h_s, anchor_y + roi_radius)
        roi = screen_img[rt:rb, rl:rr]
        roi_hits = self.find_all_matches(roi, template_img, threshold)
        if roi_hits:
            best = max(roi_hits, key=lambda x: x[2])
            abs_x = rl + best[0]
            abs_y = rt + best[1]
            self.logger(f"[VDE-A] ROI 命中 ({abs_x},{abs_y}) conf={best[2]:.2f} 共{len(roi_hits)}個")
            return (abs_x, abs_y, best[2], "roi")

        # --- 策略 B: 全螢幕 + 最近鄰 ---
        all_hits = self.find_all_matches(screen_img, template_img, threshold * 0.9)
        if all_hits:
            def dist(m):
                return ((m[0]-anchor_x)**2 + (m[1]-anchor_y)**2) ** 0.5
            best = min(all_hits, key=dist)
            d = dist(best)
            self.logger(f"[VDE-B] 最近鄰 ({best[0]},{best[1]}) 距錨點={d:.0f}px 共{len(all_hits)}個")
            return (best[0], best[1], best[2], "nearest")

        # --- 策略 C: 回退 ---
        self.logger(f"[VDE-C] 找不到目標，回退錨點 ({anchor_x},{anchor_y})")
        return (anchor_x, anchor_y, 0.0, "fallback_anchor")

    # ------------------------------------------------------------------
    # YOLO（選用）
    # ------------------------------------------------------------------
    def load_yolo_model(self, model_path):
        if not YOLO_AVAILABLE:
            self.logger("[VDE] YOLO 未安裝")
            return False
        try:
            self._yolo_model = _YOLOModel(model_path)
            self.logger(f"[VDE] YOLO 模型載入: {model_path}")
            return True
        except Exception as e:
            self.logger(f"[VDE] YOLO 載入失敗: {e}")
            return False

    def detect_with_yolo(self, screen_img, target_class=None,
                         anchor_x=None, anchor_y=None, roi_radius=150):
        """
        YOLO 物件偵測，與空間錨點結合。
        回傳格式與 find_best_match_with_anchor 相同，失敗回傳 None。
        """
        if not YOLO_AVAILABLE or self._yolo_model is None or screen_img is None:
            return None
        try:
            results = self._yolo_model(screen_img, verbose=False)
            candidates = []
            for r in results:
                for box in r.boxes:
                    cls_name = self._yolo_model.names[int(box.cls[0])]
                    if target_class and cls_name != target_class:
                        continue
                    conf = float(box.conf[0])
                    x1, y1, x2, y2 = box.xyxy[0].tolist()
                    candidates.append((int((x1+x2)/2), int((y1+y2)/2), conf))
            if not candidates:
                return None
            if anchor_x is not None and anchor_y is not None:
                best = min(candidates,
                           key=lambda m: (m[0]-anchor_x)**2 + (m[1]-anchor_y)**2)
            else:
                best = max(candidates, key=lambda x: x[2])
            return (best[0], best[1], best[2], "yolo")
        except Exception as e:
            self.logger(f"[VDE] YOLO 偵測失敗: {e}")
            return None

    # ------------------------------------------------------------------
    # OCR 文字辨識 (v2.8.5 新增)
    # ------------------------------------------------------------------
    def recognize_text(self, img, is_captcha=True):
        """
        辨識圖片中的文字。
        img: numpy BGR 陣列
        is_captcha: 是否為驗證碼模式（會強化預處理）
        """
        if not OCR_AVAILABLE or img is None:
            return ""

        try:
            # 如果是驗證碼且可用 ddddocr，執行多策略辨識
            if is_captcha and (DDDDOCR_AVAILABLE or OCR_ENGINE_TYPE == 'ddddocr'):
                # 取得 ddddocr 實例
                if not hasattr(self, '_ddddocr_instance') or self._ddddocr_instance is None:
                    try:
                        import ddddocr
                        self._ddddocr_instance = ddddocr.DdddOcr(show_ad=False)
                    except:
                        pass
                
                if hasattr(self, '_ddddocr_instance') and self._ddddocr_instance is not None:
                    # 【策略一】直接對原始影像進行 ddddocr
                    try:
                        success, encoded_image = cv2.imencode('.png', img)
                        if success:
                            res = self._ddddocr_instance.classification(encoded_image.tobytes()).strip()
                            if 3 <= len(res) <= 7:
                                return res
                    except:
                        pass

                    # 【策略二】簡單灰度化 + 兩倍放大
                    try:
                        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
                        resized_gray = cv2.resize(gray, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
                        success, encoded_image = cv2.imencode('.png', resized_gray)
                        if success:
                            res = self._ddddocr_instance.classification(encoded_image.tobytes()).strip()
                            if 3 <= len(res) <= 7:
                                return res
                    except:
                        pass

            # ----------------------------------------------------
            # 標準預處理流程 (用於非驗證碼，或當前不使用 ddddocr 時)
            # ----------------------------------------------------
            if is_captcha:
                # 方案一：地端影像預處理強化實作
                # A. 雙倍放大影像（雙立方插值），使邊緣與文字輪廓更加平滑與連續
                resized = cv2.resize(img, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
                
                # B. 轉灰階
                gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)
                
                # C. 雙邊濾波 (Bilateral Filter) 去噪，同時保留清晰的邊緣（避免模糊掉字體邊界）
                denoised = cv2.bilateralFilter(gray, 9, 75, 75)
                
                # D. 大津法自適應二值化 (Otsu Thresholding) 提取字體
                _, thresh = cv2.threshold(denoised, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
                
                # E. 進行形態學膨脹/侵蝕 (Morphological Closing) 融合字體空隙並抹除干擾線
                kernel = np.ones((2, 2), np.uint8)
                dilated = cv2.dilate(thresh, kernel, iterations=1)
                
                # F. 連通區域分析 (Connected Components) 抹除極小像素噪點
                num_labels, labels, stats, centroids = cv2.connectedComponentsWithStats(dilated)
                cleaned = np.zeros_like(dilated)
                for i in range(1, num_labels):
                    if stats[i, cv2.CC_STAT_AREA] > 15:  # 過濾掉面積小於15像素的雜訊
                        cleaned[labels == i] = 255
                
                # G. 顏色反向 (Invert) 轉換為白底黑字（這是 ddddocr 與 Tesseract 辨識度最高的格式！）
                processed = cv2.bitwise_not(cleaned)
            else:
                processed = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

            # 2. 執行辨識
            if is_captcha and (DDDDOCR_AVAILABLE or OCR_ENGINE_TYPE == 'ddddocr'):
                # 策略三：最後退回至高強度預處理圖的 ddddocr 辨識
                if not hasattr(self, '_ddddocr_instance') or self._ddddocr_instance is None:
                    import ddddocr
                    self._ddddocr_instance = ddddocr.DdddOcr(show_ad=False)
                success, encoded_image = cv2.imencode('.png', processed)
                if success:
                    res = self._ddddocr_instance.classification(encoded_image.tobytes())
                    return res.strip()

            # 對於非驗證碼（如按鈕），優先使用 cnocr
            if CNOCR_AVAILABLE or OCR_ENGINE_TYPE == 'cnocr':
                if not hasattr(self, '_cnocr_instance') or self._cnocr_instance is None:
                    from cnocr import CnOcr
                    self._cnocr_instance = CnOcr()
                
                # 單行文字辨識
                res = self._cnocr_instance.ocr_for_single_line(img)
                text = res.get('text', '').strip() if res else ''
                
                # 降級嘗試：在灰度圖上進行辨識
                if not text or res.get('score', 0) < 0.2:
                    gray_img = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
                    res_gray = self._cnocr_instance.ocr_for_single_line(gray_img)
                    if res_gray and res_gray.get('score', 0) > res.get('score', 0):
                        text = res_gray.get('text', '').strip()
                
                # 預處理中英文按鈕文字中的常見噪聲符號
                text = text.replace('|V', '').replace('|v', '').replace('|', '')
                text = text.replace('（', '').replace('）', '').replace('(', '').replace(')', '')
                return text.strip()
                
            elif OCR_ENGINE_TYPE == 'ddddocr':
                if not hasattr(self, '_ddddocr_instance') or self._ddddocr_instance is None:
                    import ddddocr
                    self._ddddocr_instance = ddddocr.DdddOcr(show_ad=False)
                success, encoded_image = cv2.imencode('.png', processed)
                if success:
                    res = self._ddddocr_instance.classification(encoded_image.tobytes())
                    return res.strip()

            elif OCR_ENGINE_TYPE == 'tesseract' or TESSERACT_AVAILABLE:
                import pytesseract
                config = '--psm 7 --oem 3 -c tessedit_char_whitelist=abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'
                res = pytesseract.image_to_string(processed, config=config)
                return res.strip()
                
        except Exception as e:
            self.logger(f"[VDE] OCR 辨識出錯: {e}")
            return ""
        
        return ""

    def cleanup(self):
        if self._sct:
            try:
                self._sct.close()
            except Exception:
                pass


# ════════════════════════════════════════════════════════════════════════════
# 【 Beta 核心 】UI 狀態機
# ════════════════════════════════════════════════════════════════════════════
class UIStateMachine:
    """
    UI 狀態機 - 識別當前畫面狀態並選擇對應動作。

    用途範例（遊戲自動化）：
      Home 狀態  -> 執行進入戰鬥腳本
      Battle 狀態 -> 執行戰鬥操作腳本
      Store 狀態  -> 執行購買腳本
      Error 狀態  -> 執行關閉廣告/彈窗腳本
    """

    def __init__(self, vde, logger=None):
        self.vde = vde               # VisualDetectionEngine 實例
        self.logger = logger or print
        self.states = {}             # {state_name: config_dict}
        self.error_handlers = []     # [{template_path, close_x, close_y, threshold}]
        self.current_state = "unknown"

    # ------ 狀態管理 ------
    def add_state(self, state_name, config):
        """
        新增 UI 狀態。
        config = {
            'template_path': '辨識此狀態的圖片路徑',
            'threshold': 0.8,
            'script': '對應腳本檔名.json'
        }
        """
        self.states[state_name] = config
        self.logger(f"[SM] 新增狀態: {state_name}")

    def remove_state(self, state_name):
        self.states.pop(state_name, None)

    def add_error_handler(self, template_path, close_x, close_y, threshold=0.75):
        """新增異常元素處理（廣告 / 更新彈窗）。"""
        self.error_handlers.append({
            'template_path': template_path,
            'close_x': close_x,
            'close_y': close_y,
            'threshold': threshold
        })
        self.logger(f"[SM] 新增錯誤處理器: {os.path.basename(template_path)}")

    # ------ 偵測 ------
    def detect_current_state(self, screen_img):
        """偵測當前畫面屬於哪個已定義狀態，回傳狀態名稱。"""
        if not CV2_AVAILABLE or screen_img is None:
            return "unknown"
        for name, cfg in self.states.items():
            path = cfg.get('template_path', '')
            if not path or not os.path.exists(path):
                continue
            tmpl = cv2.imread(path)
            if tmpl is None:
                continue
            hits = self.vde.find_all_matches(
                screen_img, tmpl, cfg.get('threshold', 0.8))
            if hits:
                self.current_state = name
                self.logger(f"[SM] 偵測到狀態: {name}")
                return name
        self.current_state = "unknown"
        return "unknown"

    def check_and_handle_errors(self, screen_img):
        """
        掃描畫面是否有異常元素（廣告/彈窗），偵測到則自動點擊關閉。
        回傳 True 代表有處理，False 代表沒有。
        """
        if not CV2_AVAILABLE or screen_img is None:
            return False
        for handler in self.error_handlers:
            path = handler.get('template_path', '')
            if not path or not os.path.exists(path):
                continue
            tmpl = cv2.imread(path)
            if tmpl is None:
                continue
            hits = self.vde.find_all_matches(
                screen_img, tmpl, handler.get('threshold', 0.75))
            if hits:
                cx, cy = handler['close_x'], handler['close_y']
                self.logger(f"[SM] 偵測到異常元素，點擊關閉: ({cx},{cy})")
                ctypes.windll.user32.SetCursorPos(int(cx), int(cy))
                time.sleep(0.1)
                # 模擬左鍵 down + up
                class _MI(ctypes.Structure):
                    _fields_ = [("dx",ctypes.c_long),("dy",ctypes.c_long),
                                ("mouseData",ctypes.c_ulong),("dwFlags",ctypes.c_ulong),
                                ("time",ctypes.c_ulong),("dwExtraInfo",ctypes.POINTER(ctypes.c_ulong))]
                class _IN(ctypes.Structure):
                    _fields_ = [("type",ctypes.c_ulong),("mi",_MI)]
                for flag in [0x0002, 0x0004]:
                    inp = _IN(); inp.type = 0
                    inp.mi = _MI(0,0,0,flag,0,None)
                    ctypes.windll.user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(inp))
                    time.sleep(0.05)
                return True
        return False

    def get_script_for_state(self, state_name):
        """取得指定狀態對應的腳本路徑。"""
        return self.states.get(state_name, {}).get('script', None)


# ====== RecorderApp 類別與其餘程式碼 ======
SCRIPTS_DIR = os.path.join(_dir, "scripts")
LAST_SCRIPT_FILE = os.path.join(_dir, "last_script.txt")
LAST_SKIN_FILE = os.path.join(_dir, "last_skin.txt")  # 新增這行
MOUSE_SAMPLE_INTERVAL = 0.01  # 10ms


class Tooltip:
    def __init__(self, widget, text):
        self.widget = widget
        self.text = text
        self.tipwindow = None
        widget.bind("<Enter>", self.show_tip)
        widget.bind("<Leave>", self.hide_tip)

    def show_tip(self, event=None):
        if self.tipwindow or not self.text:
            return
        x = self.widget.winfo_rootx() + 20
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 5
        self.tipwindow = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        label = tk.Label(
            tw, text=self.text, background="#ffffe0",
            relief="solid", borderwidth=1,
            font=font_tuple(9)
        )
        label.pack(ipadx=6, ipady=2)

    def hide_tip(self, event=None):
        if self.tipwindow:
            self.tipwindow.destroy()
            self.tipwindow = None

def get_dpi_scale():
    """獲取 Windows 系統的 DPI 縮放比例"""
    try:
        # 設定 DPI Awareness
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PROCESS_PER_MONITOR_DPI_AWARE
    except:
        pass
    
    try:
        # 獲取系統 DPI
        hdc = ctypes.windll.user32.GetDC(0)
        dpi = ctypes.windll.gdi32.GetDeviceCaps(hdc, 88)  # LOGPIXELSX
        ctypes.windll.user32.ReleaseDC(0, hdc)
        scale = dpi / 96.0  # 96 DPI 是 100% 縮放
        return scale
    except:
        return 1.0

def get_screen_resolution():
    """獲取螢幕解析度"""
    try:
        user32 = ctypes.windll.user32
        width = user32.GetSystemMetrics(0)   # SM_CXSCREEN
        height = user32.GetSystemMetrics(1)  # SM_CYSCREEN
        return (width, height)
    except:
        return (1920, 1080)  # 預設值

def get_window_info(hwnd):
    """獲取視窗的完整資訊（包含 DPI、解析度等）"""
    try:
        # 獲取視窗矩形
        rect = win32gui.GetWindowRect(hwnd)
        width = rect[2] - rect[0]
        height = rect[3] - rect[1]
        pos = (rect[0], rect[1])
        
        # 獲取系統資訊
        dpi_scale = get_dpi_scale()
        screen_res = get_screen_resolution()
        
        return {
            "size": (width, height),
            "position": pos,
            "dpi_scale": dpi_scale,
            "screen_resolution": screen_res,
            "client_size": (width, height)  # 實際可用區域
        }
    except Exception as e:
        return None

def screen_to_client(hwnd, x, y):
    # 螢幕座標轉視窗內座標
    left, top, right, bottom = win32gui.GetWindowRect(hwnd)
    return x - left, y - top

def client_to_screen(hwnd, x, y):
    left, top, right, bottom = win32gui.GetWindowRect(hwnd)
    return left + x, top + y

def _time_cycle_display_remaining(phase, deadline, interval, now):
    if not phase or deadline is None:
        return None

    phase_remaining = max(0.0, deadline - now)
    if phase == "running":
        return phase_remaining, phase_remaining + max(0.0, interval)
    return 0.0, phase_remaining

class RecorderApp(tb.Window):
    def __init__(self):
        # 初始化基本變數
        self.recording = False
        self.playing = False
        self.paused = False
        self.events = []
        self.models_loaded = False
        self.core_recorder = None
        self.vde = None
        
        # 群組播放佇列狀態
        self.playlist_data = []
        self._current_pl_index = -1
        self._is_playlist_playing = False
        self._drag_start_index = None

        self.user_config = load_user_config()
        self.sound_enabled = bool(self.user_config.get("sound_enabled", False))
        skin = self.user_config.get("skin", "darkly")
        # 讀取最後一次語言設定，預設繁體中文
        lang = self.user_config.get("language", "繁體中文")
        super().__init__(themename=skin)
        
        # 設定應用程式圖示 (這會讓 messagebox 也繼承圖示)
        try:
            icon_path = os.path.join(_dir, "umi_奶茶色.ico")
            if os.path.exists(icon_path):
                self.iconbitmap(icon_path)
        except Exception as e:
            print(f"Failed to set icon: {e}")
        
        # 初始化非同步日誌隊列 (必須在 super().__init__ 後，否則 self.after 會遞迴崩潰)
        import queue
        self.log_queue = queue.Queue()
        self.after(100, self._process_log_queue_loop)
        
        self.language_var = tk.StringVar(self, value=lang)
        self._hotkey_handlers = {}
        # 用來儲存腳本快捷鍵的 handler id
        self._script_hotkey_handlers = {}
        #  快捷鍵健康檢查變數
        self._last_hotkey_register_time = 0
        self._hotkey_check_failures = 0
        # MiniMode 管理器（由 mini.py 提供）
        self.mini_window = None
        self.mini_mode_on = False
        self.target_hwnd = None
        self.target_title = None
        
        # 首次運行標誌（用於控制是否顯示快捷鍵提示）
        self._is_first_run = self.user_config.get("first_run", True)
        if self._is_first_run:
            # 標記為已運行過
            self.user_config["first_run"] = False
            save_user_config(self.user_config)

        # 讀取 hotkey_map，若無則用預設
        default_hotkeys = {
            "start": "F10",
            "pause": "F11",
            "stop": "F9",
            "play": "F12",
            "mini": "alt+`",
            "force_quit": "ctrl+alt+z"  # 強制停止的預設快捷鍵
        }
        self.hotkey_map = self.user_config.get("hotkey_map", default_hotkeys)
        
        # 確保 force_quit 存在（向下相容舊配置）
        if "force_quit" not in self.hotkey_map:
            self.hotkey_map["force_quit"] = "ctrl+alt+z"

        # ====== 統一字體 style ======
        self.style.configure("My.TButton", font=font_tuple(9))
        self.style.configure("SideNav.TButton", font=font_tuple(8), padding=(1, 0))
        self.style.configure("My.TLabel", font=font_tuple(9))
        self.style.configure("My.TEntry", font=font_tuple(9))
        self.style.configure("My.TCombobox", font=font_tuple(9))
        self.style.configure("CompactMy.TEntry", font=font_tuple(9), padding=(7, 7))
        self.style.configure("CompactMy.TCombobox", font=font_tuple(9), padding=(7, 7, 10, 4))
        self.style.configure("CompactParameter.TEntry", font=font_tuple(9), padding=(6, 6))
        parameter_background = "#30363d"
        parameter_border = "#555b63"
        self.parameter_background = parameter_background
        self.parameter_border = parameter_border
        self.style.configure(
            "ParameterGroup.TLabel",
            font=font_tuple(9),
            background=parameter_background,
            foreground="#f5f5f5",
            padding=(4, 0),
        )
        self.style.configure(
            "ParameterGroup.TEntry",
            font=font_tuple(9),
            foreground="#f5f5f5",
            fieldbackground=parameter_background,
            background=parameter_background,
            bordercolor=parameter_background,
            lightcolor=parameter_background,
            darkcolor=parameter_background,
            padding=(4, 4),
        )
        self.style.configure(
            "ParameterGroup.TCheckbutton",
            font=font_tuple(9),
            background=parameter_background,
            foreground="#f5f5f5",
            padding=(4, 4),
        )

        self.style.configure(
            "ParameterGroup.TButton",
            font=font_tuple(9),
            background=parameter_background,
            foreground="#f5f5f5",
            borderwidth=0,
            relief="flat",
            padding=(6, 4),
        )
        self.style.configure(
            "SaveScript.TButton",
            font=font_tuple(9),
            background="#1F655D",
            foreground="#ffffff",
            borderwidth=0,
            relief="flat",
            padding=(6, 4),
        )
        self.style.map(
            "SaveScript.TButton",
            background=[("pressed", "#174E48"), ("hover", "#28776D")],
            foreground=[("pressed", "#ffffff"), ("hover", "#ffffff")],
        )
        self.style.configure(
            "SoundSettings.TButton",
            font=font_tuple(8),
            background="#3A444D",
            foreground="#f5f5f5",
            borderwidth=0,
            relief="flat",
            padding=(1, 0),
        )
        self.style.map(
            "SoundSettings.TButton",
            background=[("pressed", "#9A6700"), ("hover", "#B8860B")],
            foreground=[("pressed", "#ffffff"), ("hover", "#ffffff")],
        )

        parameter_group_frames = []
        parameter_group_height = 0
        def create_control_group(parent, column, text, variable, tooltip, padx=4, place_managed=False):
            group = tk.Frame(
                parent,
                bg=parameter_background,
                highlightbackground=parameter_border,
                highlightthickness=1,
                bd=0,
            )
            if not place_managed:
                group.grid(row=0, column=column, sticky="w", padx=padx)
            control = tb.Checkbutton(
                group,
                text=text,
                variable=variable,
                style="ParameterGroup.TCheckbutton",
            )
            control.update_idletasks()
            group.configure(
                width=control.winfo_reqwidth() + 2,
                height=action_control_height,
            )
            group.pack_propagate(False)
            control.pack(fill="both", expand=True)
            control.tooltip = Tooltip(control, tooltip)
            return control

        def create_blank_group(parent, row, column, place_managed=False):
            group = tk.Frame(
                parent,
                bg=parameter_background,
                highlightbackground=parameter_border,
                highlightthickness=1,
                bd=0,
            )
            if not place_managed:
                group.grid(row=row, column=column, sticky="nsew")
            return group

        self.style.configure("My.TCheckbutton", font=font_tuple(9))
        self.style.configure("miniBold.TButton", font=font_tuple(9, "bold"))
        
        # 設定特定 bootstyle 按鈕的字體
        for b_style in ["info", "danger", "warning", "success", "primary", "secondary"]:
            self.style.configure(f"{b_style}.TButton", font=font_tuple(9))
            self.style.configure(f"{b_style}.Outline.TButton", font=font_tuple(8))

        self.style.map(
            "info.TButton",
            background=[("disabled", "#383838"), ("pressed", "#168be3"), ("hover", "#64c5ff")],
            foreground=[("disabled", "#888888"), ("pressed", "#ffffff"), ("hover", "#ffffff")],
        )

        self.title(f"ChroLens_Mimic_{VERSION}")
        # 設定視窗圖示 (使用統一工具)
        set_window_icon(self)
        # 關閉視窗時使用強制關閉清理函式
        try:
            self.protocol("WM_DELETE_WINDOW", self.force_quit)
        except Exception:
            pass

        # 在左上角建立一個小label作為icon區域的懸浮觸發點
        self.icon_tip_label = tk.Label(self, width=2, height=1, bg=self.cget("background"))
        self.icon_tip_label.place(x=0, y=0)
        window_title = self.title()
        Tooltip(self.icon_tip_label, f"{window_title}_By_Lucien")

        # 設定響應式佈局 (Responsive Layout / Adaptive Window)
        # 設定最小視窗尺寸並允許彈性調整
        self.resizable(True, True)  # 允許調整大小
        scale = float(self.tk.call("tk", "scaling")) / (96 / 72)
        initial_width, _ = fit_window_to_work_area(
            self, preferred=(1150, 620),
            minimum=(max(760, round(435 * scale)), max(540, round(309 * scale))),
            saved=self.user_config.get("main_geometry"),
        )
        
        # 啟用內容自動適應
        self.update_idletasks()  # 更新所有待處理的 GUI 事件
        
        self.recording = False
        self.playing = False
        self.paused = False
        self.events = []
        self.speed = 1.0
        self._record_start_time = None
        self._play_start_time = None
        self._total_play_time = 0
        self._time_cycle_interval = 0.0

        # 設定腳本資料夾
        configured_script_dir = self.user_config.get("script_dir") or SCRIPTS_DIR
        configured_script_dir = os.path.expandvars(os.path.expanduser(configured_script_dir))
        if not os.path.isabs(configured_script_dir):
            configured_script_dir = os.path.join(_dir, configured_script_dir)
        configured_script_dir = os.path.abspath(configured_script_dir)
        self.script_dir = configured_script_dir
        if self.user_config.get("script_dir") != self.script_dir:
            self.user_config["script_dir"] = self.script_dir
            save_user_config(self.user_config)
        if not os.path.exists(self.script_dir):
            os.makedirs(self.script_dir, exist_ok=True)
        
        # ====== 新增管理器 ======
        # 多螢幕管理器
        self.multi_monitor = None
        # 排程管理器 - 初始化背景執行緒檢查排程
        self.schedule_manager = ScheduleManager(self)
        # 效能優化器
        self.performance_optimizer = None

        # ====== 【 Beta 新增 】視覺偵測引擎越歷 ======
        self.vde = None                     # VisualDetectionEngine 實例
        self.ui_state_machine = None        # UIStateMachine 實例
        self.visual_anchor_enabled = tk.BooleanVar(value=False)  # 智慧追蹤 Beta 暫停
        self.visual_roi_radius = tk.IntVar(value=150)            # ROI 半徑
        self.visual_threshold = tk.DoubleVar(value=0.8)          # 匹配閾値
        self.visual_capture_radius = tk.IntVar(value=50)         # 截取模板範圍
        self.visual_templates = {}  # {event_index: template_path}
        self.visual_states = {}     # 狀態機狀態記錄



        # ====== 上方操作區 ======
        frm_top = tb.Frame(self, padding=(2, 1, 2, 1))
        frm_top.pack(fill="x")
        frm_top.grid_columnconfigure(7, weight=1)
        main_button_width = 12

        self.btn_start = tb.Button(frm_top, text=f"開始錄製 ({self.hotkey_map['start']})", command=self.start_record, bootstyle=INFO, width=main_button_width)
        self.btn_start.grid(row=0, column=0, padx=(0, 1))
        self.btn_pause = tb.Button(frm_top, text=f"暫停({self.hotkey_map['pause']})", command=self.toggle_pause, bootstyle=INFO, width=main_button_width)
        self.btn_pause.grid(row=0, column=1, padx=(0, 1))
        self.btn_stop = tb.Button(frm_top, text=f"停止({self.hotkey_map['stop']})", command=self.stop_all, bootstyle=INFO, width=main_button_width)
        self.btn_stop.grid(row=0, column=2, padx=(0, 1))
        self.btn_play = tb.Button(frm_top, text=f"執行 ({self.hotkey_map['play']})", command=self.play_record, bootstyle=INFO, width=main_button_width)
        self.btn_play.grid(row=0, column=3, padx=(0, 1))
        self._sync_action_button_states()

        # ====== MiniMode 按鈕 ======
        self.mini_mode_btn = tb.Button(
            frm_top, text="MiniMode", bootstyle=INFO,
            command=self.toggle_mini_mode, width=main_button_width
        )
        self.mini_mode_btn.grid(row=0, column=4, padx=(0, 1))
        self.mini_mode_btn.update_idletasks()
        action_control_height = self.mini_mode_btn.winfo_reqheight()

        # ====== 下方操作區 ======
        frm_bottom = tb.Frame(self, padding=(2, 0, 2, 1))
        frm_bottom.pack(fill="x")

        def create_parameter_group(column, label_text, variable, width, justify="left"):
            group = tk.Frame(
                frm_bottom,
                bg=parameter_background,
                highlightbackground=parameter_border,
                highlightthickness=1,
                bd=0,
            )
            group.grid(row=0, column=column, sticky="w", padx=(0, 1))
            parameter_group_frames.append(group)
            label = tb.Label(group, text=label_text, style="ParameterGroup.TLabel")
            label.pack(side="left")
            entry = tb.Entry(
                group,
                textvariable=variable,
                width=width,
                justify=justify,
                style="ParameterGroup.TEntry",
            )
            entry.pack(side="left")
            return label, entry

        self.speed_var = tk.StringVar(value=self.user_config.get("speed", "100"))
        self.lbl_speed, speed_entry = create_parameter_group(0, "速度", self.speed_var, 4)
        ui_lang_map = LANG_MAP.get(self.language_var.get(), LANG_MAP["繁體中文"])
        self.speed_tooltip = Tooltip(self.lbl_speed, ui_lang_map["速度提示"])
        self.update_speed_tooltip()
        saved_lang = self.user_config.get("language", "繁體中文")
        self.language_var = tk.StringVar(self, value=saved_lang)

        self.repeat_var = tk.StringVar(value=self.user_config.get("repeat", "1"))
        self.repeat_label, entry_repeat = create_parameter_group(1, "重複", self.repeat_var, 4)
        # 添加重複次數的懸浮提示
        self.repeat_tooltip = Tooltip(self.repeat_label, ui_lang_map["重複次數提示"])

        self.repeat_time_var = tk.StringVar(value="00:00:00")
        self.repeat_time_label, entry_repeat_time = create_parameter_group(
            2, "執行時間", self.repeat_time_var, 8, justify="center"
        )
        self.repeat_time_tooltip = Tooltip(
            self.repeat_time_label,
            ui_lang_map["執行時間提示"]
        )
        self.stop_condition_var = tk.StringVar(value="repeat")

        self.repeat_interval_var = tk.StringVar(value="00:00:00")
        self.repeat_interval_label, repeat_interval_entry = create_parameter_group(
            3, "重複間隔", self.repeat_interval_var, 8, justify="center"
        )
        self.repeat_interval_tooltip = Tooltip(
            self.repeat_interval_label,
            ui_lang_map["重複間隔提示"]
        )

        frm_bottom.update_idletasks()
        self.repeat_interval_tooltip.text = ui_lang_map["重複間隔提示"]
        parameter_group_height = max(
            (group.winfo_reqheight() for group in parameter_group_frames),
            default=0,
        )

        self.random_interval_var = tk.BooleanVar(value=False)
        self.random_interval_check = create_control_group(
            frm_bottom,
            4,
            "隨機",
            self.random_interval_var,
            ui_lang_map["隨機間隔提示"],
            padx=(0, 1),
            place_managed=True,
        )
        self.random_interval_tooltip = self.random_interval_check.tooltip
        self.random_interval_group = self.random_interval_check.master

        # ====== 自動切換 MiniMode 勾選框 ======
        self.auto_mini_var = tk.BooleanVar(value=self.user_config.get("auto_mini_mode", False))
        lang_map = LANG_MAP.get(saved_lang, LANG_MAP["繁體中文"])
        self.main_auto_mini_check = create_control_group(
            frm_top,
            5,
            lang_map.get("自動切換", "自動切換"),
            self.auto_mini_var,
            lang_map.get("勾選時，程式錄製/執行將自動轉換", "勾選時，程式錄製/執行將自動轉換"),
            padx=(0, 1),
        )
        
        # ====== 隱藏到系統匣勾選框 ======
        self.hide_to_tray_var = tk.BooleanVar(value=self.user_config.get("hide_to_tray", False))
        self.hide_to_tray_check = create_control_group(
            frm_top,
            6,
            lang_map.get("隱藏", "隱藏"),
            self.hide_to_tray_var,
            lang_map.get("勾選後最小化將隱藏至系統匣", "勾選後最小化將隱藏至系統匣"),
            padx=(0, 1),
        )
        top_blank_group = create_blank_group(frm_top, 0, 7)
        
        # 系統匣圖示實例
        self.tray_icon = None
        
        # 綁定最小化事件
        self.bind("<Unmap>", self._on_minimize)

        
        # ====== 儲存按鈕 ======
        self.save_script_btn_text = tk.StringVar(value=LANG_MAP.get(saved_lang, LANG_MAP["繁體中文"])["儲存"])
        self.save_script_group = tk.Frame(
            frm_bottom,
            bg=parameter_background,
            highlightbackground=parameter_border,
            highlightthickness=1,
            bd=0,
        )
        self.save_script_btn = tb.Button(
            self.save_script_group, textvariable=self.save_script_btn_text,
            style="SaveScript.TButton",
            command=self.save_script_settings
        )
        self.save_script_btn.pack(fill="both", expand=True)
        self.save_script_group.update_idletasks()
        self.save_script_group.configure(
            width=self.save_script_btn.winfo_reqwidth() + 2,
            height=action_control_height,
        )
        self.save_script_group.pack_propagate(False)

        self.sound_enabled_var = tk.BooleanVar(value=self.sound_enabled)
        self.sound_settings_group = tk.Frame(
            frm_bottom,
            bg=parameter_background,
            highlightbackground=parameter_border,
            highlightthickness=1,
            bd=0,
        )
        self.sound_toggle = tb.Checkbutton(
            self.sound_settings_group,
            text="",
            variable=self.sound_enabled_var,
            style="ParameterGroup.TCheckbutton",
            command=self._on_sound_toggle,
        )
        self.sound_toggle.pack(side="left", fill="y", padx=(2, 0))
        self.sound_settings_button = tb.Button(
            self.sound_settings_group,
            text=lang_map["音效"],
            style="SoundSettings.TButton",
            command=self.open_sound_settings,
        )
        self.sound_settings_button.pack(side="left", fill="both", expand=True)
        self.sound_settings_group.update_idletasks()
        self.sound_settings_group.configure(
            width=self.main_auto_mini_check.master.winfo_reqwidth(),
            height=action_control_height,
        )
        self.sound_settings_group.pack_propagate(False)
        self.stop_condition_group = tk.Frame(
            frm_bottom,
            bg=parameter_background,
            highlightbackground=parameter_border,
            highlightthickness=1,
            bd=0,
        )
        self.stop_condition_button = tb.Button(
            self.stop_condition_group,
            text=lang_map["停止條件"],
            style="SoundSettings.TButton",
            command=self.open_stop_condition_settings,
        )
        self.stop_condition_button.pack(fill="both", expand=True)
        self.stop_condition_group.update_idletasks()
        self.stop_condition_group.configure(
            width=self.stop_condition_button.winfo_reqwidth() + 2,
            height=action_control_height,
        )
        self.stop_condition_group.pack_propagate(False)
        self.bottom_blank_group = create_blank_group(frm_bottom, 0, 6, place_managed=True)

        alignment_pending = False
        compact_toolbars = False

        def align_save_group():
            nonlocal alignment_pending
            alignment_pending = False
            if compact_toolbars or not self.save_script_group.winfo_exists():
                return
            bottom_padding = self.tk.splitlist(frm_bottom.cget("padding"))
            left_padding = self.winfo_pixels(bottom_padding[0])
            right_padding = self.winfo_pixels(bottom_padding[2]) if len(bottom_padding) >= 4 else left_padding
            bottom_left = frm_bottom.winfo_rootx() + left_padding
            bottom_right = frm_bottom.winfo_rootx() + frm_bottom.winfo_width() - right_padding
            mini_left_in_bottom = self.mini_mode_btn.winfo_rootx() - bottom_left
            mini_width = self.mini_mode_btn.winfo_width()
            if mini_width <= 1:
                mini_width = self.mini_mode_btn.winfo_reqwidth()
            random_width = min(self.random_interval_group.winfo_reqwidth(), mini_width)
            save_width = max(1, mini_width - random_width)

            self.random_interval_group.place(
                x=mini_left_in_bottom,
                y=0,
                width=random_width,
                height=action_control_height,
            )
            self.save_script_group.configure(width=save_width, height=action_control_height)
            self.save_script_group.place(
                x=mini_left_in_bottom + random_width,
                y=0,
                width=save_width,
                height=action_control_height,
            )
            mini_right_in_bottom = mini_left_in_bottom + mini_width
            auto_group = self.main_auto_mini_check.master
            auto_left = auto_group.winfo_rootx() - bottom_left
            auto_width = auto_group.winfo_width()
            if auto_width <= 1:
                auto_width = auto_group.winfo_reqwidth()
            auto_right = auto_left + auto_width
            hide_group = self.hide_to_tray_check.master
            hide_left = hide_group.winfo_rootx() - bottom_left
            row_gap = max(0, hide_left - auto_right)
            parent_right = bottom_right - bottom_left
            stop_condition_left = max(
                mini_right_in_bottom,
                min(parent_right, hide_left),
            )
            hide_width = hide_group.winfo_width()
            if hide_width <= 1:
                hide_width = hide_group.winfo_reqwidth()
            stop_condition_width = min(
                hide_width,
                max(0, parent_right - stop_condition_left),
            )
            self.stop_condition_group.configure(width=stop_condition_width)
            sound_width = max(0, stop_condition_left - auto_left - row_gap)
            self.sound_settings_group.place(
                x=auto_left,
                y=0,
                width=sound_width,
                height=action_control_height,
            )
            self.stop_condition_group.place(
                x=stop_condition_left,
                y=0,
                width=stop_condition_width,
                height=action_control_height,
            )
            blank_left = stop_condition_left + stop_condition_width
            self.bottom_blank_group.place(
                x=blank_left,
                y=0,
                width=max(0, bottom_right - bottom_left - blank_left),
                height=action_control_height,
            )

        def schedule_alignment(event=None):
            nonlocal alignment_pending
            if not alignment_pending:
                alignment_pending = True
                self.after_idle(align_save_group)

        for layout_widget in (self, frm_top, frm_bottom):
            layout_widget.bind("<Configure>", schedule_alignment, add="+")
        schedule_alignment()

        # ====== 時間輸入驗證 ======
        def validate_time_input(P):
            return re.fullmatch(r"[\d:]*", P) is not None
        vcmd = (self.register(validate_time_input), "%P")
        entry_repeat_time.config(validate="key", validatecommand=vcmd)
        repeat_interval_entry.config(validate="key", validatecommand=vcmd)

        entry_repeat.bind("<Button-3>", lambda e: self.repeat_var.set("0"))
        entry_repeat_time.bind("<Button-3>", lambda e: self.repeat_time_var.set("00:00:00"))
        repeat_interval_entry.bind("<Button-3>", lambda e: self.repeat_interval_var.set("00:00:00"))

        def on_repeat_time_change(*args):
            t = self.repeat_time_var.get()
            seconds = self._parse_time_to_seconds(t)
            if self._is_playlist_selected():
                self._update_playlist_total_time()
            elif self.stop_condition_var.get() == "time" and seconds > 0:
                self.update_total_time_label(seconds)
            elif self.stop_condition_var.get() == "time":
                self.update_total_time_label(0)
        self.repeat_time_var.trace_add("write", on_repeat_time_change)
        for duration_var in (self.speed_var, self.repeat_var, self.repeat_interval_var):
            duration_var.trace_add("write", self._update_selected_total_time)

        # ====== 腳本選單區 ======
        frm_script = tb.Frame(self, padding=(2, 0, 2, 1))
        frm_script.pack(fill="x")
        frm_script.grid_columnconfigure(2, weight=1)
        self.script_menu_label = tb.Label(frm_script, text="腳本", style="My.TLabel")
        self.script_menu_label.grid_remove()
        self.script_var = tk.StringVar(value=self.user_config.get("last_script", "") or "腳本選單")
        self.script_combo = tb.Combobox(frm_script, textvariable=self.script_var, width=19, state="readonly", style="CompactMy.TCombobox")
        self.script_combo.grid(row=0, column=0, sticky="w", padx=(0, 1))
        self.rename_var = tk.StringVar()
        self.rename_group = tk.Frame(
            frm_script,
            bg=parameter_background,
            highlightbackground=parameter_border,
            highlightthickness=1,
            bd=0,
        )
        self.rename_group.grid(row=0, column=1, sticky="ew", padx=0)
        self.rename_entry = tb.Entry(
            self.rename_group,
            textvariable=self.rename_var,
            width=19,
            style="ParameterGroup.TEntry",
        )
        self.rename_entry.pack(side="left")
        self.rename_btn = tb.Button(
            self.rename_group,
            text=lang_map["重新命名"],
            command=self.rename_script,
            style="ParameterGroup.TButton",
            width=12,
        )
        self.rename_btn.pack(side="left")
        self.update_idletasks()
        interval_group = self.repeat_interval_label.master
        target_width = (
            interval_group.winfo_rootx() + interval_group.winfo_width()
            - self.rename_group.winfo_rootx()
        )
        button_width = self.rename_btn.winfo_reqwidth()
        entry_char_width = self.rename_entry.winfo_reqwidth() / max(1, int(self.rename_entry.cget("width")))
        if target_width > button_width + entry_char_width + 4:
            entry_width = max(1, int((target_width - button_width - 4) / entry_char_width))
            self.rename_entry.configure(width=entry_width)
            self.rename_group.configure(width=target_width)
            self.rename_group.grid_propagate(False)
            self.rename_group.master.grid_columnconfigure(1, minsize=target_width)
            self.update_idletasks()
            target_right = interval_group.winfo_rootx() + interval_group.winfo_width()
            actual_right = self.rename_group.winfo_rootx() + self.rename_group.winfo_width()
            if actual_right != target_right:
                self.rename_group.configure(width=target_width + target_right - actual_right)
        create_blank_group(frm_script, 0, 2)

        # ====== 滑鼠模式（預設開啟，隱藏勾選框不讓使用者更改）======
        self.mouse_mode_var = tk.BooleanVar(value=True)  # 強制為 True

        self.script_combo.bind("<<ComboboxSelected>>", self.on_script_selected)
        # 綁定點擊事件，在展開下拉選單前自動重新整理列表
        self.script_combo.bind("<Button-1>", self._on_script_combo_click)


        # ====== 日誌顯示區 ======
        frm_log = tb.Frame(self, padding=(2, 0, 1, 0))
        frm_log.pack(fill="x")
        log_title_frame = tb.Frame(frm_log)
        log_title_frame.pack(fill="x")
        self.update_idletasks()
        status_field_height = parameter_group_height

        # 顯示目前選定的目標視窗，並將剩餘寬度留給名稱
        target_field = tk.Frame(
            log_title_frame,
            bg=parameter_background,
            highlightbackground=parameter_border,
            highlightthickness=1,
            bd=0,
            height=status_field_height,
        )
        self.target_field = target_field
        target_field.pack_propagate(False)
        self.select_target_btn = tb.Button(
            target_field,
            text=lang_map["選擇視窗"],
            command=self.select_target_window,
            style="ParameterGroup.TButton",
            width=7,
        )
        self.select_target_btn.pack(side="right", fill="both", expand=True)
        self.target_label = tb.Label(
            target_field, text="",
            font=font_tuple(10),
            foreground="#FF9500",
            background=parameter_background,
            anchor="w",
            cursor="hand2"  # 滑鼠懸停時顯示手型游標
        )
        self.target_label.pack(side="left", fill="both", expand=True, padx=(4, 2))
        # 綁定左鍵點擊事件來重新整理相同視窗
        self.target_label.bind("<Button-1>", self._refresh_target_window)
        # 綁定右鍵點擊事件來取消視窗選擇
        self.target_label.bind("<Button-3>", self._clear_target_window)

        # 錄製時間（使用 Frame 包裹多個 Label 實現部分變色）
        time_frame = tk.Frame(log_title_frame, relief="solid", borderwidth=1, bg=self.cget("background"), padx=2, height=status_field_height)
        time_frame.pack(side="right", padx=0)
        self.time_frame = time_frame
        clock_font = ("Segoe UI", 10)
        def create_clock_content(frame):
            content = tk.Frame(frame, bg=self.cget("background"))
            content.pack(expand=True)
            return content

        time_content = create_clock_content(time_frame)
        self.time_label_prefix = tb.Label(time_content, text="錄製", font=clock_font, foreground="#15D3BD")
        self.time_label_prefix.pack(side="left", padx=0)
        # 分段顯示：時:分:秒 (可獨立設定顏色)
        self.time_label_h = tb.Label(time_content, text="00", font=clock_font, foreground="#888888")
        self.time_label_h.pack(side="left", padx=0)
        tb.Label(time_content, text=":", font=clock_font, foreground="#888888").pack(side="left", padx=0)
        self.time_label_m = tb.Label(time_content, text="00", font=clock_font, foreground="#888888")
        self.time_label_m.pack(side="left", padx=0)
        tb.Label(time_content, text=":", font=clock_font, foreground="#888888").pack(side="left", padx=0)
        self.time_label_s = tb.Label(time_content, text="00", font=clock_font, foreground="#888888")
        self.time_label_s.pack(side="left", padx=0)
        self.update_idletasks()
        time_frame.configure(width=time_frame.winfo_reqwidth(), height=status_field_height)
        time_frame.pack_propagate(False)

        # 單次剩餘（使用 Frame 包裹多個 Label 實現部分變色）
        countdown_frame = tk.Frame(log_title_frame, relief="solid", borderwidth=1, bg=self.cget("background"), padx=2, height=status_field_height)
        countdown_frame.pack(side="right", padx=0)
        self.countdown_frame = countdown_frame
        countdown_content = create_clock_content(countdown_frame)
        self.countdown_label_prefix = tb.Label(countdown_content, text="單次", font=clock_font, foreground="#DB0E59")
        self.countdown_label_prefix.pack(side="left", padx=0)
        self.countdown_label_h = tb.Label(countdown_content, text="00", font=clock_font, foreground="#888888")
        self.countdown_label_h.pack(side="left", padx=0)
        tb.Label(countdown_content, text=":", font=clock_font, foreground="#888888").pack(side="left", padx=0)
        self.countdown_label_m = tb.Label(countdown_content, text="00", font=clock_font, foreground="#888888")
        self.countdown_label_m.pack(side="left", padx=0)
        tb.Label(countdown_content, text=":", font=clock_font, foreground="#888888").pack(side="left", padx=0)
        self.countdown_label_s = tb.Label(countdown_content, text="00", font=clock_font, foreground="#888888")
        self.countdown_label_s.pack(side="left", padx=0)
        self.update_idletasks()
        countdown_frame.configure(width=countdown_frame.winfo_reqwidth(), height=status_field_height)
        countdown_frame.pack_propagate(False)

        # 總運作（使用 Frame 包裹多個 Label 實現部分變色）
        total_frame = tk.Frame(log_title_frame, relief="solid", borderwidth=1, bg=self.cget("background"), padx=2, height=status_field_height)
        total_frame.pack(side="right", padx=0)
        self.total_frame = total_frame
        total_content = create_clock_content(total_frame)
        self.total_time_label_prefix = tb.Label(total_content, text="總時長", font=clock_font, foreground="#FF95CA")
        self.total_time_label_prefix.pack(side="left", padx=0)
        self.total_time_label_h = tb.Label(total_content, text="00", font=clock_font, foreground="#888888")
        self.total_time_label_h.pack(side="left", padx=0)
        tb.Label(total_content, text=":", font=clock_font, foreground="#888888").pack(side="left", padx=0)
        self.total_time_label_m = tb.Label(total_content, text="00", font=clock_font, foreground="#888888")
        self.total_time_label_m.pack(side="left", padx=0)
        tb.Label(total_content, text=":", font=clock_font, foreground="#888888").pack(side="left", padx=0)
        self.total_time_label_s = tb.Label(total_content, text="00", font=clock_font, foreground="#888888")
        self.total_time_label_s.pack(side="left", padx=0)
        self.update_idletasks()
        total_frame.configure(width=total_frame.winfo_reqwidth(), height=status_field_height)
        total_frame.pack_propagate(False)

        repeat_count_frame = tk.Frame(log_title_frame, relief="solid", borderwidth=1, bg=self.cget("background"), padx=4, height=status_field_height)
        repeat_count_frame.pack(side="right", padx=0)
        self.repeat_count_frame = repeat_count_frame
        repeat_count_content = tk.Frame(repeat_count_frame, bg=self.cget("background"))
        repeat_count_content.pack(expand=True)
        self.repeat_count_label_prefix = tb.Label(
            repeat_count_content, text="次數",
            font=font_tuple(10, monospace=True), foreground="#73C7D4",
        )
        self.repeat_count_label_prefix.pack(side="left", padx=0)
        self.repeat_count_label = tb.Label(
            repeat_count_content, text="0/1",
            font=font_tuple(10, monospace=True), foreground="#888888",
        )
        self.repeat_count_label.pack(side="left", padx=0)
        self.update_idletasks()
        repeat_count_frame.configure(width=repeat_count_frame.winfo_reqwidth(), height=status_field_height)
        repeat_count_frame.pack_propagate(False)
        target_field.pack(side="right", fill="x", expand=True, padx=(0, 1))
        self._status_field_height = status_field_height
        self._resize_status_frames()
        self.repeat_var.trace_add("write", lambda *_: self._update_repeat_count_label())
        self._update_repeat_count_label()

        # ====== row5 分頁區域 ======
        frm_page = tb.Frame(self, padding=(2, 0, 2, 2))
        frm_page.pack(fill="both", expand=True)
        frm_page.grid_rowconfigure(0, weight=1)
        frm_page.grid_columnconfigure(0, weight=0)  # 左側選單固定寬度
        frm_page.grid_columnconfigure(1, weight=1)  # 右側內容區彈性擴展

        # 左側欄（即時座標、頁面按鈕、底部固定按鈕）
        self.left_column_frame = tb.Frame(frm_page)
        self.left_column_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 1), pady=(1, 0))
        self.left_column_frame.grid_rowconfigure(0, weight=0)
        self.left_column_frame.grid_rowconfigure(1, weight=0)
        self.left_column_frame.grid_rowconfigure(2, weight=1)
        self.left_column_frame.grid_rowconfigure(3, weight=0)
        self.left_column_frame.grid_columnconfigure(0, weight=1)

        lang_map = LANG_MAP.get(saved_lang, LANG_MAP["繁體中文"])
        self.mouse_pos_group = tk.Frame(
            self.left_column_frame,
            bg=parameter_background,
            highlightbackground=parameter_border,
            highlightthickness=1,
            bd=0,
        )
        self.mouse_pos_group.grid(row=0, column=0, sticky="ew", padx=0, pady=(1, 1))
        self.mouse_pos_label = tb.Label(
            self.mouse_pos_group,
            text="X=0000 Y=0000",
            width=16,
            font=font_tuple(9, monospace=True),
            foreground="#668B9B",
            background=parameter_background,
            anchor="center",
            justify="center",
        )
        self.mouse_pos_label.pack(fill="both", expand=True)

        self.page_nav_frame = tb.Frame(self.left_column_frame)
        self.page_nav_frame.grid(row=1, column=0, sticky="ew")
        self.page_buttons = []
        for page_index, label_key in enumerate(("日誌顯示", "腳本設定", "指令編輯器")):
            page_button = tb.Button(
                self.page_nav_frame,
                text=lang_map[label_key],
                style="SideNav.TButton",
                bootstyle=SECONDARY,
                command=lambda index=page_index: self.show_page(index),
            )
            page_button.pack(fill="x", pady=(0, 1))
            self.page_buttons.append(page_button)
        # 右側內容區（隨視窗大小調整）
        # 設定 padding 與左側選單對齊 (左5, 上10, 右10, 下10)
        self.page_content_frame = tb.Frame(frm_page, padding=(0, 1, 0, 0))
        self.page_content_frame.grid(row=0, column=1, sticky="nsew")
        self.page_content_frame.grid_rowconfigure(0, weight=1)
        self.page_content_frame.grid_columnconfigure(0, weight=1)

        # ====== 日誌分頁容器 ======
        self.log_page_frame = tb.Frame(self.page_content_frame)
        self.log_page_frame.grid_rowconfigure(0, weight=1)
        self.log_page_frame.grid_columnconfigure(0, weight=54, uniform="log_playlist")
        self.log_page_frame.grid_columnconfigure(1, weight=46, uniform="log_playlist")

        # --- 左側日誌區 ---
        panel_style = tb.Style()
        panel_style.configure(
            "WorkspacePanel.TButton",
            font=font_tuple(9),
            padding=(1, 0),
            background=self.cget("background"),
            borderwidth=0,
            relief="flat",
        )
        panel_style.configure("WorkspacePanel.TCheckbutton", font=font_tuple(9))
        self.log_panel = tb.Frame(self.log_page_frame)
        self.log_panel.grid(row=0, column=0, sticky="nsew", padx=(0, 1))
        log_inner_frame = tb.Frame(self.log_panel)
        log_inner_frame.pack(fill="both", expand=True, padx=0, pady=(1, 0))
        log_inner_frame.grid_columnconfigure(0, weight=1)
        
        # --- 日誌控制區 ---
        log_ctrl_group = tk.Frame(
            log_inner_frame,
            bg=self.cget("background"),
            highlightbackground=parameter_border,
            highlightthickness=1,
            bd=0,
        )
        log_ctrl_group.grid(row=0, column=0, columnspan=2, sticky="ew", padx=0, pady=(0, 1))
        log_ctrl_group.grid_rowconfigure(0, weight=1)
        
        self.track_mode_var = tb.BooleanVar(value=False)
        self._saved_log_text = ""
        self._track_mode_saved_log = False
        def _on_track_mode_toggle():
            if hasattr(self, "clear_log_btn"):
                self.clear_log_btn.config(state="disabled" if self.track_mode_var.get() else "normal")
            if self.track_mode_var.get():
                current_lang_map = LANG_MAP.get(self.language_var.get(), LANG_MAP["繁體中文"])
                track_btn.config(text=current_lang_map["腳本動態"])
                try:
                    if self._is_playlist_selected():
                        target_script_path = self._current_playlist_script_path()
                    else:
                        target_script_path = getattr(self, "script_path", None)
                    if not getattr(self, "playing", False) and not self._is_playlist_selected():
                        script_file = self.script_var.get()
                        if script_file and "請選擇" not in script_file:
                            if not script_file.endswith('.json'):
                                script_file += '.json'
                            target_script_path = os.path.join(self.script_dir, script_file)
                    
                    if target_script_path and os.path.exists(target_script_path):
                        import json
                        with open(target_script_path, 'r', encoding='utf-8') as f:
                            data = json.load(f)
                            
                        try:
                            script_content = _events_to_script_text(data)
                            if not script_content.strip() or script_content.startswith("# "):
                                has_mouse = any(e.get("type") == "mouse" for e in data.get("events", []))
                                if has_mouse and len(script_content.splitlines()) <= 3:
                                    script_content = "# [提示] 這是一個純滑鼠/鍵盤錄製的軌跡腳本。\n# 若要檢視詳細座標，請關閉「腳本追蹤模式」。\n" + script_content
                        except Exception as e:
                            script_content = f"# [無法還原文字腳本]\n# 錯誤: {e}"
                    elif self._is_playlist_selected():
                        script_content = "# [群組播放佇列沒有啟用的腳本]"
                    else:
                        script_content = None

                    if script_content is not None:
                        if not self._track_mode_saved_log:
                            self._saved_log_text = self.log_text.get("1.0", "end")
                            self._track_mode_saved_log = True
                        self.log_text.config(state="normal")
                        self.log_text.delete("1.0", "end")
                        playlist_status = getattr(self, "_playlist_status_text", "")
                        if playlist_status:
                            script_content = script_content.rstrip() + f"\n\n# [播放佇列狀態] {playlist_status}"
                        self.log_text.insert("1.0", script_content + "\n")
                        self.log_text.config(state="disabled")
                        
                        # 嘗試高亮當前行（如果在播放中）
                        if getattr(self, "playing", False):
                            idx = getattr(self.core_recorder, "_current_play_index", 0)
                            header_offset = 2 if script_content.startswith("# [提示]") else 0
                            try:
                                self.log_text.config(state="normal")
                                self.log_text.tag_remove("highlight", "1.0", "end")
                                ln = idx + header_offset + 1
                                self.log_text.tag_add("highlight", f"{ln}.0", f"{ln}.end")
                                self.log_text.see(f"{ln}.0")
                                self.log_text.config(state="disabled")
                            except:
                                pass
                except Exception as e:
                    print("Track mode error:", e)
            else:
                current_lang_map = LANG_MAP.get(self.language_var.get(), LANG_MAP["繁體中文"])
                track_btn.config(text=current_lang_map["日誌動態"])
                if self._track_mode_saved_log:
                    self.log_text.config(state="normal")
                    self.log_text.delete("1.0", "end")
                    self.log_text.insert("1.0", self._saved_log_text)
                    self.log_text.config(state="disabled")
                    self.log_text.see("end")
                    self._saved_log_text = ""
                    self._track_mode_saved_log = False
                playlist_status = getattr(self, "_playlist_status_text", "")
                if playlist_status:
                    self.log(f"[播放佇列狀態] {playlist_status}")
                    
        track_btn = tb.Checkbutton(
            log_ctrl_group,
            text=lang_map["日誌動態"],
            variable=self.track_mode_var,
            bootstyle="success-round-toggle",
            style="WorkspacePanel.TCheckbutton",
            command=_on_track_mode_toggle,
        )
        track_btn.grid(row=0, column=0, sticky="nsew", padx=(4, 0))
        self.track_mode_btn = track_btn
        self._on_track_mode_toggle_cb = _on_track_mode_toggle

        def clear_log():
            if self.track_mode_var.get():
                return
            self.log_text.config(state="normal")
            self.log_text.delete("1.0", "end")
            self.log_text.config(state="disabled")
            
        clear_btn = tb.Button(
            log_ctrl_group,
            text=lang_map["清除日誌"],
            style="WorkspacePanel.TButton",
            command=clear_log,
        )
        clear_btn.grid(row=0, column=2, sticky="nsew", padx=(0, 4))
        self.clear_log_btn = clear_btn
        self.update_idletasks()
        log_ctrl_group.configure(height=parameter_group_height)
        log_ctrl_group.grid_propagate(False)
        self.mouse_pos_group.configure(height=log_ctrl_group.winfo_reqheight())
        self.mouse_pos_group.pack_propagate(False)
        
        self.log_text = tb.Text(log_inner_frame, state="disabled", font=font_tuple(9), width=45)
        self.log_text.grid(row=1, column=0, sticky="nsew")
        self._sync_status_frame_borders()
        self.log_text.tag_config("highlight", background="#2d5a2d", foreground="white")
        log_scroll = tb.Scrollbar(log_inner_frame, orient="vertical", command=self.log_text.yview, bootstyle="round")
        log_scroll.grid(row=1, column=1, sticky="ns", padx=(0, 4))
        self.log_text.config(yscrollcommand=log_scroll.set)
        
        log_inner_frame.grid_rowconfigure(0, weight=0)
        log_inner_frame.grid_rowconfigure(1, weight=1)

        # --- 右側群組播放佇列 ---
        playlist_style = tb.Style()
        playlist_style.configure("Playlist.TButton", font=font_tuple(9), padding=(1, 0))
        self.playlist_frame = tb.Frame(self.log_page_frame)
        self.playlist_frame.grid(row=0, column=1, sticky="nsew", padx=0)
        
        # 播放佇列按鈕區
        pl_btn_frame = tb.Frame(self.playlist_frame)
        pl_btn_frame.pack(fill="x", padx=0, pady=(1, 1))
        
        # Buttons: "讀取腳本", "清除", "取消/恢復", "儲存組合", "隨機"
        self.pl_load_btn = tb.Button(pl_btn_frame, text=lang_map["讀取腳本"], padding=(1, 0), style="Playlist.TButton", bootstyle="info-outline", command=self.pl_load_scripts)
        self.pl_load_btn.pack(side="left", fill="y", padx=(0, 1))
        
        self.pl_clear_btn = tb.Button(pl_btn_frame, text=lang_map["清除"], padding=(1, 0), style="Playlist.TButton", bootstyle="danger-outline", command=self.pl_clear)
        self.pl_clear_btn.pack(side="left", fill="y", padx=(0, 1))
        
        self.pl_toggle_btn = tb.Button(pl_btn_frame, text=lang_map["暫停"], padding=(1, 0), style="Playlist.TButton", bootstyle="warning-outline", command=self.pl_toggle)
        self.pl_toggle_btn.pack(side="left", fill="y", padx=(0, 1))
        
        self.pl_save_btn = tb.Button(pl_btn_frame, text=lang_map["儲存組合"], padding=(1, 0), style="Playlist.TButton", bootstyle="success-outline", command=self.pl_save)
        self.pl_save_btn.pack(side="left", fill="y", padx=(0, 1))
        
        self.pl_sync_btn = tb.Button(pl_btn_frame, text=lang_map["同步"], padding=(1, 0), style="Playlist.TButton", bootstyle="info-outline", command=self.pl_sync_all)
        self.pl_sync_btn.pack(side="left", fill="y", padx=0)
        self.pl_title_label = tb.Label(
            pl_btn_frame,
            text=lang_map["群組播放佇列"],
            font=font_tuple(9),
            anchor="center",
        )
        self.pl_title_label.pack(side="left", fill="both", expand=True, padx=(1, 0))
        allow_toolbar_wrap(pl_btn_frame)
        
        # (已移除上下移動按鈕，因清單支援直接拖曳)
        
        # 佇列 Treeview
        tree_frame = tb.Frame(self.playlist_frame)
        tree_frame.pack(fill="both", expand=True, padx=0, pady=(4, 0))
        
        # 建立並設定字體大小
        style = tb.Style()
        style.configure("Playlist.Treeview", font=font_tuple(10, "bold"), rowheight=28)
        
        columns = ("name", "repeats", "interval", "delay")
        self.playlist_tree = tb.Treeview(tree_frame, columns=columns, show="tree", selectmode="extended", bootstyle="info", style="Playlist.Treeview")
        self.playlist_tree.column("#0", width=0, stretch=False)  # 隱藏預設的樹狀結構標題欄位
        
        self.playlist_tree.heading("name", text=lang_map.get("腳本名稱", "腳本名稱"))
        self.playlist_tree.heading("repeats", text=lang_map.get("次數", "次數"))
        self.playlist_tree.heading("interval", text=lang_map.get("間隔(s)", "間隔(s)"))
        self.playlist_tree.heading("delay", text=lang_map.get("延遲(s)", "延遲(s)"))
        
        self.playlist_tree.column("name", width=160, anchor="w")
        self.playlist_tree.column("repeats", width=40, anchor="center")
        self.playlist_tree.column("interval", width=50, anchor="center")
        self.playlist_tree.column("delay", width=50, anchor="center")
        
        tree_vscroll = tb.Scrollbar(tree_frame, orient="vertical", command=self.playlist_tree.yview, bootstyle="round")
        self.playlist_tree.configure(yscrollcommand=tree_vscroll.set)
        
        self.playlist_tree.grid(row=0, column=0, sticky="nsew")
        tree_vscroll.grid(row=0, column=1, sticky="ns", padx=0)
        
        tree_frame.grid_rowconfigure(0, weight=1)
        tree_frame.grid_columnconfigure(0, weight=1)
        
        self.playlist_tree.tag_configure('disabled', foreground='#555555')
        self.playlist_tree.tag_configure('playing', foreground='#00ff00', background='#2a4d2a')
        
        # 綁定拖曳與右鍵/雙擊事件
        self.playlist_tree.bind("<Button-1>", self.pl_drag_start)
        self.playlist_tree.bind("<B1-Motion>", self.pl_drag_motion)
        self.playlist_tree.bind("<ButtonRelease-1>", self.pl_drag_end)
        self.playlist_tree.bind("<Button-3>", self.pl_on_right_click)
        self.playlist_tree.bind("<Double-1>", self.pl_on_double_click)

        # 腳本設定區（彈性調整）
        self.script_setting_frame = tb.Frame(self.page_content_frame)
        self.script_setting_frame.grid_rowconfigure(0, weight=1)
        self.script_setting_frame.grid_columnconfigure(0, weight=1)  # 列表區自適應
        self.script_setting_frame.grid_columnconfigure(1, weight=0)  # 右側控制固定

        # 左側腳本列表區
        list_frame = tb.Frame(self.script_setting_frame)
        list_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 1))
        list_frame.grid_rowconfigure(0, weight=1)
        list_frame.grid_columnconfigure(0, weight=1)
        
        # 使用 Treeview 來顯示三欄（腳本名稱 | 快捷鍵 | 定時）
        from tkinter import ttk
        self.script_treeview = ttk.Treeview(
            list_frame,
            columns=("name", "hotkey", "schedule", "threshold"),
            show="headings",
            height=15,
            selectmode="extended"  # 支援多選（Ctrl+點擊 或 Shift+點擊）
        )
        self.script_treeview.heading("name", text="腳本名稱")
        self.script_treeview.heading("hotkey", text="快捷鍵")
        self.script_treeview.heading("schedule", text="定時")
        self.script_treeview.heading("threshold", text="容錯率")
        self.script_treeview.column("name", width=250, anchor="w")
        self.script_treeview.column("hotkey", width=80, anchor="center")
        self.script_treeview.column("schedule", width=120, anchor="center")
        self.script_treeview.column("threshold", width=120, anchor="center")
        self.script_treeview.grid(row=0, column=0, sticky="nsew")
        
        # 加入捲軸
        list_scroll = tb.Scrollbar(list_frame, command=self.script_treeview.yview)
        list_scroll.grid(row=0, column=1, sticky="ns")
        self.script_treeview.config(yscrollcommand=list_scroll.set)
        
        # 綁定選擇事件
        self.script_treeview.bind("<<TreeviewSelect>>", self.on_script_treeview_select)
        
        # 儲存當前選中的腳本
        self.selected_script_line = None

        # 右側控制區
        self.script_right_frame = tb.Frame(self.script_setting_frame, padding=0)
        self.script_right_frame.grid(row=0, column=1, sticky="nsew")

        # 快捷鍵捕捉（可捕捉任意按鍵或組合鍵）
        self.hotkey_capture_var = tk.StringVar(value="")
        self.hotkey_capture_label = tb.Label(self.script_right_frame, text="腳本快捷鍵", style="My.TLabel")
        self.hotkey_capture_label.pack(anchor="w", pady=(0, 1))
        hotkey_entry = tb.Entry(self.script_right_frame, textvariable=self.hotkey_capture_var, font=font_tuple(10, monospace=True), width=16)
        hotkey_entry.pack(fill="x", pady=(0, 1))
        # 改用 KeyPress 事件以正確捕捉組合鍵
        hotkey_entry.bind("<KeyPress>", self.on_hotkey_entry_key)
        hotkey_entry.bind(
            "<FocusIn>",
            lambda e: self.hotkey_capture_var.set(
                LANG_MAP.get(self.language_var.get(), LANG_MAP["繁體中文"])["輸入按鍵"]
            ),
        )
        hotkey_entry.bind("<FocusOut>", lambda e: None)

        # ====== 圖片辨識強度 ======
        self.img_threshold_label = tb.Label(self.script_right_frame, text="腳本容錯設定", style="My.TLabel")
        self.img_threshold_label.pack(anchor="w", pady=(0, 1))
        
        self.img_threshold_var = tk.StringVar()
        thresholds = self._threshold_choices()
        self.img_threshold_var.set(thresholds[4])
        self.img_threshold_combo = tb.Combobox(
            self.script_right_frame, textvariable=self.img_threshold_var, values=thresholds, 
            width=16, state="readonly", style="My.TCombobox"
        )
        self.img_threshold_combo.pack(fill="x", pady=(0, 1))
        
        self._is_updating_threshold = False
        def on_threshold_change(*args):
            if self._is_updating_threshold:
                return
            # 取出開頭的數值，例如從 "0.8 (建議值)" 取出 0.8
            val_str = self.img_threshold_var.get().split(" ")[0]
            try:
                # 寫入目前選擇的腳本
                selection = self.script_treeview.selection()
                if not selection:
                    return
                item = selection[0]
                values = list(self.script_treeview.item(item, "values"))
                if not values:
                    return
                
                script_file = values[0] + ".json"
                path = os.path.join(self.script_dir, script_file)
                if not os.path.exists(path):
                    return
                    
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                
                if "settings" not in data:
                    data["settings"] = {}
                data["settings"]["image_recognition_threshold"] = float(val_str)
                
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
                    
                # 更新 Treeview 中的該行
                if len(values) >= 4:
                    values[3] = self.img_threshold_var.get()
                else:
                    values.append(self.img_threshold_var.get())
                self.script_treeview.item(item, values=values)
            except Exception as e:
                self.log(f"更新容錯率失敗: {e}")
                
        self.img_threshold_var.trace_add("write", on_threshold_change)

        # a) 設定快捷鍵按鈕：將捕捉到的快捷鍵寫入選定腳本並註冊
        self.set_hotkey_btn = tb.Button(self.script_right_frame, text="設定快捷鍵", width=16, bootstyle=SUCCESS, command=self.set_script_hotkey)
        self.set_hotkey_btn.pack(fill="x", pady=(0, 1))

        # b) 直接開啟腳本資料夾（輔助功能）
        self.open_dir_btn = tb.Button(self.script_right_frame, text="開啟資料夾", width=16, bootstyle=SECONDARY, command=self.open_scripts_dir)
        self.open_dir_btn.pack(fill="x", pady=(0, 1))

        # c) 刪除按鈕：直接刪除檔案並取消註冊其快捷鍵（若有）
        self.del_script_btn = tb.Button(self.script_right_frame, text="刪除腳本", width=16, bootstyle=DANGER, command=self.delete_selected_script)
        self.del_script_btn.pack(fill="x", pady=(0, 1))
        
        # d) 排程按鈕：設定腳本定時執行
        self.schedule_btn = tb.Button(self.script_right_frame, text=lang_map.get("定時", "排程"), width=16, bootstyle=INFO, command=self.open_schedule_settings)
        self.schedule_btn.pack(fill="x", pady=(0, 1))
        
        # e) 合併腳本按鈕：將多個腳本合併為一個
        self.merge_btn = tb.Button(self.script_right_frame, text=lang_map["合併腳本"], width=16, bootstyle=SUCCESS, command=self.merge_scripts)
        self.merge_btn.pack(fill="x", pady=(0, 1))

        self.window_target_btn = tb.Button(
            self.script_right_frame,
            text=lang_map["指定視窗"],
            width=16,
            bootstyle=INFO,
            state="disabled",
            command=self.open_selected_script_window_check,
        )
        self.window_target_btn.pack(fill="x", pady=(0, 1))

        # 初始化清單
        self.refresh_script_listbox()

        # ====== 整體設定區（固定在左側選單下方）======
        self.global_setting_frame = tb.Frame(self.left_column_frame)
        self.global_setting_frame.grid(row=3, column=0, sticky="sew", pady=(4, 0))
        
        self.btn_hotkey = tb.Button(self.global_setting_frame, text="快捷鍵", command=self.open_hotkey_settings, bootstyle=SECONDARY, style="SideNav.TButton")
        self.btn_hotkey.pack(fill="x", pady=(0, 1), padx=0)
        
        self.about_btn = tb.Button(self.global_setting_frame, text="關於", style="SideNav.TButton", command=self.show_about_dialog, bootstyle=SECONDARY)
        self.about_btn.pack(fill="x", pady=(0, 1), padx=0)
        
        # 版本資訊按鈕
        self.version_info_btn = tb.Button(
            self.global_setting_frame,
            text=lang_map["版本"],
            style="SideNav.TButton",
            command=self.show_version_info,
            bootstyle=INFO
        )
        self.version_info_btn.pack(fill="x", pady=(0, 1), padx=0)
        
        self.actual_language = saved_lang
        self._update_pause_button_label()
        self.language_display_var = tk.StringVar(self, value="Language")
        
        lang_combo_global = tb.Combobox(
            self.global_setting_frame,
            textvariable=self.language_display_var,
            values=["繁體中文", "日本語", "English"],
            width=8,
            state="readonly",
            style="My.TCombobox"
        )
        lang_combo_global.pack(fill="x", pady=(0, 1), padx=0)
        lang_combo_global.bind("<<ComboboxSelected>>", self.change_language)
        self.language_combo = lang_combo_global

        # ====== 初始化設定 ======
        self.show_page(0)
        top_controls = (
            self.btn_start, self.btn_pause, self.btn_stop, self.btn_play, self.mini_mode_btn,
            self.main_auto_mini_check.master, self.hide_to_tray_check.master,
        )
        desktop_action_width = sum(widget.winfo_reqwidth() + 1 for widget in top_controls)
        bottom_actions = (self.random_interval_group, self.save_script_group,
                          self.sound_settings_group, self.stop_condition_group)
        status_frames = (repeat_count_frame, total_frame, countdown_frame, time_frame)
        playlist_buttons = (self.pl_load_btn, self.pl_clear_btn, self.pl_toggle_btn,
                            self.pl_save_btn, self.pl_sync_btn)
        original_grids = [(widget, widget.grid_info())
                          for widget in (*top_controls, *parameter_group_frames, top_blank_group)]
        global_controls = (self.btn_hotkey, self.about_btn, self.version_info_btn, self.language_combo)
        global_packing = [(widget, widget.pack_info()) for widget in global_controls]
        page_packing = [(widget, widget.pack_info()) for widget in self.page_buttons]
        workspace_grids = [(widget, widget.grid_info()) for widget in (
            self.left_column_frame, self.page_content_frame, self.page_nav_frame, self.global_setting_frame,
        )]
        rename_width = self.rename_group.winfo_reqwidth()
        rename_entry_width = self.rename_entry.cget("width")
        desktop_sidebar_width = self.left_column_frame.winfo_reqwidth()
        layout_state = None
        layout_after = None

        def reflow(width):
            nonlocal compact_toolbars, layout_state
            width -= 6
            status_wrap = width < (sum(widget.winfo_reqwidth() for widget in status_frames)
                                   + self.select_target_btn.winfo_reqwidth() + 12)
            compact = self.actual_language != "繁體中文" or status_wrap or width < desktop_action_width
            playlist_width = (sum(button.winfo_reqwidth() + 1 for button in playlist_buttons)
                              + self.pl_title_label.winfo_reqwidth())
            content_width = width if compact else width - desktop_sidebar_width
            stacked = content_width * 0.46 < playlist_width
            action_widths = (
                self.random_interval_check.winfo_reqwidth(),
                self.save_script_btn.winfo_reqwidth(),
                self.sound_toggle.winfo_reqwidth() + self.sound_settings_button.winfo_reqwidth() + 4,
                self.stop_condition_button.winfo_reqwidth(),
            )
            bottom = (*parameter_group_frames, *bottom_actions)
            if compact:
                if not compact_toolbars:
                    for button in top_controls[:5]:
                        button.configure(width=0)
                bottom_cell = max(max(action_widths) + 3,
                                  max(widget.winfo_reqwidth() + 1 for widget in parameter_group_frames))
                status_columns = len(status_frames) if (
                    sum(widget.winfo_reqwidth() + 1 for widget in status_frames) <= width
                ) else flow_columns(status_frames, width)
                columns = (flow_columns(top_controls, width), max(1, width // bottom_cell),
                           status_columns)
            else:
                columns = ()
            new_state = (compact, stacked, status_wrap, columns, self.actual_language, action_widths)
            if new_state == layout_state:
                return
            was_compact = compact_toolbars
            status_was_wrapped = layout_state is not None and layout_state[2]
            compact_toolbars, layout_state = compact, new_state

            if compact:
                top_blank_group.grid_remove()
                self.bottom_blank_group.place_forget()
                grid_flow(top_controls, columns[0])
                for group, request in zip(bottom_actions, action_widths):
                    group.place_forget()
                    group.configure(width=request + 2, height=action_control_height)
                grid_flow(bottom, columns[1])
                frm_script.grid_columnconfigure(1, minsize=0, weight=1)
                self.rename_entry.configure(width=8)
                self.rename_entry.pack_configure(fill="x", expand=True)
                for widget in (*global_controls, *self.page_buttons):
                    widget.pack_forget()
                grid_flow(global_controls, flow_columns(global_controls, width))
                grid_flow(self.page_buttons, flow_columns(
                    self.page_buttons, width - self.mouse_pos_group.winfo_reqwidth()
                ))
                frm_page.grid_rowconfigure(0, weight=0)
                frm_page.grid_rowconfigure(1, weight=1)
                self.left_column_frame.grid_configure(columnspan=2)
                self.left_column_frame.grid_columnconfigure(1, weight=1)
                self.page_nav_frame.grid_configure(row=0, column=1, sticky="w")
                self.global_setting_frame.grid_configure(row=1, column=0, columnspan=2, sticky="w", pady=0)
                self.page_content_frame.grid_configure(row=1, column=0, columnspan=2)
            elif was_compact:
                for button in top_controls[:5]:
                    button.configure(width=main_button_width)
                for widget, options in original_grids:
                    widget.grid(**options)
                for group in bottom_actions:
                    group.grid_forget()
                for widget in (*global_controls, *self.page_buttons):
                    widget.grid_forget()
                for widget, options in (*global_packing, *page_packing):
                    widget.pack(**options)
                for widget, options in workspace_grids:
                    widget.grid(**options)
                self.left_column_frame.grid_columnconfigure(1, weight=0)
                frm_page.grid_rowconfigure(0, weight=1)
                frm_page.grid_rowconfigure(1, weight=0)
                frm_script.grid_columnconfigure(1, minsize=rename_width, weight=0)
                self.rename_entry.configure(width=rename_entry_width)
                self.rename_entry.pack_configure(fill="none", expand=False)
                schedule_alignment()

            if status_wrap:
                for frame in (target_field, *status_frames):
                    frame.pack_forget()
                target_field.grid(row=0, column=0, columnspan=columns[2], sticky="ew")
                grid_flow(status_frames, columns[2], start_row=1)
            elif status_was_wrapped:
                for frame in (target_field, *status_frames):
                    frame.grid_forget()
                for frame in reversed(status_frames):
                    frame.pack(side="right")
                target_field.pack(side="right", fill="x", expand=True, padx=(0, 1))

            row_group = "log_height" if stacked else ""
            self.log_page_frame.grid_rowconfigure(0, uniform=row_group)
            self.log_page_frame.grid_rowconfigure(1, weight=int(stacked), uniform=row_group)
            self.log_page_frame.grid_columnconfigure(1, weight=0 if stacked else 46)
            span = 2 if stacked else 1
            self.log_panel.grid_configure(columnspan=span)
            self.playlist_frame.grid_configure(row=int(stacked), column=0 if stacked else 1, columnspan=span)

        def apply_layout():
            nonlocal layout_after
            layout_after = None
            reflow(self.winfo_width())

        def schedule_layout(event=None):
            nonlocal layout_after
            if (event is None or (event.widget == self and event.width > 1)) and layout_after is None:
                layout_after = self.after_idle(apply_layout)

        self._schedule_main_layout = schedule_layout
        self._apply_main_language(saved_lang)
        reflow(initial_width)
        self.bind("<Configure>", schedule_layout, add="+")

        self.after(50, self.refresh_script_list)
        self.after(150, self._load_autosaved_playlist)
        self.after(250, self._load_initial_script)
        # 先讓核心錄製器與快捷鍵可用；大型 AI 套件留給閒置後背景載入。
        self.after(300, self._delayed_init)
        self.after(1800, self._start_bg_load_libraries)

    def _load_initial_script(self):
        script_name = self.script_var.get()
        if not self._is_script_placeholder(script_name):
            self.on_script_selected()

    def show_ocr_diagnostic(self, image_np, text):
        """[核心功能] 顯示 OCR 診斷視窗並複製內容 (v2.8.8)"""
        try:
            if not hasattr(self, 'ocr_float_win') or not self.ocr_float_win:
                self.ocr_float_win = OCRFloatWindow(self)
            
            # 獲取主視窗位置
            main_x = self.winfo_x()
            main_y = self.winfo_y()
            
            self.after(0, lambda: self.ocr_float_win.show_result(image_np, text, main_x, main_y))
            self.log(f"[OCR] 診斷視窗已更新內容: {text}")
        except Exception as e:
            print(f"顯示診斷視窗失敗: {e}")

    def highlight_area(self, x, y, w, h, color='red'):
        """[核心功能] 在螢幕上顯示紅框高亮 (v2.8.9)"""
        try:
            if hasattr(self, 'highlighter') and self.highlighter:
                self.after(0, lambda: self.highlighter.highlight(x, y, w, h, color))
        except:
            pass

    def _start_bg_load_libraries(self):
        if getattr(self, "_bg_library_thread", None) and self._bg_library_thread.is_alive():
            return

        self.log(self._ui("正在背景載入 AI/OCR 套件，主介面可繼續操作。"))

        def load_libraries():
            try:
                _bg_load_libraries()
                self._bg_models_loaded_flag = True
            except Exception as library_error:
                self._bg_models_loaded_flag = False
                self.log(f"[錯誤] AI/OCR 視覺套件載入失敗: {library_error}")
                self.log(traceback.format_exc())
            try:
                self.after(0, self._on_libraries_loaded)
            except tk.TclError:
                pass

        self._bg_library_thread = threading.Thread(target=load_libraries, daemon=True)
        self._bg_library_thread.start()

    def _poll_bg_load_libraries(self):
        # 已改為同步載入，此方法保留但不再需要輪詢
        pass
        
    def _on_libraries_loaded(self):
        # 確保回到主執行緒執行
        self._init_vde_and_models()
        
    def _init_vde_and_models(self):
        self.models_loaded = getattr(self, "_bg_models_loaded_flag", True)
        if self.models_loaded:
            self.log("AI 模型載入流程完成。")
        else:
            self.log("[警告] AI/OCR 視覺功能未完整載入；一般錄製與播放仍會繼續初始化。")

        if self.core_recorder is not None or getattr(self, "_recorder_initializing", False):
            return
        self._recorder_initializing = True

        def initialize_recorder():
            recorder = None
            error = None
            details = ""
            try:
                from core.recorder import CoreRecorder
                recorder = CoreRecorder(logger=self.log, app=self)
            except Exception as recorder_error:
                error = recorder_error
                details = traceback.format_exc()
            try:
                self.after(
                    0,
                    lambda: self._finish_recorder_initialization(recorder, error, details),
                )
            except tk.TclError:
                pass

        self._recorder_thread = threading.Thread(target=initialize_recorder, daemon=True)
        self._recorder_thread.start()

    def _finish_recorder_initialization(self, recorder, error, details):
        self._recorder_initializing = False
        self.core_recorder = recorder
        if error is not None:
            self.log(f"[錯誤] 核心錄製器初始化失敗: {error}")
            self.log(details)
            self.log("[提示] 請在目前使用的 .venv 執行: python -m pip install -r requirements.txt")
            return
        self.log(self._ui("核心錄製器已就緒。"))

    def _delayed_init(self):
        """延遲初始化核心引擎，確保日誌視窗已就緒"""
        # 1. 核心變數初始化預留
        self.ocr_float_win = None
        
        # 2. 初始化視覺高亮器 (v2.8.9)
        try:
            self.highlighter = ScreenHighlighter(self)
        except:
            self.highlighter = None

        # 4. 強化焦點獲取和快捷鍵註冊時序
        self.after(50, self._force_focus)
        self.after(200, self._force_focus)
        self.after(300, self._register_hotkeys)
        self.after(400, self._register_script_hotkeys)
        self.after(30000, self._check_hotkey_health)
        self.after(500, self.refresh_script_list)
        self.after(600, self.load_last_script)
        self.after(700, self.update_mouse_pos)
        self.after(800, self._init_background_mode)
        self.after(900, self._load_all_schedules)
        self.after(2000, self._check_update_on_startup)

    def _check_update_on_startup(self):
        # 啟動時自動檢查更新 (在背景執行緒中)
        if not self.user_config.get('auto_check_update', True):
            return
            
        import threading
        def check():
            from utils.version_manager import VersionManager
            from ui.version_info_dialog import VersionInfoDialog
            
            vm = VersionManager(VERSION, logger=self.log)
            update_info = vm.check_for_updates()
            
            
            # 將結果放入變數，讓主執行緒來處理
            self._update_check_result = update_info
                
        self._update_check_result = None
        threading.Thread(target=check, daemon=True).start()
        self._poll_update_check()

    def _poll_update_check(self):
        if hasattr(self, '_update_check_result') and self._update_check_result is not None:
            update_info = self._update_check_result
            if update_info and isinstance(update_info, dict):
                from ui.version_info_dialog import VersionInfoDialog
                from utils.version_manager import VersionManager
                vm = VersionManager(VERSION, logger=self.log)
                
                # 避免重複開啟
                if hasattr(self, '_version_dialog') and getattr(self._version_dialog, 'winfo_exists', lambda: False)():
                    self._version_dialog.lift()
                    return
                    
                self._version_dialog = VersionInfoDialog(self, vm, VERSION, self._close_for_update)
        elif hasattr(self, '_update_check_result'):
            self.after(500, self._poll_update_check)


    def _force_focus(self):
        """主動獲得焦點，確保鍵盤鉤子正常工作"""
        try:
            # 強化焦點獲取機制（不使用topmost避免蓋過其他視窗）
            self.lift()  # 提升視窗
            self.focus_force()  # 強制獲得焦點
            self.update()  # 強制更新
            
            #  额外觸發一次鍵盤事件來啟用鉤子
            self.event_generate('<KeyPress>', keysym='Shift_L')
            self.event_generate('<KeyRelease>', keysym='Shift_L')
        except Exception as e:
            pass  # 靜默處理錯誤

    def _init_background_mode(self):
        """初始化後台模式設定（固定使用智能模式）"""
        mode = "smart"
        if hasattr(self.core_recorder, 'set_background_mode'):
            self.core_recorder.set_background_mode(mode)
        # 靜默設定，不顯示日誌

    # ====== 系統匣相關方法 ======
    def _on_minimize(self, event):
        """當視窗最小化時觸發"""
        if not self.hide_to_tray_var.get():
            return  # 沒有勾選「隱藏」，不做任何事
        
        # 檢查是否真的是最小化（不是隱藏或其他事件）
        if self.state() == "iconic":
            self._hide_to_tray()
    
    def _hide_to_tray(self):
        """完全隱藏視窗到系統匣"""
        if not PYSTRAY_AVAILABLE:
            return
        
        # 隱藏主視窗
        self.withdraw()
        
        # 建立托盤圖示（如果還沒建立）
        if self.tray_icon is None:
            self._create_tray_icon()
    
    def _create_tray_icon(self):
        """建立系統匣圖示"""
        if not PYSTRAY_AVAILABLE:
            return
        
        # 載入圖示
        icon_path = get_icon_path()
        try:
            if os.path.exists(icon_path):
                image = PILImage.open(icon_path)
            else:
                # 建立預設圖示（藍色方塊）
                image = PILImage.new('RGB', (64, 64), color=(66, 133, 244))
        except Exception:
            image = PILImage.new('RGB', (64, 64), color=(66, 133, 244))
        
        # 取得當前語言的選單文字
        lang = self.language_var.get()
        lang_map = LANG_MAP.get(lang, LANG_MAP["繁體中文"])
        show_text = lang_map.get("顯示主視窗", "顯示主視窗")
        exit_text = lang_map.get("退出", "退出")
        
        # 建立選單
        menu = pystray.Menu(
            pystray.MenuItem(show_text, self._show_from_tray),
            pystray.MenuItem(exit_text, self._quit_from_tray)
        )
        
        # 建立托盤圖示
        self.tray_icon = pystray.Icon(
            "ChroLens_Mimic",
            image,
            f"ChroLens_Mimic {VERSION}",
            menu
        )
        
        # 設定點擊事件（左鍵點擊顯示視窗）
        self.tray_icon.default = pystray.MenuItem(show_text, self._show_from_tray)
        
        # 在背景執行緒執行托盤圖示
        tray_thread = threading.Thread(target=self.tray_icon.run, daemon=True)
        tray_thread.start()
    
    def _show_from_tray(self, icon=None, item=None):
        """從系統匣顯示主視窗"""
        # 停止托盤圖示
        if self.tray_icon is not None:
            try:
                self.tray_icon.stop()
            except Exception:
                pass
            self.tray_icon = None
        
        # 使用 after 確保在主執行緒執行
        self.after(0, self._restore_window)
    
    def _restore_window(self):
        """還原視窗（在主執行緒中執行）"""
        self.deiconify()  # 顯示視窗
        self.lift()       # 提升到最上層
        self.focus_force()  # 獲得焦點
    
    def _quit_from_tray(self, icon=None, item=None):
        """從系統匣退出程式"""
        # 停止托盤圖示
        if self.tray_icon is not None:
            try:
                self.tray_icon.stop()
            except Exception:
                pass
            self.tray_icon = None
        
        # 在主執行緒中執行退出
        self.after(0, self.force_quit)


    def update_speed_tooltip(self):
        lang = self.language_var.get()
        tips = {
            "繁體中文": "正常速度1倍=100,範圍1~1000",
            "日本語": "標準速度1倍=100、範囲1～1000",
            "English": "Normal speed 1x=100, range 1~1000"
        }
        tip_text = tips.get(lang, tips["繁體中文"])
        if hasattr(self, "speed_tooltip") and self.speed_tooltip:
            self.speed_tooltip.text = tip_text

    def _parse_time_to_seconds(self, t):
        """將 00:00:00 或 00:00 格式字串轉為秒數"""
        if not t or not isinstance(t, str):
            return 0
        parts = t.strip().split(":")
        try:
            if len(parts) == 3:
                h, m, s = map(int, parts)
                return h * 3600 + m * 60 + s
            elif len(parts) == 2:
                m, s = map(int, parts)
                return m * 60 + s
            elif len(parts) == 1:
                return int(parts[0])
        except Exception:
            return 0
        return 0

    def _load_stop_condition(self, settings):
        stop_condition = settings.get("stop_condition", "repeat")
        if stop_condition not in {"time", "repeat"}:
            stop_condition = "repeat"
        self.stop_condition_var.set(stop_condition)

    def _save_stop_condition_to_current_script(self, stop_condition):
        script = self.script_var.get().strip()
        if self._is_script_placeholder(script) or self._is_playlist_selected():
            self.log("\u76ee\u524d\u6c92\u6709\u53ef\u5132\u5b58\u7684\u55ae\u4e00\u8173\u672c\uff1b\u8a2d\u5b9a\u5c07\u65bc\u65b0\u8173\u672c\u5efa\u7acb\u6642\u4e00\u4f75\u5132\u5b58\u3002")
            return

        script_file = script if script.lower().endswith(".json") else f"{script}.json"
        path = os.path.join(self.script_dir, script_file)
        if not os.path.isfile(path):
            raise FileNotFoundError(f"\u627e\u4e0d\u5230\u8173\u672c\u6a94\u6848: {script_file}")

        sio_save_script_settings(path, {"stop_condition": stop_condition})
        if isinstance(getattr(self, "script_settings", None), dict):
            self.script_settings["stop_condition"] = stop_condition
        editor = getattr(self, "visual_editor_window", None)
        editor_path = getattr(editor, "script_path", None)
        editor_settings = getattr(editor, "original_settings", None)
        if (
            editor_path
            and os.path.normcase(os.path.abspath(editor_path)) == os.path.normcase(os.path.abspath(path))
            and isinstance(editor_settings, dict)
        ):
            editor_settings["stop_condition"] = stop_condition
        self.log(f"\u505c\u6b62\u689d\u4ef6\u5df2\u81ea\u52d5\u5132\u5b58\u5230\u8173\u672c: {script}")
    
    def _actions_to_events(self, actions):
        """將視覺化編輯器的動作列表轉換為事件列表
        
        增強穩定性:
        - 完整的資料驗證
        - 詳細的錯誤日誌
        - 自動修復異常資料
        - 跳過無效動作而非中斷
        """
        events = []
        current_time = 0.0
        skipped_count = 0
        
        # 資料驗證
        if not isinstance(actions, list):
            self.log(f"[轉換錯誤] actions 不是列表類型: {type(actions)}")
            return []
        
        if len(actions) == 0:
            self.log("[轉換警告] 動作列表為空")
            return []
        
        self.log(f"[轉換開始] 準備轉換 {len(actions)} 個動作為事件")
        
        try:
            for idx, action in enumerate(actions):
                # 驗證動作格式
                if not isinstance(action, dict):
                    self.log(f"[跳過] 第 {idx+1} 個動作不是字典類型")
                    skipped_count += 1
                    continue
                
                command = action.get("command", "")
                if not command:
                    self.log(f"[跳過] 第 {idx+1} 個動作缺少指令")
                    skipped_count += 1
                    continue
                
                params_str = action.get("params", "")
                
                # 安全解析延遲
                try:
                    delay = float(action.get("delay", 0)) / 1000.0  # 毫秒轉秒
                    if delay < 0:
                        delay = 0
                except (ValueError, TypeError) as e:
                    self.log(f"[警告] 第 {idx+1} 個動作的延遲值無效: {e}")
                    delay = 0
                
                # 先加上延遲
                current_time += delay
                
                # 根據指令類型創建事件
                if command == "move_to" or command == "move_to_path":
                    # 解析座標
                    try:
                        if command == "move_to_path":
                            # move_to_path: params 是 JSON 字串格式的軌跡列表
                            trajectory = None
                            
                            # 嘗試解析軌跡資料
                            try:
                                trajectory = json.loads(params_str)
                            except json.JSONDecodeError:
                                # 如果 json.loads 失敗,嘗試 ast.literal_eval
                                try:
                                    trajectory = ast.literal_eval(params_str)
                                except Exception as ast_err:
                                    self.log(f"[錯誤] 第 {idx+1} 個動作: 無法解析軌跡資料 - {ast_err}")
                                    skipped_count += 1
                                    continue
                            
                            # 驗證軌跡資料
                            if not isinstance(trajectory, list) or len(trajectory) == 0:
                                self.log(f"[跳過] 第 {idx+1} 個動作: 軌跡資料格式錯誤或為空")
                                skipped_count += 1
                                continue
                            
                            # 驗證軌跡點格式
                            valid_points = []
                            for pt_idx, point in enumerate(trajectory):
                                if isinstance(point, dict) and "x" in point and "y" in point:
                                    valid_points.append(point)
                                else:
                                    self.log(f"[警告] 軌跡點 {pt_idx+1} 格式錯誤,已跳過")
                            
                            if len(valid_points) == 0:
                                self.log(f"[跳過] 第 {idx+1} 個動作: 無有效軌跡點")
                                skipped_count += 1
                                continue
                            
                            # 取最後一個點作為終點
                            last_point = valid_points[-1]
                            x = int(last_point.get("x", 0))
                            y = int(last_point.get("y", 0))
                            
                            events.append({
                                "type": "mouse",
                                "event": "move",
                                "x": x,
                                "y": y,
                                "time": current_time,
                                "trajectory": valid_points
                            })
                            self.log(f"[轉換] 軌跡移動: {len(valid_points)} 個點")
                        else:
                            # move_to: params 是 "x, y" 或 "x, y, trajectory"
                            if not params_str:
                                self.log(f"[跳過] 第 {idx+1} 個動作: move_to 缺少參數")
                                skipped_count += 1
                                continue
                            
                            parts = [p.strip() for p in params_str.split(",", 2)]  # 最多分割為3部分
                            
                            # 驗證並解析座標
                            try:
                                x = int(parts[0]) if len(parts) > 0 and parts[0] else 0
                                y = int(parts[1]) if len(parts) > 1 and parts[1] else 0
                            except (ValueError, IndexError) as e:
                                self.log(f"[跳過] 第 {idx+1} 個動作: 座標解析失敗 - {e}")
                                skipped_count += 1
                                continue
                            
                            # 檢查是否有軌跡資料
                            if len(parts) > 2 and parts[2]:
                                # 有軌跡資料,嘗試解析
                                try:
                                    trajectory = json.loads(parts[2])
                                    events.append({
                                        "type": "mouse",
                                        "event": "move",
                                        "x": x,
                                        "y": y,
                                        "time": current_time,
                                        "trajectory": trajectory
                                    })
                                except:
                                    try:
                                        trajectory = ast.literal_eval(parts[2])
                                        events.append({
                                            "type": "mouse",
                                            "event": "move",
                                            "x": x,
                                            "y": y,
                                            "time": current_time,
                                            "trajectory": trajectory
                                        })
                                    except Exception as traj_err:
                                        self.log(f"[警告] 第 {idx+1} 個動作: 軌跡解析失敗,使用普通移動 - {traj_err}")
                                        events.append({
                                            "type": "mouse",
                                            "event": "move",
                                            "x": x,
                                            "y": y,
                                            "time": current_time
                                        })
                            else:
                                # 普通移動
                                events.append({
                                    "type": "mouse",
                                    "event": "move",
                                    "x": x,
                                    "y": y,
                                    "time": current_time
                                })
                    except Exception as e:
                        self.log(f"[錯誤] 第 {idx+1} 個動作({command}): 處理失敗 - {e}")
                        self.log(f"詳細: {traceback.format_exc()}")
                        skipped_count += 1
                        continue
                
                elif command == "click":
                    events.append({
                        "type": "mouse",
                        "event": "down",
                        "button": "left",
                        "time": current_time
                    })
                    current_time += 0.05
                    events.append({
                        "type": "mouse",
                        "event": "up",
                        "button": "left",
                        "time": current_time
                    })
                
                elif command == "double_click":
                    for _ in range(2):
                        events.append({
                            "type": "mouse",
                            "event": "down",
                            "button": "left",
                            "time": current_time
                        })
                        current_time += 0.05
                        events.append({
                            "type": "mouse",
                            "event": "up",
                            "button": "left",
                            "time": current_time
                        })
                        current_time += 0.05
                
                elif command == "right_click":
                    events.append({
                        "type": "mouse",
                        "event": "down",
                        "button": "right",
                        "time": current_time
                    })
                    current_time += 0.05
                    events.append({
                        "type": "mouse",
                        "event": "up",
                        "button": "right",
                        "time": current_time
                    })
                
                elif command == "press_down":
                    button = params_str.strip() if params_str else "left"
                    events.append({
                        "type": "mouse",
                        "event": "down",
                        "button": button,
                        "time": current_time
                    })
                
                elif command == "release":
                    button = params_str.strip() if params_str else "left"
                    events.append({
                        "type": "mouse",
                        "event": "up",
                        "button": button,
                        "time": current_time
                    })
                
                elif command == "scroll":
                    # 滾輪滾動
                    try:
                        delta = int(params_str) if params_str and params_str.strip() else 1
                        events.append({
                            "type": "mouse",
                            "event": "wheel",
                            "delta": delta,
                            "time": current_time
                        })
                    except (ValueError, TypeError) as e:
                        self.log(f"[警告] 第 {idx+1} 個動作: scroll 參數無效 - {e}")
                        skipped_count += 1
                
                elif command == "type_text":
                    # 輸入文字
                    text = params_str.strip() if params_str else ""
                    if not text:
                        self.log(f"[跳過] 第 {idx+1} 個動作: type_text 缺少文字內容")
                        skipped_count += 1
                        continue
                    
                    for char in text:
                        events.append({
                            "type": "keyboard",
                            "event": "down",
                            "key": char,
                            "time": current_time
                        })
                        current_time += 0.05
                        events.append({
                            "type": "keyboard",
                            "event": "up",
                            "key": char,
                            "time": current_time
                        })
                        current_time += 0.05
                
                elif command == "press_key":
                    # 按下按鍵
                    key = params_str.strip() if params_str else ""
                    if not key:
                        self.log(f"[跳過] 第 {idx+1} 個動作: press_key 缺少按鍵名稱")
                        skipped_count += 1
                        continue
                    
                    events.append({
                        "type": "keyboard",
                        "event": "down",
                        "key": key,
                        "time": current_time
                    })
                    current_time += 0.05
                    events.append({
                        "type": "keyboard",
                        "event": "up",
                        "key": key,
                        "time": current_time
                    })
                
                elif command == "hotkey":
                    # 快捷鍵組合
                    if not params_str or not params_str.strip():
                        self.log(f"[跳過] 第 {idx+1} 個動作: hotkey 缺少按鍵組合")
                        skipped_count += 1
                        continue
                    
                    keys = [k.strip() for k in params_str.split("+") if k.strip()]
                    if len(keys) == 0:
                        self.log(f"[跳過] 第 {idx+1} 個動作: hotkey 解析後無有效按鍵")
                        skipped_count += 1
                        continue
                    
                    # 按下所有按鍵
                    for key in keys:
                        events.append({
                            "type": "keyboard",
                            "event": "down",
                            "key": key,
                            "time": current_time
                        })
                        current_time += 0.02
                    # 釋放所有按鍵（反向）
                    for key in reversed(keys):
                        events.append({
                            "type": "keyboard",
                            "event": "up",
                            "key": key,
                            "time": current_time
                        })
                        current_time += 0.02
                
                elif command == "delay":
                    # 延遲等待
                    try:
                        extra_delay = float(params_str) / 1000.0 if params_str and params_str.strip() else 0
                        if extra_delay > 0:
                            current_time += extra_delay
                    except (ValueError, TypeError) as e:
                        self.log(f"[警告] 第 {idx+1} 個動作: delay 參數無效 - {e}")
                        skipped_count += 1
                
                else:
                    # 未知指令
                    self.log(f"[跳過] 第 {idx+1} 個動作: 未知指令 '{command}'")
                    skipped_count += 1
        
        except Exception as e:
            self.log(f"[轉換錯誤] 全局異常: {e}")
            self.log(f"詳細: {traceback.format_exc()}")
        
        # 轉換完成統計
        success_count = len(events)
        total_count = len(actions)
        
        self.log(f"[轉換完成] 成功: {success_count}/{total_count} 個動作")
        if skipped_count > 0:
            self.log(f"[轉換警告] 跳過: {skipped_count} 個無效動作")
        
        if success_count == 0 and total_count > 0:
            self.log(f"[轉換失敗] 所有動作轉換失敗,請檢查動作格式")
        
        return events

    def show_about_dialog(self):
        try:
            about.show_about(self, VERSION)
        except Exception as e:
            print(f"顯示 about 視窗失敗: {e}")
    
    def _close_for_update(self):
        self.log("更新檔已備妥，正在關閉程式以安裝...")
        self.force_quit()

    def show_version_info(self):
        """顯示版本資訊對話視窗"""
        try:
            from utils.version_manager import VersionManager
            from ui.version_info_dialog import VersionInfoDialog
            
            # 創建版本管理器
            vm = VersionManager(VERSION, logger=self.log)
            
            self._version_dialog = VersionInfoDialog(self, vm, VERSION, self._close_for_update)
            
        except Exception as e:
            self.log(f"顯示版本資訊失敗: {e}")
            traceback.print_exc()
            messagebox.showerror("錯誤", f"無法顯示版本資訊：\n{e}")
    
    

    def _ui(self, text):
        return ui_text(text, self.language_var.get())

    def _threshold_choices(self):
        levels = (("0.6", "極度寬鬆"), ("0.65", ""), ("0.7", "預設較寬鬆"), ("0.75", ""),
                  ("0.8", "建議值"), ("0.85", ""), ("0.9", "嚴格"), ("0.95", "極為嚴格"))
        return [f"{number} ({self._ui(label)})" if label else number for number, label in levels]

    def change_language(self, event=None):
        lang = self.language_display_var.get()
        if lang == "Language" or not lang:
            return
        
        # 更新實際語言和顯示
        self._apply_main_language(lang)
        
        # 更新完後重置顯示為 "Language"
        self.after(100, lambda: self.language_display_var.set("Language"))
        
        self.user_config["language"] = lang
        self.save_config()

    def _apply_main_language(self, lang):
        self.actual_language = lang
        self.language_var.set(lang)
        lang_map = get_lang_map(lang)
        self.btn_start.config(text=lang_map["開始錄製"] + f" ({self.hotkey_map['start']})")
        self._update_pause_button_label()
        self.btn_stop.config(text=lang_map["停止"] + f" ({self.hotkey_map['stop']})")
        self.btn_play.config(text=lang_map.get("執行", lang_map.get("播放", "Play")) + f" ({self.hotkey_map['play']})")
        self.mini_mode_btn.config(text=lang_map["MiniMode"])
        self.about_btn.config(text=lang_map["關於"])
        self.lbl_speed.config(text=lang_map["速度"])
        self.btn_hotkey.config(text=lang_map["快捷鍵"])
        self.total_time_label_prefix.config(text=f"{lang_map['總時長']}:")
        self.countdown_label_prefix.config(text=f"{lang_map['單次']}:")
        self.time_label_prefix.config(text=f"{lang_map['錄製']}:")
        self.repeat_count_label_prefix.config(text=f"{lang_map['次數']}:")
        self.repeat_label.config(text=lang_map["重複"])
        self.repeat_time_label.config(text=lang_map["執行時間"])
        self.repeat_interval_label.config(text=lang_map["重複間隔"])
        self._resize_status_frames()
        if hasattr(self, "sound_settings_button"):
            self.sound_settings_button.config(text=lang_map["音效"])
        if hasattr(self, "stop_condition_button"):
            self.stop_condition_button.config(text=lang_map["停止條件"])
        if hasattr(self, "version_info_btn"):
            self.version_info_btn.config(text=lang_map["版本"])
        self.update_speed_tooltip()
        for tooltip_attr, key in (
            ("repeat_tooltip", "重複次數提示"),
            ("repeat_time_tooltip", "執行時間提示"),
            ("repeat_interval_tooltip", "重複間隔提示"),
            ("random_interval_tooltip", "隨機間隔提示"),
        ):
            tooltip = getattr(self, tooltip_attr, None)
            if tooltip:
                tooltip.text = lang_map[key]
        self.script_menu_label.config(text=lang_map["腳本"])
        self.save_script_btn_text.set(lang_map["儲存"])
        # 腳本設定區按鈕
        if hasattr(self, 'rename_btn'):
            self.rename_btn.config(text=lang_map["重新命名"])
        if hasattr(self, 'merge_btn'):
            self.merge_btn.config(text=lang_map["合併腳本"])
        if hasattr(self, 'select_target_btn'):
            self.select_target_btn.config(text=lang_map["選擇視窗"], width=7 if lang == "繁體中文" else 0)
        if hasattr(self, 'mouse_mode_check'):
            self.mouse_mode_check.config(text=lang_map["滑鼠模式"])
        if hasattr(self, 'hotkey_capture_label'):
            self.hotkey_capture_label.config(text=lang_map["腳本快捷鍵"])
        if hasattr(self, 'set_hotkey_btn'):
            self.set_hotkey_btn.config(text=lang_map["設定快捷鍵"])
        if hasattr(self, 'open_dir_btn'):
            self.open_dir_btn.config(text=lang_map["開啟資料夾"])
        if hasattr(self, 'del_script_btn'):
            self.del_script_btn.config(text=lang_map["刪除腳本"])
        if hasattr(self, 'edit_script_btn'):
            self.edit_script_btn.config(text=lang_map["腳本編輯器"])
        # Treeview 標題
        if hasattr(self, 'script_treeview'):
            self.script_treeview.heading("name", text=lang_map["腳本名稱"])
            self.script_treeview.heading("hotkey", text=lang_map["快捷鍵"])
            self.script_treeview.heading("schedule", text=lang_map.get("定時", "定時"))
        # 勾選框
        if hasattr(self, 'random_interval_check'):
            self.random_interval_check.config(text=lang_map["隨機"])
        if hasattr(self, 'main_auto_mini_check'):
            self.main_auto_mini_check.config(text=lang_map["自動切換"])
            self.main_auto_mini_check.tooltip.text = lang_map["\u52fe\u9078\u6642\uff0c\u7a0b\u5f0f\u9304\u88fd/\u57f7\u884c\u5c07\u81ea\u52d5\u8f49\u63db"]
        if hasattr(self, 'page_buttons'):
            for button, label_key in zip(self.page_buttons, ("日誌顯示", "腳本設定", "指令編輯器")):
                button.config(text=lang_map[label_key])

        if hasattr(self, "hide_to_tray_check"):
            self.hide_to_tray_check.config(text=lang_map["隱藏"])
            self.hide_to_tray_check.tooltip.text = lang_map["\u52fe\u9078\u5f8c\u6700\u5c0f\u5316\u5c07\u96b1\u85cf\u81f3\u7cfb\u7d71\u5323"]
        if hasattr(self, "mini_auto_check"):
            self.mini_auto_check.config(text=lang_map["自動切換"])
        if hasattr(self, "track_mode_btn") and hasattr(self, "track_mode_var"):
            track_key = "腳本動態" if self.track_mode_var.get() else "日誌動態"
            self.track_mode_btn.config(text=lang_map[track_key])
        self.clear_log_btn.config(text=lang_map["清除日誌"])
        if hasattr(self, "pl_title_label"):
            self.pl_title_label.config(text=lang_map["群組播放佇列"])

        # ====== 更新群組播放佇列 UI 多語系 ======
        if hasattr(self, 'pl_load_btn'):
            self.pl_load_btn.config(text=lang_map.get("讀取腳本", "讀取腳本"))
        if hasattr(self, 'pl_clear_btn'):
            self.pl_clear_btn.config(text=lang_map.get("清除", "清除"))
        if hasattr(self, 'pl_toggle_btn'):
            self.pl_toggle_btn.config(text=lang_map["暫停"])
        if hasattr(self, 'pl_save_btn'):
            self.pl_save_btn.config(text=lang_map.get("儲存組合", "儲存組合"))
        if hasattr(self, 'pl_sync_btn'):
            self.pl_sync_btn.config(text=lang_map.get("同步", "同步"))
        if hasattr(self, 'schedule_btn'):
            self.schedule_btn.config(text=lang_map.get("定時", "排程"))
        if hasattr(self, 'img_threshold_label'):
            self.img_threshold_label.config(text=lang_map.get("腳本容錯設定", "腳本容錯設定"))
            choices = self._threshold_choices()
            self.img_threshold_combo.configure(values=choices, width=max(map(len, choices)))
            value = self.img_threshold_var.get().split(" ", 1)[0]
            self._is_updating_threshold = True
            try:
                self.img_threshold_var.set(next((item for item in choices if item.split(" ", 1)[0] == value), value))
            finally:
                self._is_updating_threshold = False
            by_value = {choice.split(" ", 1)[0]: choice for choice in choices}
            for row in self.script_treeview.get_children():
                shown = self.script_treeview.set(row, "threshold")
                self.script_treeview.set(row, "threshold", by_value.get(shown.split(" ", 1)[0], shown))
            
        # 更新 Treeview 中的 "容錯率" 欄位標題
        if hasattr(self, 'script_treeview'):
            self.script_treeview.heading("threshold", text=lang_map.get("腳本容錯設定", "腳本容錯設定"))

        # 刷新播放清單列表內容（以支援 [已停用] 與 秒 等語系切換）
        if hasattr(self, '_update_playlist_ui'):
            try:
                self._update_playlist_ui()
            except Exception:
                pass

        self.window_target_btn.configure(text=lang_map["指定視窗"])
        for button in (self.set_hotkey_btn, self.open_dir_btn, self.del_script_btn,
                       self.schedule_btn, self.merge_btn, self.window_target_btn):
            button.configure(width=0)
        for button in (self.main_auto_mini_check, self.hide_to_tray_check):
            button.master.configure(width=button.winfo_reqwidth() + 2)
        self.refresh_script_list()
        self._schedule_main_layout()
        self.update_idletasks()

    def log(self, msg):
        message_text = str(msg)
        if any(marker in message_text for marker in ("[錯誤]", "錯誤:", "錯誤：", "失敗:", "失敗：")):
            self._play_status_sound("error")

        # 如果是追蹤模式，不將一般日誌放入 queue
        if (
            threading.current_thread() is threading.main_thread()
            and hasattr(self, 'track_mode_var')
            and self.track_mode_var.get()
            and not msg.startswith("---")
        ):
            return
            
        if hasattr(self, 'log_queue'):
            self.log_queue.put(msg)
        else:
            # Fallback 避免尚未初始化完成時崩潰
            try:
                self.log_text.configure(state="normal")
                self.log_text.insert("end", msg + "\n")
                self.log_text.see("end")
                self.log_text.configure(state="disabled")
            except:
                pass

    def _process_log_queue_loop(self):
        """定時將佇列中的日誌一次寫入"""
        try:
            if hasattr(self, 'log_queue') and not self.log_queue.empty():
                if hasattr(self, 'track_mode_var') and self.track_mode_var.get():
                    while not self.log_queue.empty():
                        try:
                            self.log_queue.get_nowait()
                        except:
                            pass
                    self.after(500, self._process_log_queue_loop)
                    return
                lines = []
                while not self.log_queue.empty():
                    try:
                        lines.append(self.log_queue.get_nowait())
                    except:
                        break
                if lines:
                    msg_block = "\n".join(lines) + "\n"
                    self.log_text.configure(state="normal")
                    self.log_text.insert("end", msg_block)
                    self.log_text.see("end")
                    self.log_text.configure(state="disabled")
        except Exception:
            pass
        # 每 100ms 輪詢一次
        self.after(100, self._process_log_queue_loop)

    def update_time_label(self, seconds):
        """更新錄製時間顯示（動態顏色：非零數字顯示 #FF95CA）"""
        h = int(seconds // 3600)
        m = int((seconds % 3600) // 60)
        s = int(seconds % 60)
        
        # 設定顏色：非零數字顯示 #FF95CA，零顯示灰色 #888888
        h_color = "#FF95CA" if h > 0 else "#888888"
        m_color = "#FF95CA" if m > 0 or h > 0 else "#888888"  # 如果小時>0，分鐘也要亮
        s_color = "#FF95CA" if s > 0 or m > 0 or h > 0 else "#888888"  # 如果分鐘>0，秒也要亮
        
        self.time_label_h.config(text=f"{h:02d}", foreground=h_color)
        self.time_label_m.config(text=f"{m:02d}", foreground=m_color)
        self.time_label_s.config(text=f"{s:02d}", foreground=s_color)

    def update_total_time_label(self, seconds):
        """更新總運作時間顯示（動態顏色：非零數字顯示 #FF95CA）"""
        # 處理無限重複的情況
        if seconds == float('inf') or (isinstance(seconds, float) and (seconds != seconds or seconds > 1e10)):
            # NaN 或無限大，顯示 ∞
            self.total_time_label_h.config(text="∞", foreground="#FF95CA")
            self.total_time_label_m.config(text="", foreground="#888888")
            self.total_time_label_s.config(text="", foreground="#888888")
            return
        
        h = int(seconds // 3600)
        m = int((seconds % 3600) // 60)
        s = int(seconds % 60)
        
        # 設定顏色：非零數字顯示 #FF95CA，零顯示灰色 #888888
        h_color = "#FF95CA" if h > 0 else "#888888"
        m_color = "#FF95CA" if m > 0 or h > 0 else "#888888"
        s_color = "#FF95CA" if s > 0 or m > 0 or h > 0 else "#888888"
        
        self.total_time_label_h.config(text=f"{h:02d}", foreground=h_color)
        self.total_time_label_m.config(text=f"{m:02d}", foreground=m_color)
        self.total_time_label_s.config(text=f"{s:02d}", foreground=s_color)

    def _is_playlist_selected(self):
        script_var = getattr(self, "script_var", None)
        script = script_var.get() if script_var else ""
        return "群組" in script or script in self._playlist_labels()

    @staticmethod
    def _playlist_labels():
        return {"[ Group Play Queue ]", *(f"[ {labels['群組播放佇列']} ]" for labels in LANG_MAP.values())}

    @staticmethod
    def _is_script_placeholder(name):
        return not name or name == "腳本選單" or any(
            name == labels["腳本選單:"] for labels in LANG_MAP.values()
        )

    def _current_playlist_script_path(self):
        items = getattr(self, "playlist_data", [])
        if not items:
            return None

        current_index = getattr(self, "_current_pl_index", -1)
        if not getattr(self, "_is_playlist_playing", False) or not (0 <= current_index < len(items)):
            current_index = next(
                (index for index, item in enumerate(items) if item.get("enabled", True)),
                -1,
            )
        if current_index < 0:
            return None

        item = items[current_index]
        path = item.get("path")
        if path:
            return path
        script_name = item.get("name", "")
        if script_name and not script_name.endswith(".json"):
            script_name += ".json"
        return os.path.join(self.script_dir, script_name) if script_name else None

    def _estimate_playlist_total_time(self):
        """估算啟用佇列的完整執行時間，單位為秒。"""
        try:
            speed = min(1000, max(1, int(self.speed_var.get()))) / 100.0
        except (AttributeError, TypeError, ValueError):
            speed = 1.0

        one_pass = 0.0
        has_enabled_script = False
        for item in getattr(self, "playlist_data", []):
            if not item.get("enabled", True):
                continue
            has_enabled_script = True
            path = item.get("path")
            if not path:
                name = item.get("name", "")
                if name and not name.endswith(".json"):
                    name += ".json"
                path = os.path.join(getattr(self, "script_dir", ""), name)

            try:
                script_data = sio_load_script(path)
                events = script_data.get("events", [])
                event_duration = max(0.0, float(events[-1]["time"]) - float(events[0]["time"])) if events else 0.0
                script_settings = script_data.get("settings", {})
                script_speed = min(1000, max(1, int(script_settings.get("speed", 100)))) / 100.0
            except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError):
                event_duration = 0.0
                script_speed = speed

            try:
                repeats = max(1, int(item.get("repeats", 1)))
            except (TypeError, ValueError):
                repeats = 1
            try:
                repeat_interval = max(0.0, float(item.get("repeat_interval", 0)))
            except (TypeError, ValueError):
                repeat_interval = 0.0
            try:
                delay_after = max(0.0, float(item.get("delay_after", item.get("delay", 0))))
            except (TypeError, ValueError):
                delay_after = 0.0

            one_pass += event_duration / script_speed * repeats
            one_pass += repeat_interval * max(0, repeats - 1) + delay_after

        if not has_enabled_script:
            return 0.0

        try:
            group_repeats = int(self.repeat_var.get())
        except (AttributeError, TypeError, ValueError):
            group_repeats = 1
        if group_repeats == 0:
            return float("inf")
        group_repeats = max(1, group_repeats)
        group_interval = self._parse_time_to_seconds(self.repeat_interval_var.get())
        return one_pass * group_repeats + group_interval * max(0, group_repeats - 1)

    def _update_playlist_total_time(self):
        self._playlist_total_time = self._estimate_playlist_total_time()
        if getattr(self, "_is_playlist_playing", False):
            self._update_playlist_total_time_display()
        else:
            self.update_total_time_label(self._playlist_total_time)
        return self._playlist_total_time

    def _update_playlist_total_time_display(self):
        total = getattr(self, "_playlist_total_time", 0.0)
        start_time = getattr(self, "_playlist_start_time", None)
        if start_time is None or total == float("inf"):
            remaining = total
        else:
            remaining = max(0.0, total - (time.time() - start_time))
        self.update_total_time_label(remaining)

    def _update_selected_total_time(self, *args):
        if self._is_playlist_selected():
            self._update_playlist_total_time()

    def update_countdown_label(self, seconds):
        """更新單次剩餘時間顯示（動態顏色：非零數字顯示 #FF95CA）"""
        # 處理無限重複的情況
        if seconds == float('inf') or (isinstance(seconds, float) and (seconds != seconds or seconds > 1e10)):
            # NaN 或無限大，顯示 ∞
            self.countdown_label_h.config(text="∞", foreground="#FF95CA")
            self.countdown_label_m.config(text="", foreground="#888888")
            self.countdown_label_s.config(text="", foreground="#888888")
            return
        
        h = int(seconds // 3600)
        m = int((seconds % 3600) // 60)
        s = int(seconds % 60)
        
        # 設定顏色：非零數字顯示 #FF95CA，零顯示灰色 #888888
        h_color = "#FF95CA" if h > 0 else "#888888"
        m_color = "#FF95CA" if m > 0 or h > 0 else "#888888"
        s_color = "#FF95CA" if s > 0 or m > 0 or h > 0 else "#888888"
        
        self.countdown_label_h.config(text=f"{h:02d}", foreground=h_color)
        self.countdown_label_m.config(text=f"{m:02d}", foreground=m_color)
        self.countdown_label_s.config(text=f"{s:02d}", foreground=s_color)

    def _pl_poll_delay(self):
        if not getattr(self, '_is_playlist_playing', False):
            return
        if getattr(self, 'paused', False):
            # 暫停時不扣時間，繼續輪詢
            self.countdown_label_h.config(text="PA", foreground="orange")
            self.countdown_label_m.config(text="US", foreground="orange")
            self.countdown_label_s.config(text="ED", foreground="orange")
            self._playlist_delay_job = self.after(100, self._pl_poll_delay)
            return

        self._update_playlist_total_time_display()
            
        self._pl_wait_time -= 0.1
        if self._pl_wait_time <= 0:
            if hasattr(self, '_pl_wait_action'):
                self._pl_wait_action()
        else:
            self._playlist_delay_job = self.after(100, self._pl_poll_delay)

    def _update_repeat_count_label(self):
        try:
            total = int(self.repeat_var.get())
        except (TypeError, ValueError):
            total = 1

        if getattr(self, '_is_playlist_playing', False):
            current = int(getattr(self, '_global_pl_repeat_count', 1))
        elif self.playing:
            current = int(getattr(self.core_recorder, '_current_repeat_count', 0)) + 1
        else:
            current = 0

        if total <= 0 or (
            self.playing
            and not getattr(self, '_is_playlist_playing', False)
            and (getattr(self, '_repeat_time_limit', 0) or self.stop_condition_var.get() == "time")
        ):
            total = "∞"
        self.repeat_count_label.config(text=f"{current}/{total}")

    def _update_play_time(self):
        """更新執行時間顯示（強化版 - 使用實際時間確保準確倒數）"""
        self._update_repeat_count_label()
        if self.playing:
            # 檢查 core_recorder 是否仍在播放
            if not getattr(self.core_recorder, 'playing', False):
                if getattr(self.core_recorder, "_background_button_failed", False):
                    self.stop_all()
                    return
                if self._is_playlist_playing:
                    repeats = getattr(self, '_current_pl_repeats', 1)
                    count = getattr(self, '_current_pl_repeat_count', 1)

                    if count < repeats:
                        self._current_pl_repeat_count += 1
                        self._update_playlist_ui()
                        interval = self.playlist_data[self._current_pl_index].get('repeat_interval', 0)
                        path = self.playlist_data[self._current_pl_index]['path']

                        if interval > 0:
                            self.log(f"[{format_time(time.time())}] 等待 {interval} 秒執行第 {self._current_pl_repeat_count} 次")
                            self._pl_wait_time = interval
                            self._pl_wait_action = lambda: self._do_play_loaded_script(path)
                            if getattr(self, '_playlist_delay_job', None):
                                self.after_cancel(self._playlist_delay_job)
                            self._playlist_delay_job = self.after(100, self._pl_poll_delay)
                        else:
                            self.log(f"[{format_time(time.time())}] 開始執行第 {self._current_pl_repeat_count} 次")
                            self._do_play_loaded_script(path)
                        return
                    else:
                        delay_after = self.playlist_data[self._current_pl_index].get('delay_after', self.playlist_data[self._current_pl_index].get('delay', 0))
                        if delay_after > 0:
                            self.log(f"[{format_time(time.time())}] 群組腳本完成，等待 {delay_after} 秒後下一個腳本")
                            self._pl_wait_time = delay_after
                            self._pl_wait_action = self._play_next_in_playlist
                            if getattr(self, '_playlist_delay_job', None):
                                self.after_cancel(self._playlist_delay_job)
                            self._playlist_delay_job = self.after(100, self._pl_poll_delay)
                        else:
                            self._play_next_in_playlist()
                        return
                        return
                else:
                    self.playing = False
                    self._sync_action_button_states()
                    self._update_pause_button_label()
                    # ── Beta: 執行自然完成，移除視覺錨點 Hook ──
                    self._vde_detach_hook()
                    
                    self._play_status_sound("complete")
                    self.log(f"[{format_time(time.time())}] 執行完成")
                    
                    # 釋放所有可能卡住的修飾鍵
                    if not getattr(self.core_recorder, "_background_only_playback", False):
                        self._release_all_modifiers()
                    
                    self.update_time_label(0)
                    self.update_countdown_label(0)
                    self.update_total_time_label(0)
                # MiniMode倒數歸零
                if hasattr(self, 'mini_window') and self.mini_window and self.mini_window.winfo_exists():
                    if hasattr(self, "mini_countdown_label"):
                        try:
                            lang = self.language_var.get()
                            lang_map = LANG_MAP.get(lang, LANG_MAP["繁體中文"])
                            self.mini_countdown_label.config(text=f"{lang_map['剩餘']}: 00:00:00")
                        except Exception:
                            pass
                return
            
            #  修復：使用實際經過的時間而非事件索引
            # 計算腳本的總長度（邏輯時間）
            if self.events and len(self.events) > 0:
                script_duration = self.events[-1]['time'] - self.events[0]['time']
            else:
                script_duration = 0
            
            # 獲取當前迴圈計數
            current_repeat = getattr(self.core_recorder, '_current_repeat_count', 0)
            
            # 檢測迴圈變化（開始新的迴圈）
            if not hasattr(self, '_last_repeat_count'):
                self._last_repeat_count = 0
            
            if current_repeat != self._last_repeat_count:
                # 迴圈變化，重置迴圈起始時間
                self._current_cycle_start_time = time.time()
                self._last_repeat_count = current_repeat
            
            # 獲取單次執行的起始時間
            if not hasattr(self, '_current_cycle_start_time') or self._current_cycle_start_time is None:
                # 初始化當前迴圈起始時間
                self._current_cycle_start_time = time.time()
            
            # 計算當前迴圈內的實際經過時間
            elapsed_real = time.time() - self._current_cycle_start_time
            
            # 應用速度係數來計算邏輯時間
            speed = getattr(self, 'speed', 1.0)
            elapsed = elapsed_real * speed
            
            # 限制 elapsed 不超過腳本總長度（單次）
            if script_duration > 0 and elapsed > script_duration:
                elapsed = script_duration
                    
            self.update_time_label(elapsed)
            
            # 計算單次剩餘時間（邏輯時間）
            remain = max(0, script_duration - elapsed)
            time_cycle_phase = getattr(self.core_recorder, "_time_cycle_phase", None)
            time_cycle_deadline = getattr(self.core_recorder, "_time_cycle_deadline", None)
            time_cycle_display_remaining = _time_cycle_display_remaining(
                time_cycle_phase,
                time_cycle_deadline,
                self._time_cycle_interval,
                time.monotonic(),
            )
            if time_cycle_display_remaining is not None:
                remain = time_cycle_display_remaining[0]
            self.update_countdown_label(remain)
            
            # 計算總運作剩餘時間
            if hasattr(self, "_play_start_time") and self._play_start_time:
                elapsed_real = time.time() - self._play_start_time
                
                # 處理無限重複的情況
                if getattr(self, '_is_playlist_playing', False):
                    playlist_total = getattr(self, '_playlist_total_time', 0.0)
                    playlist_start = getattr(self, '_playlist_start_time', self._play_start_time)
                    total_remain = (
                        float('inf') if playlist_total == float('inf')
                        else max(0, playlist_total - (time.time() - playlist_start))
                    )
                elif time_cycle_display_remaining is not None:
                    total_remain = time_cycle_display_remaining[1]
                elif self._total_play_time == float('inf'):
                    total_remain = float('inf')
                elif self._repeat_time_limit:
                    # 使用時間限制模式
                    total_remain = max(0, self._repeat_time_limit - elapsed_real)
                else:
                    # 使用總播放時間模式
                    total_remain = max(0, self._total_play_time - elapsed_real)
                    
                self.update_total_time_label(total_remain)
                
                # 更新 MiniMode 倒數
                if hasattr(self, 'mini_window') and self.mini_window and self.mini_window.winfo_exists():
                    if hasattr(self, "mini_countdown_label"):
                        try:
                            lang = self.language_var.get()
                            lang_map = LANG_MAP.get(lang, LANG_MAP["繁體中文"])
                            
                            # 處理無限重複
                            if total_remain == float('inf'):
                                time_str = "∞"
                            else:
                                h = int(total_remain // 3600)
                                m = int((total_remain % 3600) // 60)
                                s = int(total_remain % 60)
                                time_str = f"{h:02d}:{m:02d}:{s:02d}"
                            
                            self.mini_countdown_label.config(text=f"{lang_map['剩餘']}: {time_str}")
                        except Exception:
                            pass
            
            # ====== 自動重新綁定目標視窗（hwnd 失效檢查） ======
            # 每 5 秒檢查一次目標視窗是否仍然有效，若失效則自動重新綁定
            if (self.target_hwnd and self.target_title
                    and not getattr(self.core_recorder, "_background_only_playback", False)):
                _hwnd_check_interval = 50  # 100ms * 50 = 5000ms
                if not hasattr(self, '_hwnd_check_counter'):
                    self._hwnd_check_counter = 0
                self._hwnd_check_counter += 1
                if self._hwnd_check_counter >= _hwnd_check_interval:
                    self._hwnd_check_counter = 0
                    try:
                        if not win32gui.IsWindow(self.target_hwnd):
                            self.log(f"[視窗] 目標視窗 hwnd 已失效，嘗試重新綁定「{self.target_title}」...")
                            found = None
                            def _find_cb(hwnd, _):
                                nonlocal found
                                if found: return True
                                try:
                                    if win32gui.IsWindowVisible(hwnd) and win32gui.GetWindowText(hwnd) == self.target_title:
                                        found = hwnd
                                except Exception: pass
                                return True
                            win32gui.EnumWindows(_find_cb, None)
                            if found:
                                self.target_hwnd = found
                                if hasattr(self.core_recorder, 'set_target_window'):
                                    self.core_recorder.set_target_window(found)
                                self.log(f"[視窗] 已自動重新綁定至「{self.target_title}」")
                            else:
                                self.log(f"[視窗] ⚠️ 無法找到「{self.target_title}」，繼續等待...")
                    except Exception:
                        pass  # 靜默失敗，不中斷執行

            # 持續更新（100ms 重新整理率）
            self.after(100, self._update_play_time)

        else:
            # 執行停止時重置所有時間顯示
            self.update_time_label(0)
            self.update_countdown_label(0)
            self.update_total_time_label(0)
            # MiniMode倒數歸零
            if hasattr(self, 'mini_window') and self.mini_window and self.mini_window.winfo_exists():
                if hasattr(self, "mini_countdown_label"):
                    try:
                        lang = self.language_var.get()
                        lang_map = LANG_MAP.get(lang, LANG_MAP["繁體中文"])
                        self.mini_countdown_label.config(text=f"{lang_map['剩餘']}: 00:00:00")
                    except Exception:
                        pass

    def _resize_status_frames(self):
        frames = (
            getattr(self, "time_frame", None),
            getattr(self, "countdown_frame", None),
            getattr(self, "total_frame", None),
            getattr(self, "repeat_count_frame", None),
        )
        for frame in frames:
            if frame is not None:
                frame.pack_propagate(True)
        self.update_idletasks()
        time_frames = tuple(frame for frame in frames[:3] if frame is not None)
        time_width = max((frame.winfo_reqwidth() for frame in time_frames), default=0)
        for frame in frames:
            if frame is not None:
                if frame in time_frames:
                    width = time_width + (20 if frame is self.total_frame else 0)
                else:
                    width = frame.winfo_reqwidth()
                if frame is self.repeat_count_frame:
                    width += 75
                frame.configure(width=width, height=self._status_field_height)
                frame.pack_propagate(False)

    def _sync_status_frame_borders(self):
        border_color = self.log_text.cget("highlightbackground")
        border_thickness = int(self.log_text.cget("highlightthickness"))
        frames = (
            self.time_frame,
            self.countdown_frame,
            self.total_frame,
            self.repeat_count_frame,
        )
        for frame in frames:
            frame.configure(
                relief="flat",
                borderwidth=0,
                highlightbackground=border_color,
                highlightcolor=border_color,
                highlightthickness=border_thickness,
            )

    def _update_pause_button_label(self):
        lang = getattr(self, "actual_language", self.language_var.get())
        lang_map = LANG_MAP.get(lang, LANG_MAP["繁體中文"])
        label_key = "繼續" if self.paused else "暫停"
        self.btn_pause.config(text=f"{lang_map[label_key]} ({self.hotkey_map['pause']})")

    def _sync_action_button_states(self):
        active = self.recording or self.playing or getattr(self, "_is_playlist_playing", False)
        self.btn_start.config(bootstyle="success" if self.recording else "info")
        self.btn_stop.config(bootstyle="danger" if active else "info")
        self.btn_pause.config(bootstyle="warning" if self.paused and active else "info")

    def start_record(self):
        """開始錄製 (v2.6.5 - 簡化版，參考2.5穩定機制)"""
        if self.recording:
            return
        if self.core_recorder is None:
            self.log("[錯誤] 錄製器尚未初始化，請查看上方的核心錄製器初始化錯誤後再處理。")
            return
        
        # 當群組播放正在執行時，阻擋錄製操作
        if getattr(self, '_is_playlist_playing', False):
            self.log("群組播放中，無法進行錄製。")
            return
        
        # 自動切換到 MiniMode（如果勾選）
        if self.auto_mini_var.get() and not self.mini_mode_on:
            self.toggle_mini_mode()
        
        # 每次按開始錄製時，重置「可儲存到腳本」的參數為預設值
        try:
            self.reset_to_defaults()
        except Exception:
            pass
        
        # 確保 core_recorder 知道目標視窗設定
        if hasattr(self, 'core_recorder') and hasattr(self.core_recorder, 'set_target_window'):
            self.core_recorder.set_target_window(self.target_hwnd)
        
        # 記錄目標視窗的完整資訊（包含 DPI、解析度等）
        self.recorded_window_info = None
        if self.target_hwnd:
            try:
                window_info = get_window_info(self.target_hwnd)
                if window_info:
                    self.recorded_window_info = window_info
                    self.log(f"記錄視窗資訊:")
                    self.log(f"  大小: {window_info['size'][0]} x {window_info['size'][1]}")
                    self.log(f"  位置: ({window_info['position'][0]}, {window_info['position'][1]})")
                    self.log(f"  DPI 縮放: {window_info['dpi_scale']:.2f}x ({int(window_info['dpi_scale'] * 100)}%)")
                    self.log(f"  螢幕解析度: {window_info['screen_resolution'][0]} x {window_info['screen_resolution'][1]}")
            except Exception as e:
                self.log(f"無法記錄視窗資訊: {e}")
        
        #  清空 events 並設定狀態
        self.events = []
        self.recording = True
        self.paused = False
        self._sync_action_button_states()
        self._update_pause_button_label()
        self.log(f"[{format_time(time.time())}] 開始錄製...")
        
        #  修正：直接調用 core_recorder.start_record() 以確保完整初始化
        if self.core_recorder is not None:
            self._record_start_time = self.core_recorder.start_record()
            if self._record_start_time is None:
                self._record_start_time = time.time()
            self._record_thread_handle = self.core_recorder._record_thread
        else:
            # 向後相容: 使用舊的 threading 方式
            self._record_start_time = time.time()
            self._record_thread_handle = threading.Thread(target=self._record_thread, daemon=True)
            self._record_thread_handle.start()
        
        self.after(100, self._update_record_time)

    def _update_record_time(self):
        if self.recording:
            now = time.time()
            elapsed = now - self._record_start_time
            self.update_time_label(elapsed)
            self.after(100, self._update_record_time)
        else:
            self.update_time_label(0)

    def reset_to_defaults(self):
        """將可被儲存的參數重置為預設（錄製時使用）"""
        # UI 預設
        try:
            self.speed_var.set("100")
        except Exception:
            pass
        try:
            self.repeat_var.set("1")
        except Exception:
            pass
        try:
            self.repeat_time_var.set("00:00:00")
        except Exception:
            pass
        try:
            self.repeat_interval_var.set("00:00:00")
        except Exception:
            pass
        try:
            self.random_interval_var.set(False)
        except Exception:
            pass
        # 內部同步 speed
        try:
            speed_val = int(self.speed_var.get())
            speed_val = min(1000, max(1, speed_val))
            self.speed = speed_val / 100.0
            self.speed_var.set(str(speed_val))
        except Exception:
            self.speed = 1.0
            self.speed_var.set("100")
        # 更新顯示（僅更新 tooltip，不改 lbl_speed）
        try:
            self.update_speed_tooltip()
            self.update_total_time_label(0)
            self.update_countdown_label(0)
            self.update_time_label(0)
        except Exception:
            pass

    def toggle_pause(self):
        """切換暫停/繼續（v2.6.5 - 參考2.5簡化邏輯）"""
        if self.recording or self.playing:
            #  優先使用 core_recorder 的暫停功能
            if hasattr(self, 'core_recorder'):
                is_paused = self.core_recorder.toggle_pause()
                self.paused = is_paused
            else:
                # 向後相容：直接切換狀態
                self.paused = not self.paused
            
            state = "暫停" if self.paused else "繼續"
            mode = "錄製" if self.recording else "執行"
            self.log(f"[{format_time(time.time())}] {mode}{state}。")
            if self.paused:
                self._play_status_sound("pause")
            
            self._sync_action_button_states()
            self._update_pause_button_label()
            
            #  2.5 風格：暫停時停止 keyboard 錄製，暫存事件
            if self.paused and self.recording:
                try:
                    if hasattr(self.core_recorder, "_keyboard_recording") and self.core_recorder._keyboard_recording:
                        k_events = keyboard.stop_recording()
                        if not hasattr(self.core_recorder, "_paused_k_events"):
                            self.core_recorder._paused_k_events = []
                        self.core_recorder._paused_k_events.extend(k_events)
                        self.core_recorder._keyboard_recording = False
                except Exception as e:
                    self.log(f"[警告] 暫停時停止keyboard錄製失敗: {e}")
            elif self.recording:
                # 繼續時重新開始 keyboard 錄製
                try:
                    keyboard.start_recording()
                    if hasattr(self.core_recorder, "_keyboard_recording"):
                        self.core_recorder._keyboard_recording = True
                except Exception as e:
                    self.log(f"[警告] 繼續錄製時啟動keyboard失敗: {e}")

    
    def _play_next_in_playlist(self):
        """播放佇列中的下一個啟用的腳本"""
        start_idx = self._current_pl_index + 1
        found_idx = -1
        for i in range(start_idx, len(self.playlist_data)):
            if self.playlist_data[i].get('enabled', True):
                found_idx = i
                break
        
        if found_idx == -1:
            # Check global repeat
            if hasattr(self, '_global_pl_repeats') and (self._global_pl_repeats == -1 or self._global_pl_repeat_count < self._global_pl_repeats):
                if self._global_pl_repeats != -1:
                    self._global_pl_repeat_count += 1
                self.log(f"[{format_time(time.time())}] 群組播放一輪完畢，準備進入下一主迴圈 (已執行 {self._global_pl_repeat_count} 輪)")
                if hasattr(self, '_global_pl_interval') and self._global_pl_interval > 0:
                    self.log(f"[{format_time(time.time())}] 等待主迴圈間隔 {self._global_pl_interval} 秒...")
                    self._current_pl_index = -1
                    self._pl_wait_time = self._global_pl_interval
                    self._pl_wait_action = self._play_next_in_playlist
                    self._playlist_delay_job = self.after(100, self._pl_poll_delay)
                else:
                    self._current_pl_index = -1
                    self._play_next_in_playlist()
                return False
                
            self.log(f"[{format_time(time.time())}] 群組播放佇列所有主迴圈已全數執行完畢。")
            self._is_playlist_playing = False
            self.playing = False
            self._play_status_sound("complete")
            self._sync_action_button_states()
            self._update_pause_button_label()
            self._current_pl_index = -1
            self._update_playlist_ui()
            
            # 啟用開始錄製按鈕
            try:
                self.btn_start.config(state="normal")
            except Exception:
                pass
            
            # 停止時的 UI 重置
            self.update_time_label(0)
            self.update_countdown_label(0)
            self.update_total_time_label(0)
            if getattr(self, "_playlist_used_foreground", True):
                self._release_all_modifiers()
            return False
            
        self._current_pl_index = found_idx
        self._update_playlist_ui()
        
        path = self.playlist_data[found_idx]['path']
        
        # 初始化重複計數器
        self._current_pl_repeats = self.playlist_data[found_idx].get('repeats', 1)
        self._current_pl_repeat_count = 1
        
        try:
            # 載入腳本
            data = sio_load_script(path)
            self.events = data.get("events", [])
            self.speed_var.set(data.get("settings", {}).get("speed", "100"))
            
            # 直接執行，延遲移至 _update_play_time 處理 (腳本結束後)
            self.log(f"[{format_time(time.time())}] 佇列開始執行: {os.path.basename(path)}")
            self._do_play_loaded_script(path)
            return True
        except Exception as e:
            self.log(f"佇列腳本載入失敗: {e}，跳過此腳本。")
            return self._play_next_in_playlist()

    def _do_play_loaded_script(self, path):
        """實際開始執行腳本"""
        self._playlist_delay_job = None
        if not self.playing or not getattr(self, '_is_playlist_playing', False):
            return  # 若已被停止則不再執行
        self.log(f"[{format_time(time.time())}] 佇列執行: {os.path.basename(path)}")
        self._continue_play_record()

    def _set_window_scale_ratio(self, current_info, recorded_info):
        self._scale_ratio = {
            "x": current_info["size"][0] / recorded_info["size"][0] if recorded_info["size"][0] > 0 else 1.0,
            "y": current_info["size"][1] / recorded_info["size"][1] if recorded_info["size"][1] > 0 else 1.0,
            "dpi": current_info["dpi_scale"] / recorded_info["dpi_scale"] if recorded_info["dpi_scale"] > 0 else 1.0,
        }
        self.log("使用智能適配模式進行執行")
        self.log("將自動調整座標以適應目前環境")
        self.log(
            f"縮放比例 - X: {self._scale_ratio['x']:.3f}, "
            f"Y: {self._scale_ratio['y']:.3f}, DPI: {self._scale_ratio['dpi']:.3f}"
        )

    def _show_window_state_dialog(self, recorded_info, current_info, force=False):
        differences = []
        if tuple(current_info["size"]) != tuple(recorded_info["size"]):
            differences.append(("視窗大小", recorded_info["size"], current_info["size"]))
        if tuple(current_info["position"]) != tuple(recorded_info["position"]):
            differences.append(("視窗位置", recorded_info["position"], current_info["position"]))
        if abs(current_info["dpi_scale"] - recorded_info["dpi_scale"]) > 0.01:
            differences.append(("DPI 縮放", f"{recorded_info['dpi_scale']:.2f}x", f"{current_info['dpi_scale']:.2f}x"))
        if tuple(current_info["screen_resolution"]) != tuple(recorded_info["screen_resolution"]):
            differences.append(("螢幕解析度", recorded_info["screen_resolution"], current_info["screen_resolution"]))
        if not differences and not force:
            return "direct"

        dialog = tk.Toplevel(self)
        dialog.title("視窗狀態檢測")
        dialog.geometry("640x330")
        dialog.resizable(False, False)
        dialog.transient(self)
        dialog.grab_set()
        set_window_icon(dialog)

        border_color = "#555b63"
        panel = tk.Frame(dialog, bg=MIMIC_COLORS["background"], highlightthickness=1, highlightbackground=border_color, bd=0)
        panel.pack(fill="both", expand=True, padx=1, pady=1)
        tk.Label(
            panel,
            text="視窗狀態不同" if differences else "視窗狀態一致",
            bg=MIMIC_COLORS["background"],
            fg=MIMIC_COLORS["foreground"],
            font=font_tuple(11, "bold"),
            anchor="w",
        ).pack(fill="x", padx=8, pady=(7, 5))

        table = tk.Frame(panel, bg=border_color)
        table.pack(fill="both", expand=True, padx=1, pady=(0, 6))
        for column, heading in enumerate(("項目", "腳本記錄", "目前視窗")):
            tk.Label(
                table,
                text=heading,
                bg=MIMIC_COLORS["panel"],
                fg=MIMIC_COLORS["foreground"],
                font=font_tuple(9, "bold"),
                anchor="w",
                padx=6,
                pady=4,
            ).grid(row=0, column=column, sticky="nsew", padx=(0, 1), pady=(0, 1))
            table.grid_columnconfigure(column, weight=1, uniform="window_state")

        rows = differences or [("狀態", "一致", "一致")]
        for row_index, (label, recorded_value, current_value) in enumerate(rows, start=1):
            if isinstance(recorded_value, (tuple, list)):
                recorded_value = " × ".join(str(value) for value in recorded_value)
            if isinstance(current_value, (tuple, list)):
                current_value = " × ".join(str(value) for value in current_value)
            for column, value in enumerate((label, recorded_value, current_value)):
                tk.Label(
                    table,
                    text=value,
                    bg=MIMIC_COLORS["background"],
                    fg=MIMIC_COLORS["foreground"],
                    font=font_tuple(9),
                    anchor="w",
                    padx=6,
                    pady=4,
                ).grid(row=row_index, column=column, sticky="nsew", padx=(0, 1), pady=(0, 1))

        dont_prompt_var = tk.BooleanVar(
            value=bool(self.user_config.get("suppress_window_state_dialog", False))
        )
        dont_prompt = tb.Checkbutton(
            panel,
            text=self._ui("不再提示"),
            variable=dont_prompt_var,
            bootstyle="round-toggle",
        )
        dont_prompt.pack(anchor="w", padx=8, pady=(0, 5))

        button_frame = tk.Frame(panel, bg=MIMIC_COLORS["background"])
        button_frame.pack(fill="x", padx=7, pady=(0, 7))
        for column in range(3):
            button_frame.grid_columnconfigure(column, weight=1, uniform="window_actions")

        choice = {"action": "cancel"}

        def close_with_action(action):
            choice["action"] = action
            dialog.destroy()

        for column, (text, action, style) in enumerate((
            ("視窗歸位", "adjust", "primary"),
            ("直接進行", "auto_scale", "success"),
            ("取消動作", "cancel", "danger"),
        )):
            tb.Button(
                button_frame,
                text=text,
                bootstyle=style,
                command=lambda selected=action: close_with_action(selected),
            ).grid(row=0, column=column, sticky="ew", padx=(0, 1))

        dialog.protocol("WM_DELETE_WINDOW", lambda: close_with_action("cancel"))
        dialog.update_idletasks()
        x = (dialog.winfo_screenwidth() - dialog.winfo_width()) // 2
        y = (dialog.winfo_screenheight() - dialog.winfo_height()) // 2
        dialog.geometry(f"+{x}+{y}")
        dialog.wait_window()

        self.user_config["suppress_window_state_dialog"] = dont_prompt_var.get()
        self.save_config()
        return choice["action"]

    def play_record(self):
        """開始執行"""
        if self.playing:
            return
        self._play_start_sound_sent = False
        if self.core_recorder is None:
            self.log("[錯誤] 播放器尚未初始化，請先安裝 requirements.txt 的依賴並重新啟動程式。")
            return

        is_group_selected = self._is_playlist_selected()
        has_enabled_pl = any(item.get('enabled', True) for item in self.playlist_data)
        
        if is_group_selected and has_enabled_pl:
            self.playing = True
            self._is_playlist_playing = True
            self._sync_action_button_states()
            self._update_pause_button_label()
            self._current_pl_index = -1
            self._playlist_used_foreground = False
            try:
                self._global_pl_repeats = int(self.repeat_var.get())
                if self._global_pl_repeats == 0: self._global_pl_repeats = -1
                if self._global_pl_repeats < 0: self._global_pl_repeats = -1 if self.repeat_var.get() == "0" else 1
            except:
                self._global_pl_repeats = 1
            self._global_pl_repeat_count = 1
            
            try:
                h, m, s = map(int, self.repeat_interval_var.get().split(':'))
                self._global_pl_interval = h * 3600 + m * 60 + s
            except:
                self._global_pl_interval = 0
                
            self.log(f"[{format_time(time.time())}] 開始執行群組播放佇列 (主迴圈: {self._global_pl_repeats}次, 間隔: {self._global_pl_interval}s)")
            self._playlist_start_time = time.time()
            self._update_playlist_total_time()
            
            # 停用開始錄製按鈕，避免誤觸
            try:
                self.btn_start.config(state="disabled")
            except Exception:
                pass
            
            self.playback_offset_x = 0
            self.playback_offset_y = 0
            
            self._play_next_in_playlist()
            return
            
        if not self.events:
            self.log("沒有可執行的事件，請先錄製或載入腳本。")
            return
        
        # 自動切換到 MiniMode（如果勾選）
        background_only = is_background_only(self.events)
        if not background_only and self.auto_mini_var.get() and not self.mini_mode_on:
            self.toggle_mini_mode()
        
        # 初始化座標偏移量（用於相對座標執行）
        self.playback_offset_x = 0
        self.playback_offset_y = 0
        
        # 檢查視窗狀態（大小、位置、DPI、解析度）
        if self.target_hwnd and not background_only:
            try:
                
                # 獲取當前視窗資訊
                current_info = get_window_info(self.target_hwnd)
                if not current_info:
                    self.log("無法獲取視窗資訊")
                    return
                
                # 獲取錄製時的視窗資訊
                recorded_info = getattr(self, 'recorded_window_info', None)
                
                if recorded_info:
                    if self.user_config.get("suppress_window_state_dialog", False):
                        user_action = "auto_scale"
                    else:
                        user_action = self._show_window_state_dialog(recorded_info, current_info)

                    if user_action == "cancel":
                        self.log("已取消動作")
                        return
                    if user_action == "adjust":
                        try:
                            target_width, target_height = recorded_info["size"]
                            target_x, target_y = recorded_info["position"]
                            win32gui.SetWindowPos(
                                self.target_hwnd,
                                0,
                                target_x,
                                target_y,
                                target_width,
                                target_height,
                                0x0240,
                            )
                            self.log("已將視窗還原至腳本記錄狀態，將在 2 秒後開始執行")
                            self.after(2000, self._continue_play_record)
                            return
                        except Exception as error:
                            self.log(f"無法調整視窗: {error}")
                    elif user_action == "auto_scale":
                        self._set_window_scale_ratio(current_info, recorded_info)
            except Exception as e:
                self.log(f"檢查視窗狀態時發生錯誤: {e}")
                self.log(f"錯誤詳情: {traceback.format_exc()}")
        
        # 直接開始執行
        self._continue_play_record()
    
    def play_script(self):
        """ 新增：供編輯器調用的播放方法別名"""
        self.play_record()
    
    def _continue_play_record(self):
        """實際執行執行的內部方法（支援智能縮放）"""
        if self._is_playlist_playing and not is_background_only(self.events):
            self._playlist_used_foreground = True
            if self.auto_mini_var.get() and not self.mini_mode_on:
                self.toggle_mini_mode()
        if not getattr(self, "_play_start_sound_sent", False):
            self._play_status_sound("run")
            self._play_start_sound_sent = True

        #  設定圖片辨識目錄
        images_dir = os.path.join(self.script_dir, "images")
        if os.path.exists(images_dir):
            self.core_recorder.set_images_directory(images_dir)
            self.log(f"[圖片辨識] 已設定圖片目錄: {images_dir}")
            
        # 傳遞圖片辨識容錯率
        try:
            val_str = self.img_threshold_var.get().split(" ")[0]
            self.core_recorder.image_threshold = float(val_str)
        except:
            self.core_recorder.image_threshold = 0.8  # Default fallback
        
        # 獲取當前視窗位置（如果有目標視窗）
        current_window_x = 0
        current_window_y = 0
        if self.target_hwnd:
            try:
                rect = win32gui.GetWindowRect(self.target_hwnd)
                current_window_x, current_window_y = rect[0], rect[1]
            except Exception as e:
                self.log(f"無法獲取視窗位置: {e}")
        
        # 檢查是否有縮放比例設定（智能適配模式）
        has_scale_ratio = hasattr(self, '_scale_ratio') and self._scale_ratio
        
        # 轉換事件座標
        adjusted_events = []
        scaled_count = 0  # 記錄縮放事件數量
        
        for event in self.events:
            event_copy = event.copy()
            
            # 處理滑鼠事件的座標
            if event.get('type') == 'mouse' and event.get('x') is not None and event.get('y') is not None:
                # 檢查是否為視窗相對座標
                if event.get('relative_to_window', False):
                    # 取得相對座標
                    rel_x = event['x']
                    rel_y = event['y']
                    
                    # 如果有智能縮放，應用縮放比例
                    if has_scale_ratio:
                        # 應用視窗大小縮放
                        rel_x = int(rel_x * self._scale_ratio['x'])
                        rel_y = int(rel_y * self._scale_ratio['y'])
                        scaled_count += 1
                    
                    # 轉換為當前螢幕絕對座標
                    event_copy['x'] = rel_x + current_window_x
                    event_copy['y'] = rel_y + current_window_y
                else:
                    # 螢幕絕對座標，不做轉換
                    pass
            
            adjusted_events.append(event_copy)
        
        # 顯示縮放資訊（僅顯示一次）
        if has_scale_ratio and scaled_count > 0:
            self.log(f"[智能適配] 已縮放 {scaled_count} 個座標事件")
            # 清除縮放比例（避免影響下次執行）
            del self._scale_ratio
        
        # 設定 core_recorder 的事件
        self.core_recorder.events = adjusted_events
        
        # 設定滑鼠模式
        if hasattr(self.core_recorder, 'set_mouse_mode'):
            mouse_mode = self.mouse_mode_var.get()
            self.core_recorder.set_mouse_mode(mouse_mode)
            if mouse_mode:
                self.log("執行模式：滑鼠模式（將控制真實滑鼠游標）")
            else:
                self.log("執行模式：後台模式（智能自動適應）")
        
        if self.target_hwnd and any(e.get('relative_to_window', False) for e in self.events):
            relative_count = sum(1 for e in self.events if e.get('relative_to_window', False))
            self.log(f"[座標轉換] {relative_count} 個視窗相對座標 → 當前螢幕座標")

        try:
            speed_val = int(self.speed_var.get())
            speed_val = min(1000, max(1, speed_val))
            self.speed_var.set(str(speed_val))
            self.speed = speed_val / 100.0
        except:
            self.speed = 1.0
            self.speed_var.set("100")

        repeat_time_sec = self._parse_time_to_seconds(self.repeat_time_var.get())
        repeat_interval_sec = self._parse_time_to_seconds(self.repeat_interval_var.get())
        stop_condition = self.stop_condition_var.get()

        try:
            repeat = int(self.repeat_var.get())
        except:
            repeat = 1

        repeat_time_cycle = stop_condition == "time" or (
            stop_condition == "repeat" and repeat == 0 and repeat_time_sec > 0
        )
        core_repeat_time_limit = repeat_time_sec if repeat_time_cycle else None
        self._repeat_time_limit = None

        if stop_condition == "time" and repeat_time_sec <= 0:
            messagebox.showwarning(
                "\u505c\u6b62\u689d\u4ef6",
                "\u8acb\u5148\u8a2d\u5b9a\u5927\u65bc 0 \u7684\u57f7\u884c\u6642\u9593\u3002",
                parent=self,
            )
            return

        # 重複次數 = 0 表示無限重複，傳入 -1 給 core_recorder
        if repeat_time_cycle:
            repeat = 0

        # 若是群組播放，將重複次數交由群組管理，這裡強制為 1 次
        if getattr(self, '_is_playlist_playing', False):
            repeat = 1
            repeat_time_cycle = False
            core_repeat_time_limit = None
            self._repeat_time_limit = None
            repeat_interval_sec = 0
        self._time_cycle_interval = repeat_interval_sec if repeat_time_cycle else 0.0

        if repeat == 0:
            repeat = -1  # 無限重複
            self.log(f"[{format_time(time.time())}] 設定為無限重複模式")
        elif repeat < 0:
            repeat = 1  # 負數視為1次

        # 計算總運作時間
        single_time = (self.events[-1]['time'] - self.events[0]['time']) / self.speed if self.events else 0
        if repeat_time_cycle:
            total_time = repeat_time_sec + repeat_interval_sec
        elif repeat == -1:
            # 無限重複模式
            total_time = float('inf') if not self._repeat_time_limit else self._repeat_time_limit
        elif self._repeat_time_limit and repeat > 0:
            total_time = self._repeat_time_limit
        else:
            total_time = single_time * repeat + repeat_interval_sec * max(0, repeat - 1)
        self._total_play_time = total_time

        self._play_start_time = time.time()
        self._current_cycle_start_time = time.time()  #  初始化當前迴圈起始時間
        if getattr(self, '_is_playlist_playing', False):
            self._update_playlist_total_time_display()
        else:
            self.update_total_time_label(self._total_play_time)
        self.playing = True
        self.paused = False
        self._sync_action_button_states()
        self._update_pause_button_label()
        # 初始化事件索引（用於 UI 更新）
        self._current_play_index = 0
        
        # 追蹤模式：載入文字腳本
        if hasattr(self, 'track_mode_var') and self.track_mode_var.get():
            try:
                import json
                actual_path = self.script_path
                if getattr(self, '_is_playlist_playing', False) and self._current_pl_index >= 0:
                    actual_path = self.playlist_data[self._current_pl_index]['path']
                
                with open(actual_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                self.update_idletasks() # Force UI refresh
                script_content = _events_to_script_text(data)
                if not script_content.strip() or script_content.startswith("# "):
                    has_mouse = any(e.get("type") == "mouse" for e in data.get("events", []))
                    if has_mouse and len(script_content.splitlines()) <= 3:
                        script_content = "# [提示] 這是一個純滑鼠/鍵盤錄製的軌跡腳本。\n# 若要檢視詳細座標，請關閉「腳本追蹤模式」。\n" + script_content
                self.log_text.config(state="normal")
                self.log_text.delete("1.0", "end")
                self.log_text.insert("1.0", script_content + "\n")
                self.log_text.config(state="disabled")
            except Exception as e:
                pass

        def _highlight_line(line_num):
            try:
                self.log_text.config(state="normal")
                self.log_text.tag_remove("highlight", "1.0", "end")
                ln = line_num + 1
                self.log_text.tag_add("highlight", f"{ln}.0", f"{ln}.end")
                self.log_text.see(f"{ln}.0")
                self.log_text.config(state="disabled")
            except:
                pass

        def on_event(event):
            try:
                idx = getattr(self.core_recorder, "_current_play_index", 0)
                self._current_play_index = idx
                
                if hasattr(self, 'track_mode_var') and self.track_mode_var.get():
                    log_content = self.log_text.get("1.0", "end-1c")
                    header_offset = 2 if log_content.startswith("# [提示]") else 0
                    self.after(0, lambda idx=idx: _highlight_line(idx + header_offset))
            except:
                pass

        # ── Beta: 播放前注入視覺錨點 Hook ──
        self._vde_attach_hook()

        success = self.core_recorder.play(
            speed=self.speed,
            repeat=repeat,
            repeat_time_limit=core_repeat_time_limit,
            repeat_interval=repeat_interval_sec,
            on_event=on_event,
            repeat_time_cycle=repeat_time_cycle,
        )

        if success:
            # 修正日誌顯示，不要把 ratio 字串插入 lbl，保留數值顯示與內部倍率
            self.log(f"[{format_time(time.time())}] 開始執行，速度倍率: {self.speed:.2f} ({self.speed_var.get()})")
            self.after(100, self._update_play_time)
        else:
            self.playing = False
            self.paused = False
            self._sync_action_button_states()
            self._update_pause_button_label()
            self._vde_detach_hook()
            self.log("沒有可執行的事件，請先錄製或載入腳本。")

    def stop_all(self):
        """停止所有動作（全新實作 - 更穩健的處理）"""
        stopped = False
        
        #  立即設定狀態
        if self.recording:
            self.recording = False
            stopped = True
            self.log(f"[{format_time(time.time())}] 停止錄製。")
            
            # 停止 core_recorder
            if hasattr(self, 'core_recorder'):
                try:
                    if hasattr(self.core_recorder, 'stop_record'):
                        self.core_recorder.stop_record()
                except Exception as e:
                    self.log(f"[警告] 停止 core_recorder 時發生錯誤: {e}")
                    #  強制重置狀態
                    self.core_recorder.recording = False
            
            # 等待錄製執行緒結束
            try:
                self._wait_record_thread_finish()
            except Exception as e:
                self.log(f"[警告] 等待錄製結束時發生錯誤: {e}")
            
        
        if self.playing:
            self.playing = False
            # 取消可能的延遲任務
            if getattr(self, '_playlist_delay_job', None):
                self.after_cancel(self._playlist_delay_job)
                self._playlist_delay_job = None
                
            # 重置群組播放狀態，並恢復開始錄製按鈕
            if getattr(self, '_is_playlist_playing', False):
                self._is_playlist_playing = False
                try:
                    self.btn_start.config(state="normal")
                except Exception:
                    pass
            stopped = True
            self.log(f"[{format_time(time.time())}] 停止執行。")
            
            # 停止 core_recorder 播放
            try:
                self.core_recorder.stop_play()
                # ── Beta: 停止時移除視覺錨點 Hook ──
                self._vde_detach_hook()
            except Exception as e:
                self.log(f"[警告] 停止執行時發生錯誤: {e}")
            
            # 釋放所有可能卡住的修飾鍵
            try:
                if not getattr(self.core_recorder, "_background_only_playback", False):
                    self._release_all_modifiers()
            except Exception as e:
                self.log(f"[警告] 釋放修飾鍵時發生錯誤: {e}")
        
        if not stopped:
            self.log(f"[{format_time(time.time())}] 無進行中動作可停止。")

        self.paused = False
        self._sync_action_button_states()
        self._update_pause_button_label()
        
        #  立即重新整理顯示
        self.update_time_label(0)
        self.update_countdown_label(0)
        self.update_total_time_label(0)
        
        # 強制更新時間顯示
        try:
            self._update_play_time()
            self._update_record_time()
        except Exception:
            pass
    


    # ================================================================
    # 【 Beta 】視覺偵測分頁 UI
    # ================================================================
    def _build_visual_detection_page(self):
        """動態建立（或重用）視覺偵測設定分頁。"""
        if hasattr(self, 'visual_detection_frame') and self.visual_detection_frame.winfo_exists():
            # 每次切換頁面都刷新狀態燈
            self._vde_refresh_status()
            return

        self.visual_detection_frame = tb.Frame(self.page_content_frame)
        f = self.visual_detection_frame

        # ════════════════════════════════════
        # 區塊一：標題 + 元件狀態燈
        # ════════════════════════════════════
        tb.Label(f, text="自動視覺偵測功能",
                 font=font_tuple(13, "bold"), foreground="#15D3BD").pack(anchor="w", pady=(6, 2))
        tb.Label(f, text="讓程式「看得懂畫面」，自動找到正確的按鈕點擊，即使畫面位置偏移也不怕",
                 font=font_tuple(9), foreground="#aaaaaa").pack(anchor="w", pady=(0, 6))

        # 狀態燈 Frame
        status_lf = tb.Labelframe(f, text=" 元件狀態（綠色=正常，紅色=未安裝）")
        status_lf.pack(fill="x", padx=4, pady=(0, 4))
        status_grid = tb.Frame(status_lf)
        status_grid.pack(fill="x", padx=8, pady=6)

        def _status_row(parent, row, label, ok, ok_msg, fail_msg, tip):
            dot_color = "#00e676" if ok else "#ff5252"
            dot = tb.Label(parent, text="●", foreground=dot_color, font=font_tuple(14))
            dot.grid(row=row, column=0, padx=(0, 6), sticky="w")
            tb.Label(parent, text=label, font=font_tuple(9, "bold")).grid(row=row, column=1, sticky="w")
            msg = ok_msg if ok else fail_msg
            msg_lbl = tb.Label(parent, text=msg,
                               foreground="#00e676" if ok else "#ff5252", font=font_tuple(9))
            msg_lbl.grid(row=row, column=2, sticky="w", padx=8)
            tb.Label(parent, text=tip, foreground="#666666", font=font_tuple(8)).grid(row=row, column=3, sticky="w")
            return dot, msg_lbl

        self._vde_cv2_dot, self._vde_cv2_lbl = _status_row(
            status_grid, 0,
            "影像辨識核心 (OpenCV)",
            CV2_AVAILABLE,
            "已就緒 ✔",
            "未安裝 ✘  →  執行: pip install opencv-python",
            "負責比對畫面上的按鈕圖案"
        )
        import cv2 as _cv2_check
        cv2_ver = getattr(_cv2_check, '__version__', '?') if CV2_AVAILABLE else '-'
        tb.Label(status_grid, text=f"版本: {cv2_ver}", foreground="#555555",
                 font=font_tuple(8)).grid(row=0, column=4, padx=(4,0), sticky="w")

        self._vde_mss_dot, self._vde_mss_lbl = _status_row(
            status_grid, 1,
            "高速截圖模組 (MSS)",
            MSS_AVAILABLE,
            "已就緒 ✔",
            "未安裝，改用備援截圖  →  pip install mss",
            "負責快速擷取螢幕畫面"
        )
        self._vde_yolo_dot, self._vde_yolo_lbl = _status_row(
            status_grid, 2,
            "AI 物件偵測 (YOLO)",
            YOLO_AVAILABLE,
            "已就緒 ✔（進階功能）",
            "未安裝（選用）  →  pip install ultralytics",
            "可識別更複雜的畫面元素，非必要"
        )

        # VDE 引擎本身
        vde_ok = self.vde is not None
        self._vde_engine_dot, self._vde_engine_lbl = _status_row(
            status_grid, 3,
            "偵測引擎",
            vde_ok,
            "運作中 ✔",
            "初始化失敗 ✘",
            "程式啟動時自動初始化"
        )

        # ════════════════════════════════════
        # 區塊二：主開關 + 一鍵測試
        # ════════════════════════════════════
        ctrl_lf = tb.Labelframe(f, text=" 主要控制 ")
        ctrl_lf.pack(fill="x", padx=4, pady=4)
        ctrl_inner = tb.Frame(ctrl_lf); ctrl_inner.pack(fill="x", padx=8, pady=6)

        tb.Checkbutton(ctrl_inner,
                       text="啟用智慧點擊修正  （執行腳本時，自動把點擊位置對準畫面上最近的目標按鈕）",
                       variable=self.visual_anchor_enabled,
                       style="My.TCheckbutton").pack(anchor="w")

        btn_test_row = tb.Frame(ctrl_inner); btn_test_row.pack(fill="x", pady=(6, 0))
        tb.Button(btn_test_row, text="一鍵測試（截圖 + 顯示畫面資訊）",
                  bootstyle="success-outline",
                  command=self._vde_run_test).pack(side="left", padx=(0, 8))
        tb.Button(btn_test_row, text="掃描目前畫面狀態",
                  bootstyle="info-outline",
                  command=self._scan_ui_state_now).pack(side="left", padx=2)

        # ════════════════════════════════════
        # 區塊三：精細度參數（改為 Scale 滑桿）
        # ════════════════════════════════════
        param_lf = tb.Labelframe(f, text=" 精細度設定（不確定的話保持預設即可）")
        param_lf.pack(fill="x", padx=4, pady=4)
        param_inner = tb.Frame(param_lf); param_inner.pack(fill="x", padx=8, pady=6)

        def _param_row(parent, row, label, var, from_, to, tip_text):
            tb.Label(parent, text=label, font=font_tuple(9), width=20, anchor="w").grid(
                row=row, column=0, sticky="w")
            sc = tb.Scale(parent, variable=var, from_=from_, to=to, orient="horizontal",
                          length=160, bootstyle="info")
            sc.grid(row=row, column=1, padx=6)
            val_lbl = tb.Label(parent, font=font_tuple(9, monospace=True), width=5, anchor="w")
            val_lbl.grid(row=row, column=2)
            tb.Label(parent, text=tip_text, foreground="#666666",
                     font=font_tuple(8)).grid(row=row, column=3, padx=8, sticky="w")
            def _update_val(*_):
                try:
                    val_lbl.config(text=f"{var.get():.0f}" if isinstance(var.get(), float) and var.get() == int(var.get()) else f"{var.get():.2f}")
                except Exception:
                    pass
            var.trace_add("write", _update_val)
            _update_val()

        _param_row(param_inner, 0,
                   "搜尋範圍 (像素)",
                   self.visual_roi_radius, 50, 400,
                   "在目標附近多大的範圍內搜尋？預設150像素")
        _param_row(param_inner, 1,
                   "相似度門檻",
                   self.visual_threshold, 0.5, 1.0,
                   "多像才算找到？越高越嚴格，預設0.8")
        _param_row(param_inner, 2,
                   "記憶截取範圍",
                   self.visual_capture_radius, 20, 150,
                   "錄製時截取按鈕周圍多大？預設50像素")

        # ════════════════════════════════════
        # 區塊四：已記憶的按鈕圖案
        # ════════════════════════════════════
        tmpl_lf = tb.Labelframe(f, text=" 📂 已記憶的按鈕圖案（用於智慧點擊修正）")
        tmpl_lf.pack(fill="both", expand=True, padx=4, pady=4)

        tmpl_hint = tb.Label(tmpl_lf,
                             text="這裡會顯示程式「認識」的按鈕圖片。"
                                  "目前尚無圖案，未來錄製時勾選「視覺錨點」會自動產生。",
                             font=font_tuple(8), foreground="#888888")
        tmpl_hint.pack(anchor="w", padx=6, pady=(4, 0))

        self.vde_template_listbox = tk.Listbox(
            tmpl_lf, font=font_tuple(9), bg="#1a1a1a", fg="#e0e0e0",
            selectbackground="#15D3BD", selectforeground="#000000", height=5)
        self.vde_template_listbox.pack(fill="both", expand=True, padx=4, pady=4)
        self._refresh_vde_template_list()

        btn_row = tb.Frame(tmpl_lf); btn_row.pack(fill="x", padx=4, pady=(0, 4))
        tb.Button(btn_row, text="🔄 重新整理列表",
                  bootstyle="info-outline",
                  command=self._refresh_vde_template_list).pack(side="left", padx=2)
        tb.Button(btn_row, text="🗑 刪除選取的圖案",
                  bootstyle="danger-outline",
                  command=self._delete_selected_template).pack(side="left", padx=2)
        tb.Button(btn_row, text="📁 開啟圖案儲存資料夾",
                  bootstyle="secondary-outline",
                  command=self._open_template_dir).pack(side="left", padx=2)

        # ════════════════════════════════════
        # 區塊五：即時 Log（獨立於主日誌）
        # ════════════════════════════════════
        log_lf = tb.Labelframe(f, text=" 📋 視覺偵測運作紀錄（即時）")
        log_lf.pack(fill="x", padx=4, pady=4)
        self.vde_log_text = tk.Text(log_lf, height=5, state="disabled",
                                    bg="#0d1117", fg="#c9d1d9",
                                    font=font_tuple(8, monospace=True),
                                    relief="flat", wrap="word")
        self.vde_log_text.pack(fill="both", padx=4, pady=4)

        # 狀態列
        self.vde_status_bar = tb.Label(f,
            text="就緒。請點擊「一鍵測試」確認偵測功能是否正常運作。",
            font=font_tuple(8), foreground="#666666", anchor="w")
        self.vde_status_bar.pack(fill="x", padx=4, pady=(0, 4))

        # 初始化後立刻顯示狀態
        self.after(100, self._vde_refresh_status)

    def _refresh_vde_template_list(self):
        """重新整理模板列表。"""
        if not hasattr(self, 'vde_template_listbox'):
            return
        self.vde_template_listbox.delete(0, "end")
        tmpl_dir = os.path.join(get_app_dir(), "templates")
        if os.path.isdir(tmpl_dir):
            for fn in sorted(os.listdir(tmpl_dir)):
                if fn.endswith(".png"):
                    self.vde_template_listbox.insert("end", fn)

    def _delete_selected_template(self):
        sel = self.vde_template_listbox.curselection()
        if not sel:
            return
        fname = self.vde_template_listbox.get(sel[0])
        tmpl_dir = os.path.join(get_app_dir(), "templates")
        path = os.path.join(tmpl_dir, fname)
        try:
            os.remove(path)
            self.log(f"[Beta] 已刪除模板: {fname}")
            self._vde_log(f"已刪除圖案: {fname}")
            self._refresh_vde_template_list()
        except Exception as e:
            self.log(f"[Beta] 刪除模板失敗: {e}")

    def _open_template_dir(self):
        tmpl_dir = os.path.join(get_app_dir(), "templates")
        os.makedirs(tmpl_dir, exist_ok=True)
        import subprocess
        subprocess.Popen(f'explorer "{tmpl_dir}"')

    def _vde_log(self, msg):
        """寫入 VDE 專屬 Log 區（若分頁已開啟）。"""
        if not hasattr(self, 'vde_log_text'):
            return
        try:
            ts = datetime.datetime.now().strftime("%H:%M:%S")
            self.vde_log_text.config(state="normal")
            self.vde_log_text.insert("end", f"[{ts}] {msg}\n")
            self.vde_log_text.see("end")
            self.vde_log_text.config(state="disabled")
        except Exception:
            pass

    def _vde_set_status(self, msg):
        """更新底部狀態列文字。"""
        if hasattr(self, 'vde_status_bar'):
            try:
                self.vde_status_bar.config(text=msg)
            except Exception:
                pass

    def _vde_refresh_status(self):
        """刷新狀態燈顏色（每次切換到此分頁時呼叫）。"""
        def _set(dot, lbl, ok, ok_msg, fail_msg):
            try:
                dot.config(foreground="#00e676" if ok else "#ff5252")
                lbl.config(text=ok_msg if ok else fail_msg,
                           foreground="#00e676" if ok else "#ff5252")
            except Exception:
                pass

        _set(getattr(self, '_vde_cv2_dot', None),
             getattr(self, '_vde_cv2_lbl', None),
             CV2_AVAILABLE, "已就緒 ✔", "未安裝 ✘")
        _set(getattr(self, '_vde_mss_dot', None),
             getattr(self, '_vde_mss_lbl', None),
             MSS_AVAILABLE, "已就緒 ✔", "未安裝，使用備援截圖")
        _set(getattr(self, '_vde_yolo_dot', None),
             getattr(self, '_vde_yolo_lbl', None),
             YOLO_AVAILABLE, "已就緒 ✔（進階功能）", "未安裝（選用）")
        vde_ok = self.vde is not None
        _set(getattr(self, '_vde_engine_dot', None),
             getattr(self, '_vde_engine_lbl', None),
             vde_ok, "運作中 ✔", "初始化失敗 ✘")
        self._vde_log("頁面已重新整理，狀態燈已更新。")
        self._vde_set_status("狀態燈已更新。點擊「一鍵測試」可驗證截圖功能是否正常。")

    def _vde_run_test(self):
        """一鍵測試：截圖並顯示畫面資訊到 VDE Log 區。"""
        self._vde_log("═══ 開始測試 ═══")
        self._vde_set_status("測試中，請稍候...")

        if not CV2_AVAILABLE:
            msg = "❌ 影像辨識核心 (OpenCV) 未安裝，無法測試。請先執行：pip install opencv-python"
            self._vde_log(msg)
            self._vde_set_status(msg)
            return
        if not self.vde:
            msg = "❌ 偵測引擎未初始化，請重新啟動程式。"
            self._vde_log(msg)
            self._vde_set_status(msg)
            return

        # 截圖測試
        self._vde_log("正在截取螢幕畫面...")
        try:
            screen = self.vde.capture_screen()
            if screen is None:
                raise RuntimeError("截圖回傳 None")
            h, w = screen.shape[:2]
            method = "MSS 高速截圖" if MSS_AVAILABLE else "PIL 備援截圖"
            self._vde_log(f"✅ 截圖成功！畫面大小: {w} × {h} 像素（使用 {method}）")
            self._vde_set_status(f"✅ 測試通過！畫面 {w}×{h}，偵測引擎正常運作。")
        except Exception as e:
            self._vde_log(f"❌ 截圖失敗: {e}")
            self._vde_set_status(f"❌ 截圖失敗: {e}")
            return

        # 模板狀態
        tmpl_dir = os.path.join(get_app_dir(), "templates")
        tmpl_count = 0
        if os.path.isdir(tmpl_dir):
            tmpl_count = len([x for x in os.listdir(tmpl_dir) if x.endswith(".png")])
        self._vde_log(f"📂 已記憶的按鈕圖案數量: {tmpl_count} 個")
        if tmpl_count == 0:
            self._vde_log("   （尚無圖案，智慧點擊修正功能暫時無法使用）")
        else:
            self._vde_log("   （智慧點擊修正功能可正常使用）")

        # YOLO
        yolo_status = "已安裝（進階）" if YOLO_AVAILABLE else "未安裝（選用，不影響基本功能）"
        self._vde_log(f"🤖 AI 物件偵測 (YOLO): {yolo_status}")
        self._vde_log("═══ 測試完成 ═══")
        self._refresh_vde_template_list()

    def _scan_ui_state_now(self):
        """立即截圖並偵測目前 UI 狀態。"""
        self._vde_log("正在掃描目前畫面狀態...")
        if not self.vde or not CV2_AVAILABLE:
            msg = "偵測引擎未就緒，請確認 OpenCV 已安裝。"
            self.log(f"[Beta] {msg}")
            self._vde_log(f"❌ {msg}")
            return
        screen = self.vde.capture_screen()
        if screen is None:
            msg = "截圖失敗"
            self.log(f"[Beta] {msg}")
            self._vde_log(f"❌ {msg}")
            return
        state = self.ui_state_machine.detect_current_state(screen) if self.ui_state_machine else "unknown"
        if state == "unknown":
            msg = "目前畫面狀態：未知（尚未設定任何狀態識別圖案）"
        else:
            msg = f"目前畫面狀態：{state}"
        self.log(f"[Beta] {msg}")
        self._vde_log(f"🔍 {msg}")
        self._vde_set_status(msg)
        if hasattr(self, 'sm_state_label'):
            try:
                self.sm_state_label.config(text=f"目前狀態: {state}")
            except Exception:
                pass


    # ================================================================
    # 【 Beta 】視覺錨點座標解析
    # ================================================================
    def _resolve_visual_anchor(self, event):
        """
        在執行單一事件前，使用 VDE 修正點擊座標。
        輸入: event dict（含 x, y）
        回傳: (resolved_x, resolved_y)
        """
        if not self.visual_anchor_enabled.get() or not self.vde or not CV2_AVAILABLE:
            return event.get('x', 0), event.get('y', 0)

        anchor_x = event.get('x', 0)
        anchor_y = event.get('y', 0)
        tmpl_key  = event.get('vde_template_key', '')

        # 嘗試從模板庫取模板
        tmpl_img = self.vde._templates.get(tmpl_key) if tmpl_key else None
        if tmpl_img is None and tmpl_key:
            tmpl_path = os.path.join(
                get_app_dir(), "templates", f"{tmpl_key}.png")
            if os.path.exists(tmpl_path):
                self.vde.load_template(tmpl_key, tmpl_path)
                tmpl_img = self.vde._templates.get(tmpl_key)

        if tmpl_img is None:
            return anchor_x, anchor_y  # 無模板，回退原座標

        screen = self.vde.capture_screen()
        if screen is None:
            return anchor_x, anchor_y

        best_x, best_y, conf, method = self.vde.find_best_match_with_anchor(
            screen, tmpl_img,
            anchor_x, anchor_y,
            threshold=self.visual_threshold.get(),
            roi_radius=self.visual_roi_radius.get()
        )
        self.log(f"[VDE] ({anchor_x},{anchor_y}) -> ({best_x},{best_y}) [{method}] conf={conf:.2f}")
        return best_x, best_y

    # ================================================================
    # 【 Beta 】錄製後模板截圖 & 播放 Hook 管理
    # ================================================================
    def _vde_stamp_templates(self, events):
        """
        錄製停止後，為所有 mouse-down 事件批次截取視覺模板。
        在背景執行緒執行，不阻塞 UI。
        每個 event 會取得 vde_template_key，並把 PNG 存到 templates/ 資料夾。
        """
        if not CV2_AVAILABLE or not self.vde:
            return
        if not self.visual_anchor_enabled.get():
            return

        def _do_stamp():
            tmpl_dir = os.path.join(get_app_dir(), "templates")
            os.makedirs(tmpl_dir, exist_ok=True)
            stamped = 0
            cap_radius = int(self.visual_capture_radius.get())

            for ev in events:
                if ev.get('type') != 'mouse' or ev.get('event') != 'down':
                    continue
                x = ev.get('x')
                y = ev.get('y')
                if x is None or y is None:
                    continue

                # 用時間戳 + 座標產生唯一 key，避免重複
                import hashlib
                raw = f"{ev.get('time', 0):.6f}_{x}_{y}"
                key = "vde_" + hashlib.md5(raw.encode()).hexdigest()[:10]

                # 截圖存檔
                try:
                    saved_path = self.vde.save_template_from_click(
                        x, y, key, radius=cap_radius)
                    if saved_path:
                        ev['vde_template_key'] = key
                        stamped += 1
                except Exception as _e:
                    self.log(f"[VDE] 截圖失敗 ({x},{y}): {_e}")

            msg = f"[VDE] 模板截圖完成：{stamped} 個點擊已記憶"
            self.log(msg)
            self._vde_log(msg)
            # 重新整理頁面列表（若分頁已開啟）
            self.after(0, self._refresh_vde_template_list)

        threading.Thread(target=_do_stamp, daemon=True).start()

    def _vde_attach_hook(self):
        """
        將 _resolve_visual_anchor 注入到 core_recorder.visual_anchor_hook，
        使播放時每個 mouse-down 事件都自動呼叫視覺錨點修正。
        """
        if not hasattr(self, 'core_recorder'):
            return
        if self.visual_anchor_enabled.get() and self.vde and CV2_AVAILABLE:
            self.core_recorder.visual_anchor_hook = self._resolve_visual_anchor
            self.log("[VDE] 智慧點擊修正已啟用（播放時自動修正座標）")
        else:
            self.core_recorder.visual_anchor_hook = None

    def _vde_detach_hook(self):
        """播放結束後清除 hook（避免殘留）。"""
        if hasattr(self, 'core_recorder'):
            self.core_recorder.visual_anchor_hook = None


    # ================================================================
    # 【 Beta 】播放前錯誤元素掃描
    # ================================================================
    def _pre_play_error_check(self):
        """播放腳本前先掃描並處理廣告/彈窗。"""
        if not self.vde or not self.ui_state_machine or not CV2_AVAILABLE:
            return
        screen = self.vde.capture_screen()
        if screen is None:
            return
        handled = self.ui_state_machine.check_and_handle_errors(screen)
        if handled:
            self.log("[Beta] 偵測到異常元素並已自動關閉，繼續執行腳本。")
            time.sleep(0.5)

    def force_quit(self):
        try:
            self.save_window_position("main_geometry", self)
        except:
            pass
        """
        強制停止所有動作並關閉程式（v2.6.5+ 精確清理版）
        
         重構改進：
        - 只移除本程式註冊的快捷鍵
        - 不使用 keyboard.unhook_all()
        - 保護其他程式的全域熱鍵
        
        【執行順序】
        1. 立即停止所有錄製和執行
        2. 釋放所有按鍵和 hooks
        3. 清理本程式註冊的快捷鍵（不影響其他程式）
        4. 強制終止程式
        """
        try:
            self.log("[系統]  強制停止：立即終止所有動作...")
        except:
            pass

        #  步驟1：立即停止所有動作
        try:
            self.recording = False
            self.playing = False
            self.paused = False
            
            # 停止 core_recorder
            if hasattr(self, 'core_recorder'):
                try:
                    self.core_recorder.stop_record()
                    self.core_recorder.playing = False
                    self.core_recorder.stop_play()
                except:
                    pass
        except Exception as e:
            try:
                self.log(f"[警告] 停止動作錯誤: {e}")
            except:
                pass

        try:
            if self.schedule_manager:
                self.schedule_manager.stop()
        except Exception as e:
            try:
                self.log(f"[警告] 停止排程管理器失敗: {e}")
            except:
                pass

        #  步驟2：釋放所有按鍵（避免卡鍵）
        try:
            self._release_all_modifiers()
        except:
            pass

        #  步驟3：精確清理本程式的快捷鍵（不影響其他程式）
        try:
            
            # 移除系統快捷鍵
            for handler in self._hotkey_handlers.values():
                try:
                    keyboard.remove_hotkey(handler)
                except:
                    pass
            self._hotkey_handlers.clear()
            
            # 移除腳本快捷鍵
            for handler in self._script_hotkey_handlers.values():
                try:
                    keyboard.remove_hotkey(handler)
                except:
                    pass
            self._script_hotkey_handlers.clear()
            
            #  禁止：keyboard.unhook_all() 
            # 原因：會移除所有程式的熱鍵，包括使用者的其他工具
            
        except Exception:
            pass

        # 嘗試關閉視窗與退出
        try:
            self.log("[系統] 即將結束程式")
        except:
            pass
        try:
            # 直接使用 os._exit 以確保立即終止
            try:
                self.quit()
            except:
                try:
                    self.destroy()
                except:
                    pass
            try:
                os._exit(0)
            except SystemExit:
                sys.exit(0)
        except Exception:
            try:
                sys.exit(0)
            except:
                pass
    
    def _release_all_modifiers(self):
        """釋放所有修飾鍵以防止卡住（v2.6.5 修復版 - 不移除快捷鍵）"""
        try:
            # 釋放常見的修飾鍵與常用按鍵，盡量避免卡鍵
            keys_to_release = ['ctrl', 'shift', 'alt', 'win']
            # 加入功能鍵與字母數字
            keys_to_release += [f'f{i}' for i in range(1, 13)]
            keys_to_release += [chr(c) for c in range(ord('a'), ord('z')+1)]
            keys_to_release += [str(d) for d in range(0, 10)]

            for k in keys_to_release:
                try:
                    keyboard.release(k)
                except:
                    pass

            #  v2.7.6 強制透過 Windows API 釋放核心修飾鍵 (防止 keyboard 模組失效)
            try:
                vk_map = {
                    'ctrl': [win32con.VK_CONTROL, win32con.VK_LCONTROL, win32con.VK_RCONTROL],
                    'shift': [win32con.VK_SHIFT, win32con.VK_LSHIFT, win32con.VK_RSHIFT],
                    'alt': [win32con.VK_MENU, win32con.VK_LMENU, win32con.VK_RMENU],
                    'win': [win32con.VK_LWIN, win32con.VK_RWIN]
                }
                for name, vks in vk_map.items():
                    for vk in vks:
                        # 0x0002 是 KEYEVENTF_KEYUP
                        win32api.keybd_event(vk, 0, 0x0002, 0)
            except Exception as e:
                self.log(f"️ WinAPI 釋放按鍵失敗: {e}")

            # 不再呼叫 unhook_all/unhook_all_hotkeys
            # 這些會移除系統快捷鍵 (F9/F10 等)，導致 3-5 次後失效
            # 只需釋放按鍵本身即可，快捷鍵保持註冊狀態

            self.log("[系統] 已釋放常見按鍵")
        except Exception as e:
            self.log(f"[警告] 釋放修飾鍵時發生錯誤: {e}")

    def _wait_record_thread_finish(self):
        """等待錄製執行緒由 core_recorder 結束，結束後同步 events 並 auto_save"""
        # 優先檢查 core_recorder 的 thread
        t = getattr(self.core_recorder, "_record_thread", None)
        if t and getattr(t, "is_alive", lambda: False)():
            # 還沒結束，繼續等待
            self.after(100, self._wait_record_thread_finish)
            return

        # 如果 core_recorder 已完成，從 core_recorder 取回 events 並存檔
        try:
            raw_events = list(getattr(self.core_recorder, "events", []) or [])
            self.events = raw_events
            
            # 若使用者選定了目標視窗，處理視窗相對座標
            if getattr(self, "target_hwnd", None):
                try:
                    rect = win32gui.GetWindowRect(self.target_hwnd)
                    l, t, r, b = rect
                    window_x, window_y = l, t
                    
                    # 轉換為視窗內相對座標並過濾視窗外的事件
                    converted_events = []
                    for e in self.events:
                        if not isinstance(e, dict):
                            continue
                        
                        # 檢查是否有座標
                        x = y = None
                        if 'x' in e and 'y' in e:
                            x, y = e.get('x'), e.get('y')
                        elif 'pos' in e and isinstance(e.get('pos'), (list, tuple)) and len(e.get('pos')) >= 2:
                            x, y = e.get('pos')[0], e.get('pos')[1]
                        
                        # 若找不到座標則視為非滑鼠事件，直接保留
                        if x is None or y is None:
                            converted_events.append(e)
                            continue
                        
                        # 檢查是否在視窗內
                        if (l <= int(x) <= r) and (t <= int(y) <= b):
                            # 轉換為視窗內相對座標
                            event_copy = e.copy()
                            event_copy['x'] = int(x) - window_x
                            event_copy['y'] = int(y) - window_y
                            # 標記這是視窗內相對座標
                            event_copy['relative_to_window'] = True
                            converted_events.append(event_copy)
                    
                    self.log(f"[{format_time(time.time())}] 錄製完成，原始事件數：{len(self.events)}，轉換為視窗相對座標：{len(converted_events)}")
                    source_mouse_events = [
                        event for event in raw_events
                        if isinstance(event, dict) and ('x' in event and 'y' in event or 'pos' in event)
                    ]
                    converted_mouse_events = [
                        event for event in converted_events
                        if isinstance(event, dict) and event.get('relative_to_window', False)
                    ]
                    if source_mouse_events and not converted_mouse_events:
                        self.events = raw_events
                        self.log("[警告] 沒有滑鼠事件位於目標視窗內，已保留全部原始事件座標，避免錄製資料遺失。")
                    else:
                        self.events = converted_events
                except Exception as ex:
                    self.log(f"[{format_time(time.time())}] 轉換視窗相對座標時發生錯誤: {ex}")
            else:
                self.log(f"[{format_time(time.time())}] 錄製執行緒已完成，取得事件數：{len(self.events)}")
            
            self._vde_stamp_templates(self.events)
            # 再次確保不會在尚未寫入時呼叫 auto_save
            self.auto_save_script()
        except Exception as ex:
            self.log(f"[{format_time(time.time())}] 同步錄製事件發生錯誤: {ex}")

    def get_events_json(self):
        return json.dumps(self.events, ensure_ascii=False, indent=2)

    def set_events_json(self, json_str):
        try:
            data = json.loads(json_str)
            
            # 處理兩種格式：
            # 1. 完整格式: {"events": [...], "settings": {...}}
            # 2. 簡化格式: [...] (直接是事件列表)
            if isinstance(data, dict) and "events" in data:
                self.events = data["events"]
            elif isinstance(data, list):
                self.events = data
            else:
                raise ValueError("不支援的 JSON 格式")
            
            self.log(f"[{format_time(time.time())}] 已從 JSON 載入 {len(self.events)} 筆事件。")
        except Exception as e:
            self.log(f"[{format_time(time.time())}] JSON 載入失敗: {e}")

    
    def restore_window_position(self, win_name, window, default_geometry=None):
        if win_name in self.user_config:
            try:
                window.geometry(self.user_config[win_name])
                return True
            except:
                pass
        if default_geometry:
            window.geometry(default_geometry)
        return False

    def save_window_position(self, win_name, window):
        if window.state() == "normal":
            self.user_config[win_name] = window.geometry()
            try:
                self.save_config()
            except:
                pass
                
    def save_config(self):
        # theme_var 已被移除，使用當前 theme
        current_theme = self.style.theme_use()
        self.user_config["skin"] = current_theme
        # 確保儲存時加上副檔名
        script_name = self.script_var.get()
        if self._is_script_placeholder(script_name) or script_name in self._playlist_labels():
            script_name = self.user_config.get("last_script", "")
        elif script_name and not script_name.endswith('.json'):
            script_name = script_name + '.json'
        self.user_config["last_script"] = script_name
        self.user_config["repeat"] = self.repeat_var.get()
        self.user_config["speed"] = self.speed_var.get()
        self.user_config["script_dir"] = self.script_dir
        self.user_config["language"] = self.language_var.get()
        self.user_config["repeat_time"] = self.repeat_time_var.get()
        self.user_config["hotkey_map"] = self.hotkey_map
        self.user_config["auto_mini_mode"] = self.auto_mini_var.get()  # 儲存自動切換設定
        self.user_config["mouse_mode"] = self.mouse_mode_var.get()  # 儲存滑鼠模式設定
        
        # 儲存主視窗位置
        if self.state() == "normal":
            self.user_config["main_geometry"] = self.geometry()
            
        save_user_config(self.user_config)
        self.log("【整體設定已更新】")  # 新增：日誌顯示

    def _on_sound_toggle(self):
        self.sound_enabled = bool(self.sound_enabled_var.get())
        self.user_config["sound_enabled"] = self.sound_enabled
        save_user_config(self.user_config)

    def _play_status_sound(self, category, preview=False, sound_paths=None):
        patterns = {
            "run": ((880, 70), (1175, 95)),
            "complete": ((1047, 80), (1319, 120)),
            "pause": ((659, 110),),
            "error": ((440, 140), (330, 190)),
        }
        if category not in patterns:
            return
        if not preview:
            if not getattr(self, "sound_enabled", False):
                return
            enabled_categories = self.user_config.get("status_sound_enabled", {})
            if isinstance(enabled_categories, dict) and not enabled_categories.get(category, True):
                return

        now = time.monotonic()
        last_times = getattr(self, "_status_sound_last_at", {})
        if not preview and now - last_times.get(category, 0.0) < 0.6:
            return
        if not preview:
            last_times[category] = now
            self._status_sound_last_at = last_times

        if sound_paths is None:
            sound_paths = self.user_config.get("status_sound_paths", {})
        sound_path = sound_paths.get(category, "") if isinstance(sound_paths, dict) else ""

        def play():
            try:
                import winsound
                if sound_path and os.path.isfile(sound_path):
                    winsound.PlaySound(
                        sound_path,
                        winsound.SND_FILENAME | winsound.SND_ASYNC,
                    )
                    return
                for frequency, duration in patterns[category]:
                    winsound.Beep(frequency, duration)
            except Exception:
                pass

        threading.Thread(target=play, daemon=True).start()

    def open_sound_settings(self):
        dialog = tk.Toplevel(self)
        lang_map = LANG_MAP.get(self.language_var.get(), LANG_MAP["繁體中文"])
        dialog.title(lang_map["音效設定"])
        dialog.resizable(False, False)
        dialog.transient(self)
        dialog.grab_set()
        set_window_icon(dialog)

        border_color = self.parameter_border
        panel = tk.Frame(
            dialog,
            bg=MIMIC_COLORS["background"],
            highlightbackground=border_color,
            highlightthickness=1,
            bd=0,
        )
        panel.pack(fill="both", expand=True, padx=1, pady=1)
        content = tb.Frame(panel, padding=7)
        content.pack(fill="both", expand=True)

        categories = (
            ("run", "執行"),
            ("complete", "執行完畢"),
            ("pause", "暫停"),
            ("error", "錯誤"),
        )
        configured_paths = self.user_config.get("status_sound_paths", {})
        pending_paths = dict(configured_paths) if isinstance(configured_paths, dict) else {}
        configured_enabled = self.user_config.get("status_sound_enabled", {})
        pending_enabled = {
            category: bool(configured_enabled.get(category, True))
            for category, _ in categories
        } if isinstance(configured_enabled, dict) else {category: True for category, _ in categories}
        path_vars = {}
        enabled_vars = {}

        for row, (category, label_text) in enumerate(categories):
            tk.Label(
                content,
                text=lang_map[label_text],
                width=8,
                anchor="w",
                bg=MIMIC_COLORS["background"],
                fg=MIMIC_COLORS["foreground"],
                font=font_tuple(9),
            ).grid(row=row, column=0, sticky="w", padx=(0, 4), pady=2)
            enabled_var = tk.BooleanVar(value=pending_enabled[category])
            enabled_vars[category] = enabled_var
            tb.Checkbutton(content, text=lang_map["啟用"], variable=enabled_var).grid(
                row=row, column=1, sticky="w", padx=(0, 4), pady=2
            )
            path_var = tk.StringVar(value=pending_paths.get(category, ""))
            path_vars[category] = path_var
            path_entry = tb.Entry(content, textvariable=path_var, width=24, state="readonly")
            path_entry.grid(row=row, column=2, sticky="ew", padx=(0, 3), pady=2)

            def choose_file(selected_category=category, selected_var=path_var):
                selected = filedialog.askopenfilename(
                    parent=dialog,
                    title=f"選擇{dict(categories)[selected_category]}提示音",
                    filetypes=[(f"WAV {lang_map['音效']}", "*.wav")],
                )
                if selected:
                    pending_paths[selected_category] = selected
                    selected_var.set(selected)

            def preview_file(selected_category=category):
                self._play_status_sound(
                    selected_category,
                    preview=True,
                    sound_paths=pending_paths,
                )

            def reset_file(selected_category=category, selected_var=path_var):
                pending_paths.pop(selected_category, None)
                selected_var.set("")

            tb.Button(content, text=lang_map["選擇"], width=5, command=choose_file).grid(
                row=row, column=3, padx=(0, 2), pady=2
            )
            tb.Button(content, text=lang_map["預聽"], width=5, command=preview_file).grid(
                row=row, column=4, padx=(0, 2), pady=2
            )
            tb.Button(content, text=lang_map["預設"], width=5, command=reset_file).grid(
                row=row, column=5, pady=2
            )

        content.grid_columnconfigure(2, weight=1)
        button_row = tb.Frame(content)
        button_row.grid(row=len(categories), column=0, columnspan=6, sticky="e", pady=(6, 0))

        def save_sound_settings():
            for category, path_var in path_vars.items():
                sound_path = path_var.get().strip()
                if sound_path and not os.path.isfile(sound_path):
                    messagebox.showwarning(
                        lang_map["音效設定"],
                        f"{lang_map['無法開啟檔案']}:\n{sound_path}",
                        parent=dialog,
                    )
                    return
                if sound_path:
                    pending_paths[category] = sound_path
                else:
                    pending_paths.pop(category, None)
            self.user_config["status_sound_paths"] = pending_paths
            self.user_config["status_sound_enabled"] = {
                category: bool(enabled_var.get())
                for category, enabled_var in enabled_vars.items()
            }
            save_user_config(self.user_config)
            dialog.destroy()

        tb.Button(button_row, text=lang_map["儲存"], width=8, bootstyle="success", command=save_sound_settings).pack(side="right", padx=(3, 0))
        tb.Button(button_row, text=lang_map["取消"], width=8, bootstyle="secondary", command=dialog.destroy).pack(side="right")

        dialog.update_idletasks()
        dialog_width = max(720, content.winfo_reqwidth() + 2)
        dialog_height = content.winfo_reqheight() + 2
        x = (dialog.winfo_screenwidth() - dialog_width) // 2
        y = (dialog.winfo_screenheight() - dialog_height) // 2
        dialog.geometry(f"{dialog_width}x{dialog_height}+{x}+{y}")

    def open_stop_condition_settings(self):
        dialog = tk.Toplevel(self)
        lang_map = LANG_MAP.get(self.language_var.get(), LANG_MAP["繁體中文"])
        dialog.withdraw()
        dialog.title(lang_map["停止條件"])
        dialog.resizable(False, False)
        dialog.transient(self)
        set_window_icon(dialog)

        panel = tk.Frame(
            dialog,
            bg=MIMIC_COLORS["background"],
            highlightbackground=self.parameter_border,
            highlightthickness=1,
            bd=0,
        )
        panel.pack(fill="both", expand=True, padx=1, pady=1)
        content = tb.Frame(panel, padding=(9, 7))
        content.pack(fill="both", expand=True)
        tk.Label(
            content,
            text=f"{lang_map['停止條件']}:",
            bg=MIMIC_COLORS["background"],
            fg=MIMIC_COLORS["foreground"],
            font=font_tuple(9),
        ).grid(row=0, column=0, rowspan=2, sticky="nw", padx=(0, 8), pady=(3, 0))

        modes = (
            ("time", lang_map["依照執行時間"]),
            ("repeat", lang_map["依照重複次數"]),
        )
        selected_mode = self.stop_condition_var.get()
        if selected_mode not in ("time", "repeat"):
            selected_mode = "time"
        mode_vars = {
            mode: tk.BooleanVar(value=mode == selected_mode)
            for mode, _ in modes
        }

        def select_mode(mode):
            if not mode_vars[mode].get():
                mode_vars[mode].set(True)
            for other_mode, variable in mode_vars.items():
                if other_mode != mode:
                    variable.set(False)

        for row, (mode, label) in enumerate(modes):
            tb.Checkbutton(
                content,
                text=label,
                variable=mode_vars[mode],
                command=lambda selected=mode: select_mode(selected),
            ).grid(row=row, column=1, sticky="w", pady=2)

        def confirm():
            selected = next(
                mode for mode, variable in mode_vars.items()
                if variable.get()
            )
            try:
                self._save_stop_condition_to_current_script(selected)
            except Exception as exc:
                self.log(f"{lang_map['停止條件']}: {exc}")
                messagebox.showerror(
                    lang_map["錯誤"],
                    str(exc),
                    parent=dialog,
                )
                return
            self.stop_condition_var.set(selected)
            if selected == "time":
                self.update_total_time_label(
                    self._parse_time_to_seconds(self.repeat_time_var.get())
                )
            else:
                self._update_selected_total_time()
            dialog.destroy()

        tb.Button(
            content,
            text=lang_map["確定"],
            width=6,
            bootstyle="primary",
            command=confirm,
        ).grid(row=0, column=2, rowspan=2, sticky="ns", padx=(12, 0))

        def keep_dialog_inside_parent(event=None):
            if event is not None and event.widget is not self:
                return
            if not dialog.winfo_exists():
                return
            self.update_idletasks()
            dialog.update_idletasks()
            parent_width = max(1, self.winfo_width() - 2)
            parent_height = max(1, self.winfo_height() - 2)
            dialog_width = min(content.winfo_reqwidth() + 2, parent_width)
            dialog_height = min(content.winfo_reqheight() + 2, parent_height)
            x = self.winfo_rootx() + max(0, (parent_width - dialog_width) // 2)
            y = self.winfo_rooty() + max(0, (parent_height - dialog_height) // 2)
            dialog.geometry(f"{dialog_width}x{dialog_height}+{x}+{y}")

        configure_binding = self.bind("<Configure>", keep_dialog_inside_parent, add="+")
        dialog.bind(
            "<Destroy>",
            lambda event: self.unbind("<Configure>", configure_binding)
            if event.widget is dialog and configure_binding else None,
            add="+",
        )
        keep_dialog_inside_parent()
        dialog.deiconify()
        dialog.wait_visibility()
        keep_dialog_inside_parent()
        dialog.lift(self)
        dialog.grab_set()
        dialog.focus_force()

    def auto_save_script(self):
        try:
            # 使用 script_io 的 auto_save_script
            settings = {
                "speed": self.speed_var.get(),
                "repeat": self.repeat_var.get(),
                "repeat_time": self.repeat_time_var.get(),
                "repeat_interval": self.repeat_interval_var.get(),
                "stop_condition": self.stop_condition_var.get(),
                "random_interval": self.random_interval_var.get()
            }
            # 儲存完整的視窗資訊（包含 DPI、解析度等）
            if hasattr(self, 'recorded_window_info') and self.recorded_window_info:
                settings["window_info"] = self.recorded_window_info
                self.log(f"[儲存] 視窗資訊已包含在腳本中")
            
            filename = sio_auto_save_script(self.script_dir, self.events, settings)
            # 去除 .json 副檔名以顯示在 UI
            display_name = os.path.splitext(filename)[0] if filename.endswith('.json') else filename
            self.log(f"[{format_time(time.time())}] 自動存檔：{filename}，事件數：{len(self.events)}")
            self.refresh_script_list()
            self.refresh_script_listbox()  # 同時更新腳本列表
            self.script_var.set(display_name)  # 使用去除副檔名的名稱
            with open(LAST_SCRIPT_FILE, "w", encoding="utf-8") as f:
                f.write(filename)  # 仍然儲存完整檔名以供讀取
        except Exception as ex:
            self.log(f"[{format_time(time.time())}] 存檔失敗: {ex}")

    # --- 儲存腳本設定 ---
    def save_script_settings(self):
        """將目前 speed/repeat/repeat_time/repeat_interval/random_interval 寫入當前腳本檔案
        
        增強穩定性:
        - 完整的錯誤處理
        - 資料驗證
        - 清晰的使用者反饋
        """
        script = self.script_var.get()
        
        # 驗證是否選擇腳本
        if not script or not script.strip():
            self.log("儲存失敗: 請先選擇一個腳本")
            messagebox.showwarning("警告", "請先在腳本選單中選擇一個腳本")
            return
        
        # 確保腳本名稱包含 .json 副檔名
        if not script.endswith('.json'):
            script_file = script + '.json'
        else:
            script_file = script
        
        # 建立完整路徑
        path = os.path.join(self.script_dir, script_file)
        
        # 檢查檔案是否存在
        if not os.path.exists(path):
            self.log(f"儲存失敗: 找不到腳本檔案 '{script_file}'")
            messagebox.showerror("錯誤", f"找不到腳本檔案:\n{script_file}\n\n請確認腳本是否存在")
            return
        
        try:
            # 收集設定（加入驗證）
            settings = {}
            
            # 驗證速度
            try:
                speed_val = self.speed_var.get().strip()
                speed_int = int(speed_val)
                if speed_int < 1 or speed_int > 1000:
                    raise ValueError(f"速度值 {speed_int} 超出範圍 (1-1000)")
                settings["speed"] = speed_val
            except Exception as e:
                self.log(f"警告: 速度值無效,使用預設值 100: {e}")
                settings["speed"] = "100"
            
            # 驗證重複次數
            try:
                repeat_val = self.repeat_var.get().strip()
                repeat_int = int(repeat_val)
                if repeat_int < 0:
                    raise ValueError(f"重複次數 {repeat_int} 不可為負數")
                settings["repeat"] = repeat_val
            except Exception as e:
                self.log(f"警告: 重複次數無效,使用預設值 1: {e}")
                settings["repeat"] = "1"
            
            # 驗證時間格式
            for time_var_name, var, default in [
                ("重複時間", self.repeat_time_var, "00:00:00"),
                ("重複間隔", self.repeat_interval_var, "00:00:00")
            ]:
                try:
                    time_val = var.get().strip()
                    # 驗證時間格式
                    if time_val and not self._validate_time_format(time_val):
                        raise ValueError(f"時間格式不正確: {time_val}")
                    settings[time_var_name.replace("重複", "repeat_").replace("時間", "time").replace("間隔", "interval")] = time_val if time_val else default
                except Exception as e:
                    self.log(f"警告: {time_var_name}格式無效,使用預設值 {default}: {e}")
                    settings[time_var_name.replace("重複", "repeat_").replace("時間", "time").replace("間隔", "interval")] = default
            
            settings["stop_condition"] = self.stop_condition_var.get()

            # 隨機間隔
            try:
                settings["random_interval"] = bool(self.random_interval_var.get())
            except:
                settings["random_interval"] = False
            
            # 目標視窗
            settings["target_window"] = self.target_title or ""
            
            # 使用 script_io 儲存
            sio_save_script_settings(path, settings)
            
            # 成功回饋
            self.log(f"設定已儲存到腳本: {script}")
            self.log(f"   速度: {settings['speed']}, 重複: {settings['repeat']}, " +
                    f"時間: {settings.get('repeat_time', '00:00:00')}, " +
                    f"間隔: {settings.get('repeat_interval', '00:00:00')}")
            self.log("提示: 使用快捷鍵執行時將套用這些參數")
            
        except Exception as ex:
            # 詳細錯誤報告
            error_msg = str(ex)
            self.log(f"儲存腳本設定失敗: {error_msg}")
            
            detailed_error = traceback.format_exc()
            self.log(f"錯誤詳情:\n{detailed_error}")
            
            messagebox.showerror("儲存失敗", 
                               f"無法儲存腳本設定:\n\n{error_msg}\n\n請查看日誌獲取詳細資訊")
    
    def _validate_time_format(self, time_str):
        """驗證時間格式 HH:MM:SS"""
        pattern = r'^\d{1,2}:\d{2}:\d{2}$'
        return re.match(pattern, time_str) is not None

    # --- 讀取腳本設定 ---
    
    def reload_current_script(self):
        """由外部編輯器觸發：重新載入目前腳本並刷新畫面"""
        self.on_script_selected()
        # 如果目前在腳本動態模式，強制刷新
        if hasattr(self, 'track_mode_var') and self.track_mode_var.get():
            # 關閉並重新開啟以觸發更新
            self.track_mode_var.set(False)
            if hasattr(self, '_on_track_mode_toggle_cb'):
                self._on_track_mode_toggle_cb()
            self.after(100, self._toggle_track_mode_on)

    def _toggle_track_mode_on(self):
        self.track_mode_var.set(True)
        if hasattr(self, '_on_track_mode_toggle_cb'):
            self._on_track_mode_toggle_cb()
            
    def on_script_selected(self, event=None):
        """載入選中的腳本及其設定"""
        script = self.script_var.get()
        if self._is_script_placeholder(script) or not script.strip():
            return
            
        # 根據是否選取群組相關選項來切換開始錄製按鈕狀態
        if self._is_playlist_selected():
            try:
                self.btn_start.config(state="disabled")
            except Exception:
                pass
        else:
            try:
                self.btn_start.config(state="normal")
            except Exception:
                pass
                
        if script in self._playlist_labels():
            self._reset_target_window_state()
            self.show_page(0)
            self._update_playlist_total_time()
            if self.track_mode_var.get():
                self._on_track_mode_toggle_cb()
            return
        
        # 如果沒有副檔名，加上 .json
        if not script.endswith('.json'):
            script_file = script + '.json'
        else:
            script_file = script
        
        path = os.path.join(self.script_dir, script_file)
        
        #  檢查檔案是否存在
        if not os.path.exists(path):
            self.log(f" 載入失敗: 腳本檔案不存在 '{script_file}'")
            messagebox.showwarning("警告", f"找不到腳本檔案:\n{script_file}")
            return
        
        #  檢查檔案大小 (防止空檔案)
        try:
            file_size = os.path.getsize(path)
            if file_size == 0:
                self.log(f"載入失敗: 腳本檔案為空 '{script_file}'")
                messagebox.showerror("錯誤", f"腳本檔案已損壞或為空:\n{script_file}")
                return
            elif file_size > 50 * 1024 * 1024:  # 50MB
                self.log(f"警告: 腳本檔案過大 ({file_size / 1024 / 1024:.1f} MB)")
                if not messagebox.askyesno("確認", f"腳本檔案較大 ({file_size / 1024 / 1024:.1f} MB)\n確定要載入嗎?"):
                    return
        except Exception as e:
            self.log(f"警告: 檢查檔案時發生錯誤: {e}")
        
        try:
            # 載入腳本資料
            data = sio_load_script(path)
            
            if data.get("is_group", False):
                self._reset_target_window_state()
                self.log(f"[{format_time(time.time())}] 載入群組播放佇列：{script_file}")
                self.playlist_data = data.get("playlist", [])
                self._update_playlist_ui()
                self.events = []
                self.show_page(0)
                if self.track_mode_var.get():
                    self._on_track_mode_toggle_cb()
                return
                
            #  檢查資料完整性
            if not isinstance(data, dict):
                raise ValueError("腳本格式錯誤: 不是有效的 JSON 物件")
            
            events = data.get("events", [])
            settings = data.get("settings", {})

            self.speed_var.set(settings.get("speed", "100"))
            self.repeat_var.set(settings.get("repeat", "1"))
            self.repeat_time_var.set(settings.get("repeat_time", "00:00:00"))
            self.repeat_interval_var.set(settings.get("repeat_interval", "00:00:00"))
            self._load_stop_condition(settings)
            try:
                self.random_interval_var.set(settings.get("random_interval", False))
            except Exception:
                self.random_interval_var.set(False)
            
            #  特殊處理: 視覺化編輯器格式轉換
            if not events or len(events) == 0:
                if "script_actions" in settings and settings["script_actions"]:
                    self.log("偵測到視覺化編輯器腳本,開始轉換...")
                    try:
                        events = self._actions_to_events(settings["script_actions"])
                        if len(events) == 0:
                            raise ValueError("轉換後無有效事件")
                        self.log(f"轉換完成: {len(events)} 筆事件")
                    except Exception as convert_err:
                        self.log(f"轉換失敗: {convert_err}")
                        messagebox.showerror("轉換失敗", 
                                           f"無法轉換視覺化編輯器腳本:\n\n{convert_err}")
                        return
                else:
                    self.log(f"警告: 腳本無事件且無動作列表")
                    if not messagebox.askyesno("確認", 
                                               "此腳本沒有任何內容\n是否繼續載入?"):
                        return
            
            # 設定事件列表
            self.events = events
            self.script_path = path
            
            # 自動選取記憶的目標視窗
            target_win = settings.get("target_window")
            self._reset_target_window_state()
            if target_win:
                self.target_title = target_win
                self._refresh_target_window(None, show_highlight=False, log=False)
            
            #  讀取視窗資訊 (新格式優先,兼容舊格式)
            if "window_info" in settings and isinstance(settings["window_info"], dict):
                self.recorded_window_info = settings["window_info"]
                self.log(f" 視窗資訊:")
                self.log(f"   大小: {self.recorded_window_info.get('size', ('N/A', 'N/A'))[0]} x {self.recorded_window_info.get('size', ('N/A', 'N/A'))[1]}")
                self.log(f"   DPI: {self.recorded_window_info.get('dpi_scale', 1.0):.2f}x ({int(self.recorded_window_info.get('dpi_scale', 1.0) * 100)}%)")
                self.log(f"   解析度: {self.recorded_window_info.get('screen_resolution', ('N/A', 'N/A'))[0]} x {self.recorded_window_info.get('screen_resolution', ('N/A', 'N/A'))[1]}")
            elif "window_size" in settings:
                # 兼容舊格式
                self.recorded_window_info = {
                    "size": tuple(settings["window_size"]),
                    "position": (0, 0),
                    "dpi_scale": 1.0,
                    "screen_resolution": (1920, 1080),
                    "client_size": tuple(settings["window_size"])
                }
                self.log(f"舊格式視窗資訊 (已轉換)")
            else:
                self.recorded_window_info = None
                self.log(f"無視窗資訊 (可能為絕對座標腳本)")
            
            # 顯示檔名時去除副檔名
            display_name = os.path.splitext(script_file)[0]
            self.log(f"腳本已載入: {display_name} ({len(self.events)} 筆事件)")
            self.log(f"   速度: {self.speed_var.get()}, 重複: {self.repeat_var.get()}")
            
            # 儲存到設定檔
            with open(LAST_SCRIPT_FILE, "w", encoding="utf-8") as f:
                f.write(script_file)
            
            #  計算並顯示預估時間
            if self.events and len(self.events) > 0:
                try:
                    # 單次時間
                    single_time = self.events[-1]['time'] - self.events[0]['time']
                    self.update_countdown_label(single_time)
                    
                    # 計算總運作時間
                    speed_val = int(self.speed_var.get())
                    speed = speed_val / 100.0
                    repeat = int(self.repeat_var.get())
                    repeat_time_sec = self._parse_time_to_seconds(self.repeat_time_var.get())
                    repeat_interval_sec = self._parse_time_to_seconds(self.repeat_interval_var.get())
                    
                    single_adjusted = single_time / speed
                    
                    if repeat == 0:  # 無限重複
                        total_time = float('inf') if not repeat_time_sec else repeat_time_sec
                    elif repeat_time_sec > 0:
                        total_time = repeat_time_sec
                    else:
                        total_time = single_adjusted * repeat + repeat_interval_sec * max(0, repeat - 1)
                    
                    self.update_total_time_label(total_time)
                    
                    # 顯示時間資訊
                    if total_time == float('inf'):
                        self.log(f"單次時間: {single_time:.1f}秒, 總運作: 無限重複")
                    else:
                        self.log(f"單次時間: {single_time:.1f}秒, 總運作: {total_time:.1f}秒")
                except Exception as time_err:
                    self.log(f"計算時間時發生錯誤: {time_err}")
                    self.update_countdown_label(0)
                    self.update_total_time_label(0)
            else:
                self.update_countdown_label(0)
                self.update_total_time_label(0)
                
        except json.JSONDecodeError as e:
            self.log(f"載入失敗: JSON 格式錯誤 - {e}")
            messagebox.showerror("格式錯誤", 
                               f"腳本檔案格式損壞:\n\n{e}\n\n請使用文字編輯器檢查檔案內容")
        except Exception as ex:
            self.log(f"載入腳本失敗: {ex}")
            detailed_error = traceback.format_exc()
            self.log(f"錯誤詳情:\n{detailed_error}")
            messagebox.showerror("載入失敗", 
                               f"無法載入腳本:\n\n{ex}\n\n請查看日誌獲取詳細資訊")
        
        # 儲存設定
        self.save_config()

        if getattr(self, 'track_mode_var', None) and self.track_mode_var.get():
            if hasattr(self, '_on_track_mode_toggle_cb'):
                self._on_track_mode_toggle_cb()

    def load_last_script(self):
        if os.path.exists(LAST_SCRIPT_FILE):
            with open(LAST_SCRIPT_FILE, "r", encoding="utf-8") as f:
                last_script = f.read().strip()
            if last_script:
                # 確保有副檔名
                if not last_script.endswith('.json'):
                    last_script = last_script + '.json'
                
                script_path = os.path.join(self.script_dir, last_script)
                if os.path.exists(script_path):
                    try:
                        data = sio_load_script(script_path)
                        self.events = data.get("events", [])
                        settings = data.get("settings", {})
                        self.speed_var.set(settings.get("speed", "100"))
                        self.repeat_var.set(settings.get("repeat", "1"))
                        self.repeat_time_var.set(settings.get("repeat_time", "00:00:00"))
                        self.repeat_interval_var.set(settings.get("repeat_interval", "00:00:00"))
                        self._load_stop_condition(settings)
                        self.random_interval_var.set(settings.get("random_interval", False))
                        self.script_path = script_path
                        self._reset_target_window_state()
                        target_window = settings.get("target_window")
                        if target_window:
                            self.target_title = target_window
                            self._refresh_target_window(None, show_highlight=False, log=False)
                        
                        # 讀取視窗資訊（新格式優先）
                        if "window_info" in settings:
                            self.recorded_window_info = settings["window_info"]
                        elif "window_size" in settings:
                            # 兼容舊格式
                            self.recorded_window_info = {
                                "size": tuple(settings["window_size"]),
                                "position": (0, 0),
                                "dpi_scale": 1.0,
                                "screen_resolution": (1920, 1080),
                                "client_size": tuple(settings["window_size"])
                            }
                        else:
                            self.recorded_window_info = None
                        
                        # 顯示時去除副檔名
                        display_name = os.path.splitext(last_script)[0]
                        self.script_var.set(display_name)
                        self.log(f"[{format_time(time.time())}] 自動載入腳本：{display_name}，共 {len(self.events)} 筆事件。")
                    except Exception as ex:
                        self.log(f"載入上次腳本失敗: {ex}")
                        self.random_interval_var.set(settings.get("random_interval", False))
                        self.script_var.set(last_script)
                        self.log(f"[{format_time(time.time())}] 已自動載入上次腳本：{last_script}，共 {len(self.events)} 筆事件。")
                    except Exception as ex:
                        self.log(f"載入上次腳本失敗: {ex}")

    def update_mouse_pos(self):
        try:
            x, y = win32api.GetCursorPos()
            self.mouse_pos_label.config(text=f"X={x:04d} Y={y:04d}")
        except Exception:
            self.mouse_pos_label.config(text="X=???? Y=????")
        self.after(100, self.update_mouse_pos)

    def rename_script(self):
        old_name = self.script_var.get()
        new_name = self.rename_var.get().strip()
        if self._is_script_placeholder(old_name) or old_name in self._playlist_labels() or not new_name:
            self.log(f"[{format_time(time.time())}] 請選擇腳本並輸入新名稱。")
            return
        
        # 確保 old_name 有副檔名
        if not old_name.endswith('.json'):
            old_name += '.json'
        
        # 確保 new_name 有副檔名
        if not new_name.endswith('.json'):
            new_name += '.json'
        
        old_path = os.path.join(self.script_dir, old_name)
        new_path = os.path.join(self.script_dir, new_name)
        
        if not os.path.exists(old_path):
            self.log(f"[{format_time(time.time())}] 找不到原始腳本檔案。")
            return
        
        if os.path.exists(new_path):
            self.log(f"[{format_time(time.time())}] 檔案已存在，請換個名稱。")
            return
        
        try:
            os.rename(old_path, new_path)
            # 更新 last_script.txt
            new_display_name = os.path.splitext(new_name)[0]
            self.log(f"[{format_time(time.time())}] 腳本已更名為：{new_display_name}")
            self.refresh_script_list()
            self.refresh_script_listbox()
            # 更新選擇（顯示時不含副檔名）
            self.script_var.set(new_display_name)
            with open(LAST_SCRIPT_FILE, "w", encoding="utf-8") as f:
                f.write(new_name)
        except Exception as e:
            self.log(f"[{format_time(time.time())}] 更名失敗: {e}")
        self.rename_var.set("")  # 更名後清空輸入框

    def merge_scripts(self):
        """開啟腳本合併對話視窗，允許將多個腳本按順序合併為一個新腳本"""
        lang = self.language_var.get()
        lang_map = LANG_MAP.get(lang, LANG_MAP["繁體中文"])
        
        # 創建合併對話視窗
        merge_win = tb.Toplevel(self)
        set_window_icon(merge_win)
        merge_win.title(lang_map.get("合併腳本", "合併腳本"))
        merge_win.geometry("850x550")
        merge_win.resizable(True, True)
        merge_win.minsize(750, 500)
        
        #  使用列表儲存合併資料，支援重複腳本（每個元素：{"name": script_name, "delay": delay_seconds}）
        self.merge_data_list = []
        
        # 說明標籤
        info_frame = tk.Frame(merge_win, highlightbackground="#55575a", highlightthickness=1, bd=0, padx=8, pady=5)
        info_frame.pack(fill="x")
        info_label = tb.Label(
            info_frame, 
            text=" " + self._ui("選擇要合併的腳本，按順序執行（可重複添加同一腳本，點兩下設定延遲）"),
            font=("微軟正黑體", 10),
            wraplength=800
        )
        info_label.pack()
        
        # 主要內容區
        main_content = tb.Frame(merge_win)
        main_content.pack(fill="both", expand=True, padx=8, pady=4)

        # 可用腳本列表（左側）
        left_frame = tk.Frame(main_content, bg="#252526", highlightbackground="#55575a", highlightthickness=1, bd=0)
        left_frame.pack(side="left", fill="both", expand=True, padx=(0, 4))
        tb.Label(left_frame, text=lang_map.get("所有Script", "所有腳本"), font=("微軟正黑體", 9, "bold")).pack(anchor="w", padx=7, pady=(5, 1))
        available_list = tk.Listbox(
            left_frame, height=12, selectmode=tk.EXTENDED, font=("微軟正黑體", 10),
            bg="#1e1e1e", fg="#d0d0d0", selectbackground="#34536f", selectforeground="#ffffff",
            relief="flat", bd=0, highlightthickness=1, highlightbackground="#45474b", highlightcolor="#686b70"
        )
        available_list.pack(fill="both", expand=True, padx=6, pady=(2, 6))
        
        scripts = [f for f in os.listdir(self.script_dir) if f.endswith('.json')]
        for script in scripts:
            display_name = os.path.splitext(script)[0]
            available_list.insert(tk.END, display_name)
        
        # 中間控制按鈕
        middle_frame = tb.Frame(main_content, padding=3)
        middle_frame.pack(side="left", fill="y")
        
        def add_to_merge():
            """添加選中的腳本到合併列表（允許重複）"""
            selected_indices = available_list.curselection()
            for idx in selected_indices:
                script_name = available_list.get(idx)
                #  允許重複添加
                self.merge_data_list.append({"name": script_name, "delay": 0})
                merge_list.insert(tk.END, script_name)
        
        def remove_from_merge():
            """從合併列表移除選中的項目"""
            selected_indices = list(merge_list.curselection())
            for idx in reversed(selected_indices):
                merge_list.delete(idx)
                if 0 <= idx < len(self.merge_data_list):
                    del self.merge_data_list[idx]
        
        def move_up():
            """向上移動選中的項目"""
            selected_indices = merge_list.curselection()
            if not selected_indices or selected_indices[0] == 0:
                return
            for idx in selected_indices:
                if idx > 0:
                    # 同步移動 UI 和資料
                    item = merge_list.get(idx)
                    merge_list.delete(idx)
                    merge_list.insert(idx - 1, item)
                    merge_list.selection_set(idx - 1)
                    # 同步移動 merge_data_list
                    if 0 <= idx < len(self.merge_data_list):
                        self.merge_data_list[idx], self.merge_data_list[idx - 1] = self.merge_data_list[idx - 1], self.merge_data_list[idx]
        
        def move_down():
            """向下移動選中的項目"""
            selected_indices = merge_list.curselection()
            if not selected_indices or selected_indices[-1] == merge_list.size() - 1:
                return
            for idx in reversed(selected_indices):
                if idx < merge_list.size() - 1:
                    # 同步移動 UI 和資料
                    item = merge_list.get(idx)
                    merge_list.delete(idx)
                    merge_list.insert(idx + 1, item)
                    merge_list.selection_set(idx + 1)
                    # 同步移動 merge_data_list
                    if 0 <= idx < len(self.merge_data_list) - 1:
                        self.merge_data_list[idx], self.merge_data_list[idx + 1] = self.merge_data_list[idx + 1], self.merge_data_list[idx]
        
        def on_double_click(event):
            """點兩下腳本設定延遲時間"""
            index = merge_list.nearest(event.y)
            if index < 0 or index >= len(self.merge_data_list):
                return
            script_name = self.merge_data_list[index]["name"]
            
            # 創建輸入對話視窗
            delay_win = tb.Toplevel(merge_win)
            set_window_icon(delay_win)
            delay_win.title("設定延遲")
            delay_win.geometry("300x150")
            delay_win.resizable(False, False)
            delay_win.transient(merge_win)
            delay_win.grab_set()
            
            # 置中顯示
            delay_win.update_idletasks()
            x = merge_win.winfo_x() + (merge_win.winfo_width() - 300) // 2
            y = merge_win.winfo_y() + (merge_win.winfo_height() - 150) // 2
            delay_win.geometry(f"+{x}+{y}")
            
            frame = tb.Frame(delay_win, padding=20)
            frame.pack(fill="both", expand=True)
            
            tb.Label(frame, text=f"腳本：{script_name} (#{index+1})", font=("微軟正黑體", 10, "bold")).pack(pady=(0, 10))
            tb.Label(frame, text=self._ui("延遲執行秒數："), font=("微軟正黑體", 10)).pack()
            
            #  從 merge_data_list 讀取延遲
            current_delay = self.merge_data_list[index]["delay"] if index < len(self.merge_data_list) else 0
            delay_var = tk.StringVar(value=str(current_delay))
            delay_entry = tb.Entry(frame, textvariable=delay_var, width=15, font=("微軟正黑體", 11), justify="center")
            delay_entry.pack(pady=5)
            delay_entry.focus()
            delay_entry.select_range(0, tk.END)
            
            # 只允許數字，最多 4 位
            def validate_delay(P):
                if P == "":
                    return True
                try:
                    if len(P) > 4:
                        return False
                    val = int(P)
                    return 0 <= val <= 9999
                except:
                    return False
            
            vcmd = (delay_win.register(validate_delay), '%P')
            delay_entry.config(validate="key", validatecommand=vcmd)
            
            def save_delay():
                try:
                    delay_value = int(delay_var.get()) if delay_var.get() else 0
                    #  儲存到 merge_data_list
                    if 0 <= index < len(self.merge_data_list):
                        self.merge_data_list[index]["delay"] = delay_value
                    # 更新顯示
                    update_merge_list_display()
                    delay_win.destroy()
                except:
                    messagebox.showerror("錯誤", "請輸入有效的數字")
            
            btn_frame = tb.Frame(frame)
            btn_frame.pack(pady=10)
            tb.Button(btn_frame, text=self._ui("確定"), command=save_delay, width=8, bootstyle=SUCCESS).pack(side="left", padx=5)
            tb.Button(btn_frame, text=self._ui("取消"), command=delay_win.destroy, width=8, bootstyle=SECONDARY).pack(side="left", padx=5)
            
            # Enter 鍵確認
            delay_entry.bind("<Return>", lambda e: save_delay())
        
        def update_merge_list_display():
            """更新合併列表顯示（顯示延遲時間）"""
            merge_list.delete(0, tk.END)
            for i, data in enumerate(self.merge_data_list):
                script_name = data["name"]
                delay = data["delay"]
                if delay > 0:
                    display_text = f"{script_name}  [延遲 {delay}秒]"
                else:
                    display_text = script_name
                merge_list.insert(tk.END, display_text)
        
        add_btn = tb.Button(middle_frame, text=lang_map.get("加入", "加入"), command=add_to_merge, width=10, bootstyle="success-outline")
        add_btn.pack(pady=3)
        
        remove_btn = tb.Button(middle_frame, text=lang_map.get("移除", "移除"), command=remove_from_merge, width=10, bootstyle="danger-outline")
        remove_btn.pack(pady=3)
        
        up_btn = tb.Button(middle_frame, text=self._ui("上移"), command=move_up, width=10, bootstyle="info-outline")
        up_btn.pack(pady=(8, 3))
        
        down_btn = tb.Button(middle_frame, text=self._ui("下移"), command=move_down, width=10, bootstyle="info-outline")
        down_btn.pack(pady=3)

        # 合併列表（右側）
        right_frame = tk.Frame(main_content, bg="#252526", highlightbackground="#55575a", highlightthickness=1, bd=0)
        right_frame.pack(side="left", fill="both", expand=True, padx=(4, 0))
        tb.Label(right_frame, text=self._ui("待合併腳本（執行順序）"), font=("微軟正黑體", 9, "bold")).pack(anchor="w", padx=7, pady=(5, 1))
        merge_list = tk.Listbox(
            right_frame, height=12, selectmode=tk.EXTENDED, font=("微軟正黑體", 10),
            bg="#1e1e1e", fg="#d0d0d0", selectbackground="#34536f", selectforeground="#ffffff",
            relief="flat", bd=0, highlightthickness=1, highlightbackground="#45474b", highlightcolor="#686b70"
        )
        merge_list.pack(fill="both", expand=True, padx=6, pady=(2, 6))
        merge_list.bind("<Double-Button-1>", on_double_click)
        
        # 底部操作區
        bottom_frame = tk.Frame(merge_win, highlightbackground="#55575a", highlightthickness=1, bd=0, padx=9, pady=7)
        bottom_frame.pack(fill="x", padx=8, pady=(4, 8))
        
        tb.Label(bottom_frame, text=self._ui("合併名稱："),
                font=("微軟正黑體", 10)).grid(row=0, column=0, sticky="w", padx=(0, 8))
        
        new_name_var = tk.StringVar(value="merged_script")
        new_name_entry = tb.Entry(bottom_frame, textvariable=new_name_var, width=40, font=("微軟正黑體", 10))
        new_name_entry.grid(row=0, column=1, sticky="ew", padx=(0, 20))
        
        button_frame = tb.Frame(bottom_frame)
        button_frame.grid(row=0, column=2, sticky="e", padx=(20, 0))
        
        bottom_frame.columnconfigure(1, weight=1)
        
        def do_merge():
            """執行腳本合併"""
            script_names_display = list(merge_list.get(0, tk.END))
            # 提取真實腳本名稱（移除顯示的延遲標記）
            script_names = []
            for display_name in script_names_display:
                # 移除 [延遲 X秒] 標記
                if "  [" in display_name:
                    real_name = display_name.split("  [")[0]
                else:
                    real_name = display_name
                script_names.append(real_name)
            
            if len(script_names) < 2:
                messagebox.showwarning("提示", "請至少選擇2個腳本進行合併")
                return
            
            new_name = new_name_var.get().strip()
            if not new_name:
                messagebox.showwarning("提示", "請輸入合併名稱")
                return
            
            if not new_name.endswith('.json'):
                new_name += '.json'
            
            new_path = os.path.join(self.script_dir, new_name)
            if os.path.exists(new_path):
                if not messagebox.askyesno("確認", f"腳本 {new_name} 已存在，是否覆蓋？"):
                    return
            
            try:
                merged_events = []
                time_offset = 0.0
                first_script_settings = None
                
                for i, script_data in enumerate(self.merge_data_list):
                    script_name = script_data["name"]
                    script_path = os.path.join(self.script_dir, script_name + '.json')
                    if not os.path.exists(script_path):
                        self.log(f"[警告] 找不到腳本：{script_name}")
                        continue
                    
                    data = sio_load_script(script_path)
                    events = data.get("events", [])
                    
                    if i == 0:
                        first_script_settings = data.get("settings", {}).copy()
                        self.log(f" 使用腳本A的參數設定：{script_name}")
                    
                    if not events:
                        continue
                    
                    script_base_time = events[0]['time'] if events else 0
                    
                    for event in events:
                        new_event = event.copy()
                        new_event['time'] = (event['time'] - script_base_time) + time_offset
                        merged_events.append(new_event)
                    
                    #  從 merge_data_list 獲取延遲時間
                    if merged_events:
                        script_duration = events[-1]['time'] - script_base_time
                        individual_delay = script_data["delay"]
                        time_offset = merged_events[-1]['time'] + individual_delay
                        if individual_delay > 0:
                            self.log(f" 腳本 {script_name} (#{i+1}) 設定延遲 {individual_delay} 秒")
                
                # 儲存合併後的腳本
                merged_data = {
                    "events": merged_events,
                    "settings": first_script_settings or {}
                }
                
                with open(new_path, "w", encoding="utf-8") as f:
                    json.dump(merged_data, f, ensure_ascii=False, indent=2)
                
                self.log(f" 合併完成：{new_name}，共 {len(merged_events)} 筆事件")
                messagebox.showinfo("成功", f"已合併 {len(script_names)} 個腳本為\n{new_name}")
                
                self.refresh_script_list()
                self.script_var.set(os.path.splitext(new_name)[0])
                merge_win.destroy()
                
            except Exception as e:
                self.log(f"合併失敗: {e}")
                messagebox.showerror("錯誤", f"合併失敗：\n{e}")
                traceback.print_exc()
                
                # 重新整理腳本列表
                self.refresh_script_list()
                self.refresh_script_listbox()
                
                # 關閉對話視窗
                merge_win.destroy()
                
                # 詢問是否載入新腳本
                if messagebox.askyesno("提示", "是否載入新合併的腳本？"):
                    # 載入新腳本
                    self.events = merged_events
                    self.script_settings = first_script_settings
                    self.script_var.set(os.path.splitext(new_name)[0])
                    with open(LAST_SCRIPT_FILE, "w", encoding="utf-8") as f:
                        f.write(new_name)
                
            except Exception as e:
                messagebox.showerror("錯誤", f"合併失敗：{e}")
                self.log(f"合併錯誤詳情: {traceback.format_exc()}")
        
        merge_execute_btn = tb.Button(
            button_frame, 
            text=lang_map.get("合併並儲存", "合併並儲存"), 
            command=do_merge, 
            bootstyle="success-outline",
            width=15
        )
        merge_execute_btn.pack(side="left", padx=(0, 5))
        
        cancel_btn = tb.Button(
            button_frame, 
            text=lang_map.get("取消", "取消"), 
            command=merge_win.destroy, 
            bootstyle="secondary-outline",
            width=10
        )
        cancel_btn.pack(side="left")

    def open_scripts_dir(self):
        path = os.path.abspath(self.script_dir)  # 修正
        os.startfile(path)

    def open_hotkey_settings(self):
        win = tb.Toplevel(self)
        win.title("Hotkey")
        win.geometry("400x450")  # 增大尺寸以容納強制停止欄位
        win.resizable(True, True)  # 允許調整大小
        win.minsize(350, 400)  # 設定最小尺寸
        # 設定視窗圖示
        set_window_icon(win)
        
        # 居中顯示
        win.update_idletasks()
        x = (win.winfo_screenwidth() // 2) - (win.winfo_width() // 2)
        y = (win.winfo_screenheight() // 2) - (win.winfo_height() // 2)
        win.geometry(f"+{x}+{y}")

        # 建立主框架
        main_frame = tk.Frame(
            win,
            bg=self.parameter_background,
            highlightbackground=self.parameter_border,
            highlightthickness=1,
            bd=0,
            padx=8,
            pady=8,
        )
        main_frame.pack(fill="both", expand=True, padx=8, pady=8)

        # 依目前語言取得標籤
        lang = self.language_var.get()
        lang_map = LANG_MAP.get(lang, LANG_MAP["繁體中文"])
        labels = {
            "start": lang_map["開始錄製"],
            "pause": lang_map["暫停/繼續"],
            "stop": lang_map["停止"],
            "play": lang_map["執行"],
            "mini": lang_map["MiniMode"],
            "force_quit": lang_map["強制停止"]
        }
        vars = {}
        entries = {}
        row = 0

        self.style.configure(
            "Hotkey.TEntry",
            fieldbackground=self.parameter_background,
            bordercolor=self.parameter_border,
            lightcolor=self.parameter_border,
            darkcolor=self.parameter_border,
            borderwidth=1,
            padding=(4, 3),
        )

        def on_entry_key(event, key, var):
            """強化版快捷鍵捕捉 - v2.8.2 修復版
            
            修復問題：使用者只能設定 alt+按鍵 的組合
            解決方案：正確分離修飾鍵偵測與主按鍵處理
            
            支援：
            - 單獨按鍵：z, F7, F12
            - 組合鍵：alt+z, ctrl+F3, shift+a
            - 多修飾鍵：ctrl+alt+z, ctrl+shift+F5
            """
            # 取得主按鍵名稱
            key_name = event.keysym.lower()
            
            # 修飾鍵映射（用於過濾）
            modifier_keysyms = {
                'shift_l', 'shift_r', 
                'control_l', 'control_r',
                'alt_l', 'alt_r', 'alt_gr',
                'win_l', 'win_r', 'super_l', 'super_r',
                'meta_l', 'meta_r'
            }
            
            # v2.8.3 修復：允許捕捉修飾鍵本身為快捷鍵
            is_modifier = key_name in modifier_keysyms
            
            # 檢測真正按住的修飾鍵
            modifiers = []
            
            # Ctrl 鍵：state bit 2 (0x0004)
            if event.state & 0x0004:
                modifiers.append("ctrl")
            
            # Shift 鍵：state bit 0 (0x0001)
            if event.state & 0x0001:
                modifiers.append("shift")
            
            # Alt 鍵：Windows 上 Alt 主要是 state bit 17 (0x20000)
            # v2.8.3 修復：移除 0x0008 (Mod1) 避免在某些系統上導致所有按鍵都綁定 Alt
            if event.state & 0x20000:
                modifiers.append("alt")
            
            # Win 鍵：state bit 6 (0x0040)
            if event.state & 0x0040:
                modifiers.append("win")
            
            # 特殊按鍵映射（將 Tkinter keysym 轉為 keyboard 模組格式）
            special_keys = {
                'return': 'enter',
                'prior': 'page_up',
                'next': 'page_down',
                'backspace': 'backspace',
                'delete': 'delete',
                'insert': 'insert',
                'home': 'home',
                'end': 'end',
                'tab': 'tab',
                'escape': 'esc',
                'space': 'space',
                'caps_lock': 'caps_lock',
                'num_lock': 'num_lock',
                'scroll_lock': 'scroll_lock',
                'print': 'print_screen',
                'pause': 'pause',
                'grave': '`',
                'asciitilde': '`',
                'quoteleft': '`',
                'minus': '-',
                'equal': '=',
                'bracketleft': '[',
                'bracketright': ']',
                'backslash': '\\',
                'semicolon': ';',
                'quoteright': "'",
                'apostrophe': "'",
                'comma': ',',
                'period': '.',
                'slash': '/',
            }
            
            # 處理主按鍵
            main_key = None
            
            # 功能鍵 F1-F24
            if key_name.startswith('f') and len(key_name) >= 2 and key_name[1:].isdigit():
                main_key = key_name.upper()  # F1, F12 等大寫
            # 方向鍵
            elif key_name in ('up', 'down', 'left', 'right'):
                main_key = key_name
            # 特殊按鍵
            elif key_name in special_keys:
                main_key = special_keys[key_name]
            # 數字鍵盤
            elif key_name.startswith('kp_'):
                main_key = key_name.replace('kp_', 'num_')
            # 一般按鍵（字母、數字）
            # 一般按鍵（字母、數字）
            elif len(key_name) == 1 and key_name.isalnum():
                main_key = key_name
            # 修飾鍵處理（當使用者想設定單獨修飾鍵時）
            elif is_modifier:
                if 'control' in key_name: main_key = 'ctrl'
                elif 'alt' in key_name: main_key = 'alt'
                elif 'shift' in key_name: main_key = 'shift'
                elif 'win' in key_name or 'super' in key_name: main_key = 'win'
                else: main_key = key_name.replace('_l', '').replace('_r', '')
            # 其他按鍵
            else:
                main_key = key_name
            
            # 組合最終結果
            if main_key:
                # 清除輸入框防止殘留字元
                entries[key].delete(0, tk.END)
                
                # 按照 ctrl, alt, shift, win 順序排列
                modifier_order = {'ctrl': 0, 'alt': 1, 'shift': 2, 'win': 3}
                modifiers.sort(key=lambda x: modifier_order.get(x, 99))
                
                # 去除重複
                seen = set()
                unique_modifiers = []
                for m in modifiers:
                    if m not in seen:
                        seen.add(m)
                        unique_modifiers.append(m)
                
                # 如果主按鍵本身就是修飾鍵，且 modifiers 中已經包含它，則不需要重複顯示
                if is_modifier and main_key in unique_modifiers:
                    result = "+".join(unique_modifiers)
                else:
                    result_parts = unique_modifiers + [main_key]
                    result = "+".join(result_parts)
                
                var.set(result)
            
            return "break"

        def on_entry_focus_in(event, var):
            var.set("輸入按鍵")

        def on_entry_focus_out(event, key, var):
            if var.get() == "輸入按鍵" or not var.get():
                var.set(self.hotkey_map.get(key, ""))

        for key, label in labels.items():
            entry_frame = tk.Frame(
                main_frame,
                bg=self.parameter_background,
                highlightbackground=self.parameter_border,
                highlightthickness=1,
                bd=0,
                padx=5,
                pady=3,
            )
            entry_frame.pack(fill="x", pady=2)
            
            tb.Label(entry_frame, text=label, font=("Microsoft JhengHei", 10), width=12, anchor="w").pack(side="left", padx=(2, 5))
            # 確保 hotkey_map 有此鍵，避免 KeyError
            hotkey_value = self.hotkey_map.get(key, "")
            var = tk.StringVar(value=hotkey_value)
            entry = tb.Entry(entry_frame, textvariable=var, font=("Consolas", 10), state="normal", style="Hotkey.TEntry")
            entry.pack(side="left", fill="x", expand=True, padx=(2, 1))
            vars[key] = var
            entries[key] = entry
            # 強化版：只用 KeyPress 事件
            entry.bind("<KeyPress>", lambda e, k=key, v=var: on_entry_key(e, k, v))
            entry.bind("<FocusIn>", lambda e, v=var: on_entry_focus_in(e, v))
            entry.bind("<FocusOut>", lambda e, k=key, v=var: on_entry_focus_out(e, k, v))
            row += 1

        def save_and_apply():
            for key in self.hotkey_map:
                val = vars[key].get()
                if val and val != "輸入按鍵":
                    self.hotkey_map[key] = val.lower()
            # 由 HotkeyManager 統一註冊（若存在），否則使用舊的 _register_hotkeys
            if hasattr(self, 'hotkey_manager') and self.hotkey_manager:
                try:
                    self.hotkey_manager.register_all()
                except Exception:
                    self._register_hotkeys()
            else:
                self._register_hotkeys()
            self._update_hotkey_labels()
            self.save_config()  # 新增這行,確保儲存
            self.log("快捷鍵設定已更新。")
            win.destroy()

        # 按鈕框架
        btn_frame = tk.Frame(
            main_frame,
            bg=self.parameter_background,
            highlightbackground=self.parameter_border,
            highlightthickness=1,
            bd=0,
            padx=5,
            pady=4,
        )
        btn_frame.pack(fill="x", pady=(5, 0))
        tb.Button(
            btn_frame, text=self._ui("儲存"), command=save_and_apply, width=15,
            bootstyle="success-outline"
        ).pack(pady=1)


    def _is_safe_hotkey(self, hotkey_str):
        """
        檢查快捷鍵是否安全且有效。
        禁止情形：
        1. 空字串或純空格
        2. 僅包含修飾鍵 (如 "alt", "ctrl+shift")
        3. 包含無效的空片段 (如 "alt+")
        """
        if not hotkey_str or not hotkey_str.strip():
            return False
            
        modifiers = {
            'alt', 'ctrl', 'shift', 'win', 'windows', 
            'left alt', 'right alt', 'left ctrl', 'right ctrl', 
            'left shift', 'right shift', 'command', 'option', 'control'
        }
        
        h = hotkey_str.lower().strip()
        
        # 拆解並過濾空片段
        parts = [p.strip() for p in h.split('+')]
        
        # 檢查是否有空片段 (例如 "alt+")
        if any(not p for p in parts):
            return False
            
        # 允許單獨按鍵、單獨修飾鍵或任何有效組合
        # (v2.8.2 已放寬限制，滿足使用者「不受任何限制」的需求)
        # 只要不是空片段即可。格式錯誤（如 "alt+"）將被過濾。
        
        return True

    def _is_physically_triggered(self, hotkey_str):
        """
        驗證快捷鍵是否確實由使用者實體按下，而非腳本模擬。
        利用 Win32 API GetAsyncKeyState(vk) & 0x8000 檢查硬體層級狀態。
        """
        # 模組已於頂部引入

        if not hotkey_str or not hotkey_str.strip():
            return False

        # 拆解並過濾空片段
        raw_parts = [p.strip().lower() for p in hotkey_str.split('+')]
        parts = [p for p in raw_parts if p]
        
        if not parts:
            return False
            
        # 鍵名與 VKCode 映射表
        vk_map = {
            'alt': win32con.VK_MENU,
            'left alt': win32con.VK_LMENU,
            'right alt': win32con.VK_RMENU,
            'ctrl': win32con.VK_CONTROL,
            'control': win32con.VK_CONTROL,
            'left ctrl': win32con.VK_LCONTROL,
            'right ctrl': win32con.VK_RCONTROL,
            'shift': win32con.VK_SHIFT,
            'left shift': win32con.VK_LSHIFT,
            'right shift': win32con.VK_RSHIFT,
            'win': win32con.VK_LWIN,
            'windows': win32con.VK_LWIN,
            'enter': win32con.VK_RETURN,
            'space': win32con.VK_SPACE,
            'tab': win32con.VK_TAB,
            'backspace': win32con.VK_BACK,
            'delete': win32con.VK_DELETE,
            'del': win32con.VK_DELETE,
            'esc': win32con.VK_ESCAPE,
            'escape': win32con.VK_ESCAPE,
            'up': win32con.VK_UP,
            'down': win32con.VK_DOWN,
            'left': win32con.VK_LEFT,
            'right': win32con.VK_RIGHT,
            '`': 192, '~': 192,
            '-': 189, '=': 187,
            '[': 219, ']': 221,
            '\\': 220, ';': 186,
            "'": 222, ',': 188,
            '.': 190, '/': 191,
        }
        for i in range(1, 25):
            vk_map[f'f{i}'] = win32con.VK_F1 + (i - 1)
        for i in range(0, 10):
            vk_map[f'num {i}'] = win32con.VK_NUMPAD0 + i

        # 嚴格驗證：快捷鍵中的「每一個部分」都必須能被驗證為實體按下
        # 如果有任何一部分無法對應到 VKCode，或者對應到的 VK 目前沒被按下，就視為無效觸發
        for part in parts:
            vk = 0
            if part in vk_map:
                vk = vk_map[part]
            elif len(part) == 1:
                if 'a' <= part <= 'z':
                    vk = ord(part.upper())
                elif '0' <= part <= '9':
                    vk = ord(part)
            
            # 如果這部分無法識別 (vk == 0)，為了安全起見，我們假設它沒被按下
            if vk == 0:
                return False # 無法辨識的鍵名，保守不執行
                
            # 實體按鍵狀態檢查
            if not (win32api.GetAsyncKeyState(vk) & 0x8000):
                return False
        
        return True

    def _handle_hotkey_wrapper(self, hotkey, callback):
        """封裝熱鍵回調，加入實體按鍵驗證"""
        # 徹底排除模擬按鍵：只有當按鍵在硬體層級確實被按下時，才執行回調
        if not self._is_physically_triggered(hotkey):
            return
                
        # 執行原本的回調
        if callable(callback):
            self.after(0, callback)

    def _handle_script_hotkey_wrapper(self, hotkey, script_name):
        """封裝腳本熱鍵回調，加入實體按鍵驗證"""
        # 防止連點或模擬觸發
        if self.playing or self.recording:
            return
            
        if not self._is_physically_triggered(hotkey):
            return
        
        self.after(0, lambda: (
            self.log(f"[腳本熱鍵觸發] {hotkey} -> {script_name}"),
            self._play_script_by_hotkey(script_name),
        ))

    def _register_hotkeys(self):
        """
        註冊系統快捷鍵
        
        - 儲存每個快捷鍵的 handle
        - 清理時只移除本程式註冊的快捷鍵
        - 不影響其他程式的全域熱鍵
        
        禁止：keyboard.unhook_all() - 會移除所有熱鍵（包括其他程式）
        """
        # keyboard 模組已於頂部載入
        
        method_map = {
            "start": "start_record",
            "pause": "toggle_pause",
            "stop": "stop_all",
            "play": "play_record",
            "mini": "toggle_mini_mode",
            "force_quit": "force_quit"
        }
        
        #  清除舊 handler（只移除本程式註冊的）
        for handler in self._hotkey_handlers.values():
            try:
                keyboard.remove_hotkey(handler)
            except Exception:
                pass  # 忽略移除失敗
        self._hotkey_handlers.clear()
        
        # 註冊所有快捷鍵
        for key, hotkey in self.hotkey_map.items():
            method_name = method_map.get(key)
            if not method_name:
                continue
                
            callback = getattr(self, method_name, None)
            if not callable(callback):
                continue
            
            # 安全檢查：禁止註冊單一修飾鍵
            if not self._is_safe_hotkey(hotkey):
                self.log(f"[跳過] 非法快捷鍵 '{hotkey}' (不能僅包含修飾鍵)")
                continue
            
            #  註冊並儲存 handle (加入重試機制)
            max_retries = 3
            for attempt in range(max_retries):
                try:
                    handler = keyboard.add_hotkey(
                        hotkey, 
                        lambda h=hotkey, c=callback: self._handle_hotkey_wrapper(h, c),
                        suppress=False,
                        trigger_on_release=False
                    )
                    self._hotkey_handlers[key] = handler
                    
                    if self._is_first_run:
                        self.log(self._ui("已註冊快捷鍵: {hotkey} → {action}").format(hotkey=hotkey, action=key))
                    break  # 成功則跳出重試迴圈
                except Exception as ex:
                    if attempt == max_retries - 1:  # 最後一次嘗試
                        self.log(f"快捷鍵 {hotkey} 註冊失敗 (已重試{max_retries}次): {ex}")
                    else:
                        time.sleep(0.1)  # 短暫延遲後重試
        
        # 提示：首次運行後不再顯示註冊訊息
        if self._is_first_run:
            self.log(self._ui("系統快捷鍵已就緒（錄製時仍然有效）"))
        
        #  記錄註冊時間（用於健康檢查）
        self._last_hotkey_register_time = time.time()


    def _register_script_hotkeys(self):
        """
        註冊所有腳本的快捷鍵（使用 keyboard 模組）
        
        【PyInstaller 兼容性增強】
        - 添加 keyboard 模組載入檢查
        - 詳細的錯誤處理和日誌
        """
        # keyboard 模組已於頂部載入
        
        # 移除舊的腳本快捷鍵
        for script, info in self._script_hotkey_handlers.items():
            try:
                if "handler" in info:
                    keyboard.remove_hotkey(info["handler"])
            except Exception as ex:
                # 忽略移除失敗
                pass
        self._script_hotkey_handlers.clear()

        # 掃描所有腳本並註冊快捷鍵
        if not os.path.exists(self.script_dir):
            return
        
        scripts = [f for f in os.listdir(self.script_dir) if f.endswith('.json')]
        registered_scripts = 0
        failed_scripts = 0
        
        for script in scripts:
            path = os.path.join(self.script_dir, script)
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                
                # 嘗試從 settings 讀取，如果沒有則從根讀取（兼容舊格式）
                hotkey = ""
                if "settings" in data and "script_hotkey" in data["settings"]:
                    hotkey = data["settings"]["script_hotkey"]
                elif "script_hotkey" in data:
                    hotkey = data["script_hotkey"]
                
                
                if hotkey:
                    # 安全檢查：禁止註冊單一修飾鍵
                    if not self._is_safe_hotkey(hotkey):
                        self.log(f"[跳過] 腳本 '{script}' 含有非法快捷鍵 '{hotkey}'")
                        continue
                    try:
                        # 使用 lambda 捕獲當前的 script 值與 hotkey
                        handler = keyboard.add_hotkey(
                            hotkey,
                            lambda h=hotkey, s=script: self._handle_script_hotkey_wrapper(h, s),
                            suppress=False,
                            trigger_on_release=False
                        )
                        
                        self._script_hotkey_handlers[script] = {
                            "script": script,
                            "hotkey": hotkey,
                            "handler": handler
                        }
                        registered_scripts += 1
                        self.log(f"已註冊腳本快捷鍵: {hotkey} → {script}")
                    except Exception as ex:
                        failed_scripts += 1
                        self.log(f"註冊腳本快捷鍵失敗 ({script}): {ex}")
            except Exception as ex:
                self.log(f"讀取腳本檔案失敗 ({script}): {ex}")
        
        # 總結註冊結果
        if registered_scripts > 0 or failed_scripts > 0:
            self.log(f"[腳本快捷鍵] 註冊完成: 成功 {registered_scripts}, 失敗 {failed_scripts}")

    def _check_hotkey_health(self):
        """
        定期檢查快捷鍵健康狀態並自動修復
        
        功能：
        - 檢測快捷鍵是否仍然有效
        - 自動重新註冊失效的快捷鍵
        - 記錄失敗次數並提示使用者
        
        每30秒執行一次
        """
        try:
            
            # 檢查是否需要重新註冊（如果上次註冊超過5分鐘且有失敗記錄）
            current_time = time.time()
            time_since_last_register = current_time - self._last_hotkey_register_time
            
            # 檢查快捷鍵是否仍然註冊
            hotkeys_ok = True
            
            # 簡單檢查：嘗試獲取已註冊的快捷鍵數量
            if len(self._hotkey_handlers) == 0 and len(self.hotkey_map) > 0:
                # 快捷鍵應該存在但實際上沒有 - 需要重新註冊
                hotkeys_ok = False
                self._hotkey_check_failures += 1
                self.log("️ 檢測到快捷鍵失效，正在自動修復...")
            
            # 如果檢測到問題或距離上次註冊超過10分鐘，重新註冊
            if not hotkeys_ok or time_since_last_register > 600:
                try:
                    # 重新註冊系統快捷鍵
                    self._register_hotkeys()
                    # 重新註冊腳本快捷鍵
                    self._register_script_hotkeys()
                    
                    if not hotkeys_ok:
                        self.log(" 快捷鍵已自動修復")
                        self._hotkey_check_failures = 0  # 重置失敗計數
                except Exception as ex:
                    self.log(f" 快捷鍵修復失敗: {ex}")
                    self._hotkey_check_failures += 1
            
            # 如果連續失敗3次，提示使用者
            if self._hotkey_check_failures >= 3:
                self.log("️ 快捷鍵多次失效，建議重啟程式")
                self._hotkey_check_failures = 0  # 重置計數避免重複提示
            
        except Exception as e:
            # 靜默處理錯誤，避免影響主程式
            pass
        finally:
            # 繼續下一次檢查（每30秒）
            try:
                self.after(30000, self._check_hotkey_health)
            except:
                pass  # 如果視窗已關閉，忽略錯誤

    def _play_script_by_hotkey(self, script):
        """透過快捷鍵觸發腳本執行（使用腳本儲存的參數）"""
        if self.playing or self.recording:
            self.log(f"目前正在錄製或執行中，無法執行腳本：{script}")
            return
        
        path = os.path.join(self.script_dir, script)
        if not os.path.exists(path):
            self.log(f"找不到腳本檔案：{script}")
            return
        
        try:
            # 載入腳本及其設定
            data = sio_load_script(path)
            self.events = data.get("events", [])
            settings = data.get("settings", {})
            
            # 套用腳本的參數設定
            self.speed_var.set(settings.get("speed", "100"))
            self.repeat_var.set(settings.get("repeat", "1"))
            self.repeat_time_var.set(settings.get("repeat_time", "00:00:00"))
            self.repeat_interval_var.set(settings.get("repeat_interval", "00:00:00"))
            self._load_stop_condition(settings)
            self.random_interval_var.set(settings.get("random_interval", False))
            
            # 更新腳本選單顯示
            self.script_var.set(script)
            
            self.log(f"透過快捷鍵載入腳本：{script}")
            
            # 開始執行
            self.play_record()
            
        except Exception as ex:
            self.log(f"載入並執行腳本失敗：{ex}")

    def _update_hotkey_labels(self):
        lang = getattr(self, "actual_language", self.language_var.get())
        lang_map = LANG_MAP.get(lang, LANG_MAP["繁體中文"])
        self.btn_start.config(text=f"{lang_map['開始錄製']} ({self.hotkey_map['start']})")
        self._update_pause_button_label()
        self.btn_stop.config(text=f"{lang_map['停止']} ({self.hotkey_map['stop']})")
        self.btn_play.config(text=f"{lang_map.get('執行', lang_map.get('播放', 'Play'))} ({self.hotkey_map['play']})")
        # MiniMode 按鈕同步更新
        if hasattr(self, "mini_btns") and self.mini_btns:
            for btn, icon, key in self.mini_btns:
                separator = "\u2009" if key == "play" else " "
                btn.config(text=f"{icon}{separator}{self.hotkey_map[key]}")

    def toggle_mini_mode(self):
        # 切換 MiniMode 狀態（參考 ChroLens_Mimic2.5.py 的 TinyMode）
        if not hasattr(self, "mini_mode_on"):
            self.mini_mode_on = False
        if not hasattr(self, "mini_window"):
            self.mini_window = None
        
        self.mini_mode_on = not self.mini_mode_on
        
        if self.mini_mode_on:
            if self.mini_window is None or not self.mini_window.winfo_exists():
                self.mini_window = tb.Toplevel(self)
                self.mini_window.title("ChroLens_Mimic MiniMode")
                self.restore_window_position("mini_geometry", self.mini_window, "810x40")
                self.mini_window.overrideredirect(True)
                self.mini_window.resizable(False, False)
                self.mini_window.attributes("-topmost", True)
                # 設定視窗圖示
                set_window_icon(self.mini_window)
                
                self.mini_btns = []

                def create_mini_group(column):
                    group = tk.Frame(
                        self.mini_window,
                        bg=self.parameter_background,
                        highlightbackground=self.parameter_border,
                        highlightthickness=1,
                        bd=0,
                    )
                    group.grid(row=0, column=column, padx=2, pady=3, sticky="nsew")
                    return group
                
                # 新增倒數Label（多語系）
                lang = self.language_var.get()
                lang_map = LANG_MAP.get(lang, LANG_MAP["繁體中文"])
                countdown_group = create_mini_group(0)
                self.mini_countdown_label = tb.Label(
                    countdown_group,
                    text=f"{lang_map['剩餘']}: 00:00:00",
                    font=("Microsoft JhengHei", 12),
                    foreground="#FF95CA",
                    background=self.parameter_background,
                    width=13,
                )
                self.mini_countdown_label.pack(fill="both", expand=True, padx=5, pady=2)
                
                # 拖曳功能
                self.mini_window.bind("<ButtonPress-1>", self._start_move_mini)
                self.mini_window.bind("<B1-Motion>", self._move_mini)
                
                btn_defs = [
                    ("", "start"),
                    ("", "pause"),
                    ("", "stop"),
                    ("▶︎", "play"),
                    ("⟲", "mini")
                ]
                
                for i, (icon, key) in enumerate(btn_defs):
                    command_map = {
                        "start": "start_record",
                        "pause": "toggle_pause",
                        "stop": "stop_all",
                        "play": "play_record",
                        "mini": "toggle_mini_mode"
                    }
                    button_group = create_mini_group(i + 1)
                    separator = "\u2009" if key == "play" else " "
                    btn = tb.Button(
                        button_group,
                        text=f"{icon}{separator}{self.hotkey_map[key]}",
                        width=7,
                        style="ParameterGroup.TButton",
                        command=getattr(self, command_map[key])
                    )
                    btn.pack(fill="both", expand=True, padx=1, pady=1)
                    self.mini_btns.append((btn, icon, key))
                
                # 添加自動切換勾選框
                auto_group = create_mini_group(len(btn_defs) + 1)
                self.mini_auto_check = tb.Checkbutton(
                    auto_group,
                    text=lang_map["自動切換"],
                    variable=self.auto_mini_var,
                    style="ParameterGroup.TCheckbutton"
                )
                self.mini_auto_check.pack(fill="both", expand=True, padx=1, pady=1)
                
                # 添加 Tooltip
                Tooltip(self.mini_auto_check, lang_map["勾選時，程式錄製/執行將自動轉換"])
                
                self.mini_window.update_idletasks()
                mini_x = self.mini_window.winfo_x()
                mini_y = self.mini_window.winfo_y()
                mini_width = max(self.mini_window.winfo_width(), self.mini_window.winfo_reqwidth())
                mini_height = max(self.mini_window.winfo_height(), self.mini_window.winfo_reqheight())
                self.mini_window.geometry(f"{mini_width}x{mini_height}+{mini_x}+{mini_y}")
                self.mini_window.protocol("WM_DELETE_WINDOW", self._close_mini_mode)
                self.withdraw()
        else:
            self._close_mini_mode()
    
    def _close_mini_mode(self):
        """關閉 MiniMode"""
        if hasattr(self, 'mini_window') and self.mini_window and self.mini_window.winfo_exists():
            self.user_config["mini_geometry"] = self.mini_window.geometry()
            self.save_config()
            self.mini_window.destroy()
        self.mini_window = None
        self.deiconify()
        self.mini_mode_on = False
    
    def _start_move_mini(self, event):
        """開始拖曳 MiniMode 視窗"""
        self._mini_x = event.x
        self._mini_y = event.y
    
    def _move_mini(self, event):
        """拖曳 MiniMode 視窗"""
        if hasattr(self, 'mini_window') and self.mini_window:
            x = self.mini_window.winfo_x() + event.x - self._mini_x
            y = self.mini_window.winfo_y() + event.y - self._mini_y
            self.mini_window.geometry(f"+{x}+{y}")

    def _on_script_combo_click(self, event=None):
        """當點擊腳本下拉選單時，即時重新整理列表"""
        self.refresh_script_list()

    def refresh_script_list(self):
        """重新整理腳本下拉選單內容（去除副檔名顯示）"""
        if not os.path.exists(self.script_dir):
            os.makedirs(self.script_dir)
        scripts = [f for f in os.listdir(self.script_dir) if f.endswith('.json')]
        # 顯示時去除副檔名，但實際儲存時仍使用完整檔名
        labels = get_lang_map(self.actual_language)
        placeholder = "腳本選單" if self.actual_language == "繁體中文" else labels["腳本選單:"]
        group = f"[ {labels['群組播放佇列']} ]"
        display_scripts = [placeholder, group] + [os.path.splitext(f)[0] for f in scripts]
        self.script_combo['values'] = display_scripts
        
        # 若目前選擇的腳本不存在，則清空
        current = self.script_var.get()
        if self._is_script_placeholder(current):
            self.script_var.set(placeholder)
            return
        if current in self._playlist_labels():
            self.script_var.set(group)
            return
        if current.endswith('.json'):
            current_display = os.path.splitext(current)[0]
        else:
            current_display = current
        
        if current_display not in display_scripts:
            self.script_var.set('')
        else:
            self.script_var.set(current_display)

    def refresh_script_listbox(self):
        """重新整理腳本設定區左側列表（顯示檔名、快捷鍵和定時）"""
        try:
            if hasattr(self, "window_target_btn"):
                self.window_target_btn.configure(state="disabled")
            # 清空 Treeview
            for item in self.script_treeview.get_children():
                self.script_treeview.delete(item)
            
            if not os.path.exists(self.script_dir):
                os.makedirs(self.script_dir)
            
            scripts = sorted([f for f in os.listdir(self.script_dir) if f.endswith('.json')])
            
            # 建立顯示列表
            for script_file in scripts:
                # 去除副檔名
                script_name = os.path.splitext(script_file)[0]
                
                # 讀取快捷鍵和定時
                hotkey = ""
                schedule_time = ""
                threshold = ""
                try:
                    path = os.path.join(self.script_dir, script_file)
                    with open(path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                        if "settings" in data:
                            if "script_hotkey" in data["settings"]:
                                hotkey = data["settings"]["script_hotkey"]
                            if "schedule_time" in data["settings"]:
                                schedule_time = data["settings"]["schedule_time"]
                            if "image_recognition_threshold" in data["settings"]:
                                th_val = data["settings"]["image_recognition_threshold"]
                                # 找對應文字
                                thresholds = self._threshold_choices()
                                for opt in thresholds:
                                    if opt.startswith(str(th_val)):
                                        threshold = opt
                                        break
                                if not threshold:
                                    threshold = str(th_val)
                except Exception:
                    pass
                
                # 插入到 Treeview（四欄：名稱、快捷鍵、定時、容錯率）
                self.script_treeview.insert("", "end", values=(
                    script_name, 
                    hotkey if hotkey else "", 
                    schedule_time if schedule_time else "",
                    threshold if threshold else ""
                ))
                
        except Exception as ex:
            self.log(f"重新整理腳本清單失敗: {ex}")

    def show_page(self, idx):
        if idx == 2:
            self.open_visual_editor()
            self.show_page(0)
            return

        for page_index, button in enumerate(self.page_buttons):
            button.configure(bootstyle=PRIMARY if page_index == idx else SECONDARY)

        # 清空內容區
        for widget in self.page_content_frame.winfo_children():
            widget.grid_forget()
            widget.place_forget()
        if idx == 0:
            self.log_page_frame.place(relx=0, rely=0, relwidth=1, relheight=1)
        elif idx == 1:
            self.script_setting_frame.place(relx=0, rely=0, relwidth=1, relheight=1)
            self.refresh_script_listbox()
    def on_script_treeview_select(self, event=None):
        """處理腳本 Treeview 選擇事件"""
        try:
            selection = self.script_treeview.selection()
            if not selection:
                self.window_target_btn.configure(state="disabled")
                return
            
            # 取得選中項目的值
            item = selection[0]
            values = self.script_treeview.item(item, "values")
            if not values:
                self.window_target_btn.configure(state="disabled")
                return

            self.selected_script_line = item
            self.window_target_btn.configure(state="normal")
            
            script_name = values[0]  # 腳本名稱（不含副檔名）
            
            # 加回 .json 副檔名
            script_file = script_name + ".json"
            
            # 更新下拉選單
            self.script_var.set(script_name)  # 下拉選單只顯示名稱
            
            # 載入腳本資訊
            path = os.path.join(self.script_dir, script_file)
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                
                # 顯示快捷鍵
                if "settings" in data:
                    hotkey = data["settings"].get("script_hotkey", "")
                    self.hotkey_capture_var.set(hotkey)
                    
                    # 載入其他設定
                    self.speed_var.set(data["settings"].get("speed", "100"))
                    self.repeat_var.set(data["settings"].get("repeat", "1"))
                    self.repeat_time_var.set(data["settings"].get("repeat_time", "00:00:00"))
                    self.repeat_interval_var.set(data["settings"].get("repeat_interval", "00:00:00"))
                    self._load_stop_condition(data["settings"])
                    self.random_interval_var.set(data["settings"].get("random_interval", False))
                    
                    # 載入容錯率並更新 combobox（避免觸發儲存事件）
                    th_val = data["settings"].get("image_recognition_threshold", 0)
                    self._is_updating_threshold = True
                    found_th = False
                    if th_val > 0:
                        thresholds = self._threshold_choices()
                        for opt in thresholds:
                            if opt.startswith(str(th_val)):
                                self.img_threshold_combo.set(opt)
                                found_th = True
                                break
                    if not found_th:
                        self.img_threshold_combo.set("0.8 (建議值)")
                    self._is_updating_threshold = False
                
                # 載入事件
                self.events = data.get("events", [])
                
            except Exception as ex:
                self.log(f"載入腳本資訊失敗: {ex}")
                self.hotkey_capture_var.set("")
        except Exception as ex:
            self.log(f"處理點擊事件失敗: {ex}")

    def open_selected_script_window_check(self):
        selection = self.script_treeview.selection()
        if not selection:
            self.window_target_btn.configure(state="disabled")
            return
        values = self.script_treeview.item(selection[0], "values")
        if not values:
            return

        script_path = os.path.join(self.script_dir, values[0] + ".json")
        try:
            with open(script_path, "r", encoding="utf-8") as script_file:
                script_data = json.load(script_file)
            settings = script_data.setdefault("settings", {})
        except Exception as error:
            messagebox.showerror("錯誤", f"無法讀取腳本設定：\n{error}")
            return

        if WindowSelectorDialog is None:
            messagebox.showerror("錯誤", "無法載入視窗選擇器模組")
            return

        def on_selected(hwnd, title):
            if not hwnd:
                return

            def show_state_dialog():
                try:
                    current_info = get_window_info(hwnd)
                    if not current_info:
                        raise ValueError("無法取得指定視窗狀態")

                    recorded_info = settings.get("window_info")
                    if not isinstance(recorded_info, dict):
                        if settings.get("window_size"):
                            window_size = tuple(settings["window_size"])
                            recorded_info = {
                                "size": window_size,
                                "position": (0, 0),
                                "dpi_scale": 1.0,
                                "screen_resolution": (1920, 1080),
                                "client_size": window_size,
                            }
                        else:
                            recorded_info = current_info
                        settings["window_info"] = recorded_info

                    settings["target_window"] = title
                    with open(script_path, "w", encoding="utf-8") as script_file:
                        json.dump(script_data, script_file, ensure_ascii=False, indent=2)

                    self.target_hwnd = hwnd
                    self.target_title = title
                    self.recorded_window_info = recorded_info
                    if self.core_recorder and hasattr(self.core_recorder, "set_target_window"):
                        self.core_recorder.set_target_window(hwnd)
                    try:
                        short_title = title[:27] + "..." if len(title) > 30 else title
                        self.target_label.configure(text=f"[{self._ui('目標')}] {short_title}")
                    except Exception:
                        pass

                    choice = self._show_window_state_dialog(recorded_info, current_info, force=True)
                    if choice == "adjust":
                        target_width, target_height = recorded_info["size"]
                        target_x, target_y = recorded_info["position"]
                        win32gui.SetWindowPos(hwnd, 0, target_x, target_y, target_width, target_height, 0x0240)
                except Exception as error:
                    messagebox.showerror("錯誤", f"指定視窗失敗：\n{error}")

            self.after(100, show_state_dialog)

        WindowSelectorDialog(self, on_selected)

    def on_hotkey_entry_key(self, event):
        """強化版快捷鍵捕捉（用於腳本快捷鍵）- v2.8.2 修復版
        
        修復問題：使用者只能設定 alt+按鍵 的組合
        解決方案：正確分離修飾鍵偵測與主按鍵處理
        
        支援：
        - 單獨按鍵：z, F7, F12
        - 組合鍵：alt+z, ctrl+F3, shift+a
        - 多修飾鍵：ctrl+alt+z, ctrl+shift+F5
        """
        # 取得主按鍵名稱
        key_name = event.keysym.lower()
        
        # 修飾鍵映射（用於過濾）
        modifier_keysyms = {
            'shift_l', 'shift_r', 
            'control_l', 'control_r',
            'alt_l', 'alt_r', 'alt_gr',
            'win_l', 'win_r', 'super_l', 'super_r',
            'meta_l', 'meta_r'
        }
        
        # v2.8.3 修復：允許捕捉修飾鍵本身為快捷鍵
        is_modifier = key_name in modifier_keysyms
        
        # 檢測真正按住的修飾鍵
        modifiers = []
        
        # Ctrl 鍵：state bit 2 (0x0004)
        if event.state & 0x0004:
            modifiers.append("ctrl")
        
        # Shift 鍵：state bit 0 (0x0001)
        if event.state & 0x0001:
            modifiers.append("shift")
        
        # Alt 鍵：Windows 上 Alt 是 state bit 17 (0x20000)
        # v2.8.3 修復：移除 0x0008 (Mod1) 避免在某些系統上導致所有按鍵都綁定 Alt
        if event.state & 0x20000:
            modifiers.append("alt")
        
        # Win 鍵：state bit 6 (0x0040)
        if event.state & 0x0040:
            modifiers.append("win")
        
        # 特殊按鍵映射（將 Tkinter keysym 轉為 keyboard 模組格式）
        special_keys = {
            'return': 'enter',
            'prior': 'page_up',
            'next': 'page_down',
            'backspace': 'backspace',
            'delete': 'delete',
            'insert': 'insert',
            'home': 'home',
            'end': 'end',
            'tab': 'tab',
            'escape': 'esc',
            'space': 'space',
            'caps_lock': 'caps_lock',
            'num_lock': 'num_lock',
            'scroll_lock': 'scroll_lock',
            'print': 'print_screen',
            'pause': 'pause',
            'grave': '`',
            'asciitilde': '`',
            'quoteleft': '`',
            'minus': '-',
            'equal': '=',
            'bracketleft': '[',
            'bracketright': ']',
            'backslash': '\\',
            'semicolon': ';',
            'quoteright': "'",
            'apostrophe': "'",
            'comma': ',',
            'period': '.',
            'slash': '/',
        }
        
        # 處理主按鍵
        main_key = None
        
        # 功能鍵 F1-F24
        if key_name.startswith('f') and len(key_name) >= 2 and key_name[1:].isdigit():
            main_key = key_name.upper()  # F1, F12 等大寫
        # 方向鍵
        elif key_name in ('up', 'down', 'left', 'right'):
            main_key = key_name
        # 特殊按鍵
        elif key_name in special_keys:
            main_key = special_keys[key_name]
        # 數字鍵盤
        elif key_name.startswith('kp_'):
            main_key = key_name.replace('kp_', 'num_')
        # 一般按鍵（字母、數字）
        elif len(key_name) == 1 and key_name.isalnum():
            main_key = key_name
        # 修飾鍵處理（當使用者想設定單獨修飾鍵時）
        elif is_modifier:
            if 'control' in key_name: main_key = 'ctrl'
            elif 'alt' in key_name: main_key = 'alt'
            elif 'shift' in key_name: main_key = 'shift'
            elif 'win' in key_name or 'super' in key_name: main_key = 'win'
            else: main_key = key_name.replace('_l', '').replace('_r', '')
        # 其他按鍵
        else:
            main_key = key_name
        
        # 組合最終結果
        if main_key:
            # 按照 ctrl, alt, shift, win 順序排列
            modifier_order = {'ctrl': 0, 'alt': 1, 'shift': 2, 'win': 3}
            modifiers.sort(key=lambda x: modifier_order.get(x, 99))
            
            # 去除重複
            seen = set()
            unique_modifiers = []
            for m in modifiers:
                if m not in seen:
                    seen.add(m)
                    unique_modifiers.append(m)
            
            # 如果主按鍵本身就是修飾鍵，且 modifiers 中已經包含它，則不需要重複顯示
            if is_modifier and main_key in unique_modifiers:
                result = "+".join(unique_modifiers)
            else:
                result_parts = unique_modifiers + [main_key]
                result = "+".join(result_parts)
            
            self.hotkey_capture_var.set(result)
        
        return "break"

    def set_script_hotkey(self):
        """為選中的腳本設定快捷鍵並註冊"""
        script_name = self.script_var.get()
        hotkey = self.hotkey_capture_var.get().strip().lower()
        
        if not script_name or hotkey == "輸入按鍵":
            self.log("請先選擇腳本並輸入有效的快捷鍵。(輸入空白可清除)")
            return
            
        # 安全性檢查
        if not self._is_safe_hotkey(hotkey):
            self.log(f"錯誤：'{hotkey}' 是無效的快捷鍵格式（例如包含空的 '+'）。")
            return
        
        # 確保有 .json 副檔名
        if not script_name.endswith('.json'):
            script_name = script_name + '.json'
        
        path = os.path.join(self.script_dir, script_name)
        
        if not os.path.exists(path):
            self.log(f"找不到腳本檔案：{script_name}")
            return
        
        try:
            # 讀取現有資料
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            
            # 確保有 settings 區塊
            if "settings" not in data:
                data["settings"] = {}
            
            # 儲存快捷鍵到腳本的 settings
            data["settings"]["script_hotkey"] = hotkey
            
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            
            # 重新註冊所有腳本的快捷鍵
            self._register_script_hotkeys()
            
            # 更新列表顯示
            self.refresh_script_listbox()
            
            self.log(f"已設定腳本 {script_name} 的快捷鍵：{hotkey}")
            self.log("提示：按下快捷鍵將使用腳本內儲存的參數直接執行")
        except Exception as ex:
            self.log(f"設定腳本快捷鍵失敗: {ex}")
            self.log(f"錯誤詳情: {traceback.format_exc()}")

    def delete_selected_script(self):
        """刪除選中的腳本（支援多選）"""
        # 從 Treeview 獲取所有選中的項目
        selection = self.script_treeview.selection()
        
        if not selection:
            self.log("請先選擇要刪除的腳本。")
            return
        
        # 收集要刪除的腳本名稱
        scripts_to_delete = []
        for item in selection:
            values = self.script_treeview.item(item, "values")
            if values:
                script_name = values[0]  # 腳本名稱（不含副檔名）
                # 確保有 .json 副檔名
                if not script_name.endswith('.json'):
                    script_file = script_name + '.json'
                else:
                    script_file = script_name
                
                path = os.path.join(self.script_dir, script_file)
                if os.path.exists(path):
                    scripts_to_delete.append((script_name, script_file, path))
        
        if not scripts_to_delete:
            self.log("找不到可刪除的腳本檔案。")
            return
        
        # 確認刪除
        if len(scripts_to_delete) == 1:
            # 單個腳本刪除
            script_name = scripts_to_delete[0][0]
            message = f"確定要刪除腳本「{script_name}」嗎？\n此操作無法復原！"
        else:
            # 多個腳本刪除
            script_list = "\n".join([f"• {s[0]}" for s in scripts_to_delete])
            message = f"確定要刪除以下 {len(scripts_to_delete)} 個腳本嗎？\n\n{script_list}\n\n此操作無法復原！"
        
        dialog = tk.Toplevel(self)
        set_window_icon(dialog)
        dialog.title("確認刪除")
        dialog.resizable(False, False)
        dialog.transient(self)
        result = [False]
        content = tb.Frame(dialog, padding=16)
        content.pack(fill="both", expand=True)
        tb.Label(content, text=message, wraplength=420, justify="left").pack(pady=(0, 14))
        button_frame = tb.Frame(content)
        button_frame.pack(anchor="e")

        def close_confirmation(confirmed=False):
            result[0] = confirmed
            if dialog.winfo_exists():
                dialog.destroy()

        tb.Button(
            button_frame,
            text=self._ui("取消"),
            bootstyle=SECONDARY,
            command=close_confirmation,
            width=10,
        ).pack(side="right", padx=(8, 0))
        tb.Button(
            button_frame,
            text=self._ui("刪除"),
            bootstyle=DANGER,
            command=lambda: close_confirmation(True),
            width=10,
        ).pack(side="right")
        dialog.protocol("WM_DELETE_WINDOW", close_confirmation)
        dialog.bind("<Escape>", lambda _event: close_confirmation())
        dialog.update_idletasks()
        dialog_width = max(360, dialog.winfo_reqwidth())
        dialog_height = dialog.winfo_reqheight()
        x = max(0, self.winfo_x() + (self.winfo_width() - dialog_width) // 2)
        y = max(0, self.winfo_y() + (self.winfo_height() - dialog_height) // 2)
        dialog.geometry(f"{dialog_width}x{dialog_height}+{x}+{y}")
        dialog.grab_set()
        dialog.wait_window()
        result = result[0]
        
        if not result:
            return
        
        # 執行刪除
        deleted_count = 0
        failed_count = 0
        
        for script_name, script_file, path in scripts_to_delete:
            try:
                os.remove(path)
                self.log(f" 已刪除腳本：{script_name}")
                deleted_count += 1
                
                # 取消註冊此腳本的快捷鍵（如果有的話）
                if script_file in self._script_hotkey_handlers:
                    handler_info = self._script_hotkey_handlers[script_file]
                    try:
                        keyboard.remove_hotkey(handler_info.get('handler'))
                    except:
                        pass
                    del self._script_hotkey_handlers[script_file]
                    
            except Exception as ex:
                self.log(f" 刪除腳本失敗 [{script_name}]: {ex}")
                failed_count += 1
        
        # 顯示總結
        if deleted_count > 0:
            self.log(f"[完成] 成功刪除 {deleted_count} 個腳本" + 
                    (f"，{failed_count} 個失敗" if failed_count > 0 else ""))
        
        # 重新整理列表
        self.refresh_script_listbox()
        self.refresh_script_list()
        
        # 清除相關 UI
        self.script_var.set('')
        self.hotkey_capture_var.set('')
        if hasattr(self, 'selected_script_line'):
            self.selected_script_line = None


    def open_visual_editor(self):
        """開啟腳本編輯器"""
        try:
            editor = getattr(self, 'visual_editor_window', None)
            if editor is not None and editor.winfo_exists():
                editor.deiconify()
                editor.focus_force()
                editor.lift()
                self.log("[資訊] 編輯器已開啟,切換至視窗")
                return

            editor_class = _load_visual_script_editor()
            
            # 獲取當前選中的腳本
            script_path = None
            current_script = self.script_var.get()
            if current_script:
                script_path = os.path.join(self.script_dir, f"{current_script}.json")
                if not os.path.exists(script_path):
                    self.log(f"[警告] 找不到腳本檔案: {current_script}.json")
                    script_path = None
            
            self.visual_editor_window = editor_class(self, script_path)
            self.log("[資訊] 已開啟腳本編輯器")
            self.after(100, self._ensure_editor_on_top)
        except Exception as e:
            self.log(f"[錯誤] 無法開啟編輯器：{e}")
            error_detail = traceback.format_exc()
            self.log(f"錯誤詳情: {error_detail}")
            messagebox.showerror("錯誤", f"無法開啟腳本編輯器：\n\n{e}\n\n請查看日誌獲取詳細資訊")

    def _ensure_editor_on_top(self):
        """確保編輯器視窗在最上層"""
        if hasattr(self, 'visual_editor_window') and self.visual_editor_window:
            try:
                self.visual_editor_window.lift()
                self.visual_editor_window.focus_force()
            except:
                pass

    def open_schedule_settings(self):
        """開啟排程設定視窗"""
        # 檢查是否有選中的腳本
        selection = self.script_treeview.selection()
        if not selection:
            self.log("請先選擇一個腳本")
            return
        
        item = selection[0]
        values = self.script_treeview.item(item, "values")
        script_name = values[0]
        script_file = f"{script_name}.json"
        script_path = os.path.join(self.script_dir, script_file)
        
        if not os.path.exists(script_path):
            self.log(f"腳本檔案不存在：{script_file}")
            return
        
        # 讀取現有排程
        current_schedule = ""
        try:
            with open(script_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                if "settings" in data and "schedule_time" in data["settings"]:
                    current_schedule = data["settings"]["schedule_time"]
        except Exception as e:
            self.log(f"讀取腳本失敗：{e}")
            return
        
        # 創建排程設定視窗
        schedule_win = tk.Toplevel(self)
        schedule_win.title(f"設定排程 - {script_name}")
        schedule_win.geometry("500x350")  # 增加尺寸避免按鈕被遮住
        schedule_win.resizable(True, True)  # 允許調整大小
        schedule_win.minsize(450, 320)  # 設定最小尺寸
        schedule_win.grab_set()
        schedule_win.transient(self)
        set_window_icon(schedule_win)  # 設定視窗圖示
        
        # 居中顯示
        schedule_win.update_idletasks()
        x = (schedule_win.winfo_screenwidth() // 2) - (schedule_win.winfo_width() // 2)
        y = (schedule_win.winfo_screenheight() // 2) - (schedule_win.winfo_height() // 2)
        schedule_win.geometry(f"+{x}+{y}")
        
        # 標題
        title_frame = tb.Frame(schedule_win)
        title_frame.pack(fill="x", padx=20, pady=15)
        tb.Label(title_frame, text=f"腳本：{script_name}", 
                font=("Microsoft JhengHei", 12, "bold")).pack(anchor="w")
        
        # 時間選擇框架
        time_frame = tb.Frame(schedule_win)
        time_frame.pack(fill="x", padx=20, pady=10)
        
        tb.Label(time_frame, text=self._ui("執行時間："),
                font=("Microsoft JhengHei", 11)).pack(side="left", padx=5)
        
        # 小時下拉選單
        hour_var = tk.StringVar()
        hour_combo = tb.Combobox(time_frame, textvariable=hour_var, 
                                 values=[f"{i:02d}" for i in range(24)], 
                                 width=5, state="readonly")
        hour_combo.pack(side="left", padx=5)
        
        tb.Label(time_frame, text=":", font=("Microsoft JhengHei", 11)).pack(side="left")
        
        # 分鐘下拉選單
        minute_var = tk.StringVar()
        minute_combo = tb.Combobox(time_frame, textvariable=minute_var,
                                   values=[f"{i:02d}" for i in range(60)],
                                   width=5, state="readonly")
        minute_combo.pack(side="left", padx=5)
        
        # 設定當前值
        if current_schedule:
            try:
                parts = current_schedule.split(":")
                if len(parts) == 2:
                    hour_var.set(parts[0])
                    minute_var.set(parts[1])
                else:
                    hour_var.set("09")
                    minute_var.set("00")
            except:
                hour_var.set("09")
                minute_var.set("00")
        else:
            hour_var.set("09")
            minute_var.set("00")
        
        # 說明文字
        info_frame = tb.Frame(schedule_win)
        info_frame.pack(fill="x", padx=20, pady=10)
        info_text = "設定後，程式將在每天指定時間\n自動執行此腳本"
        tb.Label(info_frame, text=info_text, 
                font=("Microsoft JhengHei", 9), 
                foreground="#666").pack(anchor="w")
        
        # 按鈕框架
        btn_frame = tb.Frame(schedule_win)
        btn_frame.pack(fill="x", padx=20, pady=20)
        
        def save_schedule():
            hour = hour_var.get()
            minute = minute_var.get()
            
            if not hour or not minute:
                self.log("請選擇時間")
                return
            
            schedule_time = f"{hour}:{minute}"
            
            # 儲存到腳本
            try:
                with open(script_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                
                if "settings" not in data:
                    data["settings"] = {}
                
                data["settings"]["schedule_time"] = schedule_time
                
                with open(script_path, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
                
                # 更新排程管理器
                if hasattr(self, 'schedule_manager') and self.schedule_manager:
                    schedule_id = f"script_{script_name}"
                    self.schedule_manager.add_schedule(schedule_id, {
                        'name': script_name,
                        'type': 'daily',
                        'time': f"{hour}:{minute}:00",
                        'script': script_file,
                        'enabled': True,
                        'callback': self._execute_scheduled_script
                    })
                    self.log(f" 已設定排程：{script_name} 每天 {schedule_time}")
                
                # 重新整理列表
                self.refresh_script_listbox()
                schedule_win.destroy()
                
            except Exception as e:
                self.log(f"儲存排程失敗：{e}")
        
        def clear_schedule():
            # 清除排程
            try:
                with open(script_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                
                if "settings" in data and "schedule_time" in data["settings"]:
                    del data["settings"]["schedule_time"]
                
                with open(script_path, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
                
                # 移除排程管理器中的排程
                if hasattr(self, 'schedule_manager') and self.schedule_manager:
                    schedule_id = f"script_{script_name}"
                    self.schedule_manager.remove_schedule(schedule_id)
                    self.log(f" 已清除排程：{script_name}")
                
                # 重新整理列表
                self.refresh_script_listbox()
                schedule_win.destroy()
                
            except Exception as e:
                self.log(f"清除排程失敗：{e}")
        
        tb.Button(btn_frame, text=self._ui("確定"), width=10, bootstyle=SUCCESS,
                 command=save_schedule).pack(side="left", padx=5)
        tb.Button(btn_frame, text=self._ui("清除排程"), bootstyle=WARNING,
                 command=clear_schedule).pack(side="left", padx=5)
        tb.Button(btn_frame, text=self._ui("取消"), width=10, bootstyle=SECONDARY,
                 command=schedule_win.destroy).pack(side="left", padx=5)

    def _load_all_schedules(self):
        """從所有腳本中載入排程設定"""
        if not hasattr(self, 'schedule_manager') or not self.schedule_manager:
            return
        
        try:
            if not os.path.exists(self.script_dir):
                return
            
            scripts = [f for f in os.listdir(self.script_dir) if f.endswith('.json')]
            loaded_count = 0
            
            for script_file in scripts:
                script_path = os.path.join(self.script_dir, script_file)
                try:
                    with open(script_path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    
                    if "settings" in data and "schedule_time" in data["settings"]:
                        schedule_time = data["settings"]["schedule_time"]
                        script_name = os.path.splitext(script_file)[0]
                        schedule_id = f"script_{script_name}"
                        
                        self.schedule_manager.add_schedule(schedule_id, {
                            'name': script_name,
                            'type': 'daily',
                            'time': f"{schedule_time}:00",
                            'script': script_file,
                            'enabled': True,
                            'callback': self._execute_scheduled_script
                        })
                        loaded_count += 1
                        print(f" [系統啟動] 已載入排程: {script_name} @ {schedule_time}")
                except Exception as e:
                    self.log(f"載入排程失敗 ({script_file}): {e}")
            
            if loaded_count > 0:
                self.log(f" [排程系統] 已成功載入 {loaded_count} 個腳本排程")
            else:
                self.log(self._ui("未設定腳本排程"))
        except Exception as e:
            self.log(f"載入排程失敗: {e}")
    
    def _execute_scheduled_script(self, script_file):
        """執行排程腳本的回調函數"""
        try:
            script_path = os.path.join(self.script_dir, script_file)
            if not os.path.exists(script_path):
                self.log(f"排程腳本不存在：{script_file}")
                return
            
            # 載入腳本
            with open(script_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            
            self.events = data.get("events", [])
            self.script_settings = data.get("settings", {})
            
            # 更新 UI 設定（以便執行時使用正確參數）
            if "speed" in self.script_settings:
                self.speed_var.set(str(self.script_settings["speed"]))
            
            if "repeat" in self.script_settings:
                # 支援舊版 loop_count 和新版 repeat
                repeat_val = self.script_settings.get("repeat", self.script_settings.get("loop_count", "1"))
                self.repeat_var.set(str(repeat_val))
            
            if "repeat_interval" in self.script_settings:
                # 支援舊版 interval 和新版 repeat_interval
                interval_val = self.script_settings.get("repeat_interval", self.script_settings.get("interval", "00:00:00"))
                self.repeat_interval_var.set(str(interval_val))

            if "repeat_time" in self.script_settings:
                self.repeat_time_var.set(str(self.script_settings["repeat_time"]))

            self._load_stop_condition(self.script_settings)
            
            if "random_interval" in self.script_settings:
                self.random_interval_var.set(bool(self.script_settings["random_interval"]))
            
            if "mouse_mode" in self.script_settings:
                self.mouse_mode_var.set(bool(self.script_settings["mouse_mode"]))
            
            # 更新下拉選單顯示目前正在執行的腳本名稱
            display_name = os.path.splitext(script_file)[0]
            self.script_var.set(display_name)
            
            self.log(f" [排程執行] 腳本: {script_file}")
            self.log(f" 執行條件: 速度 {self.speed_var.get()}, 重複 {self.repeat_var.get()} 次")
            self.log(f" 載入 {len(self.events)} 筆事件")
            
            # 自動開始執行
            self.after(500, self.play_record)
            
        except Exception as e:
            self.log(f"執行排程腳本失敗：{e}")
            self.log(f"錯誤詳情: {traceback.format_exc()}")

    def select_target_window(self):
        """開啟視窗選擇器，選定後只錄製該視窗內的滑鼠動作"""
        try:
            if WindowSelectorDialog is None:
                self.log(" 視窗選擇器模組不可用，無法選擇視窗。")
                messagebox.showerror("錯誤", "無法載入視窗選擇器模組")
                return

            def on_selected(hwnd, title):
                # 清除先前 highlight
                try:
                    self.clear_window_highlight()
                except Exception:
                    pass
                if not hwnd:
                    # 清除選定
                    self._clear_target_window()
                    return
                # 驗證 hwnd 是否有效
                try:
                    if not win32gui.IsWindow(hwnd) or not win32gui.IsWindowVisible(hwnd):
                        self.log("選取的視窗不可見或不存在。")
                        return
                except Exception:
                    pass
                self.target_hwnd = hwnd
                self.target_title = title
                # 更新 UI 顯示（只顯示文字，不顯示圖示）
                short = title if len(title) <= 30 else title[:27] + "..."
                self.target_label.config(text=f"[{self._ui('目標')}] {short}")
                self._save_target_window_to_current_script(title)
                self.log(f"已選定目標視窗：{title} (hwnd={hwnd})")
                self.log(" 提示：右鍵點擊視窗名稱可取消選擇")
                # 為使用者在畫面上畫出框框提示
                try:
                    self.show_window_highlight(hwnd)
                except Exception:
                    pass
                # 告訴 core_recorder（若支援）只捕捉該 hwnd
                if hasattr(self.core_recorder, 'set_target_window'):
                    self.core_recorder.set_target_window(hwnd)
                try:
                    setattr(self.core_recorder, "target_hwnd", hwnd)
                except Exception:
                    pass

                def ask_strategy():
                    popup = tb.Toplevel(self)
                    popup.title("視窗鎖定確認")
                    set_window_icon(popup)
                    popup.geometry("560x480")
                    popup.minsize(540, 460)
                    popup.resizable(True, True)
                    popup.transient(self)
                    popup.attributes('-topmost', True)
                    popup.update_idletasks()
                    x = self.winfo_x() + (self.winfo_width() // 2) - (560 // 2)
                    y = self.winfo_y() + (self.winfo_height() // 2) - (480 // 2)
                    popup.geometry(f"+{x}+{y}")

                    content = tb.Frame(popup, padding=(18, 14))
                    content.pack(fill="both", expand=True)
                    content.grid_columnconfigure(0, weight=1)
                    tb.Label(
                        content,
                        text=self._ui("目標視窗已鎖定"),
                        font=font_tuple(13, "bold"),
                    ).grid(row=0, column=0, sticky="w")
                    tb.Label(
                        content,
                        text=f"{short}\n背景執行時若視窗失去焦點，請選擇處理方式。",
                        justify="left",
                        wraplength=500,
                    ).grid(row=1, column=0, sticky="ew", pady=(6, 14))
                    
                    options = [
                        "1. Skip-略過該動作",
                        "2. Pause-暫停並等待焦點",
                        "3. Force-強制切換並等待"
                    ]
                    
                    # 讀取舊設定轉換
                    old_val = self.user_config.get("bg_protect_strategy", "3.")
                    if old_val == "skip" or old_val.startswith("1."): def_val = options[0]
                    elif old_val == "pause" or old_val.startswith("2."): def_val = options[1]
                    else: def_val = options[2]
                    
                    strategy_var = tb.StringVar(value=def_val)
                    strategy_frame = tb.Labelframe(content, text=self._ui("失去焦點時的策略"), padding=10)
                    strategy_frame.grid(row=2, column=0, sticky="ew", pady=(0, 10))
                    cb = tb.Combobox(strategy_frame, textvariable=strategy_var, values=options, state="readonly")
                    cb.pack(fill="x")
                    
                    delay_frame = tb.Labelframe(content, text=self._ui("強制切換等待時間"), padding=10)
                    delay_frame.grid(row=3, column=0, sticky="ew")
                    tb.Label(delay_frame, text=self._ui("等待最長時間")).pack(side="left", padx=(0, 6))
                    delay_var = tb.StringVar(value=str(self.user_config.get("bg_protect_delay", "2")))
                    tb.Entry(delay_frame, textvariable=delay_var, width=5, justify="center").pack(side="left")
                    tb.Label(delay_frame, text=self._ui("秒後繼續腳本")).pack(side="left", padx=(6, 0))
                    
                    def on_confirm():
                        selected = strategy_var.get()
                        try:
                            delay_val = float(delay_var.get())
                        except ValueError:
                            delay_val = 2.0
                            
                        self.user_config["bg_protect_strategy"] = selected
                        self.user_config["bg_protect_delay"] = delay_val
                        self.save_config()
                        
                        if hasattr(self.core_recorder, 'bg_protect_strategy'):
                            self.core_recorder.bg_protect_strategy = selected
                        if hasattr(self.core_recorder, 'bg_protect_delay'):
                            self.core_recorder.bg_protect_delay = delay_val
                            
                        self.log(f"已確認策略: {selected}, 等待: {delay_val}s")
                        popup.destroy()
                        
                    actions = tb.Frame(content)
                    actions.grid(row=4, column=0, sticky="ew", pady=(14, 0))
                    tb.Button(actions, text=self._ui("確認並套用"), bootstyle="primary", command=on_confirm).pack(side="right")

                # 延遲一點點呼叫避免跟對話框衝突
                self.after_idle(ask_strategy)

            WindowSelectorDialog(self, on_selected)
        except Exception as e:
            self.log(f"[錯誤] 無法開啟視窗選擇器：{e}")
            self.log(f"錯誤詳情: {traceback.format_exc()}")
            messagebox.showerror("錯誤", f"無法開啟視窗選擇器：\n\n{e}")
    
    def _clear_target_window(self, event=None):
        """清除目標視窗設定（可由右鍵點擊觸發）"""
        self.target_hwnd = None
        self.target_title = None
        self.target_label.config(text="")
        # 告訴 core_recorder 取消視窗限定
        if hasattr(self.core_recorder, 'set_target_window'):
            self.core_recorder.set_target_window(None)
        self._save_target_window_to_current_script("")
        self.log("已清除目標視窗設定")

    def _reset_target_window_state(self):
        try:
            self.clear_window_highlight()
        except Exception:
            pass
        self.target_hwnd = None
        self.target_title = None
        self.target_label.config(text="")
        if self.core_recorder and hasattr(self.core_recorder, "set_target_window"):
            self.core_recorder.set_target_window(None)

    def _save_target_window_to_current_script(self, title):
        script = self.script_var.get().strip()
        if self._is_script_placeholder(script) or self._is_playlist_selected() or script.startswith("["):
            return
        script_file = script if script.endswith(".json") else script + ".json"
        path = os.path.join(self.script_dir, script_file)
        if not os.path.isfile(path):
            return
        try:
            sio_save_script_settings(path, {"target_window": title})
        except Exception as e:
            self.log(f"儲存目標視窗失敗：{e}")

    def _refresh_target_window(self, event=None, show_highlight=True, log=True):
        """重新整理目標視窗（可由左鍵點擊觸發）- 以相同視窗名稱重新指定"""
        if not self.target_title:
            if log:
                self.log("沒有目標視窗可重新整理")
            return
        
        original_title = self.target_title
        if not show_highlight and not log:
            short_title = original_title if len(original_title) <= 30 else original_title[:27] + "..."
            self.target_label.config(text=f"[{self._ui('目標')}] {short_title}")
        if log:
            self.log(f"正在搜尋視窗：{original_title}")
        
        # 搜尋所有可見視窗，找到符合標題的第一個
        found_hwnd = None
        
        def enum_callback(hwnd, _):
            nonlocal found_hwnd
            if found_hwnd:
                return True  # 已經找到，繼續列舉但不處理
            
            try:
                if not win32gui.IsWindowVisible(hwnd):
                    return True
                
                window_text = win32gui.GetWindowText(hwnd)
                if window_text and window_text == original_title:
                    found_hwnd = hwnd
                    return False  # 找到了，停止列舉
            except Exception:
                pass
            return True
        
        try:
            win32gui.EnumWindows(enum_callback, None)
        except Exception as e:
            self.log(f"列舉視窗時發生錯誤：{e}")
        
        if found_hwnd:
            # 更新視窗控制碼
            self.target_hwnd = found_hwnd
            self.target_title = original_title
            if show_highlight or log:
                self.target_label.config(text=f"視窗：{original_title}")
            
            # 通知 core_recorder
            if hasattr(self.core_recorder, 'set_target_window'):
                self.core_recorder.set_target_window(found_hwnd)
            
            if show_highlight:
                self.show_window_highlight(found_hwnd)
            if log:
                self.log(f"已重新指定視窗：{original_title}")
        else:
            if log:
                self.log(f"找不到名為「{original_title}」的視窗，請檢查視窗是否已關閉或更名")

    # 新增：在畫面上以 topmost 無邊框視窗顯示選定視窗的邊框提示
    def show_window_highlight(self, hwnd):
        try:
            rect = win32gui.GetWindowRect(hwnd)
        except Exception:
            return
        l, t, r, b = rect
        w = max(2, r - l)
        h = max(2, b - t)
        # 清除已存在
        self.clear_window_highlight()
        try:
            win = tk.Toplevel(self)
            win.overrideredirect(True)
            win.attributes("-topmost", True)
            # 半透明背景，內側以 frame 畫出 border
            win.attributes("-alpha", 0.5)
            win.geometry(f"{w}x{h}+{l}+{t}")
            # 設定視窗圖示
            set_window_icon(win)
            
            # 設定視窗為 click-through（滑鼠事件穿透）
            hwnd_win = win.winfo_id()
            try:
                # WS_EX_TRANSPARENT = 0x00000020, WS_EX_LAYERED = 0x00080000
                GWL_EXSTYLE = -20
                WS_EX_LAYERED = 0x00080000
                WS_EX_TRANSPARENT = 0x00000020
                style = ctypes.windll.user32.GetWindowLongW(hwnd_win, GWL_EXSTYLE)
                ctypes.windll.user32.SetWindowLongW(hwnd_win, GWL_EXSTYLE, style | WS_EX_LAYERED | WS_EX_TRANSPARENT)
            except Exception:
                pass
            
            # 顯示邊框
            frm = tk.Frame(win, bg="#00ff00", bd=4, relief="solid")
            frm.pack(fill="both", expand=True, padx=2, pady=2)
            
            # 中央顯示提示文字（使用 Canvas 以避免被視窗大小限制）
            canvas = tk.Canvas(frm, bg="#000000", highlightthickness=0)
            canvas.pack(fill="both", expand=True)
            
            # 計算適當的字體大小（根據視窗大小）
            font_size = max(12, min(24, min(w, h) // 20))
            
            # 在 Canvas 上繪製文字（不受視窗大小限制）
            text = " 已設定目標視窗"
            canvas.create_text(
                w // 2, h // 2,
                text=text,
                font=("Microsoft JhengHei", font_size, "bold"),
                fill="#00ff00",
                anchor="center"
            )
            
            self._highlight_win = win
            
            # 2秒後自動清除高亮框
            self.after(2000, self.clear_window_highlight)
        except Exception as ex:
            self._highlight_win = None
            self.log(f"顯示高亮框時發生錯誤: {ex}")

    def clear_window_highlight(self):
        """清除視窗高亮框"""
        w = getattr(self, "_highlight_win", None)
        if w:
            try:
                if w.winfo_exists():
                    w.destroy()
            except Exception:
                pass
            finally:
                self._highlight_win = None

    # ==========================================
    # 群組播放佇列 (Playlist) 相關邏輯
    # ==========================================
    
    def _autosave_playlist(self):
        try:
            path = os.path.join(self.script_dir, "_autosave_playlist.json")
            if not self.playlist_data:
                if os.path.exists(path):
                    os.remove(path)
                return
            group_data = {
                "is_group": True,
                "playlist": self.playlist_data
            }
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(group_data, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def _load_autosaved_playlist(self):
        try:
            path = os.path.join(self.script_dir, "_autosave_playlist.json")
            if os.path.exists(path):
                with open(path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                if data.get("is_group") and isinstance(data.get("playlist"), list):
                    self.playlist_data = data["playlist"]
                    self._update_playlist_ui()
                    self.log("已自動載入上次未完成的播放佇列")
        except Exception:
            pass
            
    def _update_playlist_ui(self):
        # 取得目前語系對照表
        lang = getattr(self, "actual_language", "繁體中文")
        lang_map = LANG_MAP.get(lang, LANG_MAP["繁體中文"])

        for item in self.playlist_tree.get_children():
            self.playlist_tree.delete(item)
            
        for idx, item_data in enumerate(self.playlist_data):
            prefix = "" if item_data.get('enabled', True) else lang_map.get("[已停用] ", "[已停用] ")
            pointer = "▶ " if self._is_playlist_playing and idx == self._current_pl_index else ""
            
            delay_after = item_data.get('delay_after', item_data.get('delay', 0))
            repeats = item_data.get('repeats', 1)
            
            # 動態顯示剩餘次數
            if self._is_playlist_playing and getattr(self, '_current_pl_index', -1) == idx:
                curr_count = getattr(self, '_current_pl_repeat_count', 1)
                repeats_display = f"{max(0, repeats - curr_count + 1)}"
            else:
                repeats_display = str(repeats)
                
            repeat_interval = item_data.get('repeat_interval', 0)
            
            name_disp = item_data['name']
            if name_disp.endswith('.json'):
                name_disp = name_disp[:-5]
                
            full_name = f"{pointer}{idx+1:2d} {prefix}{name_disp}"
            
            tags = ()
            if not item_data.get('enabled', True):
                tags = ('disabled',)
            elif self._is_playlist_playing and idx == self._current_pl_index:
                tags = ('playing',)
                
            self.playlist_tree.insert("", "end", iid=str(idx), values=(full_name, repeats_display, repeat_interval, delay_after), tags=tags)

        playlist_status = (
            lang_map.get("狀態: 群組播放待命", "狀態: 群組播放待命")
            if self.playlist_data
            else lang_map["單一載入"]
        )
        if playlist_status != getattr(self, "_playlist_status_text", None):
            self._playlist_status_text = playlist_status
            status_line = f"[播放佇列狀態] {playlist_status}"
            if getattr(self, "track_mode_var", None) and self.track_mode_var.get():
                self.log_text.configure(state="normal")
                self.log_text.insert("end", f"\n# {status_line}\n")
                self.log_text.configure(state="disabled")
                self.log_text.see("end")
            else:
                self.log(status_line)
            
        if len(self.playlist_data) > 0:
            # 有群組播放佇列時，禁用開始錄製按鈕避免誤觸
            try:
                self.btn_start.config(state="disabled")
            except Exception:
                pass
        else:
            # 佇列清空且未播放時，恢復開始錄製按鈕
            try:
                if not getattr(self, '_is_playlist_playing', False):
                    self.btn_start.config(state="normal")
            except Exception:
                pass
                
        self._autosave_playlist()
        if not getattr(self, '_is_playlist_playing', False) and self._is_playlist_selected():
            self._update_playlist_total_time()

    def pl_load_scripts(self):
        """開啟自訂的加入群組播放清單視窗"""
        # 取得目前語系對照表
        lang = getattr(self, "actual_language", "繁體中文")
        lang_map = LANG_MAP.get(lang, LANG_MAP["繁體中文"])

        try:
            # 確保腳本目錄存在且為絕對路徑
            script_path = os.path.abspath(self.script_dir)
            if not os.path.exists(script_path):
                os.makedirs(script_path)
            
            # 獲取腳本列表
            scripts = sorted([f for f in os.listdir(script_path) if f.endswith('.json') and not f.startswith('群組-')])
            
            # 開啟視窗
            dialog = tk.Toplevel(self)
            dialog.title(lang_map.get("腳本列表", "腳本列表"))
            dialog.geometry("400x600")
            dialog.grab_set()
            dialog.transient(self)
            set_window_icon(dialog)
            
            # 居中
            dialog.update_idletasks()
            x = (dialog.winfo_screenwidth() // 2) - (dialog.winfo_width() // 2)
            y = (dialog.winfo_screenheight() // 2) - (dialog.winfo_height() // 2)
            dialog.geometry(f"+{x}+{y}")
            
            main_frame = tb.Frame(dialog, padding=15)
            main_frame.pack(fill="both", expand=True)
            
            # 標題
            tb.Label(main_frame, text=lang_map.get("請選擇要加入的腳本 (可多選)", "請選擇要加入的腳本 (可多選)"), font=("Microsoft JhengHei", 10, "bold")).pack(anchor="w", pady=(0, 10))
            
            # 搜尋框
            search_frame = tb.Frame(main_frame)
            search_frame.pack(fill="x", pady=(0, 10))
            tb.Label(search_frame, text=lang_map.get("搜尋：", "搜尋："), font=("Microsoft JhengHei", 10)).pack(side="left")
            search_var = tk.StringVar()
            search_entry = tb.Entry(search_frame, textvariable=search_var, font=("Microsoft JhengHei", 10))
            search_entry.pack(side="left", fill="x", expand=True)
            
            # 列表區域 (使用 Frame 包裹以確保佈局穩定)
            list_container = tb.Frame(main_frame)
            list_container.pack(fill="both", expand=True)
            
            listbox = tk.Listbox(
                list_container, 
                font=("Microsoft JhengHei", 11), 
                selectmode="extended", 
                bg="#1e1e1e", 
                fg="#ffffff",
                selectbackground="#007acc",
                borderwidth=0,
                highlightthickness=1,
                highlightbackground="#333333"
            )
            listbox.pack(side="left", fill="both", expand=True)
            
            scrollbar = tb.Scrollbar(list_container, command=listbox.yview)
            scrollbar.pack(side="right", fill="y")
            listbox.config(yscrollcommand=scrollbar.set)
            
            def update_list(*args):
                term = search_var.get().lower()
                listbox.delete(0, tk.END)
                for s in scripts:
                     if term in s.lower():
                        listbox.insert(tk.END, s)
            
            # 監聽搜尋
            search_var.trace_add("write", update_list)
            update_list()
            
            # 按鈕區
            btn_frame = tb.Frame(main_frame)
            btn_frame.pack(fill="x", pady=(15, 0))
            
            def on_confirm():
                selections = listbox.curselection()
                if not selections:
                    dialog.destroy()
                    return
                
                added_count = 0
                for idx in selections:
                    script_name = listbox.get(idx)
                    full_path = os.path.join(script_path, script_name)
                    self.playlist_data.append({
                        'path': full_path,
                        'name': script_name,
                        'enabled': True
                    })
                    added_count += 1
                
                self._update_playlist_ui()
                success_fmt = lang_map.get("已成功加入 {} 個腳本至佇列", "已成功加入 {} 個腳本至佇列")
                self.log(success_fmt.format(added_count))
                dialog.destroy()
            
            # 確認與取消按鈕
            tb.Button(btn_frame, text=lang_map.get(" 確認新增 ", " 確認新增 "), bootstyle="success", command=on_confirm).pack(side="right", padx=(5, 0))
            tb.Button(btn_frame, text=lang_map.get(" 取消 ", " 取消 "), bootstyle="secondary-outline", command=dialog.destroy).pack(side="right")
            
            # 點擊 Enter 也可以確認
            dialog.bind("<Return>", lambda e: on_confirm())
            dialog.bind("<Escape>", lambda e: dialog.destroy())
            
        except Exception as e:
            self.log(f"開啟腳本選擇視窗失敗: {e}")
            if 'dialog' in locals():
                dialog.destroy()
            messagebox.showerror("錯誤", f"無法開啟腳本選擇視窗:\n{e}")



    def pl_clear(self):
        self.playlist_data.clear()
        self._update_playlist_ui()

    def pl_toggle(self):
        selections = self.playlist_tree.selection()
        for iid in selections:
            idx = int(iid)
            self.playlist_data[idx]['enabled'] = not self.playlist_data[idx].get('enabled', True)
        self._update_playlist_ui()
        # 重新選取
        for iid in selections:
            self.playlist_tree.selection_add(iid)
    def pl_save(self):
        if not getattr(self, 'playlist_data', []):
            self.log("[群組] 佇列為空，無須儲存")
            return
        
        default_name = getattr(self, '_current_loaded_playlist_name', "")
        
        import tkinter.simpledialog as simpledialog
        lang_dict = getattr(self, 'lang_map', {})
        title = lang_dict.get("儲存組合", "儲存組合")
        prompt = lang_dict.get("請輸入組合名稱（將自動加上 '群組-' 前綴）：", "請輸入組合名稱（將自動加上 '群組-' 前綴）：")
        name = simpledialog.askstring(title, prompt, initialvalue=default_name, parent=self)
        
        if not name or not name.strip():
            return
            
        name = name.strip()
        self._current_loaded_playlist_name = name
        if not name.startswith("群組-"):
            name = f"群組-{name}"
        if not name.endswith(".json"):
            name += ".json"
            
        path = os.path.join(self.script_dir, name)
        
        import json
        try:
            # 儲存為一個特殊的群組格式
            group_data = {
                "is_group": True,
                "playlist": self.playlist_data
            }
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(group_data, f, ensure_ascii=False, indent=2)
            
            save_success_fmt = lang_dict.get("群組播放佇列已儲存: {}", "群組播放佇列已儲存: {}")
            self.log(save_success_fmt.format(name))
            
            # 強制更新下拉選單
            if hasattr(self, 'refresh_script_list'):
                self.refresh_script_list()
            if hasattr(self, 'refresh_script_listbox'):
                self.refresh_script_listbox()
        except Exception as e:
            fail_fmt = lang_dict.get("儲存失敗", "儲存失敗")
            self.log(f"{fail_fmt}: {e}")

    def pl_move_up(self):
        selections = self.playlist_tree.selection()
        if not selections:
            return
        idx = int(selections[0])
        if idx == 0:
            return
        self.playlist_data[idx - 1], self.playlist_data[idx] = self.playlist_data[idx], self.playlist_data[idx - 1]
        self._is_playlist_modified = True
        self._update_playlist_ui()
        self.playlist_tree.selection_set(str(idx - 1))

    def pl_move_down(self):
        selections = self.playlist_tree.selection()
        if not selections:
            return
        idx = int(selections[0])
        if idx == len(self.playlist_data) - 1:
            return
        self.playlist_data[idx + 1], self.playlist_data[idx] = self.playlist_data[idx], self.playlist_data[idx + 1]
        self._is_playlist_modified = True
        self._update_playlist_ui()
        self.playlist_tree.selection_set(str(idx + 1))

    def pl_drag_start(self, event):
        iid = self.playlist_tree.identify_row(event.y)
        if iid:
            self._drag_start_index = int(iid)
        else:
            self._drag_start_index = None

    def pl_drag_motion(self, event):
        if not hasattr(self, '_drag_start_index') or self._drag_start_index is None:
            return
        iid = self.playlist_tree.identify_row(event.y)
        if not iid:
            return
        current_idx = int(iid)
        if current_idx != self._drag_start_index and 0 <= current_idx < len(self.playlist_data):
            item = self.playlist_data.pop(self._drag_start_index)
            self.playlist_data.insert(current_idx, item)
            self._is_playlist_modified = True
            self._update_playlist_ui()
            self._drag_start_index = current_idx
            self.playlist_tree.selection_set(str(current_idx))

    def pl_drag_end(self, event):
        self._drag_start_index = None
        self._is_playlist_modified = True

    def pl_on_right_click(self, event):
        iid = self.playlist_tree.identify_row(event.y)
        if iid:
            idx = int(iid)
            if 0 <= idx < len(self.playlist_data):
                item_name = self.playlist_data[idx].get('name', '此腳本')
                if messagebox.askyesno("移除腳本", f"確定要從播放佇列中移除 {item_name} 嗎？", parent=self):
                    del self.playlist_data[idx]
                    self._update_playlist_ui()
                    # 儲存最新的佇列
                    self._autosave_playlist()

    def pl_on_double_click(self, event):
        iid = self.playlist_tree.identify_row(event.y)
        if iid:
            idx = int(iid)
            if 0 <= idx < len(self.playlist_data):
                item = self.playlist_data[idx]
                self._show_playlist_config_window(idx, item)

    def _show_playlist_config_window(self, idx, item):
        dialog = tk.Toplevel(self)
        dialog.title("腳本設定")
        dialog.resizable(False, False)
        dialog.grab_set()
        dialog.transient(self)
        try:
            set_window_icon(dialog)
        except:
            pass
            
        def on_dialog_close():
            pos = dialog.geometry().split('+')
            if len(pos) == 3:
                # 儲存 geometry
                self.user_config["group_script_setting_pos"] = f"+{pos[1]}+{pos[2]}"
                self.save_config()
            dialog.destroy()
            
        dialog.protocol("WM_DELETE_WINDOW", on_dialog_close)
        
        main_frame = tk.Frame(
            dialog,
            bg=MIMIC_COLORS["background"],
            highlightbackground=self.parameter_border,
            highlightthickness=1,
            bd=0,
        )
        main_frame.pack(fill="both", expand=True, padx=1, pady=1)
        content_frame = tb.Frame(main_frame, padding=8)
        content_frame.pack(fill="both", expand=True)
        
        # 腳本名稱
        name_disp = item['name']
        if name_disp.endswith('.json'):
            name_disp = name_disp[:-5]
        tb.Label(content_frame, text=f"腳本名稱: {name_disp}", font=font_tuple(10, "bold"), foreground=MIMIC_COLORS["info"]).pack(anchor="w", pady=(0, 6))
        
        # 重複執行次數
        frame_repeats = tb.Frame(content_frame)
        frame_repeats.pack(fill="x", pady=2)
        tb.Label(frame_repeats, text=self._ui("重複執行次數"), width=-15).pack(side="left")
        var_repeats = tk.StringVar(value=str(item.get('repeats', 1)))
        tb.Entry(frame_repeats, textvariable=var_repeats, width=10).pack(side="left")
        
        # 每次重複間隔
        frame_interval = tb.Frame(content_frame)
        frame_interval.pack(fill="x", pady=2)
        tb.Label(frame_interval, text=self._ui("每次重複間隔 (秒):"), width=-15).pack(side="left")
        var_interval = tk.StringVar(value=str(item.get('repeat_interval', 0)))
        tb.Entry(frame_interval, textvariable=var_interval, width=10).pack(side="left")
        
        # 執行完畢後延遲
        frame_delay = tb.Frame(content_frame)
        frame_delay.pack(fill="x", pady=2)
        tb.Label(frame_delay, text=self._ui("執行完畢後延遲 (秒):"), width=-15).pack(side="left")
        # 為了相容舊存檔，若有 delay_after 優先，否則使用 delay
        default_delay = item.get('delay_after', item.get('delay', 0))
        var_delay = tk.StringVar(value=str(default_delay))
        tb.Entry(frame_delay, textvariable=var_delay, width=10).pack(side="left")
        
        def save_config():
            try:
                repeats = int(var_repeats.get())
                interval = int(var_interval.get())
                delay_after = int(var_delay.get())
                
                if repeats < 1:
                    repeats = 1
                if interval < 0:
                    interval = 0
                if delay_after < 0:
                    delay_after = 0
                    
                self.playlist_data[idx]['repeats'] = repeats
                self.playlist_data[idx]['repeat_interval'] = interval
                self.playlist_data[idx]['delay_after'] = delay_after
                # 為了舊存檔相容，也同步寫入 delay
                self.playlist_data[idx]['delay'] = delay_after
                
                self._is_playlist_modified = True
                self._update_playlist_ui()
                dialog.destroy()
            except ValueError:
                self.log("格式錯誤，請輸入整數")
                
        btn_frame = tb.Frame(content_frame)
        btn_frame.pack(fill="x", pady=(6, 0))
        tb.Button(btn_frame, text=self._ui("儲存"), bootstyle="success", command=save_config).pack(side="right", padx=5)
        tb.Button(btn_frame, text=self._ui("取消"), bootstyle="secondary", command=dialog.destroy).pack(side="right")

        dialog.update_idletasks()
        dialog_width = max(450, content_frame.winfo_reqwidth() + 2)
        dialog_height = content_frame.winfo_reqheight() + 2
        dialog.minsize(dialog_width, dialog_height)
        pos = self.user_config.get("group_script_setting_pos")
        if pos and "+" in pos:
            coords = pos.split("+", 1)
            if len(coords) == 2:
                dialog.geometry(f"{dialog_width}x{dialog_height}+{coords[1]}")
        else:
            x = (dialog.winfo_screenwidth() - dialog_width) // 2
            y = (dialog.winfo_screenheight() - dialog_height) // 2
            dialog.geometry(f"{dialog_width}x{dialog_height}+{x}+{y}")

    def pl_sync_all(self):
        """同步設定套用至所有播放佇列腳本"""
        if not self.playlist_data:
            self.log("播放佇列為空，無法同步")
            return
            
        dialog = tk.Toplevel(self)
        dialog.title("同步所有腳本設定")
        dialog.geometry("450x300")
        dialog.grab_set()
        dialog.transient(self)
        try:
            set_window_icon(dialog)
        except:
            pass
            
        dialog.update_idletasks()
        x = (dialog.winfo_screenwidth() // 2) - (dialog.winfo_width() // 2)
        y = (dialog.winfo_screenheight() // 2) - (dialog.winfo_height() // 2)
        dialog.geometry(f"+{x}+{y}")
        
        main_frame = tb.Frame(dialog, padding=20)
        main_frame.pack(fill="both", expand=True)
        
        tb.Label(main_frame, text=self._ui("批次同步設定至所有腳本"), font=("Microsoft JhengHei", 12, "bold"), foreground="#00aaff").pack(anchor="w", pady=(0, 15))
        
        # 重複執行次數
        frame_repeats = tb.Frame(main_frame)
        frame_repeats.pack(fill="x", pady=5)
        var_sync_repeats = tk.BooleanVar(value=True)
        tb.Checkbutton(frame_repeats, variable=var_sync_repeats, bootstyle="round-toggle").pack(side="left", padx=(0, 10))
        tb.Label(frame_repeats, text=self._ui("重複執行次數"), width=-15).pack(side="left")
        var_repeats = tk.StringVar(value=getattr(self, '_last_sync_repeats', "1"))
        tb.Entry(frame_repeats, textvariable=var_repeats, width=10).pack(side="left")
        
        # 每次重複間隔
        frame_interval = tb.Frame(main_frame)
        frame_interval.pack(fill="x", pady=5)
        var_sync_interval = tk.BooleanVar(value=True)
        tb.Checkbutton(frame_interval, variable=var_sync_interval, bootstyle="round-toggle").pack(side="left", padx=(0, 10))
        tb.Label(frame_interval, text=self._ui("每次重複間隔 (秒):"), width=-15).pack(side="left")
        var_interval = tk.StringVar(value=getattr(self, '_last_sync_interval', "0"))
        tb.Entry(frame_interval, textvariable=var_interval, width=10).pack(side="left")
        
        # 執行完畢後延遲
        frame_delay = tb.Frame(main_frame)
        frame_delay.pack(fill="x", pady=5)
        var_sync_delay = tk.BooleanVar(value=True)
        tb.Checkbutton(frame_delay, variable=var_sync_delay, bootstyle="round-toggle").pack(side="left", padx=(0, 10))
        tb.Label(frame_delay, text=self._ui("執行完畢後延遲 (秒):"), width=-15).pack(side="left")
        var_delay = tk.StringVar(value=getattr(self, '_last_sync_delay', "0"))
        tb.Entry(frame_delay, textvariable=var_delay, width=10).pack(side="left")
        
        def save_config():
            try:
                repeats = int(var_repeats.get())
                interval = int(var_interval.get())
                delay_after = int(var_delay.get())
                
                if repeats < 1:
                    repeats = 1
                if interval < 0:
                    interval = 0
                if delay_after < 0:
                    delay_after = 0
                    
                for idx in range(len(self.playlist_data)):
                    if var_sync_repeats.get():
                        self.playlist_data[idx]['repeats'] = repeats
                    if var_sync_interval.get():
                        self.playlist_data[idx]['repeat_interval'] = interval
                    if var_sync_delay.get():
                        self.playlist_data[idx]['delay_after'] = delay_after
                        self.playlist_data[idx]['delay'] = delay_after
                
                self._is_playlist_modified = True
                self._update_playlist_ui()
                self.log("已同步設定至所有佇列腳本")
                dialog.destroy()
            except ValueError:
                self.log("格式錯誤，請輸入整數")
                
        btn_frame = tb.Frame(main_frame)
        btn_frame.pack(fill="x", pady=(15, 0))
        tb.Button(btn_frame, text=self._ui("儲存同步"), bootstyle="success", command=save_config).pack(side="right", padx=5)
        tb.Button(btn_frame, text=self._ui("取消"), bootstyle="secondary", command=dialog.destroy).pack(side="right")

    def skip_current_script(self):
        """跳過目前正在執行的佇列腳本，直接執行下一個"""
        if not self._is_playlist_playing or not self.playing:
            self.log("目前未在群組播放中，無法跳過。")
            return
        
        self.log(f"[{format_time(time.time())}] 使用者要求跳過目前腳本...")
        
        # 停止當前核心播放器
        if hasattr(self.core_recorder, 'stop'):
            self.core_recorder.stop()
        
        # _update_play_time 會偵測到停止並自動調用 _play_next_in_playlist
        # 但為了即時性，我們可以直接排程觸發
        self.after(100, self._play_next_in_playlist)

# ====== 設定檔讀寫 ======
CONFIG_FILE = os.path.join(_dir, "user_config.json")

def load_user_config():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    # 首次開啟才預設繁體中文
    return {

        "skin": "darkly",
        "last_script": "",
        "repeat": "1",
        "speed": "100",  # 預設100
        "script_dir": SCRIPTS_DIR,
        "language": "繁體中文"
    }

def save_user_config(config):
    try:
        temp_path = CONFIG_FILE + ".tmp"
        with open(temp_path, "w", encoding="utf-8") as f:
            json.dump(config, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp_path, CONFIG_FILE)
    except Exception:
        pass

def format_time(ts):
    """將 timestamp 轉為 HH:MM:SS 字串"""
    return datetime.datetime.fromtimestamp(ts).strftime("%H:%M:%S")





if __name__ == "__main__":
    # 🔧 PyInstaller 支援：必須在主程式入口呼叫 freeze_support()
    # 這是因為 YOLO (ultralytics) 和其他模組可能使用 multiprocessing
    multiprocessing.freeze_support()
    
    # 正常啟動主程式
    update_ready_path = os.environ.pop("MIMIC_UPDATE_READY_PATH", "")
    app = RecorderApp()
    if update_ready_path:
        from utils.version_manager import report_updated_app_ready
        app.after_idle(report_updated_app_ready, update_ready_path, VERSION, app.log)
    app.mainloop()
