# -*- coding: utf-8 -*-
"""
ChroLens 文字指令式腳本編輯器
將JSON事件轉換為簡單的文字指令格式

強化功能：
- 正確處理空白行和僅包含空白字符的行，不影響腳本轉換
- 支援使用者在指令之間添加空行以提高可讀性
"""

import tkinter as tk
import ttkbootstrap as tb
from tkinter import ttk, messagebox, scrolledtext, simpledialog, filedialog
from tkinter import font as tkfont
import json
import os
import queue
from utils.db_manager import GalleryDBManager
from utils.image_paths import ImageReferenceIndex, normalize_image_reference, resolve_image_path
from ui.font_utils import LINE_SEED_FONT_LOADED, font_tuple

import re
import sys
import time
from urllib.parse import quote, unquote
from typing import List, Dict, Any, Tuple
from PIL import Image, ImageGrab, ImageTk

# 優化：引入更快的螢幕截圖庫
try:
    import mss
    import numpy as np
    MSS_AVAILABLE = True
except ImportError:
    MSS_AVAILABLE = False

from utils.utils import apply_mimic_window_style, set_window_icon, MIMIC_COLORS


def _apply_mimic_control_style(root):
    style = ttk.Style(root)
    style.configure("TButton", font=font_tuple(9), borderwidth=1)

    def apply(widget):
        try:
            if isinstance(widget, ttk.Button):
                button_style = widget.cget("style") or "TButton"
                style.configure(button_style, font=font_tuple(9), borderwidth=1)
            elif isinstance(widget, tk.Button):
                widget.configure(
                    font=font_tuple(9),
                    bd=1,
                    relief="flat",
                    highlightthickness=0,
                    padx=6,
                    pady=2,
                )
            elif widget.winfo_class() in {"Frame", "Labelframe"}:
                if int(widget.cget("bd")) > 1:
                    widget.configure(bd=1)
        except (tk.TclError, TypeError, ValueError):
            pass

        for child in widget.winfo_children():
            apply(child)

    apply(root)


# ========== 智能軌跡過濾器 (v1.0) ==========
# 用於壓縮大量滑鼠軌跡事件，同時保留拖曳操作的完整性

def filter_mouse_trajectory(events, threshold=5, time_threshold=0.1):
    """
    智能過濾滑鼠軌跡，減少檔案大小並提升效能
    
    保留規則：
    1. 所有非移動事件（點擊、鍵盤等）
    2. 拖曳操作的完整軌跡（點擊按下 → 移動 → 點擊放開）
    3. 軌跡的起點和終點
    4. 方向改變超過閾值的轉折點
    5. 時間間隔超過閾值的點
    
    :param events: 原始事件列表
    :param threshold: 方向改變閾值（像素）
    :param time_threshold: 時間間隔閾值（秒）
    :return: 過濾後的事件列表
    """
    if not events:
        return []
    
    filtered = []
    last_move = None
    last_direction = None
    is_dragging = False  # 追蹤是否正在拖曳
    drag_start_index = None  # 拖曳開始的索引
    pending_moves = []  # 暫存拖曳期間的移動事件
    
    for i, event in enumerate(events):
        event_type = event.get('type')
        event_name = event.get('event')
        
        # === 1. 處理滑鼠按下事件 ===
        if event_type == 'mouse' and event_name == 'down':
            filtered.append(event)
            is_dragging = True  # 開始追蹤拖曳
            drag_start_index = len(filtered) - 1
            pending_moves = []  # 清空暫存
            last_move = event
            continue
        
        # === 2. 處理滑鼠放開事件 ===
        if event_type == 'mouse' and event_name == 'up':
            # 如果正在拖曳，保留所有暫存的移動事件
            if is_dragging and pending_moves:
                filtered.extend(pending_moves)
                pending_moves = []
            
            filtered.append(event)
            is_dragging = False
            drag_start_index = None
            last_move = event
            continue
        
        # === 3. 處理滑鼠移動事件 ===
        if event_type == 'mouse' and event_name == 'move':
            # 如果正在拖曳，暫存所有移動事件（稍後決定是否保留）
            if is_dragging:
                pending_moves.append(event)
                last_move = event
                continue
            
            # 非拖曳狀態：應用智能過濾
            # 保留第一個移動事件
            if last_move is None or last_move.get('event') != 'move':
                filtered.append(event)
                last_move = event
                last_direction = None
                continue
            
            # 計算方向變化
            dx = event.get('x', 0) - last_move.get('x', 0)
            dy = event.get('y', 0) - last_move.get('y', 0)
            current_direction = (dx, dy)
            
            # 保留方向改變明顯的點
            if last_direction and (
                abs(dx - last_direction[0]) > threshold or
                abs(dy - last_direction[1]) > threshold
            ):
                filtered.append(event)
                last_move = event
                last_direction = current_direction
                continue
            
            # 保留時間間隔大的點
            if event.get('time', 0) - last_move.get('time', 0) > time_threshold:
                filtered.append(event)
                last_move = event
                last_direction = current_direction
                continue
            
            # 保留最後一個移動事件（檢查下一個事件）
            if i == len(events) - 1 or events[i + 1].get('event') != 'move':
                filtered.append(event)
                last_move = event
                last_direction = current_direction
                continue
            
            # 更新方向但不保留此點
            if last_direction is None:
                last_direction = current_direction
            continue
        
        # === 4. 保留所有其他事件（鍵盤、滾輪等） ===
        filtered.append(event)
        last_move = None  # 重置移動追蹤
    
    return filtered


# ========== v2.7.7 腳本格式自動轉換器 ==========
# 將舊格式 (T=0s000) 自動轉換為新格式 (間隔模式)

def convert_old_format_to_new(text_script: str):
    """
    將舊格式腳本自動轉換為新格式（v2.7.7）
    
    舊格式: >按下7, 延遲50ms, T=0s000
           >延遲1000ms, T=0s050
    新格式: >按下7,1050ms  (包含動作延遲 + 間隔時間)
    
    :param text_script: 原始文字腳本
    :return: (轉換後的腳本, 是否進行了轉換)
    """
    # 檢查是否為舊格式（包含 T= 時間戳）
    if not re.search(r'T=\d+s\d+', text_script):
        return text_script, False
    
    lines = text_script.split('\n')
    new_lines = []
    last_timestamp = 0  # 上一個動作的時間戳（毫秒）
    
    for line in lines:
        stripped = line.strip()
        
        # 空行直接保留
        if not stripped:
            new_lines.append(line)
            continue
        
        # 匹配舊格式: >動作, 延遲XXms, T=Xs000
        old_format_match = re.match(
            r'^(>.*?),\s*延遲(\d+)ms,\s*T=(\d+)s(\d+)',
            stripped
        )
        
        if old_format_match:
            action = old_format_match.group(1).strip()
            delay_ms = int(old_format_match.group(2))
            time_s = int(old_format_match.group(3))
            time_ms = int(old_format_match.group(4))
            
            # 計算該動作的絕對時間 (基於 T=)
            current_abs_time = time_s * 1000 + time_ms
            
            # 計算間隔時間：
            # 在舊格式概念中，T= 是該動作「開始」的時間。
            # 而間隔是指「上一個動作結束」到「這個動作開始」的時間。
            # 但舊格式的 T= 其實是累積時間，包含所有之前的延遲。
            # 簡化邏輯：
            # 第一個動作的間隔 = T值
            # 後續動作的間隔 = (當前T - 上一個T) - 上一個動作的延遲 ? 
            # 不，舊系統是： 動作 -> 延遲 -> 下一個動作
            # T=0s000 (第一個動作) -> 延遲50ms
            # T=0s050 (第二個動作)
            # 所以 T(n) = T(n-1) + Delay(n-1) ?
            # 如果是這樣，那 T(n) - T(n-1) 等於上一步的延遲，這就沒有額外間隔了。
            
            # 但新格式是：動作, 間隔(等待這個動作執行的時間)
            # 或 動作, 延遲(這個動作之後等待的時間)
            
            # 根據註解：新格式: >動作,總時間(動作延遲+間隔)
            # 讓我們保持簡單：保留既有的延遲參數作為該動作的屬性。
            new_lines.append(f'{action},{delay_ms}ms')
            
        else:
            # 嘗試匹配沒有延遲參數的格式: >動作, T=XsXXX
            match_no_delay = re.match(
                r'^(>.*?),\s*T=(\d+)s(\d+)',
                stripped
            )
            if match_no_delay:
                action = match_no_delay.group(1).strip()
                # 預設無延遲
                new_lines.append(f'{action}')
            else:
                new_lines.append(line)
    
    return '\n'.join(new_lines), True


# ========== PCB 風格布線器 (v11 - GitHub Actions 風格) ==========
# 用於圖形模式的線路碰撞偵測和路徑計算

PCB_COLORS = {
    "main": "#30363d",      # GitHub Actions 風格 - 主連線灰色
    "inactive": "#484f58",  # 無作用節點的連線用深灰色
    "success": "#3fb950",   # 成功 - 綠色
    "failure": "#f85149",   # 失敗 - 紅色
    "loop": "#58a6ff",      # 迴圈 - 藍色
    "fork": "#56d364",      # 並行分叉 - 亮綠色
    "parallel": "#a371f7",  # 並行執行緒 - 紫色
    "background": "#0d1117", # GitHub 深色背景
    "card": "#161b22",      # 卡片背景
    "text": "#c9d1d9",       # 文字顏色
    "border": "#30363d",    # 邊框顏色
}

PCB_LINE_WIDTH = 1
PCB_GRID_SIZE = 10
PCB_GRAY_COLOR = "#30363d"
PCB_CORNER_RADIUS = 12  # 圓角半徑


def create_rounded_rect(canvas, x1, y1, x2, y2, radius=12, **kwargs):
    """
    在 Canvas 上繪製圓角矩形
    
    使用 Bézier 曲線近似圓角
    """
    points = [
        x1 + radius, y1,           # 上邊起點
        x2 - radius, y1,           # 上邊終點
        x2, y1,                    # 右上角控制點
        x2, y1 + radius,           # 右邊起點
        x2, y2 - radius,           # 右邊終點
        x2, y2,                    # 右下角控制點
        x2 - radius, y2,           # 下邊起點
        x1 + radius, y2,           # 下邊終點
        x1, y2,                    # 左下角控制點
        x1, y2 - radius,           # 左邊起點
        x1, y1 + radius,           # 左邊終點
        x1, y1,                    # 左上角控制點
        x1 + radius, y1,           # 回到起點
    ]
    return canvas.create_polygon(points, smooth=True, **kwargs)



class GlobalRouter:
    """全域碰撞偵測布線器 - PCB 風格 (v2.8.3: 支援視覺縮放)"""
    
    def __init__(self, nodes, scale=1.0):
        self.nodes = nodes
        self.scale = scale
        # 基於縮放比例動態調整網格
        self.grid_size = max(2, int(PCB_GRID_SIZE * scale))
        self.h_segments = {}
        self.v_segments = {}
        self.label_rects = []
        self.node_rects = []
        self.line_count = 0
        self._mark_nodes_as_blocked()
    
    def _mark_nodes_as_blocked(self):
        self.node_rects = []
        #  Padding 隨比例縮放
        padding = 4 * self.scale
        for node in self.nodes:
            # 使用 .get 以防寬高度缺失
            w = node.get("width", 150)
            h = node.get("height", 36)
            self.node_rects.append({
                "x1": node["x"] - padding,
                "y1": node["y"] - padding,
                "x2": node["x"] + w + padding,
                "y2": node["y"] + h + padding,
            })
    
    def _snap(self, val):
        return round(val / self.grid_size) * self.grid_size
    
    def _is_h_free(self, y, x1, x2, check_nodes=True, from_node_idx=None, to_node_idx=None):
        y_key = self._snap(y)
        x1, x2 = min(x1, x2), max(x1, x2)
        safe_dist = 5 * self.scale
        
        if y_key in self.h_segments:
            for sx1, sx2, _ in self.h_segments[y_key]:
                if not (x2 <= sx1 - safe_dist or x1 >= sx2 + safe_dist):
                    return False
        
        if check_nodes:
            for i, rect in enumerate(self.node_rects):
                if from_node_idx is not None and i == from_node_idx: continue
                if to_node_idx is not None and i == to_node_idx: continue
                if rect["y1"] <= y <= rect["y2"]:
                    if not (x2 <= rect["x1"] or x1 >= rect["x2"]):
                        return False
        return True
    
    def _is_v_free(self, x, y1, y2, check_nodes=True, from_node_idx=None, to_node_idx=None):
        x_key = self._snap(x)
        y1, y2 = min(y1, y2), max(y1, y2)
        safe_dist = 5 * self.scale
        
        if x_key in self.v_segments:
            for sy1, sy2, _ in self.v_segments[x_key]:
                if not (y2 <= sy1 - safe_dist or y1 >= sy2 + safe_dist):
                    return False
        
        if check_nodes:
            for i, rect in enumerate(self.node_rects):
                if from_node_idx is not None and i == from_node_idx: continue
                if to_node_idx is not None and i == to_node_idx: continue
                if rect["x1"] <= x <= rect["x2"]:
                    if not (y2 <= rect["y1"] or y1 >= rect["y2"]):
                        return False
        return True
    
    def _can_direct_connect(self, x1, y1, x2, y2, from_idx, to_idx):
        min_x, max_x = min(x1, x2), max(x1, x2)
        for i, rect in enumerate(self.node_rects):
            if i == from_idx or i == to_idx: continue
            if rect["x1"] < max_x and rect["x2"] > min_x:
                if rect["y1"] <= y1 <= rect["y2"]:
                    return False
        return True
    
    def _is_label_pos_free(self, x, y, w=30, h=16):
        w, h = w * self.scale, h * self.scale
        for rect in self.label_rects:
            if not (x + w < rect["x1"] or x - w > rect["x2"] or
                    y + h < rect["y1"] or y - h > rect["y2"]):
                return False
        for rect in self.node_rects:
            if not (x + w < rect["x1"] or x - w > rect["x2"] or
                    y + h < rect["y1"] or y - h > rect["y2"]):
                return False
        return True
    
    def find_label_position(self, path):
        scale_off20 = 20 * self.scale
        scale_off10 = 10 * self.scale
        
        for i in range(len(path)):
            x, y = path[i]
            for offset_y in [0, -scale_off20, scale_off20]:
                test_y = y + offset_y
                if self._is_label_pos_free(x, test_y):
                    self.label_rects.append({"x1": x - scale_off20, "y1": test_y - scale_off10, "x2": x + scale_off20, "y2": test_y + scale_off10})
                    return (x, test_y)
        mid = len(path) // 2
        return path[mid] if path else (0, 0)
    
    def _mark_used(self, path, line_id):
        for i in range(len(path) - 1):
            x1, y1 = path[i]
            x2, y2 = path[i + 1]
            if abs(y2 - y1) < 2:
                y_key = self._snap(y1)
                if y_key not in self.h_segments: self.h_segments[y_key] = []
                self.h_segments[y_key].append((min(x1, x2), max(x1, x2), line_id))
            elif abs(x2 - x1) < 2:
                x_key = self._snap(x1)
                if x_key not in self.v_segments: self.v_segments[x_key] = []
                self.v_segments[x_key].append((min(y1, y2), max(y1, y2), line_id))
    
    def _find_h_channel(self, base_y, x1, x2, direction=1):
        for offset in range(0, int(400 * self.scale), self.grid_size):
            test_y = base_y + offset * direction
            if self._is_h_free(test_y, x1, x2):
                return test_y
        return base_y + (250 * self.scale) * direction
    
    def _find_v_channel(self, base_x, y1, y2, direction=1):
        for offset in range(0, int(400 * self.scale), self.grid_size):
            test_x = base_x + offset * direction
            if self._is_v_free(test_x, y1, y2):
                return test_x
        return base_x + (250 * self.scale) * direction
    
    def route(self, from_node, to_node, path_type, from_idx=None, to_idx=None):
        self.line_count += 1
        
        #  使用即時縮放後的寬高 (使用 .get 確保安全)
        fw = from_node.get("width", 150)
        fh = from_node.get("height", 36)
        tw = to_node.get("width", 150)
        th = to_node.get("height", 36)
        
        x1 = from_node["x"] + fw
        y1 = from_node["y"] + fh // 2
        x2 = to_node["x"]
        y2 = to_node["y"] + th // 2
        
        path = [(x1, y1)]
        dx = x2 - x1
        off15 = 15 * self.scale
        off20 = 20 * self.scale
        
        # 1. 向右發展的情形
        if dx > 0:
            # 如果在同一行，嘗試直線連接
            if from_node.get("row") == to_node.get("row") and self._can_direct_connect(x1, y1, x2, y2, from_idx, to_idx):
                path.append((x2, y1))
            else:
                # 不同行或有障礙，使用三段式佈線 (H-V-H)
                # 分叉 (fork) 類型通常需要更早的轉折，讓視覺更像分支
                split_ratio = 0.3 if path_type == "fork" else 0.5
                mid_x = x1 + dx * split_ratio
                
                path.append((mid_x, y1))
                path.append((mid_x, y2))
                path.append((x2, y2))
        
        # 2. 向左發展的情形 (重試或跳轉)
        elif dx <= 0:
            off30 = 30 * self.scale
            off40 = 40 * self.scale
            off50 = 50 * self.scale
            
            if path_type == "loop":
                top_y = min(n["y"] for n in self.nodes) - off50
                channel_y = self._find_h_channel(top_y, min(x1, x2) - off30, max(x1, x2) + off30, -1)
            elif path_type == "failure":
                bottom_y = max(n["y"] + n.get("height", 36) for n in self.nodes) + off50
                channel_y = self._find_h_channel(bottom_y, min(x1, x2) - off30, max(x1, x2) + off30, 1)
            else:
                channel_y = self._find_h_channel(min(n["y"] for n in self.nodes) - off40, min(x1, x2) - off30, max(x1, x2) + off30, -1)
            
            exit_x = x1 + off20
            entry_x = x2 - off20
            path.append((exit_x, y1))
            path.append((exit_x, channel_y))
            path.append((entry_x, channel_y))
            path.append((entry_x, y2))
            path.append((x2, y2))
        
        # 3. 垂直發展的情形 (罕見)
        else:
            path.append((x2, y2))
            
        return path


class RelativeMoveDistanceTool(tk.Toplevel):
    """相對移動距離測量工具 (覆蓋全螢幕的透明 UI)"""
    def __init__(self, parent, callback):
        super().__init__(parent)
        self.parent = parent
        self.callback = callback
        
        self.title("相對移動距離測量")
        self.attributes('-fullscreen', True)
        self.attributes('-topmost', True)
        self.configure(cursor="crosshair")
        
        # 截取螢幕並調暗
        self.screenshot = None
        try:
            if MSS_AVAILABLE:
                with mss.mss() as sct:
                    monitor = sct.monitors[1]
                    sct_img = sct.grab(monitor)
                    img = Image.frombytes("RGB", sct_img.size, sct_img.bgra, "raw", "BGRX")
            else:
                img = ImageGrab.grab()
                
            dim_layer = Image.new('RGBA', img.size, (0, 0, 0, 128))
            img = img.convert('RGBA')
            img = Image.alpha_composite(img, dim_layer)
            self.screenshot = ImageTk.PhotoImage(img)
        except Exception as e:
            print(f"截圖失敗: {e}")
            
        self.canvas = tk.Canvas(self, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        
        if self.screenshot:
            self.canvas.create_image(0, 0, image=self.screenshot, anchor="nw")
            
        self.start_x = None
        self.start_y = None
        self.end_x = None
        self.end_y = None
        
        self.shift_pressed = False
        
        self.bind("<Button-1>", self.on_click)
        self.bind("<Motion>", self.on_mouse_move)
        self.bind("<KeyPress-Shift_L>", self.on_shift_press)
        self.bind("<KeyRelease-Shift_L>", self.on_shift_release)
        self.bind("<KeyPress-Shift_R>", self.on_shift_press)
        self.bind("<KeyRelease-Shift_R>", self.on_shift_release)
        self.bind("<Return>", self.on_enter)
        self.bind("<KP_Enter>", self.on_enter)
        self.bind("<Escape>", self.on_escape)
        
        self.canvas.bind("<Return>", self.on_enter)
        self.canvas.bind("<KP_Enter>", self.on_enter)
        
        self.update_instruction_text("請點擊左鍵設定起點 (按 Esc 取消)")
        
        self.focus_force()

    def update_instruction_text(self, text):
        self.canvas.delete("instruction")
        self.canvas.delete("instruction_shadow")
        w = self.winfo_screenwidth()
        
        # 陰影
        self.canvas.create_text(
            w // 2 + 2, 52,
            text=text,
            font=font_tuple(24, "bold"),
            fill="black",
            tags="instruction_shadow"
        )
        # 主文字
        self.canvas.create_text(
            w // 2, 50,
            text=text,
            font=font_tuple(24, "bold"),
            fill="white",
            tags="instruction"
        )
        
    def on_shift_press(self, event):
        self.shift_pressed = True
        self._update_line(event.x, event.y)
        
    def on_shift_release(self, event):
        self.shift_pressed = False
        self._update_line(event.x, event.y)
        
    def _apply_shift_constraint(self, cx, cy):
        if self.start_x is None or self.start_y is None:
            return cx, cy
            
        dx = cx - self.start_x
        dy = cy - self.start_y
        
        if abs(dx) > 2 * abs(dy):
            return cx, self.start_y
        elif abs(dy) > 2 * abs(dx):
            return self.start_x, cy
        else:
            import math
            dist = max(abs(dx), abs(dy))
            new_dx = math.copysign(dist, dx) if dx != 0 else dist
            new_dy = math.copysign(dist, dy) if dy != 0 else dist
            return self.start_x + int(new_dx), self.start_y + int(new_dy)

    def _update_line(self, x, y):
        if self.start_x is not None and self.end_x is None:
            cx, cy = x, y
            if self.shift_pressed:
                cx, cy = self._apply_shift_constraint(cx, cy)
                
            self.canvas.delete("temp_line")
            self.canvas.create_line(
                self.start_x, self.start_y, cx, cy,
                fill="#FF5722", width=3, arrow=tk.LAST, tags="temp_line"
            )
            
            self.canvas.delete("distance_text")
            self.canvas.delete("distance_text_shadow")
            
            dx = cx - self.start_x
            dy = cy - self.start_y
            dist_text = f"dx: {dx}, dy: {dy}"
            
            self.canvas.create_text(
                cx + 12, cy + 12,
                text=dist_text,
                font=font_tuple(14, "bold", monospace=True),
                fill="black",
                tags="distance_text_shadow",
                anchor="nw"
            )
            self.canvas.create_text(
                cx + 10, cy + 10,
                text=dist_text,
                font=font_tuple(14, "bold", monospace=True),
                fill="#FFEB3B",
                tags="distance_text",
                anchor="nw"
            )

    def on_mouse_move(self, event):
        self._update_line(event.x, event.y)
        
    def on_click(self, event):
        if self.start_x is None:
            self.start_x = event.x
            self.start_y = event.y
            self.canvas.create_oval(
                self.start_x - 6, self.start_y - 6,
                self.start_x + 6, self.start_y + 6,
                fill="#FF5722", outline="white", width=2, tags="start_dot"
            )
            self.update_instruction_text("請點擊左鍵設定終點 (按住 Shift 鎖定直線/45度角)")
        elif self.end_x is None:
            cx, cy = event.x, event.y
            if self.shift_pressed:
                cx, cy = self._apply_shift_constraint(cx, cy)
            
            self.end_x = cx
            self.end_y = cy
            
            self._update_line(cx, cy)
            
            self.canvas.create_oval(
                self.end_x - 6, self.end_y - 6,
                self.end_x + 6, self.end_y + 6,
                fill="#4CAF50", outline="white", width=2, tags="end_dot"
            )
            self.update_instruction_text("按下 Enter 鍵儲存路徑，或按 Esc 取消")

    def on_enter(self, event):
        if self.start_x is not None and self.end_x is not None:
            dx = self.end_x - self.start_x
            dy = self.end_y - self.start_y
            self.callback(dx, dy)
            self.destroy()

    def on_escape(self, event):
        self.destroy()

from parser.editor_parser import EditorParserMixin
from ui.editor_flowchart import EditorFlowchartMixin
class TextCommandEditor(EditorParserMixin, EditorFlowchartMixin, tk.Toplevel):
    """文字指令式腳本編輯器"""
    
    def __init__(self, parent=None, script_path=None):
        super().__init__(parent)
        
        self.parent = parent
        self.script_path = script_path
        self.title("指令編輯器")
        set_window_icon(self)
        if self.parent and hasattr(self.parent, "user_config") and "editor_geometry" in self.parent.user_config:
            try:
                saved_geom = self.parent.user_config["editor_geometry"]
                if '+' in saved_geom:
                    pos = saved_geom[saved_geom.find('+'):]
                    self.geometry(pos)
                self.minsize(1405, 1095)
            except:
                self.minsize(1405, 1095)
        else:
            self.minsize(1405, 1095)  # 寬度+50，高度+100
        
        self.protocol("WM_DELETE_WINDOW", self.on_close_editor)
        apply_mimic_window_style(self, parent)
        
        # 設定最小視窗尺寸，確保按鈕群不被遮住
        self.minsize(1405, 995)
        
        # 設定視窗圖標(與主程式相同)
        set_window_icon(self)
        
        # 預設按鍵持續時間 (毫秒)
        self.default_key_duration = 50
        
        # 初始化 original_settings（防止儲存時找不到屬性）
        self.original_settings = {
            "speed": "100",
            "repeat": "1",
            "repeat_time": "00:00:00",
            "stop_condition": "repeat",
            "repeat_interval": "00:00:00",
            "random_interval": False,
            "script_hotkey": "",
            "script_actions": [],
            "window_info": None
        }
        
        # 圖片辨識相關資料夾
        self.images_dir = self._get_images_dir()
        os.makedirs(self.images_dir, exist_ok=True)
        self.image_reference_index = ImageReferenceIndex(self.images_dir)
        
        # 自訂模組資料夾
        self.modules_dir = self._get_modules_dir()
        os.makedirs(self.modules_dir, exist_ok=True)
        
        # 圖片編號計數器（自動命名 pic01, pic02...）
        self._pic_counter = self._get_next_pic_number()
        
        self._create_ui()
        self._apply_mimic_theme()
        
        # 重新整理腳本列表
        self._refresh_script_list()
        
        # 如果有指定腳本路徑，載入它
        if self.script_path:
            script_name = os.path.splitext(os.path.basename(self.script_path))[0]
            self.script_var.set(script_name)
            self._load_script()
        
        # 確保編輯器視窗顯示並獲得焦點（但不強制置頂避免覆蓋問題）
        self.focus_set()
        
    def on_close_editor(self):
        if self.parent and hasattr(self.parent, "user_config"):
            self.parent.user_config["editor_geometry"] = self.geometry()
            try:
                self.parent.save_config()
            except Exception as e:
                pass
        self.destroy()

    def _apply_mimic_theme(self):
        """將舊版 tk 元件的淺色預設值統一為主程式 darkly 外觀。"""
        light_backgrounds = {"#f0f0f0", "#f5f5f5", "#ffffff", "white", "SystemButtonFace"}

        def apply(widget):
            try:
                widget_class = widget.winfo_class()
                current_bg = str(widget.cget("bg")).lower()
                if widget_class in {"Frame", "Labelframe"} and current_bg in light_backgrounds:
                    widget.configure(bg=MIMIC_COLORS["panel"])
                elif widget_class == "Label" and current_bg in light_backgrounds:
                    widget.configure(bg=MIMIC_COLORS["panel"], fg=MIMIC_COLORS["foreground"])
                elif widget_class in {"Entry", "Listbox"} and current_bg in light_backgrounds:
                    widget.configure(
                        bg=MIMIC_COLORS["input"],
                        fg=MIMIC_COLORS["foreground"],
                        insertbackground=MIMIC_COLORS["foreground"],
                    )
            except (tk.TclError, TypeError):
                pass
            for child in widget.winfo_children():
                apply(child)

        apply(self)
        _apply_mimic_control_style(self)

    def _get_images_dir(self):
        """獲取圖片儲存目錄"""
        if self.script_path:
            script_dir = os.path.dirname(self.script_path)
            return os.path.join(script_dir, "images")
        parent_script_dir = getattr(self.parent, "script_dir", None)
        if parent_script_dir:
            return os.path.join(parent_script_dir, "images")
        return os.path.join(os.getcwd(), "scripts", "images")
    
    def _get_modules_dir(self):
        """獲取自訂模組目錄"""
        if self.script_path:
            script_dir = os.path.dirname(self.script_path)
            return os.path.join(script_dir, "modules")
        return os.path.join(os.getcwd(), "scripts", "modules")
    
    def _get_next_pic_number(self):
        """獲取下一個可用的圖片編號（pic01, pic02...）
        
        注意：這個函數只用於自動生成純數字編號的圖片名稱
        使用者可以自由命名圖片（pic王01、pic小怪等），不受此限制
        """
        if not os.path.exists(self.images_dir):
            return 1
        
        # 掃描現有圖片檔案，找出已使用的編號
        existing_nums = set()
        try:
            # 支援的圖片副檔名
            image_extensions = ['.png', '.jpg', '.jpeg', '.bmp', '.gif']
            
            for filename in os.listdir(self.images_dir):
                # 取得副檔名
                ext = os.path.splitext(filename)[1].lower()
                
                # 只處理圖片檔案且以 "pic" 開頭、後面直接接數字的檔案
                if ext in image_extensions and filename.startswith("pic"):
                    # 提取 "pic" 後面的部分
                    try:
                        # 例如 pic01.png -> 01, pic999.jpg -> 999
                        name_without_ext = os.path.splitext(filename)[0]
                        num_str = name_without_ext[3:]  # 移除 "pic" 前綴
                        
                        # 只處理純數字的情況（排除 pic王01、pic小怪 等）
                        if num_str.isdigit():
                            existing_nums.add(int(num_str))
                    except:
                        continue
        except:
            pass
        
        # 從 1 開始尋找尚未被使用的最小編號
        num = 1
        while num in existing_nums:
            num += 1
            
        return num
    
    def _create_ui(self):
        """創建UI"""
        # 配置 ttk.Combobox 現代化樣式（不改變全局主題，避免影響主程式）
        self.editor_style = ttk.Style(self)
        # 不使用 theme_use，直接配置樣式以避免影響主程式
        self.editor_style.configure('Editor.TCombobox',
                   fieldbackground=MIMIC_COLORS['input'],
                   background=MIMIC_COLORS['primary'],
                   foreground=MIMIC_COLORS['foreground'],
                       borderwidth=1,
                       relief='flat',
                       arrowsize=15,
                       padding=5)
        self.editor_style.map('Editor.TCombobox',
                       fieldbackground=[('readonly', MIMIC_COLORS['input'])],
                       selectbackground=[('readonly', MIMIC_COLORS['primary'])],
                       selectforeground=[('readonly', MIMIC_COLORS['foreground'])])
        self.editor_style.configure(
            "Mimic.Vertical.TScrollbar",
            background=MIMIC_COLORS["input"],
            troughcolor=MIMIC_COLORS["background"],
            arrowcolor=MIMIC_COLORS["foreground"],
            bordercolor=MIMIC_COLORS["background"],
        )
        self.editor_style.configure(
            "Mimic.Horizontal.TScrollbar",
            background=MIMIC_COLORS["input"],
            troughcolor=MIMIC_COLORS["background"],
            arrowcolor=MIMIC_COLORS["foreground"],
            bordercolor=MIMIC_COLORS["background"],
        )
        
        # 頂部工具列
        toolbar = tk.Frame(self, bg=MIMIC_COLORS["background"], height=50)
        toolbar.pack(fill="x", padx=1, pady=(0, 1))
        
        # 腳本選單區域（不顯示"腳本:"文字）
        # 下拉選單
        self.script_var = tk.StringVar()
        self.script_combo = ttk.Combobox(
            toolbar, 
            textvariable=self.script_var, 
            width=25, 
            height=10,
            state="readonly", 
            font=font_tuple(9),
            style='Editor.TCombobox'
        )
        self.script_combo.pack(side="left", padx=(0, 1), pady=0)
        self.script_combo.bind("<<ComboboxSelected>>", self._on_script_selected)
        self.script_combo.bind("<Button-1>", self._on_combo_click)
        
        # 操作按鈕（移除圖片辨識，移到底部指令區）
        buttons = [
            ("重新載入", self._load_script, MIMIC_COLORS["primary"]),
            ("儲存", self._save_script, MIMIC_COLORS["success"]),
            ("查看圖庫", self._open_image_gallery, MIMIC_COLORS["info"])
        ]
        for text, cmd, color in buttons:
            tk.Button(toolbar, text=text, command=cmd, bg=color, fg="white", font=font_tuple(9), padx=15, pady=5).pack(side="left", padx=(0, 1))
        
        # 新增：指令說明按鈕（靠右對齊）
        tk.Button(
            toolbar, 
            text="指令說明", 
            command=self._show_command_reference, 
            bg=MIMIC_COLORS["warning"],
            fg="white", 
            font=font_tuple(9),
            padx=15, 
            pady=5
        ).pack(side="right", padx=(1, 0))
        
        # 主編輯區 - 使用 2x2 Grid 佈局
        main_frame = tk.Frame(self, bg=MIMIC_COLORS["background"])
        main_frame.pack(fill="both", expand=True, padx=1, pady=(0, 1))
        
        main_frame.columnconfigure(0, weight=0, minsize=450) # 左側固定寬度
        main_frame.columnconfigure(1, weight=1)              # 右側自動延展
        main_frame.rowconfigure(0, weight=1)                 # 上方自動延展
        main_frame.rowconfigure(1, weight=0, minsize=380)    # 下方固定高度
        
        # ==================== 左上: 快速指令按鈕區 ====================
        left_frame = tk.Frame(main_frame, bg=MIMIC_COLORS["panel"], relief="groove", bd=1)
        left_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 1))
        self._create_command_buttons_in_frame(left_frame)
        
        # ==================== 左下: 自訂模組管理 ====================
        left_bottom_frame = tk.Frame(main_frame, bg=MIMIC_COLORS["panel"], relief="groove", bd=1)
        left_bottom_frame.grid(row=1, column=0, sticky="nsew", padx=(0, 1), pady=(1, 0))
        left_bottom_frame.pack_propagate(False)
        
        tk.Label(
            left_bottom_frame,
            text="自訂模組",
            font=font_tuple(9),
            bg=MIMIC_COLORS["panel"],
            fg=MIMIC_COLORS["foreground"]
        ).pack(anchor="w", padx=1, pady=(0, 1))
        
        # 按鈕列
        module_btn_frame = tk.Frame(left_bottom_frame, bg=MIMIC_COLORS["panel"])
        module_btn_frame.pack(fill="x", padx=1, pady=(0, 1))
        
        tk.Button(
            module_btn_frame,
            text="儲存新模組",
            command=self._save_new_module_inline,
            bg=MIMIC_COLORS["success"],
            fg="white",
            font=font_tuple(9),
            padx=10,
            pady=3
        ).pack(side="left", padx=(0, 1))
        
        tk.Button(
            module_btn_frame,
            text="插入模組",
            command=self._insert_module_inline,
            bg=MIMIC_COLORS["primary"],
            fg="white",
            font=font_tuple(9),
            padx=10,
            pady=3
        ).pack(side="left", padx=(0, 1))
        
        tk.Button(
            module_btn_frame,
            text="刪除",
            command=self._delete_module_inline,
            bg=MIMIC_COLORS["danger"],
            fg="white",
            font=font_tuple(9),
            padx=10,
            pady=3
        ).pack(side="left", padx=(0, 1))
        
        # 模組列表
        module_list_frame = tk.Frame(left_bottom_frame, bg=MIMIC_COLORS["panel"])
        module_list_frame.pack(fill="both", expand=True, padx=1, pady=(0, 1))
        
        tk.Label(
            module_list_frame,
            text="已儲存的模組 (雙擊插入):",
            font=font_tuple(9),
            bg=MIMIC_COLORS["panel"],
            fg=MIMIC_COLORS["foreground"]
        ).pack(anchor="w", pady=(0, 1))
        
        list_container = tk.Frame(module_list_frame)
        list_container.pack(fill="both", expand=True)
        
        list_scrollbar = tk.Scrollbar(
            list_container,
            bg=MIMIC_COLORS["input"],
            troughcolor=MIMIC_COLORS["background"],
            activebackground=MIMIC_COLORS["primary"],
            highlightthickness=0,
            width=12,
        )
        list_scrollbar.pack(side="right", fill="y")
        
        self.module_listbox = tk.Listbox(
            list_container,
            font=font_tuple(9),
            yscrollcommand=list_scrollbar.set,
            width=35,
            bg=MIMIC_COLORS["input"],
            fg=MIMIC_COLORS["foreground"],
            selectbackground=MIMIC_COLORS["primary"],
            selectforeground=MIMIC_COLORS["foreground"],
            highlightbackground=MIMIC_COLORS["input"],
            relief="flat",
        )
        self.module_listbox.pack(side="left", fill="both", expand=True)
        list_scrollbar.config(command=self.module_listbox.yview)
        
        self.module_listbox.bind("<Double-Button-1>", lambda e: self._insert_module_inline())
        self.module_listbox.bind("<<ListboxSelect>>", self._on_module_selected_inline)
        
        # 載入模組列表
        self._load_modules_inline()
        
        # ==================== 右上: 文字編輯器 ====================
        right_frame = tk.Frame(main_frame, bg=MIMIC_COLORS["panel"], relief="solid", bd=1, highlightthickness=1, highlightbackground="#55575a")
        right_frame.grid(row=0, column=1, sticky="nsew")
        
        # 新增：摺疊軌跡顯示勾選框和圖形模式開關
        trajectory_control = tk.Frame(right_frame, bg=MIMIC_COLORS["panel"])
        trajectory_control.pack(fill="x", pady=(0, 1))
        
        self.simplify_display_var = tk.BooleanVar(value=False)
        self.simplify_check = tk.Checkbutton(
            trajectory_control,
            text="摺疊滑鼠軌跡",
            variable=self.simplify_display_var,
            command=self._toggle_trajectory_display,
            font=font_tuple(9),
            bg=MIMIC_COLORS["panel"],
            fg=MIMIC_COLORS["foreground"],
            activebackground=MIMIC_COLORS["panel"],
            activeforeground=MIMIC_COLORS["foreground"],
            selectcolor=MIMIC_COLORS["primary"],
            highlightthickness=0,
        )
        self.simplify_check.pack(side="left", padx=(0, 1))
        
        # 圖形模式開關 (新的 Workflow 流程圖)
        # 圖形模式開關 (新的 Workflow 流程圖)
        self.workflow_mode_var = tk.BooleanVar(value=False)
        workflow_mode_check = tk.Checkbutton(
            trajectory_control,
            text="圖形模式",
            variable=self.workflow_mode_var,
            command=self._toggle_workflow_mode,
            font=font_tuple(9),
            bg=MIMIC_COLORS["panel"],
            fg=MIMIC_COLORS["foreground"],
            activebackground=MIMIC_COLORS["panel"],
            activeforeground=MIMIC_COLORS["foreground"],
            selectcolor=MIMIC_COLORS["primary"],
            highlightthickness=0,
        )
        workflow_mode_check.pack(side="left", padx=(0, 1))
        
        # 網格模式開關
        self.grid_mode_var = tk.BooleanVar(value=False)
        self.grid_mode = False
        grid_mode_check = tk.Checkbutton(
            trajectory_control,
            text="網格模式",
            variable=self.grid_mode_var,
            command=self._toggle_grid_mode,
            font=font_tuple(9),
            bg=MIMIC_COLORS["panel"],
            fg=MIMIC_COLORS["foreground"],
            activebackground=MIMIC_COLORS["panel"],
            activeforeground=MIMIC_COLORS["foreground"],
            selectcolor=MIMIC_COLORS["primary"],
            highlightthickness=0,
        )
        grid_mode_check.pack(side="left", padx=(0, 1))

        # ENG mode
        self.eng_mode_var = tk.BooleanVar(value=False)
        self.eng_mode_check = tk.Checkbutton(
            trajectory_control,
            text="ENG mode",
            variable=self.eng_mode_var,
            command=self._toggle_eng_mode,
            font=font_tuple(9),
            bg=MIMIC_COLORS["panel"],
            fg=MIMIC_COLORS["foreground"],
            activebackground=MIMIC_COLORS["panel"],
            activeforeground=MIMIC_COLORS["foreground"],
            selectcolor=MIMIC_COLORS["primary"],
            highlightthickness=0,
        )
        self.eng_mode_check.pack(side="left", padx=(0, 1))
        
        # 使用 LINE Seed 字體
        editor_font = font_tuple(9) if LINE_SEED_FONT_LOADED else font_tuple(9, monospace=True)
        
        # 創建編輯器容器（用於切換文字/畫布模式）
        self.editor_container = tk.Frame(right_frame, bg=MIMIC_COLORS["panel"])
        self.editor_container.pack(fill="both", expand=True)
        
        # 文字編輯器
        self.text_editor = scrolledtext.ScrolledText(
            self.editor_container,
            font=editor_font,
            wrap="none",
            bg="#1e1e1e",           # VS Code 深色背景
            fg="#c2c2c2",           # 柔和灰色（非指令文字）
            insertbackground="white",
            relief="solid",
            bd=1,
            highlightthickness=1,
            highlightbackground="#55575a",
            highlightcolor="#686b70",
            selectbackground="#264f78",  # VS Code 選取背景色
            selectforeground="white",
            undo=True,
            maxundo=-1
        )
        self.text_editor.pack(fill="both", expand=True)
        self.text_editor.vbar.configure(
            bg=MIMIC_COLORS["input"],
            troughcolor=MIMIC_COLORS["background"],
            activebackground=MIMIC_COLORS["primary"],
            highlightthickness=0,
            width=12,
        )
        
        # 建立網格編輯器容器（初始隱藏）
        self.grid_frame = tk.Frame(self.editor_container, bg="#1e1e1e")
        
        # 網格 Canvas 與滾動條，實現滾動功能
        self.grid_canvas = tk.Canvas(self.grid_frame, bg="#1e1e1e", highlightthickness=0)
        self.grid_scrollbar = ttk.Scrollbar(self.grid_frame, orient="vertical", command=self.grid_canvas.yview, style="Mimic.Vertical.TScrollbar")
        
        # 網格內部容器，放置每一列
        self.grid_inner = tk.Frame(self.grid_canvas, bg="#1e1e1e")
        
        # 建立 Canvas 視窗，綁定內部 Frame
        self.grid_canvas_window = self.grid_canvas.create_window((0, 0), window=self.grid_inner, anchor="nw")
        
        # 綁定滾動配置
        self.grid_inner.bind("<Configure>", self._on_grid_inner_configure)
        self.grid_canvas.bind("<Configure>", self._on_grid_canvas_configure)
        
        # 滾輪事件
        self.bind("<MouseWheel>", self._on_grid_mousewheel, add="+")
        
        # 配對 Scrollbar
        self.grid_canvas.configure(yscrollcommand=self.grid_scrollbar.set)
        
        # pack 排版
        self.grid_scrollbar.pack(side="right", fill="y")
        self.grid_canvas.pack(side="left", fill="both", expand=True)
        self.grid_loading_overlay = tk.Frame(self.grid_frame, bg="#1e1e1e")
        tk.Label(
            self.grid_loading_overlay,
            text="正在載入動作...",
            bg="#1e1e1e",
            fg=MIMIC_COLORS["foreground"],
            font=font_tuple(9),
        ).pack(expand=True)
        
        # 儲存每一列資料的列表
        self.grid_rows = []
        self._grid_load_generation = 0
        self._grid_load_after_id = None
        self._grid_load_specs = []
        self._grid_load_index = 0
        self._grid_loading = False
        
        # 綁定 Ctrl+A 全選功能
        self.text_editor.bind("<Control-a>", self._select_all_text)
        self.text_editor.bind("<Control-A>", self._select_all_text)
        
        # 畫布編輯器（初始隱藏）
        self.canvas_frame = tk.Frame(self.editor_container, bg="#252526")
        self.canvas = tk.Canvas(
            self.canvas_frame,
            bg="#252526",
            highlightthickness=0,
            cursor="crosshair"
        )
        self.canvas.pack(fill="both", expand=True)
        
        # 畫布資料結構
        self.canvas_nodes = []  # 儲存所有節點
        self.canvas_connections = []  # 儲存所有連接線
        self.selected_node = None
        self.drag_data = {"x": 0, "y": 0, "item": None}
        self.canvas_mode = False  # 當前是否為畫布模式
        
        # 畫布縮放相關
        self.canvas_scale = 1.0  # 當前縮放比例
        self.canvas_offset_x = 0  # X軸偏移
        self.canvas_offset_y = 0  # Y軸偏移
        self.pan_data = {"x": 0, "y": 0, "active": False}  # 平移資料
        
        # 畫布事件綁定
        self.canvas.bind("<Button-1>", self._on_canvas_click)
        self.canvas.bind("<B1-Motion>", self._on_canvas_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_canvas_release)
        self.canvas.bind("<Button-3>", self._show_canvas_context_menu)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self.canvas.bind("<MouseWheel>", self._on_canvas_zoom)  # 滾輪縮放
        self.canvas.bind("<Button-2>", self._on_canvas_pan_start)  # 中鍵平移開始
        self.canvas.bind("<B2-Motion>", self._on_canvas_pan_move)  # 中鍵平移中
        self.canvas.bind("<ButtonRelease-2>", self._on_canvas_pan_end)  # 中鍵平移結束
        
        # === 新增 Workflow 流程圖畫布 ===
        self.workflow_frame = tk.Frame(self.editor_container, bg="#1e1e1e")
        self.workflow_canvas = tk.Canvas(
            self.workflow_frame,
            bg="#1e1e1e",
            highlightthickness=0
        )
        
        # 添加滾動條
        workflow_v_scroll = tk.Scrollbar(self.workflow_frame, orient="vertical", command=self.workflow_canvas.yview, bg=MIMIC_COLORS["input"], troughcolor=MIMIC_COLORS["background"], activebackground=MIMIC_COLORS["primary"], highlightthickness=0, width=12)
        workflow_h_scroll = tk.Scrollbar(self.workflow_frame, orient="horizontal", command=self.workflow_canvas.xview, bg=MIMIC_COLORS["input"], troughcolor=MIMIC_COLORS["background"], activebackground=MIMIC_COLORS["primary"], highlightthickness=0, width=12)
        self.workflow_canvas.configure(yscrollcommand=workflow_v_scroll.set, xscrollcommand=workflow_h_scroll.set)
        
        workflow_v_scroll.pack(side="right", fill="y")
        workflow_h_scroll.pack(side="bottom", fill="x")
        self.workflow_canvas.pack(side="left", fill="both", expand=True)
        
        # Workflow 資料結構
        self.workflow_nodes = {}  # {label_name: node_data}
        self.workflow_connections = []  # [(from_label, to_label, connection_type)]
        self.workflow_mode = False
        self.workflow_scale = 1.0
        self.workflow_dragging_node = None  # 正在拖移的節點
        self.workflow_drag_start_x = 0
        self.workflow_drag_start_y = 0
        self.workflow_pan_start_x = 0  # 畫布拖移起點
        self.workflow_pan_start_y = 0
        self.workflow_is_panning = False
        self.workflow_tooltip = None  # 浮動提示框
        
        # 畫布事件綁定
        #  啟用畫布拖移，但只能拖移畫布
        self.workflow_canvas.bind("<Button-1>", self._on_workflow_canvas_click)
        self.workflow_canvas.bind("<B1-Motion>", self._on_workflow_canvas_drag)
        self.workflow_canvas.bind("<ButtonRelease-1>", self._on_workflow_canvas_release)
        self.workflow_canvas.bind("<Button-3>", self._show_workflow_context_menu)
        self.workflow_canvas.bind("<MouseWheel>", self._on_workflow_zoom)
        
        # 設定語法高亮標籤 (VS Code Dark+ 配色方案)
        self.text_editor.tag_config("syntax_symbol", foreground="#b8b8b8")      # 柔和灰色 - 符號（,、>等）
        self.text_editor.tag_config("syntax_time", foreground="#ce9178")        # 橘色 - 時間參數
        self.text_editor.tag_config("syntax_wait", foreground="#d7ba7d")        # 柔和黃色 - 等待關鍵字
        self.text_editor.tag_config("syntax_label", foreground="#4ec9b0")       # 青綠色 - 標籤
        self.text_editor.tag_config("syntax_keyboard", foreground="#9cdcfe")    # 淺藍色 - 鍵盤操作
        self.text_editor.tag_config("syntax_key_ctrl", foreground="#569cd6")
        self.text_editor.tag_config("syntax_key_alt", foreground="#dcdcaa")
        self.text_editor.tag_config("syntax_key_shift", foreground="#4ec9b0")
        self.text_editor.tag_config("syntax_key_plus", foreground="#d4d4d4")
        self.text_editor.tag_config("syntax_key_normal", foreground="#c586c0")
        self.text_editor.tag_config("syntax_mouse", foreground="#569cd6")       # 藍色 - 滑鼠座標
        self.text_editor.tag_config("syntax_image", foreground="#4ec9b0")       # 青綠色 - 圖片辨識
        self.text_editor.tag_config("syntax_condition", foreground="#c586c0")   # 紫色 - 條件判斷
        self.text_editor.tag_config("syntax_ocr", foreground="#4ec9b0")         # 青綠色 - OCR 文字
        self.text_editor.tag_config("syntax_delay", foreground="#dcdcaa")       # 淺黃色 - 延遲控制
        self.text_editor.tag_config("syntax_flow", foreground="#c586c0")        # 紫色 - 流程控制
        self.text_editor.tag_config("syntax_picname", foreground="#ce9178")     # 橘色 - 圖片名稱
        self.text_editor.tag_config("syntax_comment", foreground="#7fb069")
        self.text_editor.tag_config("syntax_comment_inline", foreground="#7fb069")     # 綠色 - 註解
        self.text_editor.tag_config("syntax_module_ref", foreground="#ffd700", font=font_tuple(9, "bold"))  # 金色 - 模組引用
        
        # 新增：軌跡摺疊相關標籤和配置
        self.text_editor.tag_config("trajectory_hidden", elide=True)
        self.text_editor.tag_config("trajectory_endpoint", foreground="#4ec9b0")
        
        #  新增：標籤範圍摺疊相關標籤和配置
        self.text_editor.tag_config("label_foldable", foreground="#4ec9b0", font=font_tuple(9, "bold"), underline=1)
        self.text_editor.tag_config("label_end", foreground="#587c50", font=font_tuple(9))  # 標籤結束標記
        self.text_editor.tag_config("label_content_hidden", elide=True)  # 隱藏標籤內容
        
        # 追蹤摺疊狀態 {行號: 是否已摺疊}
        self.trajectory_fold_state = {}
        self._trajectory_ranges = {}
        self._trajectory_marker_widgets = {}
        self._trajectory_marker_counter = 0
        self._trajectory_source_text = ""
        self.label_fold_state = {}  # 標籤摺疊狀態 {標籤名: 是否已摺疊}
        
        # 綁定內容變更事件以觸發語法高亮
        self.text_editor.bind("<<Modified>>", self._on_text_modified)
        
        # 綁定滑鼠點擊事件以處理摺疊/展開
        self.text_editor.bind("<Button-1>", self._on_editor_click)
        
        # 綁定右鍵選單
        self.text_editor.bind("<Button-3>", self._show_context_menu)
        
        # ==================== 右下: 模組內容 ====================
        module_frame = tk.Frame(main_frame, bg=MIMIC_COLORS["panel"], relief="groove", bd=1)
        module_frame.grid(row=1, column=1, sticky="nsew", pady=(1, 0))
        module_frame.pack_propagate(False)
        
        # 模組標題與按鈕區
        mod_top_frame = tk.Frame(module_frame, bg=MIMIC_COLORS["panel"])
        mod_top_frame.pack(fill="x", padx=1, pady=(0, 1))
        
        tk.Label(
            mod_top_frame,
            text="模組內容",
            font=font_tuple(9),
            bg=MIMIC_COLORS["panel"],
            fg=MIMIC_COLORS["foreground"]
        ).pack(side="left")
        
        tk.Button(
            mod_top_frame,
            text="儲存修改",
            command=self._save_module_edits_inline,
            bg=MIMIC_COLORS["success"],
            fg="white",
            font=font_tuple(9),
            padx=10,
            pady=2
        ).pack(side="right")
        
        self.module_preview = scrolledtext.ScrolledText(
            module_frame,
            font=font_tuple(9, monospace=True),
            wrap="none",
            state="normal",
            bg="#1e1e1e",
            fg="#d4d4d4",
            insertbackground=MIMIC_COLORS["foreground"],
            selectbackground="#264f78",
            selectforeground="white",
            undo=True,
            maxundo=-1
        )
        self.module_preview.pack(fill="both", expand=True, padx=1, pady=(0, 1))
        self.module_preview.vbar.configure(
            bg=MIMIC_COLORS["input"],
            troughcolor=MIMIC_COLORS["background"],
            activebackground=MIMIC_COLORS["primary"],
            highlightthickness=0,
            width=12,
        )
        
        # 為模組預覽框配置語法高亮標籤
        self.module_preview.tag_config("syntax_symbol", foreground="#d4d4d4")
        self.module_preview.tag_config("syntax_time", foreground="#ce9178")
        self.module_preview.tag_config("syntax_wait", foreground="#FFFF00")
        self.module_preview.tag_config("syntax_label", foreground="#4ec9b0")
        self.module_preview.tag_config("syntax_keyboard", foreground="#9cdcfe")
        self.module_preview.tag_config("syntax_key_ctrl", foreground="#569cd6")
        self.module_preview.tag_config("syntax_key_alt", foreground="#dcdcaa")
        self.module_preview.tag_config("syntax_key_shift", foreground="#4ec9b0")
        self.module_preview.tag_config("syntax_key_plus", foreground="#d4d4d4")
        self.module_preview.tag_config("syntax_key_normal", foreground="#c586c0")
        self.module_preview.tag_config("syntax_mouse", foreground="#569cd6")
        self.module_preview.tag_config("syntax_image", foreground="#4ec9b0")
        self.module_preview.tag_config("syntax_condition", foreground="#c586c0")
        self.module_preview.tag_config("syntax_ocr", foreground="#4ec9b0")
        self.module_preview.tag_config("syntax_delay", foreground="#dcdcaa")
        self.module_preview.tag_config("syntax_flow", foreground="#c586c0")
        self.module_preview.tag_config("syntax_picname", foreground="#ce9178")
        self.module_preview.tag_config("syntax_comment", foreground="#6a9955")
        
        # 底部狀態列
        self.status_label = tk.Label(
            self,
            text="就緒",
            font=font_tuple(9),
            bg="#e8f5e9",
            fg="#2e7d32",
            anchor="w",
            padx=10,
            pady=5
        )
        self.status_label.pack(fill="x", side="bottom")
    
    def _show_message(self, title, message, msg_type="info"):
        """顯示自訂訊息對話視窗，不會改變父視窗位置"""
        dialog = tk.Toplevel(self)
        apply_mimic_window_style(dialog, self)
        dialog.title(title)
        dialog.transient(self)  # 設定為編輯器的子視窗
        dialog.grab_set()  # 模態對話視窗
        
        # 警告/錯誤/資訊對應的文字符號
        icon_map = {"info": "[資訊]", "warning": "[警告]", "error": "[錯誤]"}
        color_map = {"info": "#1976d2", "warning": "#f57c00", "error": "#d32f2f"}
        
        icon = icon_map.get(msg_type, "[資訊]")
        color = color_map.get(msg_type, "#1976d2")
        
        # 主框架
        frame = tk.Frame(dialog, bg=MIMIC_COLORS["panel"], padx=20, pady=15)
        frame.pack(fill="both", expand=True)
        
        # 標題列（圖示+訊息）
        msg_frame = tk.Frame(frame, bg=MIMIC_COLORS["panel"])
        msg_frame.pack(fill="both", expand=True, pady=(0, 15))
        
        icon_label = tk.Label(msg_frame, text=icon, font=font_tuple(20), bg=MIMIC_COLORS["panel"], fg=color)
        icon_label.pack(side="left", padx=(0, 10))
        
        msg_label = tk.Label(msg_frame, text=message, font=font_tuple(9), bg=MIMIC_COLORS["panel"], fg=MIMIC_COLORS["foreground"], justify="left", wraplength=300)
        msg_label.pack(side="left", fill="both", expand=True)
        
        # 確認按鈕
        btn = tk.Button(frame, text="確定", font=font_tuple(9), bg=color, fg="white",
                       command=dialog.destroy, relief="flat", padx=20, pady=5, cursor="hand2")
        btn.pack()
        
        # 置中顯示
        dialog.update_idletasks()
        x = self.winfo_x() + (self.winfo_width() - dialog.winfo_width()) // 2
        y = self.winfo_y() + (self.winfo_height() - dialog.winfo_height()) // 2
        dialog.geometry(f"+{x}+{y}")
        
        dialog.wait_window()
    
    def _show_confirm(self, title, message):
        """顯示確認對話視窗（是/否）"""
        result = [False]  # 使用列表來儲存結果（可變物件）
        
        dialog = tk.Toplevel(self)
        apply_mimic_window_style(dialog, self)
        dialog.title(title)
        dialog.transient(self)
        dialog.grab_set()
        
        # 主框架
        frame = tk.Frame(dialog, bg=MIMIC_COLORS["panel"], padx=20, pady=15)
        frame.pack(fill="both", expand=True)
        
        # 訊息
        msg_frame = tk.Frame(frame, bg=MIMIC_COLORS["panel"])
        msg_frame.pack(fill="both", expand=True, pady=(0, 15))
        
        icon_label = tk.Label(msg_frame, text="[確認]", font=font_tuple(14, "bold"), bg=MIMIC_COLORS["panel"], fg="#f57c00")
        icon_label.pack(side="left", padx=(0, 10))
        
        msg_label = tk.Label(msg_frame, text=message, font=font_tuple(9), bg=MIMIC_COLORS["panel"], fg=MIMIC_COLORS["foreground"], justify="left", wraplength=300)
        msg_label.pack(side="left", fill="both", expand=True)
        
        # 按鈕列
        btn_frame = tk.Frame(frame, bg=MIMIC_COLORS["panel"])
        btn_frame.pack()
        
        def on_yes():
            result[0] = True
            dialog.destroy()
        
        def on_no():
            result[0] = False
            dialog.destroy()
        
        yes_btn = tk.Button(btn_frame, text="是", font=font_tuple(9), bg="#4caf50", fg="white",
                           command=on_yes, relief="flat", padx=20, pady=5, cursor="hand2")
        yes_btn.pack(side="left", padx=5)
        
        no_btn = tk.Button(btn_frame, text="否", font=font_tuple(9), bg="#757575", fg="white",
                          command=on_no, relief="flat", padx=20, pady=5, cursor="hand2")
        no_btn.pack(side="left", padx=5)
        
        # 置中顯示
        dialog.update_idletasks()
        x = self.winfo_x() + (self.winfo_width() - dialog.winfo_width()) // 2
        y = self.winfo_y() + (self.winfo_height() - dialog.winfo_height()) // 2
        dialog.geometry(f"+{x}+{y}")
        
        dialog.wait_window()
        return result[0]
    
    def _on_editor_click(self, event):
        """處理編輯器點擊事件（用於軌跡和標籤展開/收合）"""
        try:
            # 獲取點擊位置的索引
            index = self.text_editor.index(f"@{event.x},{event.y}")
            line_start = self.text_editor.index(f"{index} linestart")
            line_end = self.text_editor.index(f"{index} lineend")
            line_text = self.text_editor.get(line_start, line_end)

            line_num = int(index.split('.')[0])
            for start_line, end_line in self._trajectory_ranges.items():
                if line_num in (start_line, end_line):
                    self._toggle_trajectory_fold(start_line)
                    return "break"
            
            # 檢查是否點擊了標籤範圍
            if line_text.startswith("#b"):
                label_name = line_text[2:].strip()
                self._toggle_label_fold(label_name)
                return "break"
        except Exception as e:
            pass  # 忽略錯誤，不影響正常編輯
    
    def _select_all_text(self, event):
        """全選文字內容 (Ctrl+A)"""
        self.text_editor.tag_remove("sel", "1.0", "end")
        self.text_editor.tag_add("sel", "1.0", "end")
        return "break"  # 阻止 ttkbootstrap 的預設處理
    
    def _toggle_trajectory_fold(self, summary_line):
        """切換單段連續滑鼠移動的顯示狀態，不改寫指令文字。"""
        if summary_line not in self._trajectory_ranges:
            return
        self._set_trajectory_fold(summary_line, not self.trajectory_fold_state.get(summary_line, False))

    def _set_trajectory_fold(self, start_line, folded):
        end_line = self._trajectory_ranges.get(start_line)
        if not end_line:
            return
        self._remove_trajectory_markers(start_line)
        self.text_editor.tag_remove("trajectory_hidden", f"{start_line + 1}.0", f"{end_line}.0")
        self.text_editor.tag_remove("trajectory_endpoint", f"{start_line}.0", f"{end_line}.end")
        self.trajectory_fold_state[start_line] = folded
        if not folded:
            return

        self.text_editor.tag_add("trajectory_hidden", f"{start_line + 1}.0", f"{end_line}.0")
        self.text_editor.tag_add("trajectory_endpoint", f"{start_line}.0", f"{start_line}.end")
        self.text_editor.tag_add("trajectory_endpoint", f"{end_line}.0", f"{end_line}.end")
        for line_num, marker_text in ((start_line, "↓"), (end_line, "↑")):
            marker = tk.Label(
                self.text_editor,
                text=marker_text,
                bg="#1e1e1e",
                fg="#4ec9b0",
                font=font_tuple(9, "bold"),
                cursor="hand2",
                padx=3,
            )
            marker.bind("<Button-1>", lambda event, line=start_line: self._toggle_trajectory_fold(line))
            mark_name = f"trajectory_fold_marker_{self._trajectory_marker_counter}"
            self._trajectory_marker_counter += 1
            self.text_editor.mark_set(mark_name, f"{line_num}.end")
            self.text_editor.mark_gravity(mark_name, tk.LEFT)
            self.text_editor.window_create(mark_name, window=marker, padx=4, align="baseline")
            self._trajectory_marker_widgets.setdefault(start_line, []).append((mark_name, marker))

    def _remove_trajectory_markers(self, start_line=None):
        if start_line is None:
            start_lines = list(self._trajectory_marker_widgets)
        else:
            start_lines = [start_line]
        for line in start_lines:
            for mark_name, marker in self._trajectory_marker_widgets.pop(line, []):
                try:
                    marker_index = self.text_editor.index(mark_name)
                    self.text_editor.delete(marker_index, f"{marker_index}+1c")
                    self.text_editor.mark_unset(mark_name)
                except tk.TclError:
                    pass
                if marker.winfo_exists():
                    marker.destroy()

    def _refresh_trajectory_display(self, fold_all=None):
        self._remove_trajectory_markers()
        self.text_editor.tag_remove("trajectory_hidden", "1.0", "end")
        self.text_editor.tag_remove("trajectory_endpoint", "1.0", "end")
        lines = self.text_editor.get("1.0", "end-1c").splitlines()
        try:
            from parser.command_lang import translate_script_line_to_canonical
            canonical_lines = [translate_script_line_to_canonical(line) for line in lines]
        except Exception:
            canonical_lines = lines
        move_pattern = re.compile(r"^\s*>移動至\(\s*-?\d+\s*,\s*-?\d+\s*\)")
        self._trajectory_ranges = {}
        self.trajectory_fold_state = {}
        line_index = 0
        while line_index < len(canonical_lines):
            if not move_pattern.match(canonical_lines[line_index]):
                line_index += 1
                continue
            start = line_index
            while line_index + 1 < len(canonical_lines) and move_pattern.match(canonical_lines[line_index + 1]):
                line_index += 1
            end = line_index
            if end - start >= 2:
                start_line = start + 1
                self._trajectory_ranges[start_line] = end + 1
                self.trajectory_fold_state[start_line] = False
            line_index += 1

        self._trajectory_source_text = self.text_editor.get("1.0", "end-1c")
        if fold_all is None:
            fold_all = self.simplify_display_var.get()
        if fold_all:
            for start_line in self._trajectory_ranges:
                self._set_trajectory_fold(start_line, True)

    def _replace_editor_text(self, content):
        """Safely replace the script buffer and rebuild display-only folds."""
        self._remove_trajectory_markers()
        self.text_editor.delete("1.0", "end")
        self.text_editor.insert("1.0", content)
        self.text_editor.edit_modified(False)
        self._refresh_trajectory_display()

    def _toggle_trajectory_display(self):
        """只切換軌跡列的顯示，不重新載入或改寫腳本。"""
        if self.grid_mode:
            if self._grid_loading:
                self.simplify_display_var.set(not self.simplify_display_var.get())
                return
            self._save_grid_to_text()
            self._load_text_to_grid()
            return
        self._refresh_trajectory_display(fold_all=self.simplify_display_var.get())
    
    def _toggle_label_fold(self, label_name):
        """切換標籤範圍的摺疊狀態"""
        try:
            # 找到標籤起始和結束行
            start_line = None
            end_line = None
            
            total_lines = int(self.text_editor.index('end-1c').split('.')[0])
            
            # 搜尋標籤範圍
            for i in range(1, total_lines + 1):
                line_text = self.text_editor.get(f"{i}.0", f"{i}.0 lineend").strip()
                
                if line_text == f"#b{label_name}":
                    start_line = i
                elif line_text == f"#/{label_name}" and start_line:
                    end_line = i
                    break
            
            if not start_line or not end_line:
                return  # 找不到完整的標籤範圍
            
            # 切換摺疊狀態
            is_folded = self.label_fold_state.get(label_name, False)
            
            if is_folded:
                # 展開：移除 elide 標籤
                self.text_editor.tag_remove("label_content_hidden", f"{start_line + 1}.0", f"{end_line}.0")
                self.label_fold_state[label_name] = False
                # 展開後重新套用語法高亮
                self._apply_syntax_highlighting()
            else:
                # 收合：添加 elide 標籤
                self.text_editor.tag_add("label_content_hidden", f"{start_line + 1}.0", f"{end_line}.0")
                self.label_fold_state[label_name] = True
                
        except Exception as e:
            print(f"切換標籤摺疊失敗: {e}")
    
    def _update_status(self, text, status_type="info"):
        """更新狀態列，支援不同類型的狀態顯示"""
        status_colors = {
            "info": {"bg": "#e3f2fd", "fg": "#1976d2"},
            "success": {"bg": "#e8f5e9", "fg": "#2e7d32"},
            "warning": {"bg": "#fff3e0", "fg": "#e65100"},
            "error": {"bg": "#ffebee", "fg": "#c62828"}
        }
        
        colors = status_colors.get(status_type, status_colors["info"])
        self.status_label.config(text=text, bg=colors["bg"], fg=colors["fg"])
    
    def _toggle_workflow_mode(self):
        """切換文字/Workflow流程圖模式"""
        if self.workflow_mode_var.get():
            if self.grid_mode and self._grid_loading:
                self.workflow_mode_var.set(False)
                self._update_status("網格仍在載入，完成後再切換圖形模式。", "warning")
                return
            if self.grid_mode:
                self.grid_mode_var.set(False)
                self._toggle_grid_mode()
            # 切換到 Workflow 模式
            self._switch_to_workflow_mode()
        else:
            # 切換回文字模式
            self._switch_to_text_mode_from_workflow()
    

    def _switch_to_workflow_mode(self):
        """切換到 Workflow 流程圖模式"""
        try:
            # 獲取文字內容
            text_content = self.text_editor.get("1.0", tk.END).strip()
            if not text_content:
                self._update_status("沒有內容可以轉換", "warning")
                self.workflow_mode_var.set(False)
                return
            
            # 解析文字指令生成流程圖
            self._parse_and_draw_workflow(text_content)
            
            # 隱藏文字編輯器，顯示 Workflow 畫布
            self.text_editor.pack_forget()
            self.workflow_frame.pack(fill="both", expand=True)
            
            self.workflow_mode = True
            self._update_status("已切換到圖形模式", "success")
            
        except Exception as e:
            self._update_status(f"切換失敗: {str(e)}", "error")
            self.workflow_mode_var.set(False)
    
    def _switch_to_text_mode_from_workflow(self):
        """從 Workflow 模式切換回文字模式"""
        # 隱藏 Workflow 畫布，顯示文字編輯器
        self.workflow_frame.pack_forget()
        self.text_editor.pack(fill="both", expand=True)
        
        self.workflow_mode = False
        self._update_status("已切換回文字模式", "success")
    
    def _toggle_canvas_mode(self):
        """切換文字/畫布模式"""
        if self.canvas_mode_var.get():
            # 切換到畫布模式
            self._switch_to_canvas_mode()
        else:
            # 切換到文字模式
            self._switch_to_text_mode()
    
    def _switch_to_canvas_mode(self):
        """切換到畫布模式"""
        # 轉換文字指令為畫布節點
        text_content = self.text_editor.get("1.0", tk.END).strip()
        if text_content:
            self._convert_text_to_canvas(text_content)
        
        # 隱藏文字編輯器，顯示畫布
        self.text_editor.pack_forget()
        self.canvas_frame.pack(fill="both", expand=True)
        
        # 繪製網格
        self._draw_grid()
        
        self.canvas_mode = True
        self._update_status("已切換到圖形模式", "success")
    
    def _switch_to_text_mode(self):
        """切換到文字模式"""
        # 轉換畫布節點為文字指令
        if self.canvas_nodes:
            self._convert_canvas_to_text()
        
        # 隱藏畫布，顯示文字編輯器
        self.canvas_frame.pack_forget()
        self.text_editor.pack(fill="both", expand=True)
        
        self.canvas_mode = False
        self._update_status("已切換到文字模式", "success")
    
    def _draw_grid(self):
        """繪製畫布網格（已取消格線，保持深色背景）"""
        # 清除現有網格
        self.canvas.delete("grid")
        # 不再繪製格線，僅保持深色背景
    
    def _on_canvas_configure(self, event):
        """畫布大小改變事件"""
        self._draw_grid()
    
    def _convert_text_to_canvas(self, text_content):
        """將文字指令轉換為畫布節點（n8n 風格左到右布局）"""
        try:
            from parser.command_lang import translate_script_line_to_canonical
            lines = text_content.splitlines()
            text_content = "\n".join([translate_script_line_to_canonical(line) for line in lines])
        except ImportError:
            pass
        # 清空現有節點
        self.canvas.delete("all")
        self.canvas_nodes = []
        self.canvas_connections = []
        
        lines = text_content.split('\n')
        
        # 解析層級結構
        parsed_structure = self._parse_marker_structure(lines)
        
        # === n8n 風格左到右布局 ===
        # 節點尺寸
        node_width = 200
        node_height = 70
        
        # 間距設定
        horizontal_gap = 80   # 節點之間的水平間距
        vertical_gap = 100    # 分支之間的垂直間距
        start_x = 80          # 起始 X 位置
        start_y = 120         # 起始 Y 位置（為分支留出空間）
        
        # 追蹤當前位置
        current_x = start_x
        current_y = start_y
        
        # 追蹤分支結構
        branch_stack = []  # 用於追蹤分支點
        max_y = start_y    # 追蹤最大 Y 值，用於新分支
        
        # 解析並繪製節點
        for item in parsed_structure:
            if item['type'] == 'marker':
                # 標記容器 - 作為一個大節點處理
                marker_name = item['name']
                children = item['children']
                
                # 繪製標記容器
                container_height = self._draw_marker_container(item, current_x, current_y)
                
                # 更新位置（向右移動）
                current_x += node_width + horizontal_gap + 50
                max_y = max(max_y, current_y + container_height)
                
            else:
                # 單獨的指令
                line = item['line'].strip()
                if not line:
                    continue
                
                # 跳過分支跳轉指令（>>#label 或 >>>#label），它們只用於連線
                if line.startswith('>>'):
                    continue
                
                color = self._get_command_color(line)
                display_text = self._get_command_display_text(line)
                
                # 創建節點
                self._create_canvas_node(display_text, color, current_x, current_y, original_command=line)
                
                # 更新位置（向右移動）
                current_x += node_width + horizontal_gap
                
                # 如果超過某個寬度，換行（防止無限寬）
                if current_x > 1200:
                    current_x = start_x
                    current_y = max_y + vertical_gap
                    max_y = current_y
        
        # 建立分支連接（在所有節點繪製完成後）
        self._create_branch_connections()
        
        # 調整畫布滾動區域
        bbox = self.canvas.bbox("all")
        if bbox:
            # 增加一些邊距
            padding = 100
            self.canvas.configure(scrollregion=(
                bbox[0] - padding,
                bbox[1] - padding,
                bbox[2] + padding,
                bbox[3] + padding
            ))
    
    def _parse_marker_structure(self, lines):
        """解析標記層級結構
        返回: [{'type': 'marker', 'name': '#mm', 'children': [...]}, 
               {'type': 'command', 'line': '...'}]
        """
        result = []
        i = 0
        
        while i < len(lines):
            line = lines[i]
            stripped = line.strip()
            
            # 跳過空行和軌跡標記
            if not stripped or stripped.startswith('# [軌跡]') or stripped.startswith('# [軌跡結束]'):
                i += 1
                continue
            
            # 檢查是否是標記（#開頭，且只有一個>）
            if stripped.startswith('#') and not stripped.startswith('##'):
                # 這是一個標記
                marker_name = stripped
                children = []
                i += 1
                
                # 收集標記內的所有子元素（以>開頭，且縮排比標記多）
                while i < len(lines):
                    child_line = lines[i]
                    child_stripped = child_line.strip()
                    
                    # 空行跳過
                    if not child_stripped:
                        i += 1
                        continue
                    
                    # 檢查是否是標記的子元素（>開頭且只有一個>）
                    if child_stripped.startswith('>') and not child_stripped.startswith('>>'):
                        children.append(child_stripped)
                        i += 1
                    else:
                        # 遇到非子元素，退出
                        break
                
                result.append({
                    'type': 'marker',
                    'name': marker_name,
                    'children': children
                })
            else:
                # 普通指令
                result.append({
                    'type': 'command',
                    'line': line
                })
                i += 1
        
        return result
    
    def _create_branch_connections(self):
        """建立分支連接（處理 >>#label 和 >>>#label）"""
        # 解析當前的文字內容以找到分支關係
        text_content = self.text_editor.get("1.0", tk.END).strip()
        lines = text_content.split('\n')
        
        # 建立標籤名到節點索引的映射
        label_to_node = {}
        for idx, node in enumerate(self.canvas_nodes):
            cmd = node.get("original_command", node.get("command", ""))
            if cmd.startswith('#') and not cmd.startswith('##'):
                # 這是一個標籤，提取標籤名
                label_name = cmd.strip()
                label_to_node[label_name] = idx
        
        # 查找分支指令並建立連接
        i = 0
        current_marker = None
        current_marker_has_condition = False
        
        while i < len(lines):
            line = lines[i].strip()
            
            # 追蹤當前標籤
            if line.startswith('#') and not line.startswith('##'):
                current_marker = line
                current_marker_has_condition = False
                
            # 檢查標籤內是否有條件判斷指令
            elif current_marker and line.startswith('>'):
                # 檢查是否是條件判斷類型的指令
                if any(keyword in line for keyword in ['>辨識>', '>if>', '>if文字>', '>if變數>', '>if全部存在>', '>if任一存在>', '>隨機執行>']):
                    current_marker_has_condition = True
            
            # 檢查是否是分支指令
            elif line.startswith('>>#') or line.startswith('>>>#'):
                # 解析目標標籤
                target_label = '#' + line.split('#', 1)[1].split(',')[0].split('*')[0].strip()
                
                # 找到目標節點
                if target_label in label_to_node:
                    target_idx = label_to_node[target_label]
                    
                    # 找到當前標籤的節點
                    if current_marker and current_marker in label_to_node:
                        source_idx = label_to_node[current_marker]
                        
                        # 判斷是成功分支還是失敗分支
                        if line.startswith('>>#'):
                            self._connect_nodes(source_idx, target_idx, label="成功")
                        else:  # >>>#
                            self._connect_nodes(source_idx, target_idx, label="失敗")
            
            i += 1
        
        # 如果沒有找到任何分支連接，建立順序連接作為備用
        if not self.canvas_connections and len(self.canvas_nodes) > 1:
            for i in range(len(self.canvas_nodes) - 1):
                self._connect_nodes(i, i + 1)
    
    def _get_command_color(self, command):
        """根據指令類型返回對應的顏色（與VS Code語法高亮一致）"""
        # 註解
        if command.startswith('#'):
            return "#6a9955"
        
        # 滑鼠操作（藍色系）
        if command.startswith('>'):
            if '移動至' in command:
                return "#569cd6"  # syntax_mouse
            elif '點擊' in command:
                return "#569cd6"  # syntax_mouse
            elif '拖曳' in command:
                return "#569cd6"  # syntax_mouse
            elif '滾輪' in command:
                return "#569cd6"  # syntax_mouse
            return "#569cd6"
        
        # 鍵盤操作（淺藍色）
        if command.startswith('@'):
            return "#9cdcfe"  # syntax_keyboard
        
        # 等待延遲（淺黃色）
        if command.startswith('等待'):
            return "#dcdcaa"  # syntax_delay
        
        # 標籤（青綠色）
        if command.startswith('標籤:'):
            return "#4ec9b0"  # syntax_label
        
        # 圖片辨識（青綠色）
        if command.startswith('找圖'):
            return "#4ec9b0"  # syntax_image
        
        # OCR文字（青綠色）
        if command.startswith('找字'):
            return "#4ec9b0"  # syntax_ocr
        
        # 流程控制（紫色）
        if '條件判斷' in command or '迴圈' in command or '如果' in command or '否則' in command:
            return "#c586c0"  # syntax_flow/syntax_condition
        
        # 時間格式（橘色）
        if 'T=' in command:
            return "#ce9178"  # syntax_time
        
        return "#d4d4d4"  # 預設 - 淺灰色
    
    def _get_command_display_text(self, command):
        """獲取指令的顯示文字（簡化版）"""
        # 限制顯示長度
        if len(command) > 30:
            return command[:27] + "..."
        return command
    
    def _create_rounded_rectangle(self, x1, y1, x2, y2, radius=10, **kwargs):
        """創建圓角矩形（模擬Workflow風格）"""
        points = [
            x1 + radius, y1,
            x2 - radius, y1,
            x2, y1,
            x2, y1 + radius,
            x2, y2 - radius,
            x2, y2,
            x2 - radius, y2,
            x1 + radius, y2,
            x1, y2,
            x1, y2 - radius,
            x1, y1 + radius,
            x1, y1,
        ]
        return self.canvas.create_polygon(points, smooth=True, **kwargs)
    
    def _convert_canvas_to_text(self):
        """將畫布節點轉換為文字指令（支援標記容器）"""
        if not self.canvas_nodes:
            return
        
        # 清空文字編輯器
        self.text_editor.delete("1.0", tk.END)
        
        # 轉換節點為文字（使用原始指令）
        for node in self.canvas_nodes:
            # 檢查是否是標記容器
            if node.get("is_marker", False):
                # 標記容器：先寫標記名，再寫所有子元素
                marker_name = node.get("original_command", node["command"])
                self.text_editor.insert(tk.END, marker_name + "\n")
                
                # 寫入所有子元素
                for child_cmd in node.get("marker_children", []):
                    self.text_editor.insert(tk.END, child_cmd + "\n")
            else:
                # 普通節點
                original_command = node.get("original_command", node["command"])
                self.text_editor.insert(tk.END, original_command + "\n")
    
    def _on_canvas_click(self, event):
        """畫布點擊事件（支援節點拖動和畫布平移）"""
        # 檢查是否點擊到節點
        items = self.canvas.find_overlapping(event.x - 5, event.y - 5, event.x + 5, event.y + 5)
        
        for item in items:
            tags = self.canvas.gettags(item)
            # 檢查標記容器和普通節點
            if "node" in tags or "marker_container" in tags or "marker_name" in tags or "marker_child" in tags:
                # 查找對應的節點索引
                for idx, node in enumerate(self.canvas_nodes):
                    # 檢查是否點擊到該節點的任何元素
                    if node.get("is_marker", False):
                        # 標記容器：檢查容器、標記名或子元素
                        if (item == node.get("container_rect") or 
                            item == node.get("marker_text") or
                            item == node.get("separator")):
                            self.selected_node = idx
                            self.drag_data["item"] = item
                            self.drag_data["x"] = event.x
                            self.drag_data["y"] = event.y
                            return
                        # 檢查子元素
                        for child_elem in node.get("child_elements", []):
                            if item == child_elem["rect"] or item == child_elem["text"]:
                                self.selected_node = idx
                                self.drag_data["item"] = item
                                self.drag_data["x"] = event.x
                                self.drag_data["y"] = event.y
                                return
                    else:
                        # 普通節點
                        if item == node.get("rect") or item == node.get("text") or item == node.get("shadow"):
                            self.selected_node = idx
                            self.drag_data["item"] = item
                            self.drag_data["x"] = event.x
                            self.drag_data["y"] = event.y
                            return
        
        # 如果沒有點擊到節點，啟動畫布拖移模式
        self.pan_data["active"] = True
        self.pan_data["x"] = event.x
        self.pan_data["y"] = event.y
        self.canvas.config(cursor="fleur")
    
    def _on_canvas_drag(self, event):
        """畫布拖曳事件（節點拖動或畫布平移）"""
        if self.drag_data["item"] and self.selected_node is not None:
            # 拖動節點
            dx = event.x - self.drag_data["x"]
            dy = event.y - self.drag_data["y"]
            
            node = self.canvas_nodes[self.selected_node]
            
            # 檢查是否是標記容器
            if node.get("is_marker", False):
                # 移動整個標記容器
                self.canvas.move(node["container_rect"], dx, dy)
                self.canvas.move(node["marker_text"], dx, dy)
                self.canvas.move(node["separator"], dx, dy)
                
                # 移動所有子元素
                for child_elem in node.get("child_elements", []):
                    self.canvas.move(child_elem["rect"], dx, dy)
                    self.canvas.move(child_elem["text"], dx, dy)
                    child_elem["x"] += dx
                    child_elem["y"] += dy
            else:
                # 移動普通節點（n8n 風格，包含多個元素）
                # 陰影
                if "shadow" in node:
                    self.canvas.move(node["shadow"], dx, dy)
                # 主卡片
                self.canvas.move(node["rect"], dx, dy)
                # 標題文字
                self.canvas.move(node["text"], dx, dy)
                # 圖示背景
                if "icon_bg" in node:
                    self.canvas.move(node["icon_bg"], dx, dy)
                # 圖示文字
                if "icon_text" in node:
                    self.canvas.move(node["icon_text"], dx, dy)
                # 副標題
                if "subtitle_text" in node:
                    self.canvas.move(node["subtitle_text"], dx, dy)
                # 輸入連接點
                if "input_port" in node:
                    self.canvas.move(node["input_port"], dx, dy)
                # 輸出連接點
                if "output_port" in node:
                    self.canvas.move(node["output_port"], dx, dy)
                # 第二輸出連接點（條件判斷）
                if node.get("output_port_2"):
                    self.canvas.move(node["output_port_2"], dx, dy)
            
            # 更新節點位置
            node["x"] += dx
            node["y"] += dy
            
            # 更新連接線
            self._update_node_connections(self.selected_node)
            
            # 更新拖曳資料
            self.drag_data["x"] = event.x
            self.drag_data["y"] = event.y
        elif self.pan_data["active"]:
            # 拖移畫布
            dx = event.x - self.pan_data["x"]
            dy = event.y - self.pan_data["y"]
            
            # 移動所有元素
            self.canvas.move("all", dx, dy)
            
            # 更新節點位置記錄
            for node in self.canvas_nodes:
                node["x"] += dx
                node["y"] += dy
            
            self.pan_data["x"] = event.x
            self.pan_data["y"] = event.y
    
    def _on_canvas_release(self, event):
        """畫布釋放事件（結束節點拖動或畫布平移）"""
        self.drag_data["item"] = None
        self.selected_node = None
        if self.pan_data["active"]:
            self.pan_data["active"] = False
            self.canvas.config(cursor="crosshair")
    
    def _update_node_connections(self, node_idx):
        """更新與指定節點相關的所有連接線 - 使用 Bezier 曲線"""
        for conn in self.canvas_connections:
            if conn["from"] == node_idx or conn["to"] == node_idx:
                from_node = self.canvas_nodes[conn["from"]]
                to_node = self.canvas_nodes[conn["to"]]
                
                # 獲取節點尺寸
                node_width = from_node.get("width", 200)
                node_height = from_node.get("height", 70)
                
                # 計算起點（從節點右側）和終點（到節點左側）
                x1 = from_node["x"] + node_width
                y1 = from_node["y"] + node_height // 2
                x2 = to_node["x"]
                y2 = to_node["y"] + to_node.get("height", 70) // 2
                
                # 獲取連線索引
                connection_index = conn.get("connection_index", 0)
                
                # 計算偏移
                output_offset = (connection_index - 0.5) * 15 if connection_index > 0 else 0
                y1 += output_offset
                
                # 計算控制點
                dx = abs(x2 - x1)
                dy = abs(y2 - y1)
                control_offset = max(50, min(dx * 0.4, 150))
                
                if x2 < x1:
                    control_offset = max(80, dy * 0.5 + 50)
                    cp1_x = x1 + control_offset
                    cp1_y = y1
                    cp2_x = x2 - control_offset
                    cp2_y = y2
                    if dy > 100:
                        cp1_y = y1 + (y2 - y1) * 0.3
                        cp2_y = y2 - (y2 - y1) * 0.3
                else:
                    cp1_x = x1 + control_offset
                    cp1_y = y1
                    cp2_x = x2 - control_offset
                    cp2_y = y2
                
                # 計算 Bezier 曲線點
                bezier_points = []
                num_segments = 20
                
                for i in range(num_segments + 1):
                    t = i / num_segments
                    t2 = t * t
                    t3 = t2 * t
                    mt = 1 - t
                    mt2 = mt * mt
                    mt3 = mt2 * mt
                    
                    px = mt3 * x1 + 3 * mt2 * t * cp1_x + 3 * mt * t2 * cp2_x + t3 * x2
                    py = mt3 * y1 + 3 * mt2 * t * cp1_y + 3 * mt * t2 * cp2_y + t3 * y2
                    
                    bezier_points.extend([px, py])
                
                # 更新連線座標
                self.canvas.coords(conn["line"], *bezier_points)
                if conn.get("glow_line"):
                    self.canvas.coords(conn["glow_line"], *bezier_points)
                
                # 更新箭頭和起點圓形位置
                arrow_radius = 4
                if conn.get("arrow_end"):
                    self.canvas.coords(conn["arrow_end"],
                                       x2 - arrow_radius, y2 - arrow_radius,
                                       x2 + arrow_radius, y2 + arrow_radius)
                if conn.get("start_dot"):
                    self.canvas.coords(conn["start_dot"],
                                       x1 - 3, y1 - 3,
                                       x1 + 3, y1 + 3)
                
                # 更新標籤位置
                if conn.get("label_text"):
                    label_x = (x1 + x2) / 2
                    label_y = (y1 + y2) / 2 - 15
                    
                    self.canvas.coords(conn["label_text"], label_x, label_y)
                    if conn.get("label_bg"):
                        self.canvas.coords(conn["label_bg"],
                                         label_x - 25, label_y - 10,
                                         label_x + 25, label_y + 10)
    
    def _on_canvas_zoom(self, event):
        """畫布縮放事件（滾輪）- 同步縮放文字和圖形"""
        # 獲取滾輪方向
        if event.delta > 0:
            scale_factor = 1.1
        else:
            scale_factor = 0.9
        
        # 限制縮放範圍
        new_scale = self.canvas_scale * scale_factor
        if new_scale < 0.3 or new_scale > 3.0:
            return
        
        self.canvas_scale = new_scale
        
        # 縮放所有元素（圖形部分）
        self.canvas.scale("all", event.x, event.y, scale_factor, scale_factor)
        
        # 更新節點位置和文字大小
        for node in self.canvas_nodes:
            # 更新節點位置記錄
            dx = node["x"] - event.x
            dy = node["y"] - event.y
            node["x"] = event.x + dx * scale_factor
            node["y"] = event.y + dy * scale_factor
            
            # 同步更新文字大小（確保文字跟圖形框同步）
            new_font_size = max(6, int(9 * self.canvas_scale))
            self.canvas.itemconfig(node["text"], font=font_tuple(new_font_size, "bold"))
        
        # 顯示縮放比例
        self._update_status(f"縮放: {int(self.canvas_scale * 100)}%", "info")
    
    def _on_canvas_pan_start(self, event):
        """開始平移畫布（中鍵）"""
        self.pan_data["active"] = True
        self.pan_data["x"] = event.x
        self.pan_data["y"] = event.y
        self.canvas.config(cursor="fleur")
    
    def _on_canvas_pan_move(self, event):
        """平移畫布中"""
        if self.pan_data["active"]:
            dx = event.x - self.pan_data["x"]
            dy = event.y - self.pan_data["y"]
            
            # 移動所有元素
            self.canvas.move("all", dx, dy)
            
            # 更新節點位置記錄
            for node in self.canvas_nodes:
                node["x"] += dx
                node["y"] += dy
            
            self.pan_data["x"] = event.x
            self.pan_data["y"] = event.y
    
    def _on_canvas_pan_end(self, event):
        """結束平移畫布"""
        self.pan_data["active"] = False
        self.canvas.config(cursor="crosshair")
    
    def _show_canvas_context_menu(self, event):
        """顯示畫布右鍵選單（簡化版）"""
        menu = tk.Menu(self, tearoff=0)
        
        # 只保留自動排列功能
        menu.add_command(label=" 自動排列", command=self._auto_arrange_nodes)
        
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
    
    def _clear_canvas(self):
        """清空畫布"""
        if messagebox.askyesno("確認", "確定要清空畫布嗎？"):
            self.canvas.delete("all")
            self.canvas_nodes = []
            self.canvas_connections = []
            self._draw_grid()
            self._update_status("已清空畫布", "success")
    
    def _add_command_node(self, x, y):
        """在指定位置添加指令節點"""
        # 彈出對話視窗輸入指令
        command = simpledialog.askstring("添加指令", "請輸入指令內容：\n(例如：>移動至(100,100), 延遲0ms, T=0s000)")
        if command:
            color = self._get_command_color(command)
            display_text = self._get_command_display_text(command)
            self._create_canvas_node(display_text, color, x, y, original_command=command)
            self._update_status("已添加指令節點", "success")
    
    def _add_marker_node(self, x, y):
        """在指定位置添加標記節點"""
        # 彈出對話視窗輸入標記名
        marker_name = simpledialog.askstring("添加標記", "請輸入標記名稱：\n(例如：#start、#loop等)")
        if marker_name:
            if not marker_name.startswith('#'):
                marker_name = '#' + marker_name
            
            # 創建標記容器（暫無子元素）
            marker_item = {
                'type': 'marker',
                'name': marker_name,
                'children': []
            }
            self._draw_marker_container(marker_item, x, y)
            self._update_status("已添加標記節點", "success")
    
    def _edit_node(self, node_idx):
        """編輯節點內容"""
        if node_idx < 0 or node_idx >= len(self.canvas_nodes):
            return
        
        node = self.canvas_nodes[node_idx]
        current_command = node.get("original_command", node["command"])
        
        if node.get("is_marker"):
            # 編輯標記名
            new_name = simpledialog.askstring("編輯標記", f"當前標記：{current_command}\n請輸入新的標記名稱：", 
                                              initialvalue=current_command)
            if new_name and new_name != current_command:
                if not new_name.startswith('#'):
                    new_name = '#' + new_name
                node["original_command"] = new_name
                node["command"] = new_name
                # 更新顯示
                self.canvas.itemconfig(node["marker_text"], text=new_name)
                self._update_status("已更新標記名稱", "success")
        else:
            # 編輯普通指令
            new_command = simpledialog.askstring("編輯指令", f"當前指令：{current_command}\n請輸入新的指令：",
                                                 initialvalue=current_command)
            if new_command and new_command != current_command:
                node["original_command"] = new_command
                node["command"] = self._get_command_display_text(new_command)
                node["color"] = self._get_command_color(new_command)
                # 更新顯示
                self.canvas.itemconfig(node["text"], text=node["command"])
                self.canvas.itemconfig(node["rect"], fill=node["color"])
                self._update_status("已更新指令內容", "success")
    
    def _delete_node(self, node_idx):
        """刪除節點"""
        if node_idx < 0 or node_idx >= len(self.canvas_nodes):
            return
        
        if not messagebox.askyesno("確認", "確定要刪除此節點嗎？"):
            return
        
        node = self.canvas_nodes[node_idx]
        
        # 刪除canvas元素
        if node.get("is_marker"):
            # 刪除標記容器及所有子元素
            self.canvas.delete(node["container_rect"])
            self.canvas.delete(node["marker_text"])
            self.canvas.delete(node["separator"])
            for child_elem in node.get("child_elements", []):
                self.canvas.delete(child_elem["rect"])
                self.canvas.delete(child_elem["text"])
        else:
            # 刪除普通節點
            if "shadow" in node:
                self.canvas.delete(node["shadow"])
            self.canvas.delete(node["rect"])
            self.canvas.delete(node["text"])
        
        # 從列表中移除
        self.canvas_nodes.pop(node_idx)
        
        # 刪除相關連接線
        self.canvas_connections = [conn for conn in self.canvas_connections 
                                   if conn["from"] != node_idx and conn["to"] != node_idx]
        
        self._update_status("已刪除節點", "success")
    
    def _add_action_to_marker(self, marker_idx):
        """向標記添加子動作"""
        if marker_idx < 0 or marker_idx >= len(self.canvas_nodes):
            return
        
        node = self.canvas_nodes[marker_idx]
        if not node.get("is_marker"):
            return
        
        # 輸入新動作
        action = simpledialog.askstring("添加動作", "請輸入要添加的動作：\n(例如：>按下a, 延遲50ms, T=0s000)")
        if action:
            # 添加到標記的子元素列表
            node["marker_children"].append(action)
            
            # 重新繪製整個標記容器
            # 先刪除舊的
            self.canvas.delete(node["container_rect"])
            self.canvas.delete(node["marker_text"])
            self.canvas.delete(node["separator"])
            for child_elem in node.get("child_elements", []):
                self.canvas.delete(child_elem["rect"])
                self.canvas.delete(child_elem["text"])
            
            # 重新創建
            marker_item = {
                'type': 'marker',
                'name': node["original_command"],
                'children': node["marker_children"]
            }
            
            x, y = node["x"], node["y"]
            # 移除舊節點
            self.canvas_nodes.pop(marker_idx)
            # 插入新節點到相同位置
            self._draw_marker_container(marker_item, x, y)
            # 將新節點移動到正確的索引位置
            new_node = self.canvas_nodes.pop()
            self.canvas_nodes.insert(marker_idx, new_node)
            
            self._update_status("已添加動作到標記", "success")
    
    def _reset_canvas_zoom(self):
        """重置畫布縮放到100%"""
        if self.canvas_scale == 1.0:
            self._update_status("已是100%縮放", "info")
            return
        
        # 計算需要的縮放因子
        reset_factor = 1.0 / self.canvas_scale
        
        # 獲取畫布中心點
        width = self.canvas.winfo_width()
        height = self.canvas.winfo_height()
        center_x = width / 2
        center_y = height / 2
        
        # 以中心點為基準縮放
        self.canvas.scale("all", center_x, center_y, reset_factor, reset_factor)
        
        # 更新節點位置記錄
        for node in self.canvas_nodes:
            dx = node["x"] - center_x
            dy = node["y"] - center_y
            node["x"] = center_x + dx * reset_factor
            node["y"] = center_y + dy * reset_factor
        
        # 重置縮放比例
        self.canvas_scale = 1.0
        self._update_status("已重置縮放到100%", "success")
    
    def _auto_arrange_nodes(self):
        """智能自動排列節點（符合指令判斷邏輯）"""
        if not self.canvas_nodes:
            return
        
        # 建立標籤到節點索引的映射
        label_to_idx = {}
        for idx, node in enumerate(self.canvas_nodes):
            cmd = node.get("original_command", node.get("command", ""))
            if cmd.startswith('#') and not cmd.startswith('##'):
                label_to_idx[cmd.strip()] = idx
        
        # 建立節點層級和位置映射
        node_levels = {}  # {idx: level}
        node_columns = {}  # {idx: column}
        visited = set()
        
        def calculate_layout(idx, level=0, column=0):
            """遞迴計算節點的層級和列位置"""
            if idx in visited or idx >= len(self.canvas_nodes):
                return
            
            visited.add(idx)
            node_levels[idx] = level
            node_columns[idx] = column
            
            # 查找此節點的分支目標
            node = self.canvas_nodes[idx]
            cmd = node.get("original_command", node.get("command", ""))
            
            # 查找文字內容中的分支指令
            text_content = self.text_editor.get("1.0", tk.END)
            lines = text_content.split('\n')
            
            # 找到當前標籤後的分支指令
            in_current_label = False
            for line in lines:
                line = line.strip()
                if line == cmd:
                    in_current_label = True
                    continue
                
                if in_current_label:
                    # 檢查是否到下一個標籤
                    if line.startswith('#') and not line.startswith('##'):
                        break
                    
                    # 檢查分支指令
                    if line.startswith('>>#') or line.startswith('>>>#'):
                        target_label = '#' + line.split('#', 1)[1].split(',')[0].strip()
                        if target_label in label_to_idx:
                            target_idx = label_to_idx[target_label]
                            # 成功分支往右，失敗分支往更右
                            branch_column = column + 1 if line.startswith('>>#') else column + 2
                            calculate_layout(target_idx, level + 1, branch_column)
        
        # 從第一個節點開始計算
        if self.canvas_nodes:
            calculate_layout(0, 0, 0)
        
        # 根據層級和列進行排列
        x_spacing = 300
        y_spacing = 120
        start_x = 150
        start_y = 100
        
        for idx, node in enumerate(self.canvas_nodes):
            if idx not in node_levels:
                # 未訪問的節點按順序排列
                level = len([i for i in range(idx) if i in node_levels])
                column = 0
            else:
                level = node_levels[idx]
                column = node_columns[idx]
            
            new_x = start_x + column * x_spacing
            new_y = start_y + level * y_spacing
            
            # 計算位移
            dx = new_x - node["x"]
            dy = new_y - node["y"]
            
            # 移動節點
            if node.get("is_marker", False):
                # 移動標記容器
                self.canvas.move(node["container_rect"], dx, dy)
                self.canvas.move(node["marker_text"], dx, dy)
                self.canvas.move(node["separator"], dx, dy)
                for child_elem in node.get("child_elements", []):
                    self.canvas.move(child_elem["rect"], dx, dy)
                    self.canvas.move(child_elem["text"], dx, dy)
                    child_elem["x"] += dx
                    child_elem["y"] += dy
            else:
                # 移動普通節點
                if "shadow" in node:
                    self.canvas.move(node["shadow"], dx, dy)
                self.canvas.move(node["rect"], dx, dy)
                self.canvas.move(node["text"], dx, dy)
            
            # 更新節點位置
            node["x"] = new_x
            node["y"] = new_y
        
        # 更新所有連接線
        for i in range(len(self.canvas_nodes)):
            self._update_node_connections(i)
        
        # 調整畫布滾動區域
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        
        self._update_status("已智能排列節點", "success")
    
    def _auto_fold_all_trajectories(self):
        """自動摺疊所有軌跡區塊。"""
        self._refresh_trajectory_display(fold_all=True)

    def _simplify_trajectory_display(self, lines: list) -> list:
        """保留相容介面；軌跡只由 Text widget 的顯示標籤折疊。"""
        return lines
    
    def _create_command_buttons_in_frame(self, parent_frame):
        """在指定的父框架中創建快速指令按鈕區（分類選單切換）"""
        # 主容器框架
        cmd_frame = tk.Frame(parent_frame, bg="#2b2b2b")
        cmd_frame.pack(fill="both", expand=True, pady=(0, 10))
        
        self.button_categories = {
            "圖片辨識": [
                ("圖片辨識", "#9C27B0", self._capture_and_recognize, None),
                ("範圍辨識", "#7B1FA2", self._capture_region_for_recognition, None),
                ("移動至圖片", "#673AB7", None, ">移動至>pic01, T=1s500"),
                ("點擊圖片", "#3F51B5", None, ">左鍵點擊>pic01, T=1s500"),
                ("條件判斷", "#2196F3", None, ">if>pic01, T=1s500\n>>#標籤\n>>>#標籤"),
                ("等待圖片", "#1976D2", None, ">等待圖片>pic01, 等待T=0s000, T=1s500"),
                ("驗證碼辨識beta", "#E91E63", self._capture_region_for_ocr_input, None),
            ],
            "滑鼠鍵盤": [
                ("座標左鍵點擊", "#03A9F4", self._capture_left_click_coordinate, None),
                ("座標右鍵點擊", "#00BCD4", self._capture_right_click_coordinate, None),
                ("左鍵點擊", "#0288D1", None, ">左鍵點擊, T=0s500"),
                ("右鍵點擊", "#0097A7", None, ">右鍵點擊, T=0s500"),
                ("滑鼠移動", "#009688", None, ">移動至(0,0), T=0s500"),
                ("相對移動", "#FF5722", self._capture_relative_move, None),
                ("滑鼠滾輪", "#4CAF50", None, ">滾輪(1), T=0s500"),
                ("按下按鍵", "#8BC34A", self._capture_keyboard, None),
                ("放開按鍵", "#CDDC39", None, ">放開a, T=0s500"),
                ("輸入文字", "#9E9E9E", None, ">輸入文字>請輸入內容, T=0s500"),
                ("拖曳 (捕捉起點與終點)", "#0288D1", self._capture_drag_coordinate, None),
            ],
            "流程控制": [
                ("新增標籤", "#FFC107", None, "#標籤名稱"),
                ("跳轉標籤", "#FF9800", None, ">>#標籤名稱"),
                ("條件失敗跳轉", "#FF5722", None, ">>>#標籤名稱"),
                ("延遲等待", "#795548", None, ">延遲1000ms, T=0s500"),
            ],
            "迴圈控制": [
                ("重複N次", "#1565C0", None, ">重複>10次, T=0s500\n  # 在此處添加要重複的指令\n>重複結束, T=0s500"),
                ("條件迴圈", "#1976D2", None, ">當圖片存在>loading, T=0s500\n  # 在此處添加迴圈內的指令\n>迴圈結束, T=0s500"),
            ],
            "多條件與隨機": [
                ("全部圖片存在", "#00695C", None, ">if全部存在>pic01,pic02,pic03, T=0s500\n>>#全部找到\n>>>#缺少某個"),
                ("任一圖片存在", "#00796B", None, ">if任一存在>pic01,pic02,pic03, T=0s500\n>>#找到其中一個\n>>>#全部都沒有"),
                ("隨機延遲", "#388E3C", None, ">隨機延遲>100ms,500ms, T=0s500"),
                ("隨機分支", "#4CAF50", None, ">隨機執行>30%, T=0s500\n>>#執行A\n>>>#執行B"),
            ],
            "計時系統": [
                ("計數器觸發", "#E65100", None, ">計數器>找圖失敗, 3次後, T=0s500\n>>#下一步"),
                ("計時器觸發", "#F57C00", None, ">計時器>等待載入, 60秒後, T=0s500\n>>#逾時處理"),
                ("重置計數器", "#FF6F00", None, ">重置計數器>找圖失敗, T=0s500"),
                ("重置計時器", "#FF9800", None, ">重置計時器>等待載入, T=0s500"),
                ("開始", "#4CAF50", None, ">開始>10秒後, T=0s500"),
                ("結束", "#F44336", None, ">結束>60秒後, T=0s500"),
            ]
        }
        category_palette = {
            "圖片辨識": "#5D7894",
            "滑鼠鍵盤": "#5D7A66",
            "流程控制": "#827145",
            "迴圈控制": "#78658A",
            "多條件與隨機": "#965F73",
            "計時系統": "#70767C",
        }
        self._category_palette = category_palette
        
        # 創建分類選單按鈕區（上方）
        category_btn_frame = tk.Frame(cmd_frame, bg="#2b2b2b")
        category_btn_frame.pack(fill="x", padx=1, pady=(0, 1))
        
        # 創建分類按鈕
        self.category_buttons = {}
        self.current_category = "圖片辨識"  # 預設選中
        
        for idx, category_name in enumerate(self.button_categories.keys()):
            category_color = category_palette[category_name]

            btn = tk.Button(
                category_btn_frame,
                text=category_name,
                bg=category_color,
                activebackground=category_color,
                fg="white",
                font=font_tuple(9, "bold"),
                padx=10,
                pady=5,
                relief="sunken" if category_name == self.current_category else "raised",
                bd=1,
                cursor="hand2",
                command=lambda cat=category_name: self._switch_category(cat)
            )
            btn.grid(row=idx // 3, column=idx % 3, padx=(0, 1), pady=(0, 1), sticky="ew")
            self.category_buttons[category_name] = btn
            
            # 配置列權重使按鈕平均分配寬度
            category_btn_frame.grid_columnconfigure(idx % 3, weight=1)
        
        # 創建按鈕區外框
        button_area_frame = tk.Frame(cmd_frame, bg="#2b2b2b", relief="groove", bd=1, highlightbackground="#555555", highlightthickness=1)
        button_area_frame.pack(fill="both", expand=True, padx=1, pady=(0, 1))
        
        # 創建 Canvas 和 Scrollbar 以支援捲動（顯示當前分類的按鈕）
        canvas = tk.Canvas(button_area_frame, bg="#2b2b2b", highlightthickness=0)
        scrollbar = tk.Scrollbar(
            button_area_frame,
            orient="vertical",
            command=canvas.yview,
            bg=MIMIC_COLORS["input"],
            troughcolor=MIMIC_COLORS["background"],
            activebackground=MIMIC_COLORS["primary"],
            highlightthickness=0,
            width=12,
        )
        
        # 可捲動的按鈕容器
        self.button_container = tk.Frame(canvas, bg="#2b2b2b")
        
        # 配置 Canvas
        canvas.configure(yscrollcommand=scrollbar.set)
        
        # 放置 Canvas 和 Scrollbar
        canvas.pack(side="left", fill="both", expand=True, padx=1, pady=1)
        scrollbar.pack(side="right", fill="y")
        
        # 在 Canvas 上創建視窗
        canvas_window = canvas.create_window((0, 0), window=self.button_container, anchor="nw")
        
        # 綁定事件以更新捲動區域
        def _on_frame_configure(event=None):
            canvas.configure(scrollregion=canvas.bbox("all"))
        
        def _on_canvas_configure(event):
            # 更新 canvas_window 的寬度以匹配 canvas
            canvas.itemconfig(canvas_window, width=event.width)
        
        self.button_container.bind("<Configure>", _on_frame_configure)
        canvas.bind("<Configure>", _on_canvas_configure)
        
        # 滑鼠滾輪支援
        def _on_mousewheel(event):
            try:
                if canvas.winfo_exists():
                    canvas.yview_scroll(int(-1*(event.delta/120)), "units")
            except tk.TclError:
                pass
        
        canvas.bind("<MouseWheel>", _on_mousewheel)
        
        # 儲存 canvas 引用
        self.cmd_canvas = canvas
        
        # 顯示預設分類的按鈕
        self._show_category_buttons(self.current_category)
        self.after(100, lambda: self._switch_category(self.current_category))
    
    def _switch_category(self, category_name):
        """切換分類並更新按鈕顯示"""
        # 更新當前分類
        self.current_category = category_name
        
        # 更新分類按鈕的顏色
        for cat_name, btn in self.category_buttons.items():
            btn.config(
                bg=self._category_palette[cat_name],
                relief="sunken" if cat_name == category_name else "raised",
            )
        
        # 顯示該分類的按鈕
        self._show_category_buttons(category_name)
    
    def _show_category_buttons(self, category_name):
        """顯示指定分類的按鈕"""
        # 清空容器中的所有按鈕
        for widget in self.button_container.winfo_children():
            widget.destroy()
        
        # 獲取該分類的按鈕列表
        buttons = self.button_categories.get(category_name, [])
        button_color = self._category_palette.get(category_name, MIMIC_COLORS["primary"])
        
        # 創建按鈕（每行3個）
        for idx, (text, color, command, template) in enumerate(buttons):
            row = idx // 3
            col = idx % 3
            color = button_color
            
            if command:
                # 特殊功能按鈕（如圖片辨識）
                btn = tk.Button(
                    self.button_container,
                    text=text,
                    bg=color,
                    fg="white",
                    font=font_tuple(9, "bold"),
                    padx=8,
                    pady=6,
                    height=2,
                    relief="raised",
                    bd=1,
                    cursor="hand2",
                    command=command,
                    wraplength=100  # 文字換行
                )
            else:
                # 插入模板的按鈕
                btn = tk.Button(
                    self.button_container,
                    text=text,
                    bg=color,
                    fg="white",
                    font=font_tuple(9, "bold"),
                    padx=8,
                    pady=6,
                    height=2,
                    relief="raised",
                    bd=1,
                    cursor="hand2",
                    command=lambda t=template: self._insert_command_template(t),
                    wraplength=100  # 文字換行
                )
            
            btn.grid(row=row, column=col, padx=(0, 1), pady=(0, 1), sticky="ew")
            
            # 配置列權重使按鈕平均分配寬度
            self.button_container.grid_columnconfigure(col, weight=1)
    def _insert_command_template(self, template):
        """插入指令模板並套用內容感知 (v2.8)"""
        try:
            from parser.command_lang import translate_ui_string
            lang = getattr(self.parent, "actual_language", "繁體中文")
            template = translate_ui_string(template, lang)
        except ImportError:
            pass
        cursor_pos = self.text_editor.index(tk.INSERT)
        
        # 內容感知：自動尋找上一個圖片名稱
        if "pic01" in template:
            try:
                content = self.text_editor.get("1.0", tk.INSERT)
                # 尋找最近的 picXXX 名稱
                pic_matches = re.findall(r'>(?:辨識|移動至|if|左鍵點擊|右鍵點擊)>(pic[\w\d]+)', content)
                if pic_matches:
                    last_pic = pic_matches[-1]
                    template = template.replace("pic01", last_pic)
            except:
                pass

        # 內容感知：自動尋找上一個按下的按鍵
        if ">放開a" in template:
            try:
                content = self.text_editor.get("1.0", tk.INSERT)
                # 尋找最近的按下按鍵
                key_matches = re.findall(r'>按下([^,]+)', content)
                if key_matches:
                    last_key = key_matches[-1].strip()
                    template = template.replace(">放開a", f">放開{last_key}")
            except:
                pass

        # 在游標位置插入模板
        self.text_editor.insert(cursor_pos, template + "\n")
        
        # 更新狀態
        self._update_status(f"已插入指令模板", "success")
        
        # 聚焦到編輯器
        self.text_editor.focus_set()
    
    def _insert_module_reference(self):
        """插入模組引用"""
        # 獲取所有可用模組
        modules = []
        if os.path.exists(self.modules_dir):
            for filename in os.listdir(self.modules_dir):
                if filename.endswith('.txt'):
                    module_name = filename[:-4]
                    modules.append(module_name)
        
        if not modules:
            self._show_message("提示", "沒有可用的模組\n\n請先儲存模組（選擇指令後點擊「儲存新模組」）", "info")
            return
        
        # 創建對話視窗選擇模組
        dialog = tk.Toplevel(self)
        apply_mimic_window_style(dialog, self)
        dialog.title("選擇模組")
        dialog.minsize(400, 300)
        dialog.transient(self)
        dialog.grab_set()
        
        tk.Label(dialog, text="選擇要引用的模組：", font=font_tuple(9)).pack(pady=10)
        
        # 模組列表
        listbox = tk.Listbox(dialog, font=font_tuple(9), height=10)
        listbox.pack(fill="both", expand=True, padx=10, pady=5)
        
        for module in modules:
            listbox.insert(tk.END, module)
        
        # 選擇層級
        level_frame = tk.Frame(dialog)
        level_frame.pack(pady=5)
        
        tk.Label(level_frame, text="引用層級：", font=font_tuple(9)).pack(side="left", padx=5)
        level_var = tk.StringVar(value=">>")
        
        tk.Radiobutton(level_frame, text=">>  (條件成功)", variable=level_var, value=">>", font=font_tuple(9)).pack(side="left")
        tk.Radiobutton(level_frame, text=">>> (條件失敗)", variable=level_var, value=">>>", font=font_tuple(9)).pack(side="left")
        
        def insert():
            selection = listbox.curselection()
            if not selection:
                return
            
            module_name = listbox.get(selection[0])
            level = level_var.get()
            reference = f"{level}#{module_name}"
            
            # 插入到編輯器
            self.text_editor.insert(tk.INSERT, reference + "\n")
            self._update_status(f"已插入模組引用：{reference}", "success")
            dialog.destroy()
        
        # 按鈕
        btn_frame = tk.Frame(dialog)
        btn_frame.pack(pady=10)
        
        tk.Button(btn_frame, text="插入", command=insert, bg="#4CAF50", fg="white", 
                 font=font_tuple(9), padx=20, pady=5).pack(side="left", padx=5)
        tk.Button(btn_frame, text="取消", command=dialog.destroy, bg="#757575", fg="white",
                 font=font_tuple(9), padx=20, pady=5).pack(side="left", padx=5)
        # 雙擊也可以插入
        listbox.bind("<Double-Button-1>", lambda e: insert())
    

    def _open_image_gallery(self):
        self._gallery_window = ImageGalleryViewer(self, self)

    def _show_command_reference(self):
        """顯示指令說明視窗（2.7.4 版本 - 使用 grid 佈局）"""
        # 創建獨立的說明視窗
        ref_window = tk.Toplevel(self)
        set_window_icon(ref_window)
        ref_window.title("ChroLens Mimic - 指令說明")
        ref_window.minsize(1200, 750)
        ref_window.configure(bg="#1e1e1e")
        
        # 創建帶滾動條的 Canvas 容器
        container = tk.Frame(ref_window, bg="#1e1e1e")
        container.pack(fill="both", expand=True, padx=10, pady=10)
        
        # 創建 Canvas 和滾動條（深色樣式）
        canvas = tk.Canvas(container, bg="#1e1e1e", highlightthickness=0)
        scrollbar = tk.Scrollbar(
            container,
            orient="vertical",
            command=canvas.yview,
            bg=MIMIC_COLORS["input"],
            troughcolor=MIMIC_COLORS["background"],
            activebackground=MIMIC_COLORS["primary"],
            highlightthickness=0,
            width=12,
        )
        scrollable_frame = tk.Frame(canvas, bg="#1e1e1e")
        
        scrollable_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        
        canvas_window = canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)

        def _resize_reference_table(event):
            canvas.itemconfigure(canvas_window, width=event.width)

        canvas.bind("<Configure>", _resize_reference_table)
        
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        
        # 插入指令表格（使用 grid）
        self._insert_command_grid_table(scrollable_frame)
        
        # 底部提示文字
        info_frame = tk.Frame(ref_window, bg="#1e1e1e")
        info_frame.pack(fill="x", padx=10, pady=(0, 10))
        
        info_text = "提示：指令中的 T= 參數表示執行時間（格式：秒s毫秒，例如 T=1s500 表示 1.5 秒）｜所有座標和時間都可以根據需要調整"
        info_label = tk.Label(info_frame,
                             text=info_text,
                             font=font_tuple(9),
                             bg="#1e1e1e",
                             fg="#6a9955",
                             justify="left")
        info_label.pack(anchor="w")
        
        # 綁定滑鼠滾輪
        def _on_mousewheel(event):
            try:
                if canvas.winfo_exists():
                    canvas.yview_scroll(int(-1*(event.delta/120)), "units")
            except tk.TclError:
                pass  # Canvas 已銷毀，忽略
        
        canvas.bind("<MouseWheel>", _on_mousewheel)
        
        # 視窗關閉時解綁事件
        def _on_close():
            ref_window.destroy()
        
        ref_window.protocol("WM_DELETE_WINDOW", _on_close)
        
        # 確保視窗在編輯器之上
        ref_window.transient(self)
        ref_window.lift()
        ref_window.focus_force()

    def _configure_reference_tags(self, text_widget):
        """配置指令說明的文字標籤樣式（與編輯器一致）"""
        # 表格標題樣式
        text_widget.tag_config("header", foreground="#46DDC3", font=font_tuple(9, "bold"))
        
        # 表格框線樣式
        text_widget.tag_config("table_border", foreground="#569cd6")
        
        # 指令按鈕名稱
        text_widget.tag_config("button_name", foreground="#569cd6", font=font_tuple(9, "bold"))
        
        # 指令內容（與編輯器語法高亮一致）
        text_widget.tag_config("syntax_symbol", foreground="#d4d4d4")      # 淺灰色 - 符號
        text_widget.tag_config("syntax_time", foreground="#ce9178")        # 橘色 - 時間參數
        text_widget.tag_config("syntax_wait", foreground="#FFFF00")        # 亮黃色 - 等待關鍵字
        text_widget.tag_config("syntax_label", foreground="#4ec9b0")       # 青綠色 - 標籤
        text_widget.tag_config("syntax_keyboard", foreground="#9cdcfe")    # 淺藍色 - 鍵盤操作
        text_widget.tag_config("syntax_key_ctrl", foreground="#569cd6")
        text_widget.tag_config("syntax_key_alt", foreground="#dcdcaa")
        text_widget.tag_config("syntax_key_shift", foreground="#4ec9b0")
        text_widget.tag_config("syntax_key_plus", foreground="#d4d4d4")
        text_widget.tag_config("syntax_key_normal", foreground="#c586c0")
        text_widget.tag_config("syntax_mouse", foreground="#569cd6")       # 藍色 - 滑鼠座標
        text_widget.tag_config("syntax_image", foreground="#4ec9b0")       # 青綠色 - 圖片辨識
        text_widget.tag_config("syntax_condition", foreground="#c586c0")   # 紫色 - 條件判斷
        text_widget.tag_config("syntax_ocr", foreground="#4ec9b0")         # 青綠色 - OCR 文字
        text_widget.tag_config("syntax_delay", foreground="#dcdcaa")       # 淺黃色 - 延遲控制
        text_widget.tag_config("syntax_flow", foreground="#c586c0")        # 紫色 - 流程控制
        text_widget.tag_config("syntax_picname", foreground="#ce9178")     # 橘色 - 圖片名稱
        text_widget.tag_config("syntax_comment", foreground="#6a9955")     # 綠色 - 註解
        text_widget.tag_config("syntax_operator", foreground="#d4d4d4")    # 淺灰色 - 操作符
        
        # 說明文字
        text_widget.tag_config("description", foreground="#b8c5d6")

    def _insert_command_grid_table(self, parent_frame):
        """使用 grid 佈局插入指令表格（2.7.4 完整版本）"""
        # 定義所有指令的說明資料
        commands = [
            ("圖片辨識", ">按下>pic01, T=1s500", "捕捉目標圖片並自動產生點擊指令"),
            ("範圍辨識", ">範圍>pic01, 範圍(100,100,500,500), T=1s500", "設定搜尋區域以加速圖片辨識"),
            ("移動至圖片", ">移動至>pic01, T=1s500", "尋找圖片並將滑鼠移動至該處不點擊"),
            ("點擊圖片", ">左鍵點擊>pic01, T=1s500", "尋找圖片並點擊該處"),
            ("條件判斷", ">if>pic01, T=1s500 | >>#標籤 | >>>#標籤", "判斷圖片是否存在，存在跳轉分支A，否則跳轉分支B"),
            ("等待圖片", ">等待圖片>pic01, 等待T=0s000, T=1s500", "暫停執行直到指定圖片出現"),
            ("驗證碼辨識beta", ">OCR點擊>請輸入, T=1s500", "框選特定區域進行 OCR 並點擊輸入"),
            ("座標左鍵點擊", ">左鍵點擊(100,200), T=0s500", "捕捉絕對座標並點擊左鍵"),
            ("座標右鍵點擊", ">右鍵點擊(100,200), T=0s500", "捕捉絕對座標並點擊右鍵"),
            ("左鍵點擊", ">左鍵點擊, T=0s500", "在當前滑鼠位置點擊左鍵"),
            ("右鍵點擊", ">右鍵點擊, T=0s500", "在當前滑鼠位置點擊右鍵"),
            ("滑鼠移動", ">移動至(0,0), T=0s500", "將滑鼠移動至指定座標"),
            ("相對移動", ">相對移動(50,50), T=0s500", "從當前滑鼠位置進行相對偏移"),
            ("滑鼠滾輪", ">滾輪(1), T=0s500", "滾動滑鼠滾輪，正數向上負數向下"),
            ("按下按鍵", ">按下a, T=0s500", "捕捉並按下指定的鍵盤按鍵"),
            ("放開按鍵", ">放開a, T=0s500", "放開指定的鍵盤按鍵"),
            ("輸入文字", ">輸入文字>請輸入內容, T=0s500", "自動輸入指定的文字內容"),
            ("拖曳 (捕捉起點與終點)", ">拖曳(100,100,500,500), T=0s500", "捕捉兩點座標並執行拖曳動作"),
            ("新增標籤", "#標籤名稱", "定義一個可跳轉的執行點"),
            ("跳轉標籤", ">>#標籤名稱", "無條件跳轉到指定標籤"),
            ("條件失敗跳轉", ">>>#標籤名稱", "當上一行條件不成立時跳轉"),
            ("延遲等待", ">延遲1000ms, T=0s500", "暫停腳本執行指定毫秒"),
            ("重複N次", ">重複>10次, T=0s500", "開啟固定次數的迴圈執行"),
            ("條件迴圈", ">當圖片存在>loading, T=0s500", "當條件成立時持續迴圈執行"),
            ("全部圖片存在", ">if全部存在>pic01,pic02, T=0s500", "判斷多張圖片是否同時存在"),
            ("任一圖片存在", ">if任一存在>pic01,pic02, T=0s500", "判斷列表中是否有任意一張圖片存在"),
            ("隨機延遲", ">隨機延遲>100ms,500ms, T=0s500", "在指定的時間範圍內隨機等待"),
            ("隨機分支", ">隨機執行>30%, T=0s500", "以指定的機率隨機執行第一分支"),
            ("計數器觸發", ">計數器>找圖失敗, 3次後, T=0s500", "當同一計數器達到指定次數時觸發"),
            ("計時器觸發", ">計時器>等待載入, 60秒後, T=0s500", "當同一計時器經過指定秒數時觸發"),
            ("重置計數器", ">重置計數器>找圖失敗, T=0s500", "將指定的計數器歸零"),
            ("重置計時器", ">重置計時器>等待載入, T=0s500", "重新開始計算指定的計時器"),
            ("開始", ">開始>10秒後, T=0s500", "啟動一個背景任務（視具體功能而定）"),
            ("結束", ">結束>60秒後, T=0s500", "結束一個背景任務（視具體功能而定）")
        ]
        
        # 表頭與資料列共用同一組欄位，確保欄寬一致。
        headers = ["指令按鈕", "指令內容", "說明"]
        column_widths = (180, 500, 350)
        column_weights = (2, 6, 4)
        for col, (width, weight) in enumerate(zip(column_widths, column_weights)):
            parent_frame.grid_columnconfigure(
                col,
                minsize=width,
                weight=weight,
                uniform="command_reference",
            )

        for col, header in enumerate(headers):
            label = tk.Label(parent_frame, text=header, font=font_tuple(9), bg="#2d2d30", fg="#ffffff", padx=10, pady=8, relief="solid", borderwidth=1)
            label.grid(row=0, column=col, sticky="nsew")

        command_rows = []

        def make_click_handler(selected_widgets):
            def on_click(event=None):
                for row_widgets in command_rows:
                    for widget in row_widgets:
                        widget.config(bg="#1e1e1e")

                for widget in selected_widgets:
                    widget.config(bg="#264f78")

            return on_click
        
        # 插入指令資料
        for row, (button_name, command, description) in enumerate(commands, start=1):
            # 按鈕名稱
            btn_label = tk.Label(parent_frame, text=button_name, font=font_tuple(9), bg="#1e1e1e", fg="#569cd6", padx=10, pady=5, anchor="w", relief="solid", borderwidth=1)
            btn_label.grid(row=row, column=0, sticky="nsew")
            
            # 指令內容
            cmd_text = tk.Text(parent_frame, font=font_tuple(9, monospace=True), bg="#1e1e1e", fg="#d4d4d4", width=1, height=1, wrap="none", padx=10, pady=5, relief="solid", borderwidth=1, highlightthickness=0)
            cmd_text.grid(row=row, column=1, sticky="nsew")
            
            self._configure_reference_tags(cmd_text)
            self._insert_command_with_syntax_highlight(cmd_text, command)
            cmd_text.config(state="disabled")
            
            # 說明
            desc_label = tk.Label(parent_frame, text=description, font=font_tuple(9), bg="#1e1e1e", fg="#b8c5d6", padx=10, pady=5, anchor="w", wraplength=420, relief="solid", borderwidth=1)
            desc_label.grid(row=row, column=2, sticky="nsew")

            widgets = [btn_label, cmd_text, desc_label]
            command_rows.append(widgets)
            click_handler = make_click_handler(widgets)

            for widget in widgets:
                widget.bind("<Button-1>", click_handler)

    def _insert_command_with_syntax_highlight(self, text_widget, command):
        """插入單一指令並套用語法高亮"""
        pos = 0
        while pos < len(command):
            if command[pos] == '>':
                text_widget.insert("end", '>', "syntax_symbol")
                pos += 1
            elif command[pos] == '#':
                text_widget.insert("end", command[pos:], "syntax_comment")
                break
            elif command[pos:pos+2] == 'T=':
                end = pos + 2
                while end < len(command) and command[end] not in ' ,\n': end += 1
                text_widget.insert("end", command[pos:end], "syntax_time")
                pos = end
            elif command[pos:pos+3] == 'pic':
                end = pos + 3
                while end < len(command) and command[end] not in ' ,\n>': end += 1
                text_widget.insert("end", command[pos:end], "syntax_image")
                pos = end
            elif any(command.startswith(kw, pos) for kw in ['if', '辨識', '移動', '點擊', '等待', '設定', '重複', '當', '延遲']):
                end = pos
                while end < len(command) and command[end] not in ' ,>\n': end += 1
                keyword = command[pos:end]
                tag = "syntax_label"
                if keyword.startswith('if'): tag = "syntax_condition"
                elif keyword in ['辨識', '移動至', '點擊圖片']: tag = "syntax_image"
                elif '文字' in keyword: tag = "syntax_ocr"
                elif '延遲' in keyword: tag = "syntax_delay"
                elif keyword in ['重複', '重複結束', '當', '迴圈結束', '隨機執行']: tag = "syntax_flow"
                text_widget.insert("end", keyword, tag)
                pos = end
            elif any(command.startswith(kw, pos) for kw in ['左鍵', '右鍵', '滾輪', '移動至', '按', '按下', '放開']):
                end = pos
                while end < len(command) and command[end] not in ' ,\n>(': end += 1
                keyword = command[pos:end]
                tag = "syntax_mouse" if any(k in keyword for k in ['左鍵', '右鍵', '滾輪', '移動至']) else "syntax_keyboard"
                text_widget.insert("end", keyword, tag)
                pos = end
            else:
                text_widget.insert("end", command[pos], "description")
                pos += 1

    
    def _on_combo_click(self, event):
        """點擊下拉選單時重新整理列表"""
        self._refresh_script_list()
    
    def _refresh_script_list(self):
        """重新整理腳本下拉選單內容"""
        script_dir = os.path.join(os.getcwd(), "scripts")
        if not os.path.exists(script_dir):
            os.makedirs(script_dir)
        
        # 獲取所有腳本（去除副檔名）
        scripts = [f for f in os.listdir(script_dir) if f.endswith('.json')]
        display_scripts = [os.path.splitext(f)[0] for f in scripts]
        
        # 第一個選項固定為"新增腳本"
        all_options = ["新增腳本"] + sorted(display_scripts)
        self.script_combo['values'] = all_options
    
    def _on_script_selected(self, event):
        """處理腳本選擇事件"""
        selected = self.script_var.get()
        
        if selected == "新增腳本":
            # 彈出簡單命名對話視窗
            self._show_create_script_dialog()
        else:
            # 載入選中的腳本
            script_dir = os.path.join(os.getcwd(), "scripts")
            self.script_path = os.path.join(script_dir, selected + ".json")
            
            # 載入前檢查檔案是否存在且有效
            if os.path.exists(self.script_path):
                try:
                    with open(self.script_path, 'r', encoding='utf-8') as f:
                        test_data = json.load(f)
                    # 檢查是否為有效的腳本格式
                    if isinstance(test_data, dict) and ("events" in test_data or "settings" in test_data):
                        self._load_script()
                    else:
                        self._show_message("錯誤", f"腳本格式不正確：{selected}", "error")
                except Exception as e:
                    self._show_message("錯誤", f"無法讀取腳本：{e}", "error")
            else:
                self._show_message("警告", f"腳本檔案不存在：{selected}", "warning")
    
    def _show_create_script_dialog(self):
        """顯示新增腳本命名對話視窗"""
        dialog = tk.Toplevel(self)
        set_window_icon(dialog)
        dialog.title("")
        dialog.minsize(300, 100)
        dialog.resizable(False, False)
        dialog.transient(self)
        dialog.grab_set()
        
        # 文字輸入框
        entry_var = tk.StringVar()
        entry = tk.Entry(dialog, textvariable=entry_var, font=font_tuple(11), width=25)
        entry.pack(padx=20, pady=20)
        entry.focus()
        
        # 確定按鈕
        def on_confirm():
            name = entry_var.get().strip()
            if name:
                dialog.result = name
                dialog.destroy()
        
        btn = tk.Button(dialog, text="確定", command=on_confirm, 
                       font=font_tuple(9), bg="#4CAF50", fg="white",
                       padx=30, pady=5)
        btn.pack(pady=5)
        
        # 綁定 Enter 鍵
        entry.bind('<Return>', lambda e: on_confirm())
        
        # 置中顯示
        dialog.update_idletasks()
        x = self.winfo_x() + (self.winfo_width() - dialog.winfo_width()) // 2
        y = self.winfo_y() + (self.winfo_height() - dialog.winfo_height()) // 2
        dialog.geometry(f"+{x}+{y}")
        
        dialog.result = None
        dialog.wait_window()
        
        # 如果有輸入名稱，創建腳本
        if dialog.result:
            self._create_custom_script(dialog.result)
    
    def _create_custom_script(self, custom_name):
        """建立自訂腳本"""
        custom_name = custom_name.strip()
        
        # 檢查檔名是否合法
        if any(char in custom_name for char in ['/', '\\', ':', '*', '?', '"', '<', '>', '|']):
            self._show_message("錯誤", "檔名包含非法字元", "error")
            return
        
        script_dir = os.path.join(os.getcwd(), "scripts")
        script_path = os.path.join(script_dir, custom_name + ".json")
        
        # 檢查檔案是否已存在
        if os.path.exists(script_path):
            self._show_message("提示", f"腳本「{custom_name}」已存在", "warning")
            return
        
        # 建立空白腳本
        try:
            new_settings = {
                "speed": "100",
                "repeat": "1",
                "repeat_time": "00:00:00",
                "stop_condition": "repeat",
                "repeat_interval": "00:00:00",
                "random_interval": False,
                "script_hotkey": "",
                "script_actions": [],
                "window_info": None,
            }
            empty_script = {"events": [], "settings": new_settings.copy()}
            
            with open(script_path, 'w', encoding='utf-8') as f:
                json.dump(empty_script, f, ensure_ascii=False, indent=2)
            
            # 設定為當前腳本
            self.script_path = script_path
            self.original_settings = new_settings.copy()
            
            # 載入空白腳本
            self.text_editor.delete("1.0", "end")
            # 不再顯示標題文字，直接空白
            
            # 重新整理列表並選中新腳本
            self._refresh_script_list()
            self.script_var.set(custom_name)
            
            self.status_label.config(
                text=f"已建立新腳本: {custom_name}",
                bg="#e8f5e9",
                fg="#2e7d32"
            )
            
        except Exception as e:
            self._show_message("錯誤", f"建立腳本失敗:\n{e}", "error")
    
    def _load_script(self):
        """載入腳本並轉換為文字指令"""
        self._remove_trajectory_markers()
        if not self.script_path or not os.path.exists(self.script_path):
            self.text_editor.delete("1.0", "end")
            self._refresh_trajectory_display()
            # 不再顯示標題文字，直接空白
            return
        
        try:
            # === 檢查檔案大小，決定是否需要過濾軌跡 ===
            file_size = os.path.getsize(self.script_path)
            should_filter = False
            
            # 超過 1MB 的檔案提示使用者
            if file_size > 1024 * 1024:
                response = self._show_confirm(
                    "大型腳本偵測",
                    f"此腳本檔案較大 ({file_size / 1024 / 1024:.2f} MB)\n"
                    "是否自動過濾滑鼠軌跡以提升效能？\n\n"
                    "（建議選擇「是」，可大幅減少檔案大小）\n"
                    "註：拖曳操作的軌跡會完整保留"
                )
                should_filter = response
            
            # 載入 JSON
            with open(self.script_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
                
            # === 檢查是否為群組播放組合 ===
            if data.get("is_group", False):
                self.text_editor.delete("1.0", "end")
                self._show_message("無法編輯", "群組播放組合無法直接在編輯器中修改！\n\n請單獨開啟左側列表中的個別腳本進行編輯，群組播放佇列請在主介面中操作。", "warning")
                self.text_editor.insert("end", "# [系統提示] 您正在嘗試開啟群組播放佇列\n# 此檔案格式為虛擬組合，無法直接編輯\n# 若要修改動作，請單獨開啟組合內的各別腳本")
                self._apply_syntax_highlighting()
                self._refresh_trajectory_display()
                return
            
            # === 應用軌跡過濾 ===
            if should_filter and isinstance(data, dict) and 'events' in data:
                original_count = len(data.get('events', []))
                
                # 呼叫過濾函數
                data['events'] = filter_mouse_trajectory(data['events'])
                
                filtered_count = len(data['events'])
                reduction = original_count - filtered_count
                reduction_percent = (reduction / original_count * 100) if original_count > 0 else 0
                
                # 顯示過濾結果
                self._show_message(
                    "軌跡過濾完成",
                    f"已智能過濾滑鼠軌跡\n\n"
                    f"原始事件數: {original_count:,}\n"
                    f"過濾後: {filtered_count:,}\n"
                    f"減少: {reduction:,} ({reduction_percent:.1f}%)\n\n"
                    f"註：拖曳操作的軌跡已完整保留",
                    "info"
                )
            
            # 儲存原始設定（防止儲存時被預設值覆蓋）
            if isinstance(data, dict) and "settings" in data:
                self.original_settings = data["settings"].copy()
            elif isinstance(data, dict) and "events" in data:
                # 舊格式：沒有 settings 區塊，使用預設值
                self.original_settings = {
                    "speed": "100",
                    "repeat": "1",
                    "repeat_time": "00:00:00",
                    "stop_condition": "repeat",
                    "repeat_interval": "00:00:00",
                    "random_interval": False,
                    "script_hotkey": "",
                    "script_actions": [],
                    "window_info": None
                }
            else:
                # 純 events 陣列格式
                self.original_settings = {
                    "speed": "100",
                    "repeat": "1",
                    "repeat_time": "00:00:00",
                    "stop_condition": "repeat",
                    "repeat_interval": "00:00:00",
                    "random_interval": False,
                    "script_hotkey": "",
                    "script_actions": [],
                    "window_info": None
                }
            
            # 轉換為文字指令（增加錯誤處理）
            try:
                text_commands = self._json_to_text(data)
                
                # 檢查轉換結果是否有效（避免載入空內容）
                if not text_commands or text_commands.strip() == "":
                    raise ValueError("轉換結果為空")
                
                # 只有轉換成功且有內容才更新編輯器
                self.text_editor.delete("1.0", "end")
                self.text_editor.insert("1.0", text_commands)
                
                # 載入後套用語法高亮
                self._apply_syntax_highlighting()
                self._refresh_trajectory_display()
                
                self._update_status(
                    f"已載入: {os.path.basename(self.script_path)} ({len(data.get('events', []))}筆事件)",
                    "success"
                )
            except Exception as convert_error:
                # 轉換失敗不清空編輯器，顯示錯誤訊息
                import traceback
                error_detail = traceback.format_exc()
                
                error_msg = f"# 轉換失敗：{convert_error}\n\n"
                error_msg += f"# 錯誤詳情：\n# {error_detail.replace(chr(10), chr(10) + '# ')}\n\n"
                error_msg += "# 原始 JSON 資料：\n"
                error_msg += json.dumps(data, ensure_ascii=False, indent=2)
                
                self.text_editor.delete("1.0", "end")
                self.text_editor.insert("1.0", error_msg)
                
                self._update_status(f"警告: 轉換失敗: {convert_error}", "warning")
                
                self._show_message(
                    "警告", 
                    f"腳本轉換失敗，可能包含異常資料：\n\n{convert_error}\n\n"
                    f"已顯示原始 JSON 資料，請查看日誌或手動修復。",
                    "warning"
                )
            
        except Exception as e:
            self._show_message("錯誤", f"載入腳本失敗:\n{e}", "error")
            self._update_status(f"錯誤: 載入失敗: {e}", "error")
    
    def _format_generic_event(self, event: dict, rel_delay: float = 0.0) -> str:
        """
        通用格式化 (作為後備)
        用於處理未被顯式處理的事件類型
        """
        event_type = event.get("type", "")
        time_suffix = f", T={self._format_time(rel_delay)}"
        
        if event_type == "mouse":
            evt = event.get("event")
            btn = "左鍵" if event.get("button") == "left" else "右鍵" if event.get("button") == "right" else "中鍵"
            x, y = event.get("x"), event.get("y")
            coord_str = f"({x},{y})" if x is not None else ""
            
            if evt == "down": return f"按下{btn}{coord_str}{time_suffix}"
            if evt == "up": return f"放開{btn}{coord_str}{time_suffix}"
            if evt == "move": return f"移動至{coord_str}{time_suffix}"
            if evt == "wheel": return f"滾輪({event.get('delta', 0)}){time_suffix}"
        
        elif event_type == "keyboard":
            evt = event.get("event")
            key = event.get("name", "")
            if evt == "down": return f"按下{key}{time_suffix}"
            if evt == "up": return f"放開{key}{time_suffix}"
            
        # 如果無法格式化，返回描述性字串
        return f"未知指令({event_type}){time_suffix}"

    def _parse_time(self, time_str: str) -> float:
        """解析時間字串為秒數"""
        # T=17s500 或 T=1m30s500
        time_str = time_str.replace("T=", "").strip()
        
        total_seconds = 0.0
        
        # 解析分鐘
        if "m" in time_str:
            parts = time_str.split("m")
            total_seconds += float(parts[0]) * 60
            time_str = parts[1]
        
        # 解析秒和毫秒
        if "s" in time_str:
            parts = time_str.split("s")
            total_seconds += float(parts[0])
            if len(parts) > 1 and parts[1]:
                total_seconds += float(parts[1]) / 1000
        
        return total_seconds
    
    def _parse_branches(self, next_lines):
        """
        解析分支指令
        :param next_lines: 後續行列表
        :return: 分支字典
        """
        branches = {}
        
        for line in next_lines[:5]:  # 只看接下來5行
            line = line.strip()
            # 強化：處理空行和僅包含空白字元的行
            if not line or line.isspace():
                continue
            # 遇到新指令或標籤就停止
            if line.startswith(">") or line.startswith("#"):
                break
            
            # 成功分支
            success_pattern = r'\s*成功→(.+)'
            match = re.match(success_pattern, line)
            if match:
                branches["success"] = self._parse_branch_action(match.group(1).strip())
                continue
            
            # 失敗分支
            failure_pattern = r'\s*失敗→(.+)'
            match = re.match(failure_pattern, line)
            if match:
                branches["failure"] = self._parse_branch_action(match.group(1).strip())
                continue
            
            # 執行分支
            execute_pattern = r'\s*執行→(.+)'
            match = re.match(execute_pattern, line)
            if match:
                branches["execute"] = self._parse_branch_action(match.group(1).strip())
                continue
        
        return branches
    
    def _parse_condition_branches(self, next_lines: list) -> dict:
        """
        解析條件判斷的分支(成功/失敗)
        :param next_lines: 後續行列表
        :return: 分支字典 {'success': {...}, 'failure': {...}}
        """
        branches = {}
        
        for line in next_lines[:5]:  # 只看接下來5行
            line = line.strip()
            # 強化：處理空行和僅包含空白字元的行
            if not line or line.isspace():
                continue
            # 遇到新指令或標籤就停止
            if line.startswith(">") or line.startswith("#"):
                break
            
            # 成功分支：成功→繼續 / 成功→停止 / 成功→跳到#標籤
            success_pattern = r'成功→(.+)'
            match = re.match(success_pattern, line)
            if match:
                action_str = match.group(1).strip()
                if action_str == "繼續":
                    branches["success"] = {"action": "continue"}
                elif action_str == "停止":
                    branches["success"] = {"action": "stop"}
                elif action_str.startswith("跳到#"):
                    label = action_str.replace("跳到#", "").strip()
                    branches["success"] = {"action": "jump", "target": label}
                continue
            
            # 失敗分支：失敗→繼續 / 失敗→停止 / 失敗→跳到#標籤
            failure_pattern = r'失敗→(.+)'
            match = re.match(failure_pattern, line)
            if match:
                action_str = match.group(1).strip()
                if action_str == "繼續":
                    branches["failure"] = {"action": "continue"}
                elif action_str == "停止":
                    branches["failure"] = {"action": "stop"}
                elif action_str.startswith("跳到#"):
                    label = action_str.replace("跳到#", "").strip()
                    branches["failure"] = {"action": "jump", "target": label}
                continue
        
        return branches
    
    def _parse_simple_condition_branches(self, next_lines: list) -> dict:
        """
        解析簡化條件判斷的分支(>> 成功, >>> 失敗)
        :param next_lines: 後續行列表
        :return: 分支字典 {'success': {...}, 'failure': {...}}
        
         修正：只搜尋緊接著的分支指令，不跳過其他指令
        """
        branches = {}
        
        for line in next_lines[:5]:  # 只看接下來5行
            line_stripped = line.strip()
            
            # 空行跳過
            if not line_stripped or line_stripped.isspace():
                continue
            
            #  關鍵修正：遇到任何非分支的 > 指令就停止搜尋
            # 這確保分支指令必須緊接在條件判斷後面
            if line_stripped.startswith(">") and not line_stripped.startswith(">>"):
                # 不是分支指令，停止搜尋
                break
            
            # 遇到標籤定義時停止（不是##開頭的標籤引用）
            if line_stripped.startswith("#") and not line_stripped.startswith("##"):
                break
            
            # 失敗分支（三個>）
            if line_stripped.startswith(">>>"):
                action_str = line_stripped[3:].strip()
                
                if not action_str or action_str == "繼續":
                    branches["failure"] = {"action": "continue"}
                elif action_str == "停止":
                    branches["failure"] = {"action": "stop"}
                elif action_str.startswith("跳到#"):
                    # 跳轉到標籤（完整格式：'跳到#標籤'）
                    label = action_str[3:].strip()
                    branches["failure"] = {"action": "jump", "target": label}
                elif action_str.startswith("#"):
                    # 簡化格式：直接寫 '>>>#標籤' 或 '>>>#標籤*N' 表示跳轉到該標籤並執行N次
                    #  修復：沒有指定次數時，預設為無限迴圈（999999次）
                    label_with_count = action_str[1:].strip()
                    if "*" in label_with_count:
                        label, count_str = label_with_count.split("*", 1)
                        try:
                            count = int(count_str.strip())
                            branches["failure"] = {"action": "jump", "target": label.strip(), "repeat_count": count}
                        except ValueError:
                            branches["failure"] = {"action": "jump", "target": label_with_count, "repeat_count": 999999}
                    else:
                        # 沒有指定次數，預設無限迴圈
                        branches["failure"] = {"action": "jump", "target": label_with_count, "repeat_count": 999999}
                else:
                    # 其他文字視為註解，儲存下來（保留使用者的註解內容）
                    branches["failure"] = {"action": "continue", "comment": action_str}
                continue
            
            # 成功分支（兩個>）
            elif line_stripped.startswith(">>"):
                action_str = line_stripped[2:].strip()
                
                if not action_str or action_str == "繼續":
                    branches["success"] = {"action": "continue"}
                elif action_str == "停止":
                    branches["success"] = {"action": "stop"}
                elif action_str.startswith("跳到#"):
                    # 跳轉到標籤（完整格式：'跳到#標籤'）
                    label = action_str[3:].strip()
                    branches["success"] = {"action": "jump", "target": label}
                elif action_str.startswith("#"):
                    # 簡化格式：直接寫 '>>#標籤' 或 '>>#標籤*N' 表示跳轉到該標籤並執行N次
                    #  修復：沒有指定次數時，預設為無限迴圈（999999次）
                    label_with_count = action_str[1:].strip()
                    if "*" in label_with_count:
                        label, count_str = label_with_count.split("*", 1)
                        try:
                            count = int(count_str.strip())
                            branches["success"] = {"action": "jump", "target": label.strip(), "repeat_count": count}
                        except ValueError:
                            branches["success"] = {"action": "jump", "target": label_with_count, "repeat_count": 999999}
                    else:
                        # 沒有指定次數，預設無限迴圈
                        branches["success"] = {"action": "jump", "target": label_with_count, "repeat_count": 999999}
                else:
                    # 其他文字視為註解，儲存下來（保留使用者的註解內容）
                    branches["success"] = {"action": "continue", "comment": action_str}
                continue
        
        # 不設定預設值，讓呼叫者決定是否需要預設行為
        return branches
    
    def _parse_branch_action(self, action: str) -> dict:
        """
        解析分支動作
        :param action: 動作字串
        :return: 動作字典
        """
        # 跳到標籤
        jump_pattern = r'跳到\s*#(.+)'
        match = re.match(jump_pattern, action)
        if match:
            return {"action": "jump", "label": match.group(1).strip()}
        
        # 重試
        retry_pattern = r'重試(\d+)次(?:,?\s*間隔([\d.]+)[sS])?'
        match = re.match(retry_pattern, action)
        if match:
            return {
                "action": "retry",
                "count": int(match.group(1)),
                "interval": float(match.group(2)) if match.group(2) else 1.0
            }
        
        # 繼續
        if action == "繼續":
            return {"action": "continue"}
    
    def _parse_combat_command_to_json(self, command_line: str, start_time: float) -> dict:
        """
        解析戰鬥指令並轉換為JSON格式
        :param command_line: 戰鬥指令行
        :param start_time: 起始時間戳
        :return: JSON事件字典
        """
        from combat_command_parser import CombatCommandParser
        
        parser = CombatCommandParser()
        result = parser.parse_combat_command(command_line)
        
        if result:
            # 添加時間戳
            result["time"] = start_time
            return result
        
        return None
    
    def _format_combat_event(self, event: dict) -> str:
        """
        將戰鬥事件轉換為文字指令格式
        :param event: 戰鬥事件字典
        :return: 文字指令字串
        """
        event_type = event.get("type")
        
        # 啟動自動戰鬥
        if event_type == "start_combat":
            enemies = event.get("enemies", [])
            attack_key = event.get("attack_key", "1")
            skills = event.get("skills", [])
            
            parts = ["啟動自動戰鬥"]
            if enemies:
                parts.append(f"敵人[{', '.join(enemies)}]")
            parts.append(f"攻擊鍵{attack_key}")
            if skills:
                parts.append(f"技能[{','.join(skills)}]")
            
            return ", ".join(parts)
        
        # 尋找並攻擊
        elif event_type == "find_and_attack":
            template = event.get("template", "")
            move_duration = event.get("move_duration", 0.3)
            
            return f"尋找並攻擊[{template}], 移動時間{move_duration}s"
        
        # 迴圈攻擊
        elif event_type == "loop_attack":
            templates = event.get("templates", [])
            attack_key = event.get("attack_key", "1")
            interval = event.get("interval", 1.0)
            
            return f"迴圈攻擊[{', '.join(templates)}], 攻擊鍵{attack_key}, 間隔{interval}s"
        
        # 智能戰鬥
        elif event_type == "smart_combat":
            priority = event.get("priority", [])
            attack_key = event.get("attack_key", "1")
            skills = event.get("skills", [])
            
            parts = ["智能戰鬥"]
            if priority:
                parts.append(f"優先順序[{' > '.join(priority)}]")
            parts.append(f"攻擊鍵{attack_key}")
            if skills:
                parts.append(f"技能[{','.join(skills)}]")
            
            return ", ".join(parts)
        
        # 設定戰鬥區域
        elif event_type == "set_combat_region":
            region = event.get("region", {})
            x = region.get("x", 0)
            y = region.get("y", 0)
            w = region.get("width", 0)
            h = region.get("height", 0)
            
            return f"設定戰鬥區域[X={x}, Y={y}, W={w}, H={h}]"
        
        # 暫停/恢復/停止
        elif event_type == "pause_combat":
            return "暫停戰鬥"
        elif event_type == "resume_combat":
            return "恢復戰鬥"
        elif event_type == "stop_combat":
            return "停止戰鬥"
        
        return ""
    
    def _format_branch_action(self, branch: dict) -> str:
        """
        將分支動作字典轉換為文字格式(簡化版, 不帶→符號)
        :param branch: 分支字典 {"action": "continue"/"stop"/"jump", "target": "label"}
        :return: 文字格式的分支動作
        """
        action = branch.get("action", "continue")
        
        if action == "continue":
            # 如果有註解內容，輸出註解；否則不輸出
            comment = branch.get("comment", "")
            return comment if comment else ""
        elif action == "stop":
            return "停止"
        elif action == "jump":
            target = branch.get("target", "")
            repeat_count = branch.get("repeat_count", 1)
            #  優化顯示：999999視為無限迴圈，不顯示次數；其他次數才顯示
            if repeat_count == 999999:
                # 無限迴圈，不顯示次數
                return f"#{target}"
            elif repeat_count > 1:
                # 有限次數迴圈
                return f"#{target}*{repeat_count}"
            else:
                # 只跳轉1次
                return f"#{target}"
        
        return ""  # 預設值
    
    def _save_script(self):
        """儲存文字指令回JSON格式（支援模組引用展開）"""
        if not self.script_path:
            self._show_message("警告", "沒有指定要儲存的腳本檔案", "warning")
            return

        if self.grid_mode:
            if self._grid_loading:
                self._update_status("網格仍在載入，完成後再儲存。", "warning")
                return
            self._save_grid_to_text()
        
        try:
            # 獲取編輯器內容
            text_content = self.text_editor.get("1.0", "end-1c")
            
            #  展開模組引用（將 >>#a 替換為模組內容）
            expanded_content = self._expand_module_references(text_content)
            
            # 檢查是否只有註解和空行（避免儲存空腳本）
            has_commands = False
            for line in expanded_content.split("\n"):
                line_stripped = line.strip()
                if line_stripped and not line_stripped.startswith("#"):
                    has_commands = True
                    break
            
            if not has_commands:
                self._show_message(
                    "警告", 
                    "腳本沒有任何指令，無法儲存！\n\n請先添加指令（以 > 或 # 開頭的行）",
                    "warning"
                )
                self._update_status("警告: 無法儲存：腳本無指令", "warning")
                return
            
            # 轉換為JSON（使用展開後的內容）
            json_data = self._text_to_json(expanded_content)
            
            # 二次檢查：確保轉換後的events不為空
            if not json_data.get("events") or len(json_data.get("events", [])) == 0:
                self._show_message(
                    "錯誤", 
                    "指令解析失敗，無法產生有效的事件！\n\n可能原因：\n"
                    "• 指令格式不正確\n"
                    "• 缺少必要欄位（如時間T=）\n"
                    "• 座標或按鍵名稱解析失敗\n\n"
                    "請檢查編輯器中的指令格式。",
                    "error"
                )
                self._update_status("錯誤: 解析失敗：events為空", "error")
                return
            
            #  雙向驗證：將JSON轉回文字，確保可以正確還原
            try:
                verification_text = self._json_to_text(json_data)
                # 簡單檢查：確保轉換後有內容
                if not verification_text or len(verification_text.strip()) < 10:
                    raise ValueError("JSON轉文字驗證失敗：內容過短")
            except Exception as verify_error:
                self._show_message(
                    "錯誤",
                    f"雙向驗證失敗！\n\n儲存的JSON無法正確轉回文字格式。\n\n錯誤：{verify_error}\n\n請檢查指令格式。",
                    "error"
                )
                self._update_status("錯誤: 雙向驗證失敗", "error")
                return
            
            # 備份原檔案
            backup_path = self.script_path + ".backup"
            if os.path.exists(self.script_path):
                try:
                    with open(self.script_path, 'r', encoding='utf-8') as f:
                        with open(backup_path, 'w', encoding='utf-8') as bf:
                            bf.write(f.read())
                except:
                    pass  # 備份失敗不影響儲存流程
            
            # 使用臨時檔案儲存（防止寫入失敗損毀原檔案）
            temp_path = self.script_path + ".tmp"
            with open(temp_path, 'w', encoding='utf-8') as f:
                json.dump(json_data, f, indent=2, ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            
            # 驗證臨時檔案內容
            with open(temp_path, 'r', encoding='utf-8') as f:
                verify_data = json.load(f)
                if not verify_data.get("events") or len(verify_data.get("events", [])) == 0:
                    raise ValueError("儲存後驗證失敗：events為空")
                
                #  再次雙向驗證：確保儲存的檔案可以正確讀取
                verify_text_2 = self._json_to_text(verify_data)
                if not verify_text_2 or len(verify_text_2.strip()) < 10:
                    raise ValueError("儲存檔案二次驗證失敗")
            
            # 驗證成功後才替換原檔案
            os.replace(temp_path, self.script_path)

            reference_issues = self.image_reference_index.diagnose(
                event.get("image") for event in json_data.get("events", [])
            )
            if reference_issues and self.parent and hasattr(self.parent, "log"):
                for issue_type, reference, matches in reference_issues:
                    if issue_type == "missing":
                        self.parent.log(f"[圖片索引] 找不到圖片參照：{reference}")
                    else:
                        self.parent.log(f"[圖片索引] 同名圖片參照：{reference} -> {', '.join(matches)}")
            
            event_count = len(json_data.get("events", []))
            self._update_status(
                f"已儲存: {os.path.basename(self.script_path)} ({event_count}筆事件)",
                "success"
            )
            
        except ValueError as ve:
            # 解析/驗證錯誤
            self._show_message("錯誤", f"儲存驗證失敗:\n{ve}", "error")
            self._update_status(f"錯誤: 驗證失敗: {ve}", "error")
            # 清理臨時檔案
            temp_path = self.script_path + ".tmp"
            if os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except:
                    pass
        except Exception as e:
            # 其他錯誤
            self._show_message("錯誤", f"儲存腳本失敗:\n{e}", "error")
            self._update_status(f"錯誤: 儲存失敗: {e}", "error")
            # 清理臨時檔案
            temp_path = self.script_path + ".tmp"
            if os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except:
                    pass
    
    # ==================== 內嵌自訂模組功能 ====================
    
    def _load_modules_inline(self):
        """載入模組列表"""
        self.module_listbox.delete(0, tk.END)
        
        if not os.path.exists(self.modules_dir):
            os.makedirs(self.modules_dir, exist_ok=True)
            return
        
        modules = [f for f in os.listdir(self.modules_dir) if f.endswith('.txt')]
        for module in sorted(modules):
            display_name = os.path.splitext(module)[0]
            self.module_listbox.insert(tk.END, display_name)
    
    def _on_module_selected_inline(self, event):
        """模組選取事件"""
        selection = self.module_listbox.curselection()
        if not selection:
            return
        
        module_name = self.module_listbox.get(selection[0])
        module_path = os.path.join(self.modules_dir, f"{module_name}.txt")
        
        try:
            with open(module_path, 'r', encoding='utf-8') as f:
                content = f.read()
            
            self.module_preview.config(state="normal")
            self.module_preview.delete("1.0", tk.END)
            self.module_preview.insert("1.0", content)
            
            #  為模組預覽套用語法高亮
            self._apply_syntax_highlighting_to_widget(self.module_preview)
            
            # 不再設為 disabled，允許編輯
            # self.module_preview.config(state="disabled")
        except Exception as e:
            self.module_preview.config(state="normal")
            self.module_preview.delete("1.0", tk.END)
            self.module_preview.insert("1.0", f"讀取失敗: {e}")
            # self.module_preview.config(state="disabled")
    
    def _save_module_edits_inline(self):
        """儲存對模組內容的修改"""
        selection = self.module_listbox.curselection()
        if not selection:
            self._show_message("提示", "請先從左側選擇一個模組", "warning")
            return
            
        module_name = self.module_listbox.get(selection[0])
        module_path = os.path.join(self.modules_dir, f"{module_name}.txt")
        
        content = self.module_preview.get("1.0", tk.END).strip()
        if not content:
            self._show_message("提示", "模組內容不能為空", "warning")
            return
            
        try:
            with open(module_path, 'w', encoding='utf-8') as f:
                f.write(content)
            self._show_message("成功", f"模組 [{module_name}] 已儲存修改", "info")
            self._apply_syntax_highlighting_to_widget(self.module_preview)
        except Exception as e:
            self._show_message("錯誤", f"儲存失敗: {e}", "error")
    
    def _save_new_module_inline(self):
        """儲存新模組（內嵌版，支援標記引用）"""
        try:
            selected_text = self.text_editor.get(tk.SEL_FIRST, tk.SEL_LAST)
        except:
            self._show_message("提示", "請先在編輯器中選取（反白）要儲存的指令", "warning")
            return
        
        if not selected_text.strip():
            self._show_message("提示", "選取的內容為空", "warning")
            return
        
        # 自動檢測模組名稱（如果選取內容以#開頭，提取標記名）
        lines = selected_text.strip().split('\n')
        suggested_name = ""
        
        if lines[0].startswith('#') and not lines[0].startswith('##'):
            # 第一行是標記，使用標記名作為預設模組名
            suggested_name = lines[0].strip()[1:]  # 移除#
        
        # 詢問模組名稱
        module_name = simpledialog.askstring(
            "模組名稱",
            "請輸入自訂模組的名稱：\n\n提示：如果儲存標記（例如#a），可以直接用'a'作為模組名",
            parent=self,
            initialvalue=suggested_name
        )
        
        if not module_name:
            return
        
        # 儲存模組（檔案名為 mod_模組名.txt）
        module_path = os.path.join(self.modules_dir, f"mod_{module_name}.txt")
        
        try:
            with open(module_path, 'w', encoding='utf-8') as f:
                f.write(selected_text)
            
            # 重新載入列表
            self._load_modules_inline()
            
            # 選中新建的模組
            for i in range(self.module_listbox.size()):
                if self.module_listbox.get(i) == module_name:
                    self.module_listbox.selection_clear(0, tk.END)
                    self.module_listbox.selection_set(i)
                    self.module_listbox.see(i)
                    self._on_module_selected_inline(None)
                    break
            
            self.status_label.config(
                text=f"模組已儲存：mod_{module_name}.txt (可使用 >#mod_{module_name} 引用)",
                bg="#e8f5e9",
                fg="#2e7d32"
            )
        except Exception as e:
            self._show_message("錯誤", f"儲存模組失敗：{e}", "error")
    
    def _insert_module_inline(self):
        """插入選取的模組（內嵌版）"""
        selection = self.module_listbox.curselection()
        if not selection:
            self._show_message("提示", "請先選擇要插入的模組", "warning")
            return
        
        module_name = self.module_listbox.get(selection[0])
        module_path = os.path.join(self.modules_dir, f"{module_name}.txt")
        
        try:
            with open(module_path, 'r', encoding='utf-8') as f:
                content = f.read()
            
            # 在游標位置插入
            self.text_editor.insert(tk.INSERT, content + "\n")
            
            self.status_label.config(
                text=f"已插入模組：{module_name}",
                bg="#e8f5e9",
                fg="#2e7d32"
            )
        except Exception as e:
            self._show_message("錯誤", f"插入模組失敗：{e}", "error")
    
    def _delete_module_inline(self):
        """刪除選取的模組（內嵌版）"""
        selection = self.module_listbox.curselection()
        if not selection:
            self._show_message("提示", "請先選擇要刪除的模組", "warning")
            return
        
        module_name = self.module_listbox.get(selection[0])
        
        # 確認刪除
        if not self._show_confirm("確認刪除", f"確定要刪除模組「{module_name}」嗎？"):
            return
        
        module_path = os.path.join(self.modules_dir, f"{module_name}.txt")
        
        try:
            os.remove(module_path)
            
            # 清空預覽
            self.module_preview.config(state="normal")
            self.module_preview.delete("1.0", tk.END)
            self.module_preview.config(state="disabled")
            
            # 重新載入列表
            self._load_modules_inline()
            
            self.status_label.config(
                text=f"已刪除模組：{module_name}",
                bg="#e8f5e9",
                fg="#2e7d32"
            )
        except Exception as e:
            self._show_message("錯誤", f"刪除模組失敗：{e}", "error")
    
    def _expand_module_references(self, text_content):
        """展開模組引用：將 >#mod_a 替換為模組內容
        
        用於在儲存或執行時，將標記引用替換為實際的模組內容
        
         新格式規則：
        1. 模組引用格式：>#mod_模組名 (例如：>#mod_a, >#mod_click01)
        2. 模組名只包含英文字母、數字和底線，長度1-30個字符
        3. 模組檔案儲存為 mod_模組名.txt (例如：mod_a.txt, mod_click01.txt)
        4. 分支指令（>>、>>>）永遠不會被當作模組引用
        """
        lines = text_content.split('\n')
        expanded_lines = []
        
        for line in lines:
            stripped = line.strip()
            
            #  新格式：匹配 >#mod_模組名
            # 正則表達式：^>#mod_([a-zA-Z0-9_]{1,30})$
            # 例如：>#mod_a, >#mod_click01, >#mod_戰鬥迴圈
            if re.match(r'^>#mod_([a-zA-Z0-9_\u4e00-\u9fa5]{1,30})$', stripped):
                match = re.match(r'^>#mod_([a-zA-Z0-9_\u4e00-\u9fa5]{1,30})$', stripped)
                module_ref = match.group(1)  # 獲取模組名（a、click01等）
                
                # 嘗試載入對應的模組（檔案名為 mod_模組名.txt）
                module_path = os.path.join(self.modules_dir, f"mod_{module_ref}.txt")
                
                if os.path.exists(module_path):
                    try:
                        with open(module_path, 'r', encoding='utf-8') as f:
                            module_content = f.read()
                        
                        # 處理模組內容，直接添加
                        module_lines = module_content.strip().split('\n')
                        for module_line in module_lines:
                            expanded_lines.append(module_line)
                    except Exception as e:
                        # 載入失敗，保留原始引用並添加註釋
                        expanded_lines.append(f"{line}  # 模組載入失敗: {e}")
                else:
                    # 模組不存在，保留原始引用並添加註釋
                    expanded_lines.append(f"{line}  # 模組不存在: mod_{module_ref}.txt")
            else:
                # 非模組引用，直接保留（包括分支指令 >>、>>> 等）
                expanded_lines.append(line)
        
        return '\n'.join(expanded_lines)
    
    def _get_module_content(self, module_name):
        """獲取模組內容（用於預覽和引用）"""
        module_path = os.path.join(self.modules_dir, f"{module_name}.txt")
        if os.path.exists(module_path):
            try:
                with open(module_path, 'r', encoding='utf-8') as f:
                    return f.read()
            except:
                return None
        return None
    
    # ==================== 右鍵選單功能 ====================
    
    
    def _on_text_modified(self, event=None):
        """文字內容修改時觸發語法高亮（優化版：防抖動處理）"""
        if self.text_editor.get("1.0", "end-1c") == self._trajectory_source_text:
            self.text_editor.edit_modified(False)
            return

        # 重置 modified 標誌
        self.text_editor.edit_modified(False)
        
        #  使用防抖動機制：取消之前的延遲任務
        if hasattr(self, '_highlight_after_id'):
            self.after_cancel(self._highlight_after_id)
        
        # 延遲執行語法高亮以提高效能（延長至150ms避免卡頓）
        self._highlight_after_id = self.after(150, self._apply_syntax_highlighting)
        if hasattr(self, "_trajectory_refresh_after_id"):
            self.after_cancel(self._trajectory_refresh_after_id)
        self._trajectory_refresh_after_id = self.after(180, self._refresh_trajectory_display)
    
    def _apply_syntax_highlighting(self):
        self._apply_syntax_highlighting_to_widget(self.text_editor)

    def _apply_syntax_highlighting_to_widget(self, text_widget):
        """為指定的Text小工具套用語法高亮"""
        try:
            content = text_widget.get("1.0", "end-1c")
            
            # 清除所有舊標籤
            for tag in text_widget.tag_names():
                if tag.startswith("syntax_"):
                    text_widget.tag_remove(tag, "1.0", "end")
            
            # 定義需要高亮的模式
            patterns = [
                # 符號與結構
                (r'^>+?', 'syntax_symbol'),
                (r',', 'syntax_symbol'),
                
                # 標籤
                (r'^#\S+', 'syntax_label'),
                (r'>>#\S+', 'syntax_label'),
                (r'>>>#\S+', 'syntax_label'),
                
                # 延遲
                (r'>延遲\d+ms', 'syntax_delay'),
                (r'>隨機延遲>[^,]+', 'syntax_delay'),
                
                # 條件與判斷
                (r'>if>[^,]+', 'syntax_condition'),
                (r'>if全部存在>[^,]+', 'syntax_condition'),
                (r'>if任一存在>[^,]+', 'syntax_condition'),
                
                # 迴圈與流程控制
                (r'>重複>[^,]+', 'syntax_flow'),
                (r'>當圖片存在>[^,]+', 'syntax_flow'),
                (r'>隨機執行>[^,]+', 'syntax_flow'),
                
                # OCR
                (r'>OCR點擊>[^,]+', 'syntax_ocr'),
                
                # 圖片操作
                (r'>(?:按下|範圍|移動至|左鍵點擊|等待圖片)>pic\w*', 'syntax_image'),
                (r'>辨識>pic\w*', 'syntax_image'),
                
                # 滑鼠操作
                (r'>(?:左鍵點擊|右鍵點擊)\(\d+,\d+\)', 'syntax_mouse'),
                (r'>(?:左鍵點擊|右鍵點擊)(?!>)', 'syntax_mouse'),
                (r'>移動至\(\d+,\d+\)', 'syntax_mouse'),
                (r'>相對移動\(-?\d+,-?\d+\)', 'syntax_mouse'),
                (r'>滾輪\(-?\d+\)', 'syntax_mouse'),
                (r'>拖曳\(\d+,\d+,\d+,\d+\)', 'syntax_mouse'),
                
                # 鍵盤輸入 (簡單標示，稍後還有詳細處理)
                (r'>輸入文字>[^,]+', 'syntax_keyboard'),
                
                # 計時與計數系統
                (r'>(?:計數器|計時器|重置計數器|重置計時器|開始|結束)>[^,]+', 'syntax_time'),
                
                # 參數 (例如 T=1s500)
                (r'T=\d+[smh]\d*', 'syntax_time'),
                
                # 等待關鍵字
                (r'等待', 'syntax_wait'),
                
                # 註解
                (r'# .*', 'syntax_comment'),
                (r'//.*', 'syntax_comment_inline'),
            ]
            
            # 加入英文翻譯對應的 Patterns
            try:
                from parser.command_lang import COMMAND_MAP_EN
                eng_patterns = []
                for p, tag in patterns:
                    for zh, en in COMMAND_MAP_EN.items():
                        if zh in p:
                            eng_patterns.append((p.replace(zh, en), tag))
                patterns.extend(eng_patterns)
            except: pass

            # 逐行正則匹配
            lines = content.split('\n')
            for line_num, line in enumerate(lines, 1):
                # 尋找並標記
                for pattern, tag in patterns:
                    for match in re.finditer(pattern, line):
                        start_idx = f"{line_num}.{match.start()}"
                        end_idx = f"{line_num}.{match.end()}"
                        text_widget.tag_add(tag, start_idx, end_idx)
                        
                # 獨立處理按鍵高亮 (>按下alt+tab, 等等)
                for match in re.finditer(r'(>(?:按下|放開|KeyDown|KeyUp|Press)?)([a-zA-Z0-9+]+)(?=,|$)', line):
                    # 防止匹配到 T=...
                    if 'T=' in match.group(): continue
                    
                    prefix_str = match.group(1)
                    key_str = match.group(2)
                    base_offset_prefix = match.start(1)
                    base_offset_key = match.start(2)
                    
                    # 給予 >按下 淺藍色
                    text_widget.tag_add('syntax_keyboard', f"{line_num}.{base_offset_prefix}", f"{line_num}.{base_offset_prefix + len(prefix_str)}")
                    
                    # Tokenize key string (+, ctrl, alt, etc.)
                    for sub_match in re.finditer(r'[a-zA-Z0-9]+|\+', key_str):
                        token = sub_match.group()
                        start_idx = f"{line_num}.{base_offset_key + sub_match.start()}"
                        end_idx = f"{line_num}.{base_offset_key + sub_match.end()}"
                        
                        if token.lower() in ('ctrl', 'win'):
                            text_widget.tag_add('syntax_key_ctrl', start_idx, end_idx)
                        elif token.lower() == 'alt':
                            text_widget.tag_add('syntax_key_alt', start_idx, end_idx)
                        elif token.lower() == 'shift':
                            text_widget.tag_add('syntax_key_shift', start_idx, end_idx)
                        elif token == '+':
                            text_widget.tag_add('syntax_key_plus', start_idx, end_idx)
                        else:
                            text_widget.tag_add('syntax_key_normal', start_idx, end_idx)
                            
                # 特別標記 pic名稱 (橘色)
                for match in re.finditer(r'pic[a-zA-Z0-9_\u4e00-\u9fa5]+', line):
                    start_idx = f"{line_num}.{match.start()}"
                    end_idx = f"{line_num}.{match.end()}"
                    text_widget.tag_add('syntax_picname', start_idx, end_idx)
                    
        except Exception as e:
            import traceback
            with open("smart_parser_error.log", "w") as f:
                f.write(traceback.format_exc())
    
    def _validate_script(self, content=None):
        """腳本語法與邏輯檢查器 (Linter) - 僅作標示，不阻擋儲存"""
        if content is None:
            content = self.text_editor.get("1.0", "end-1c")
            
        # 清除舊的錯誤標籤
        self.text_editor.tag_remove("syntax_error", "1.0", "end")
        self.text_editor.tag_config("syntax_error", underline=True, underlinefg="red", background="#5a1d1d")
        
        lines = content.split('\n')
        
        # 1. 收集所有已定義的標籤
        defined_labels = set()
        for line in lines:
            stripped = line.strip()
            # 定義標籤如 #標籤, #b標籤, 但不是註解 # (帶空格) 或 >>#
            if stripped.startswith('#') and not stripped.startswith('##') and not stripped.startswith('# '):
                # 處理帶時間參數或後續字串的情況
                lbl = stripped.split(',')[0].strip()
                defined_labels.add(lbl)
        
        # 2. 狀態追蹤
        pressed_keys = {} # 記錄按下的鍵: 行號
        
        import re
        for offset, line in enumerate(lines):
            line_num = offset + 1
            stripped = line.strip()
            
            # 檢查缺少的跳轉目標標籤
            if stripped.startswith('>>#') or stripped.startswith('>>>#'):
                # 擷取跳轉目標 (>>#標籤名稱)
                match = re.search(r'>>>(#\S+)|>>(#\S+)', stripped)
                if match:
                    target = (match.group(1) or match.group(2)).split(',')[0].strip()
                    if target not in defined_labels:
                        self.text_editor.tag_add("syntax_error", f"{line_num}.0", f"{line_num}.end")
            
            # 檢查按鍵是否成對
            if stripped.startswith('>按下'):
                # 提取按鍵名
                match = re.search(r'>按下([^,]+)', stripped)
                if match:
                    key = match.group(1).strip()
                    pressed_keys[key] = line_num
            elif stripped.startswith('>放開'):
                match = re.search(r'>放開([^,]+)', stripped)
                if match:
                    key = match.group(1).strip()
                    if key in pressed_keys:
                        del pressed_keys[key]
                        
        # 3. 標示所有未放開的按鍵
        for key, line_num in pressed_keys.items():
            self.text_editor.tag_add("syntax_error", f"{line_num}.0", f"{line_num}.end")

    def _toggle_eng_mode(self):
        if self.eng_mode_var.get():
            self._translate_script_to_lang("English")
        else:
            lang = getattr(self.parent, "actual_language", "繁體中文")
            self._translate_script_to_lang(lang)
            
    def _translate_script_to_current_lang(self):
        lang = getattr(self.parent, "actual_language", "繁體中文")
        self._translate_script_to_lang(lang)

    def _translate_script_to_lang(self, lang):
        try:
            from parser.command_lang import translate_ui_string, translate_script_line_to_canonical

            if self.grid_mode and self._grid_loading:
                self.eng_mode_var.set(not self.eng_mode_var.get())
                self._update_status("網格仍在載入，完成後再切換 ENG mode。", "warning")
                return
            if self.grid_mode:
                self._save_grid_to_text()
            
            content = self.text_editor.get("1.0", "end-1c")
            lines = content.split('\n')
            
            translated_lines = []
            for line in lines:
                if line.lstrip().startswith("#"):
                    translated_lines.append(line)
                    continue
                zh_line = translate_script_line_to_canonical(line)
                target_line = translate_ui_string(zh_line, lang)
                translated_lines.append(target_line)
                
            new_content = '\n'.join(translated_lines)
            
            self._replace_editor_text(new_content)
            self._apply_syntax_highlighting()
            if self.grid_mode:
                self._load_text_to_grid()
        except Exception as e:
            self._show_message("Error", f"Failed to translate script: {e}", "error")

    def _show_context_menu(self, event):
        """顯示右鍵選單"""
        # 檢查是否有選取文字
        try:
            selected_text = self.text_editor.get(tk.SEL_FIRST, tk.SEL_LAST)
            has_selection = bool(selected_text.strip())
        except:
            has_selection = False
        
        # 創建右鍵選單
        context_menu = tk.Menu(self, tearoff=0)
        
        if has_selection:
            context_menu.add_command(
                label="儲存為自訂模組",
                command=self._save_selection_as_module
            )
            context_menu.add_separator()
        
        # 載入已存在的模組子選單
        modules_menu = tk.Menu(context_menu, tearoff=0)
        
        # 取得所有模組
        module_files = []
        if os.path.exists(self.modules_dir):
            module_files = [f for f in os.listdir(self.modules_dir) if f.endswith('.txt')]
        
        if module_files:
            for module_file in sorted(module_files):
                module_name = os.path.splitext(module_file)[0]
                modules_menu.add_command(
                    label=module_name,
                    command=lambda name=module_name: self._insert_module_from_menu(name)
                )
            context_menu.add_cascade(label="插入自訂模組", menu=modules_menu)
        else:
            context_menu.add_command(
                label="插入自訂模組 (無可用模組)",
                state="disabled"
            )
        
        # 顯示選單
        try:
            context_menu.tk_popup(event.x_root, event.y_root)
        finally:
            context_menu.grab_release()
    
    def _save_selection_as_module(self):
        """將選取的文字儲存為自訂模組"""
        try:
            selected_text = self.text_editor.get(tk.SEL_FIRST, tk.SEL_LAST)
        except:
            self._show_message("提示", "請先選取（反白）要儲存的指令", "warning")
            return
        
        if not selected_text.strip():
            self._show_message("提示", "選取的內容為空", "warning")
            return
        
        # 詢問模組名稱
        module_name = simpledialog.askstring(
            "自訂模組名稱",
            "請輸入模組名稱：",
            parent=self
        )
        
        if not module_name:
            return
        
        # 儲存模組（檔案名為 mod_模組名.txt）
        module_path = os.path.join(self.modules_dir, f"mod_{module_name}.txt")
        
        try:
            with open(module_path, 'w', encoding='utf-8') as f:
                f.write(selected_text)
            
            # 重新載入右側模組列表
            self._load_modules_inline()
            
            # 選中新建的模組
            for i in range(self.module_listbox.size()):
                if self.module_listbox.get(i) == module_name:
                    self.module_listbox.selection_clear(0, tk.END)
                    self.module_listbox.selection_set(i)
                    self.module_listbox.see(i)
                    self._on_module_selected_inline(None)
                    break
            
            self.status_label.config(
                text=f"模組已儲存：mod_{module_name}.txt (可使用 >#mod_{module_name} 引用)",
                bg="#e8f5e9",
                fg="#2e7d32"
            )
        except Exception as e:
            self._show_message("錯誤", f"儲存失敗：{e}", "error")
    
    def _insert_module_from_menu(self, module_name):
        """從右鍵選單插入模組"""
        module_path = os.path.join(self.modules_dir, f"{module_name}.txt")
        
        try:
            with open(module_path, 'r', encoding='utf-8') as f:
                content = f.read()
            
            # 在游標位置插入
            self.text_editor.insert(tk.INSERT, content + "\n")
        except Exception as e:
            self._show_message("錯誤", f"讀取模組失敗：{e}", "error")
    
    # ==================== 執行功能 ====================
    
    def _execute_script(self):
        """執行當前文字指令（先儲存再執行）"""
        if not self.parent:
            self.status_label.config(text="錯誤: 無法執行：找不到主程式")
            return
        
        # 確保不在錄製或播放狀態 (移到最前面，防止覆蓋正在執行中的事件)
        if hasattr(self.parent, 'recording') and self.parent.recording:
            self.status_label.config(text="錯誤: 請先停止錄製")
            return
        if hasattr(self.parent, 'playing') and self.parent.playing:
            self.status_label.config(text="錯誤: 已在播放中")
            return

        # 1. 先儲存腳本
        if not self.script_path:
            self._show_message("提示", "請先建立或選擇一個腳本", "warning")
            return
        
        # 儲存當前內容
        self._save_script()
        
        # 2. 確認儲存成功後再執行
        if not os.path.exists(self.script_path):
            self.status_label.config(text="錯誤: 執行失敗：腳本未儲存")
            return
        
        try:
            # 3. 讀取儲存後的腳本
            with open(self.script_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            # 4. 載入到主程式
            if hasattr(self.parent, 'events'):
                self.parent.events = data.get("events", [])
            else:
                self.status_label.config(text="錯誤: 主程式缺少events屬性")
                return
            
            if hasattr(self.parent, 'metadata'):
                self.parent.metadata = data.get("settings", {})
            
            # (移除對 core_recorder.events 的直接修改，因為 ChroLens_Mimic.py 的 _continue_play_record() 會處理)
            
            # 5. 更新主程式設定
            settings = data.get("settings", {})
            if hasattr(self.parent, 'speed_var'):
                self.parent.speed_var.set(settings.get("speed", "100"))
            if hasattr(self.parent, 'repeat_var'):
                self.parent.repeat_var.set(settings.get("repeat", "1"))
            if hasattr(self.parent, 'repeat_time_var'):
                self.parent.repeat_time_var.set(settings.get("repeat_time", "00:00:00"))
            if hasattr(self.parent, "_load_stop_condition"):
                self.parent._load_stop_condition(settings)
            if hasattr(self.parent, 'repeat_interval_var'):
                self.parent.repeat_interval_var.set(settings.get("repeat_interval", "00:00:00"))
            
            # 同步更新主程式的腳本選擇（避免選擇不一致）
            if hasattr(self.parent, 'script_var'):
                script_name = os.path.splitext(os.path.basename(self.script_path))[0]
                self.parent.script_var.set(script_name)
            
            # 6. 保留腳本記錄的視窗狀態，供主程式播放前比較
            if hasattr(self.parent, 'recorded_window_info'):
                window_info = settings.get("window_info")
                if isinstance(window_info, dict):
                    self.parent.recorded_window_info = window_info
                elif settings.get("window_size"):
                    window_size = settings["window_size"]
                    self.parent.recorded_window_info = {
                        "size": tuple(window_size),
                        "position": (0, 0),
                        "dpi_scale": 1.0,
                        "screen_resolution": (1920, 1080),
                        "client_size": tuple(window_size),
                    }
                else:
                    self.parent.recorded_window_info = None
            
            # 7. 確認狀態並執行腳本
            event_count = len(data.get("events", []))
            if event_count == 0:
                self.status_label.config(text="錯誤: 腳本無事件")
                if hasattr(self.parent, 'log'):
                    self.parent.log("錯誤: 腳本無事件，無法執行")
                return
            
            self.status_label.config(text=f"執行中... ({event_count}筆事件)")
            
            # 記錄日誌
            if hasattr(self.parent, 'log'):
                script_name = os.path.splitext(os.path.basename(self.script_path))[0]
                self.parent.log(f"從編輯器執行腳本：{script_name}（{event_count}筆事件）")
            
            # 調用 play_record（直接播放）
            if hasattr(self.parent, 'play_record'):
                self.parent.play_record()
            else:
                self.status_label.config(text="錯誤: 主程式缺少play_record方法")
                
        except Exception as e:
            self.status_label.config(text=f"錯誤: 執行失敗：{e}")
            if hasattr(self.parent, 'log'):
                self.parent.log(f"錯誤: 編輯器執行失敗：{e}")
    
    # ==================== 圖片辨識功能 ====================
    
    def _show_image_help(self):
        """顯示圖片使用說明"""
        help_text = """
 圖片辨識使用說明

【方法1: 使用截圖功能（推薦新手）】
1. 點擊「圖片辨識」按鈕
2. 框選螢幕上要辨識的目標區域
3. 系統自動命名為 pic01, pic02... 並插入指令
4. 您可以手動將圖片重新命名為有意義的名稱

【方法2: 自行放入圖片（進階使用者）】
1. 準備圖片檔案（建議使用去背景或純淨的圖片）
   - 支援格式: .png, .jpg, .jpeg, .bmp, .gif
   - 建議大小: 50x50 ~ 200x200 px
   - 圖片越純淨,辨識越準確

2. 圖片命名規則（任何以 pic 開頭的命名都可以）:
    純數字: pic01, pic02, pic999
    中文描述: pic血條, pic怪物, pic確定按鈕
    中文+數字: pic王01, pic王02, pic小怪03
    英文描述: pic右上角, pic_button, pic_monster
   
   注意: 必須以 "pic" 開頭才能被辨識

3. 放入圖片資料夾:
    {images_path}

4. 在編輯器中輸入指令（無需寫副檔名）:
   >辨識>pic01, T=0s000
   >移動至>pic血條, T=0s000
   >左鍵點擊>pic怪物, T=0s000
   >if>pic王01, T=0s000

【注意事項】
 圖片名稱必須以 "pic" 開頭才能被辨識
 編輯器會自動搜尋對應的圖片檔案（任何副檔名）
 指令中不需要寫副檔名（例如寫 pic血條 即可，不用寫 pic血條.png）
 使用去背景或高對比圖片可提升辨識準確度
 避免過小的圖片（建議 > 30x30 px）

【範例】
假設你放入了 pic登入按鈕.png
在編輯器中輸入:
  >辨識>pic登入按鈕, T=0s000
  >>=點擊
  >>>=找不到

系統會自動找到並使用 pic登入按鈕.png 進行辨識
"""
        
        help_text = help_text.replace("{images_path}", self.images_dir)
        
        # 創建說明視窗
        help_win = tk.Toplevel(self)
        apply_mimic_window_style(help_win, self)
        help_win.title("圖片辨識使用說明")
        help_win.minsize(600, 550)
        help_win.resizable(False, False)
        
        # 文字區域
        text_area = tk.Text(
            help_win,
            wrap="word",
            font=font_tuple(9),
            bg=MIMIC_COLORS["input"],
            fg=MIMIC_COLORS["foreground"],
            insertbackground=MIMIC_COLORS["foreground"],
            padx=15,
            pady=15,
            relief="flat"
        )
        text_area.pack(fill="both", expand=True, padx=10, pady=10)
        text_area.insert("1.0", help_text)
        text_area.config(state="disabled")
        
        # 關閉按鈕
        close_btn = tk.Button(
            help_win,
            text="知道了",
            font=font_tuple(9, "bold"),
            bg=MIMIC_COLORS["success"],
            fg="white",
            padx=30,
            pady=8,
            cursor="hand2",
            command=help_win.destroy
        )
        close_btn.pack(pady=10)
        
        # 居中顯示
        help_win.update_idletasks()
        x = self.winfo_x() + (self.winfo_width() - help_win.winfo_width()) // 2
        y = self.winfo_y() + (self.winfo_height() - help_win.winfo_height()) // 2
        help_win.geometry(f"+{x}+{y}")
    
    def _capture_and_recognize(self):
        """截圖並儲存，插入辨識指令"""
        try:
            # 儲存當前視窗尺寸和位置
            self.saved_geometry = self.geometry()
            if self.parent:
                self.saved_parent_geometry = self.parent.geometry()
            
            # 獲取螢幕尺寸
            screen_width = self.winfo_screenwidth()
            screen_height = self.winfo_screenheight()
            
            # 編輯器是 transient 視窗，不能 iconify；直接隱藏即可。
            if self.parent:
                self.parent.state('iconic')
            
            self.update_idletasks()
            if self.parent:
                self.parent.update_idletasks()
            
            #  優化後的延遲：200ms 足以完成視窗最小化
            self.after(200)
            self.update()
            if self.parent:
                self.parent.update()
            
            # 步驟2: 完全隱藏視窗（withdraw）
            self.withdraw()
            if self.parent:
                self.parent.withdraw()
            
            self.update_idletasks()
            if self.parent:
                self.parent.update_idletasks()
            
            # 步驟3: 移到螢幕外（三重保險）
            self.geometry(f"1x1+{screen_width + 2000}+{screen_height + 2000}")
            if self.parent:
                self.parent.geometry(f"1x1+{screen_width + 3000}+{screen_height + 3000}")
            
            self.update_idletasks()
            if self.parent:
                self.parent.update_idletasks()
            
            # 步驟4: 強制更新並等待 Windows DWM 完成重繪
            self.update()
            if self.parent:
                self.parent.update()
            
            # 步驟5: 使用 Windows API 強制重繪桌面（確保視窗消失）
            try:
                import ctypes
                # InvalidateRect: 強制重繪整個桌面
                ctypes.windll.user32.InvalidateRect(0, None, True)
                # UpdateWindow: 立即更新桌面
                ctypes.windll.user32.UpdateWindow(0)
                # RedrawWindow: 強制重繪所有視窗
                RDW_INVALIDATE = 0x0001
                RDW_ALLCHILDREN = 0x0080
                RDW_UPDATENOW = 0x0100
                ctypes.windll.user32.RedrawWindow(0, None, None, RDW_INVALIDATE | RDW_ALLCHILDREN | RDW_UPDATENOW)
            except:
                pass  # API 調用失敗不影響主流程
            
            #  優化後的總延遲：800ms 內完成截圖（200ms + 600ms = 800ms < 1秒）
            self.after(600, self._do_capture)
            
        except Exception as e:
            print(f"隱藏視窗失敗: {e}")
            self._restore_windows()
    
    def _do_capture(self):
        """執行截圖"""
        try:
            # 創建截圖選取視窗
            capture_win = ScreenCaptureSelector(self, self._on_capture_complete)
            capture_win.wait_window()
        except Exception as e:
            self._show_message("錯誤", f"截圖失敗：{e}", "error")
            self._restore_windows()
    
    def _restore_windows(self):
        """恢復視窗顯示"""
        try:
            # 步驟1: 從 withdraw 狀態恢復
            self.deiconify()
            if self.parent:
                self.parent.deiconify()
            
            # 步驟2: 恢復正常狀態
            self.state('normal')
            if self.parent:
                self.parent.state('normal')
            
            # 步驟3: 恢復視窗尺寸和位置
            if hasattr(self, 'saved_geometry'):
                self.geometry(self.saved_geometry)
            if self.parent and hasattr(self, 'saved_parent_geometry'):
                self.parent.geometry(self.saved_parent_geometry)
            
            # 強制更新
            self.update()
            if self.parent:
                self.parent.update()
            
            #  修復：確保編輯器視窗在父視窗之上
            # 先提升父視窗（主程式）
            if self.parent:
                self.parent.lift()
                self.parent.update()
            
            # 再提升編輯器視窗到最上層
            self.lift()
            self.focus_force()
            
            # 短暫延遲後再次確保編輯器在最上層（防止主程式蓋過編輯器）
            self.after(10, self._ensure_on_top)
        except Exception as e:
            print(f"恢復視窗失敗: {e}")
    
    def _ensure_on_top(self):
        """確保編輯器視窗在最上層"""
        try:
            self.lift()
            self.focus_force()
        except:
            pass
    
    def _on_capture_complete(self, image_region):
        """截圖完成回調"""
        #  修正：先檢查是否取消，如果取消才立即恢復視窗
        if image_region is None:
            self._restore_windows()
            return
        
        try:
            x1, y1, x2, y2 = image_region
            
            #  修正：在視窗仍然隱藏的狀態下截圖（ 優化：使用 mss）
            if MSS_AVAILABLE:
                try:
                    with mss.mss() as sct:
                        monitor = {"left": x1, "top": y1, "width": x2 - x1, "height": y2 - y1}
                        screenshot_mss = sct.grab(monitor)
                        screenshot = Image.frombytes('RGB', screenshot_mss.size, screenshot_mss.bgra, 'raw', 'BGRX')
                except Exception:
                    screenshot = ImageGrab.grab(bbox=(x1, y1, x2, y2))
            else:
                screenshot = ImageGrab.grab(bbox=(x1, y1, x2, y2))
            
            #  修正：截圖完成後才恢復視窗
            self._restore_windows()
            
            # 顯示合併的命名+預覽對話視窗
            self._show_name_and_preview_dialog(screenshot)
            
        except Exception as e:
            #  確保即使發生錯誤也要恢復視窗
            self._restore_windows()
            self._show_message("錯誤", f"儲存圖片失敗：{e}", "error")
    
    def _get_image_sound_settings(self, image_name):
        try:
            script_text = self.text_editor.get("1.0", "end-1c")
        except Exception:
            return "off", "", 1

        for line in script_text.splitlines():
            name_match = re.match(r"\s*>辨識>\s*([^,]+)", line)
            if not name_match or name_match.group(1).strip() != image_name:
                continue
            sound_match = re.search(r"音效\((預設|關閉|WAV:([^)]*))\)", line)
            repeat_match = re.search(r"提示次數\((\d+)\)", line)
            sound_mode = "off"
            sound_path = ""
            if sound_match:
                sound_value = sound_match.group(1)
                if sound_value.startswith("WAV:"):
                    sound_mode = "custom"
                    sound_path = unquote(sound_value[4:])
                elif sound_value == "預設":
                    sound_mode = "default"
                elif sound_value == "關閉":
                    sound_mode = "off"
            repeat = max(1, min(10, int(repeat_match.group(1)))) if repeat_match else 1
            return sound_mode, sound_path, repeat
        return "off", "", 1

    def _edit_existing_image_sound(self, image_path):
        try:
            with Image.open(image_path) as image:
                self._show_name_and_preview_dialog(
                    image.copy(),
                    existing_image_path=image_path,
                )
        except Exception as exc:
            messagebox.showerror("錯誤", f"無法開啟圖庫圖片：{exc}", parent=self)

    def _show_name_and_preview_dialog(self, screenshot, existing_image_path=None):
        """顯示圖片預覽和命名的合併對話視窗"""

        existing_image_name = None
        if existing_image_path:
            existing_image_name = os.path.splitext(os.path.basename(existing_image_path))[0]
        else:
            self._pic_counter = self._get_next_pic_number()
        
        dialog = tk.Toplevel(self)
        set_window_icon(dialog)
        dialog.title("圖片辨識 - 命名與預覽")
        dialog.resizable(False, False)
        dialog.attributes('-topmost', True)
        dialog.transient(self)
        dialog.grab_set()
        
        result = {"confirmed": False, "name": None}
        
        # 主框架
        main_frame = tk.Frame(dialog, bg=MIMIC_COLORS["panel"], padx=1, pady=1)
        main_frame.pack(fill="both", expand=True)
        
        # ========== 命名區域 ==========
        name_frame = tk.Frame(main_frame, bg=MIMIC_COLORS["panel"])
        name_frame.pack(fill="x", pady=(0, 1))
        
        tk.Label(
            name_frame,
            text="請輸入圖片名稱",
            font=font_tuple(11, "bold"),
            bg=MIMIC_COLORS["panel"],
            fg=MIMIC_COLORS["info"]
        ).pack(anchor="w", pady=(0, 1))
        
        # 輸入框
        input_frame = tk.Frame(name_frame, bg=MIMIC_COLORS["panel"])
        input_frame.pack(anchor="w")
        
        name_prefix_label = tk.Label(input_frame, text="pic", font=font_tuple(9, "bold"), bg=MIMIC_COLORS["panel"], fg=MIMIC_COLORS["foreground"])
        name_prefix_label.pack(side="left")

        name_entry = tk.Entry(input_frame, width=20, font=font_tuple(9))
        name_entry.pack(side="left", padx=1)
        if existing_image_name:
            if existing_image_name.lower().startswith("pic"):
                name_entry.insert(0, existing_image_name[3:])
            else:
                name_prefix_label.pack_forget()
                name_entry.insert(0, existing_image_name)
            sound_mode, sound_path, sound_repeat = self._get_image_sound_settings(existing_image_name)
        else:
            name_entry.insert(0, f"{self._pic_counter:02d}")
            name_entry.focus_set()
            name_entry.select_range(0, tk.END)
            sound_mode, sound_path, sound_repeat = "off", "", 1

        sound_frame = tk.Frame(main_frame, bg=MIMIC_COLORS["panel"])
        sound_frame.pack(fill="x", pady=0)
        tk.Label(
            sound_frame,
            text="辨識提示音",
            bg=MIMIC_COLORS["panel"],
            fg=MIMIC_COLORS["foreground"],
        ).pack(anchor="w", pady=(0, 1))
        sound_controls_frame = tb.Frame(sound_frame)
        sound_controls_frame.pack(fill="x")
        sound_mode_labels = {
            "default": "預設提示音",
            "custom": "自訂 WAV",
            "off": "關閉提示音",
        }
        sound_mode_var = tk.StringVar(value=sound_mode_labels[sound_mode])
        sound_mode_combo = ttk.Combobox(
            sound_controls_frame,
            textvariable=sound_mode_var,
            values=("預設提示音", "自訂 WAV", "關閉提示音"),
            state="readonly",
            width=11,
            style="My.TCombobox",
        )
        sound_mode_combo.pack(side="left", padx=(0, 1))
        sound_path_var = tk.StringVar()
        sound_path_var.set(sound_path)
        sound_path_entry = tb.Entry(
            sound_frame,
            textvariable=sound_path_var,
            width=32,
            style="My.TEntry",
        )
        sound_path_entry.pack(fill="x", pady=(1, 0))

        def choose_sound_file():
            sound_path = filedialog.askopenfilename(
                parent=dialog,
                title="選擇提示音 WAV",
                filetypes=[("WAV 音效", "*.wav")],
            )
            if sound_path:
                sound_path_var.set(sound_path)
                sound_mode_var.set("自訂 WAV")

        def preview_sound():
            try:
                import winsound
                if sound_mode_var.get() == "自訂 WAV":
                    sound_path = sound_path_var.get().strip()
                    if not sound_path or not os.path.isfile(sound_path):
                        messagebox.showwarning("提示音", "請先選擇有效的 WAV 檔案。", parent=dialog)
                        return
                    winsound.PlaySound(sound_path, winsound.SND_FILENAME | winsound.SND_ASYNC)
                elif sound_mode_var.get() == "預設提示音":
                    winsound.Beep(880, 70)
                    winsound.Beep(1175, 95)
            except Exception as exc:
                messagebox.showwarning("提示音", f"無法播放提示音：{exc}", parent=dialog)

        tb.Button(
            sound_controls_frame,
            text="選擇",
            command=choose_sound_file,
            bootstyle="info",
            width=5,
        ).pack(side="left", padx=(0, 1))
        tb.Button(
            sound_controls_frame,
            text="▶",
            command=preview_sound,
            bootstyle="info",
            width=3,
        ).pack(side="left", padx=(0, 1))
        tk.Label(
            sound_controls_frame,
            text="次數",
            bg=MIMIC_COLORS["input"],
            fg=MIMIC_COLORS["foreground"],
            font=font_tuple(9),
        ).pack(side="left", padx=(0, 1))
        sound_repeat_var = tk.StringVar(value=str(sound_repeat))
        sound_repeat_entry = tk.Entry(
            sound_controls_frame,
            textvariable=sound_repeat_var,
            width=4,
            font=font_tuple(9),
            bg=MIMIC_COLORS["input"],
            fg=MIMIC_COLORS["foreground"],
            insertbackground=MIMIC_COLORS["foreground"],
            relief="flat",
            highlightthickness=1,
            highlightbackground=MIMIC_COLORS["panel"],
            highlightcolor=MIMIC_COLORS["info"],
        )
        repeat_vcmd = (dialog.register(lambda value: value.isdigit() or value == ""), "%P")
        sound_repeat_entry.configure(validate="key", validatecommand=repeat_vcmd)
        sound_repeat_entry.pack(side="left")
        
        # ========== 分隔線 ==========
        tk.Frame(main_frame, height=1, bg="#e0e0e0").pack(fill="x", pady=(1, 0))
        
        # ========== 預覽與去背區域 ==========
        preview_frame = tk.Frame(main_frame, bg=MIMIC_COLORS["panel"])
        preview_frame.pack(fill="both", expand=True)
        
        tk.Label(
            preview_frame,
            text="圖片預覽與去背",
            font=font_tuple(11, "bold"),
            bg=MIMIC_COLORS["panel"],
            fg=MIMIC_COLORS["info"]
        ).pack(anchor="w", pady=(0, 1))
        
        # 二值化控制區
        bin_frame = tk.Frame(preview_frame, bg=MIMIC_COLORS["input"], relief="solid", bd=1)
        bin_frame.pack(fill="x", pady=(0, 1), padx=1)
        
        enable_bin_var = tk.BooleanVar(value=False)
        invert_bin_var = tk.BooleanVar(value=False)
        threshold_var = tk.IntVar(value=200)
        
        # 儲存處理後的圖片狀態
        processed_img_ref = [screenshot]
        
        def update_preview(*args):
            img_width, img_height = screenshot.size
            max_width, max_height = 330, 350
            scale = min(max_width / img_width, max_height / img_height, 1.0)
            new_width = int(img_width * scale)
            new_height = int(img_height * scale)
            
            if enable_bin_var.get():
                import cv2
                import numpy as np
                # 轉成 numpy array (RGB)
                cv_img = cv2.cvtColor(np.array(screenshot), cv2.COLOR_RGB2BGR)
                
                # 轉灰階
                gray = cv2.cvtColor(cv_img, cv2.COLOR_BGR2GRAY)
                
                # 二值化
                thresh_val = threshold_var.get()
                if invert_bin_var.get():
                    _, mask = cv2.threshold(gray, thresh_val, 255, cv2.THRESH_BINARY_INV)
                else:
                    _, mask = cv2.threshold(gray, thresh_val, 255, cv2.THRESH_BINARY)
                
                # 建立 RGBA 圖片，將黑色背景變成透明
                b, g, r = cv2.split(cv_img)
                rgba = cv2.merge([b, g, r, mask])
                
                processed_pil = Image.fromarray(cv2.cvtColor(rgba, cv2.COLOR_BGRA2RGBA))
                processed_img_ref[0] = processed_pil
            else:
                processed_img_ref[0] = screenshot
                
            resized_img = processed_img_ref[0].resize((new_width, new_height), Image.Resampling.LANCZOS)
            photo = ImageTk.PhotoImage(resized_img)
            img_label.configure(image=photo)
            img_label.image = photo

        ctrl_top = tk.Frame(bin_frame, bg=MIMIC_COLORS["input"])
        ctrl_top.pack(fill="x", padx=1, pady=(1, 0))
        
        tk.Checkbutton(ctrl_top, text="啟用二值化去背", variable=enable_bin_var, command=update_preview, bg=MIMIC_COLORS["input"], fg=MIMIC_COLORS["foreground"], selectcolor=MIMIC_COLORS["primary"]).pack(side="left")
        tk.Checkbutton(ctrl_top, text="反轉黑白", variable=invert_bin_var, command=update_preview, bg=MIMIC_COLORS["input"], fg=MIMIC_COLORS["foreground"], selectcolor=MIMIC_COLORS["primary"]).pack(side="left", padx=(0, 1))
        
        ctrl_bot = tk.Frame(bin_frame, bg=MIMIC_COLORS["input"])
        ctrl_bot.pack(fill="x", padx=1, pady=(1, 0))
        
        tk.Label(ctrl_bot, text="亮度門檻:", bg=MIMIC_COLORS["input"], fg=MIMIC_COLORS["foreground"]).pack(side="left")
        slider = tk.Scale(ctrl_bot, from_=0, to=255, orient="horizontal", variable=threshold_var, command=update_preview, bg=MIMIC_COLORS["input"], fg=MIMIC_COLORS["foreground"], troughcolor=MIMIC_COLORS["primary"], length=200)
        slider.pack(side="left", padx=1)
        
        img_label = tk.Label(preview_frame, bg="gray", relief="solid", borderwidth=1)
        img_label.pack(pady=(0, 1))
        
        update_preview()
        
        # ========== 按鈕區域 ==========
        btn_frame = tk.Frame(main_frame, bg=MIMIC_COLORS["panel"])
        btn_frame.pack(fill="x")
        
        def on_confirm():
            custom_name = name_entry.get().strip()
            if not custom_name:
                custom_name = f"{self._pic_counter:02d}"
            if any(char in custom_name for char in '<>:"/\\|?*,\r\n') or custom_name in {".", ".."}:
                messagebox.showwarning("圖片名稱", "名稱含有無效字元。", parent=dialog)
                return
            sound_mode = sound_mode_var.get()
            sound_path = sound_path_var.get().strip()
            if sound_mode == "自訂 WAV" and (not sound_path or not os.path.isfile(sound_path)):
                messagebox.showwarning("提示音", "請選擇有效的 WAV 檔案。", parent=dialog)
                return
            if existing_image_name and not existing_image_name.lower().startswith("pic"):
                result["name"] = custom_name
            else:
                result["name"] = f"pic{custom_name}"
            result["screenshot"] = processed_img_ref[0]
            result["existing_image_path"] = existing_image_path
            result["sound_mode"] = sound_mode
            result["sound_path"] = sound_path
            repeat_value = sound_repeat_var.get().strip()
            result["sound_repeat"] = max(1, min(10, int(repeat_value))) if repeat_value else 1
            result["confirmed"] = True
            dialog.destroy()
        
        def on_cancel():
            dialog.destroy()
        
        tk.Button(
            btn_frame,
            text="儲存",
            command=on_confirm,
            bg="#4caf50",
            fg="white",
            font=font_tuple(9, "bold"),
            relief="flat",
            padx=30,
            pady=8,
            cursor="hand2"
        ).pack(side="left", padx=(0, 1))
        
        tk.Button(
            btn_frame,
            text="取消",
            command=on_cancel,
            bg="#757575",
            fg="white",
            font=font_tuple(9),
            relief="flat",
            padx=30,
            pady=8,
            cursor="hand2"
        ).pack(side="left")
        
        # 快捷鍵
        name_entry.bind('<Return>', lambda e: on_confirm())
        dialog.bind('<Escape>', lambda e: on_cancel())
        
        # 置中顯示
        dialog.update_idletasks()
        dialog_width = dialog.winfo_width()
        dialog_height = dialog.winfo_height()
        x = (dialog.winfo_screenwidth() - dialog_width) // 2
        y = (dialog.winfo_screenheight() - dialog_height) // 2
        dialog.geometry(f"+{x}+{y}")
        
        # 等待對話視窗關閉
        dialog.wait_window()
        
        # 如果確認，儲存圖片並插入指令
        if result["confirmed"] and result["name"]:
            self._save_and_insert_commands(
                result.get("screenshot", screenshot),
                result["name"],
                result.get("sound_mode", "關閉提示音"),
                result.get("sound_path", ""),
                result.get("sound_repeat", 1),
                result.get("existing_image_path"),
            )
    
    def _save_and_insert_commands(self, screenshot, display_name, sound_mode="關閉提示音", sound_path="", sound_repeat=1, existing_image_path=None):
        """儲存圖片並自動插入指令"""
        try:
            sound_repeat = max(1, min(10, int(sound_repeat)))
            if sound_mode == "自訂 WAV":
                sound_option = f"WAV:{quote(sound_path, safe='')}"
            elif sound_mode == "關閉提示音":
                sound_option = "關閉"
            else:
                sound_option = "預設"
            sound_options = f", 音效({sound_option}), 提示次數({sound_repeat})"

            if existing_image_path:
                old_name = os.path.splitext(os.path.basename(existing_image_path))[0]
                extension = os.path.splitext(existing_image_path)[1]
                new_image_path = os.path.join(os.path.dirname(existing_image_path), display_name + extension)
                renamed = os.path.normcase(os.path.abspath(existing_image_path)) != os.path.normcase(os.path.abspath(new_image_path))
                if renamed and os.path.exists(new_image_path):
                    raise FileExistsError(f"圖片名稱已存在：{display_name}{extension}")
                if renamed:
                    os.rename(existing_image_path, new_image_path)
                try:
                    if not self._update_image_sound_command(old_name, sound_options, display_name):
                        self.text_editor.insert(
                            tk.INSERT,
                            f">辨識>{display_name}{sound_options}, T=0s000\n",
                        )
                except Exception:
                    if renamed:
                        os.rename(new_image_path, existing_image_path)
                    raise
                recorder = getattr(self.parent, "core_recorder", None)
                if recorder and hasattr(recorder, "clear_image_cache"):
                    recorder.clear_image_cache()
                gallery = getattr(self, "_gallery_window", None)
                if gallery:
                    try:
                        if gallery.winfo_exists():
                            gallery.db.sync_directory(gallery.images_root)
                            gallery._load_directories()
                            gallery._load_images()
                    except tk.TclError:
                        pass
                self._update_status(f"已更新圖片辨識提示音：{display_name}", "success")
                return

            # 檔案名稱使用完整的 display_name
            image_filename = f"{display_name}.png"
            image_path = os.path.join(self.images_dir, image_filename)
            
            # 儲存圖片
            screenshot.save(image_path)
            
            # 更新計數器
            self._pic_counter += 1
            
            # 自動插入辨識指令（時間固定為 T=0s000）
            # 生成指令文字
            commands = (
                f">辨識>{display_name}{sound_options}, T=0s000\n"
            )
            
            # 在游標位置插入
            self.text_editor.insert(tk.INSERT, commands)
            
            # 更新狀態列
            self._update_status(f"圖片已儲存並插入指令：{display_name}", "success")
            
        except Exception as e:
            self._show_message("錯誤", f"儲存圖片失敗：{e}", "error")

    def _update_image_sound_command(self, image_name, sound_options, new_image_name=None):
        current_text = self.text_editor.get("1.0", "end-1c")
        updated_lines = []
        updated = False
        command_pattern = re.compile(
            rf"^(\s*>辨識>\s*{re.escape(image_name)})(?=\s*(?:,|$))(.*)$"
        )

        for line in current_text.splitlines(keepends=True):
            match = command_pattern.match(line.rstrip("\r\n"))
            if not match:
                updated_lines.append(line)
                continue

            prefix, options = match.groups()
            if new_image_name is not None:
                prefix = prefix[:-len(image_name)] + new_image_name
            options = re.sub(r",\s*音效\([^)]*\)", "", options)
            options = re.sub(r",\s*提示次數\(\d+\)", "", options)
            time_match = re.search(r",\s*T=", options)
            if time_match:
                options = options[:time_match.start()] + sound_options + options[time_match.start():]
            else:
                options += sound_options
            updated_lines.append(prefix + options + ("\n" if line.endswith(("\n", "\r")) else ""))
            updated = True

        if updated:
            self.text_editor.delete("1.0", tk.END)
            self.text_editor.insert("1.0", "".join(updated_lines))
            self._on_text_modified()
        return updated
    
    def _capture_keyboard(self):
        dialog = KeyCaptureDialog(self, lambda key: self._insert_command_template(f">按下{key}, T=0s500"))

    def _capture_relative_move(self):
        """啟動相對移動距離測量工具"""
        if self.script_var.get() == "":
            messagebox.showwarning("警告", "請先選擇或建立一個腳本")
            return
            
        def on_complete(dx, dy):
            command = f">相對移動({dx},{dy}), T=0s000\n"
            self.text_editor.insert(tk.INSERT, command)
            self.text_editor.see(tk.INSERT)
            self.text_editor.focus_set()
            # 觸發內容變更事件以更新流程圖等
            self._on_text_modified()
            
        RelativeMoveDistanceTool(self, on_complete)

    def _capture_left_click_coordinate(self):
        """捕捉左鍵點擊座標"""
        self._capture_click_coordinate("left")
    
    def _capture_right_click_coordinate(self):
        """捕捉右鍵點擊座標"""
        self._capture_click_coordinate("right")

    def _capture_drag_coordinate(self):
        """捕捉拖曳終點座標"""
        self._capture_click_coordinate("drag")
    
    def _capture_click_coordinate(self, button_type):
        """捕捉滑鼠點擊座標的通用函數"""
        try:
            # 儲存當前視窗尺寸和位置
            self.saved_geometry = self.geometry()
            if self.parent:
                self.saved_parent_geometry = self.parent.geometry()
            
            # 獲取螢幕尺寸
            screen_width = self.winfo_screenwidth()
            screen_height = self.winfo_screenheight()
            
            # 編輯器是 transient 視窗，不能 iconify；直接隱藏即可。
            if self.parent:
                self.parent.state('iconic')
            
            self.update_idletasks()
            if self.parent:
                self.parent.update_idletasks()
            
            self.after(200)
            self.update()
            if self.parent:
                self.parent.update()
            
            # 步驟2: 完全隱藏視窗
            self.withdraw()
            if self.parent:
                self.parent.withdraw()
            
            self.update_idletasks()
            if self.parent:
                self.parent.update_idletasks()
            
            # 步驟3: 移到螢幕外
            self.geometry(f"1x1+{screen_width + 2000}+{screen_height + 2000}")
            if self.parent:
                self.parent.geometry(f"1x1+{screen_width + 3000}+{screen_height + 3000}")
            
            self.update_idletasks()
            if self.parent:
                self.parent.update_idletasks()
            
            self.update()
            if self.parent:
                self.parent.update()
            
            # 延遲後執行座標捕捉
            self.after(600, lambda: self._do_coordinate_capture(button_type))
            
        except Exception as e:
            print(f"隱藏視窗失敗: {e}")
            self._restore_windows()
    
    def _do_coordinate_capture(self, button_type):
        """執行座標捕捉"""
        try:
            # 創建座標選擇視窗
            capture_win = CoordinateSelector(self, button_type, lambda coord: self._on_coordinate_captured(coord, button_type))
            capture_win.wait_window()
        except Exception as e:
            self._show_message("錯誤", f"座標捕捉失敗：{e}", "error")
            self._restore_windows()
    
    def _on_coordinate_captured(self, coordinate, button_type):
        """座標捕捉完成回調"""
        # 恢復視窗
        self._restore_windows()
        
        if coordinate is None:
            return
        
        try:
            current_time = self._get_next_available_time()
            
            # 生成點擊或拖曳指令
            if button_type == "left":
                x, y = coordinate
                command = f">左鍵點擊({x},{y}), T={current_time}\n"
            elif button_type == "right":
                x, y = coordinate
                command = f">右鍵點擊({x},{y}), T={current_time}\n"
            elif button_type == "drag":
                points = coordinate["points"]
                durations = coordinate["durations"]
                start_x, start_y = points[0]
                
                # 起點移動與按下
                lines = [
                    f">移動至({start_x},{start_y}), T={current_time}",
                    f">按下左鍵, T=0s050"
                ]
                # 中繼與終點移動
                for idx in range(1, len(points)):
                    px, py = points[idx]
                    dur_s = durations[idx - 1]
                    formatted_dur = self._format_time(dur_s)
                    lines.append(f">移動至({px},{py}), T={formatted_dur}")
                # 放開左鍵
                lines.append(f">放開左鍵, T=0s000")
                
                command = "\n".join(lines) + "\n"
            
            #  確保編輯器在最上層再插入文字
            self.lift()
            self.focus_force()
            
            # 在游標位置插入
            self.text_editor.insert(tk.INSERT, command)
            self.text_editor.focus_set()
            
            # 更新狀態列
            if button_type == "drag":
                self._update_status(f"拖曳軌跡已插入：共 {len(points)} 個點，總用時 {sum(durations):.2f} 秒", "success")
            else:
                button_name = "left" if button_type == "left" else "right" if button_type == "right" else "click"
                button_name = "左鍵" if button_name == "left" else "右鍵" if button_name == "right" else "點擊"
                self._update_status(f"{button_name}座標已插入：({x}, {y})", "success")
            
        except Exception as e:
            self._show_message("錯誤", f"插入點擊指令失敗：{e}", "error")
    
    def _capture_region_for_recognition(self):
        """選擇範圍用於圖片辨識"""
        # 儲存視窗狀態
        self.editor_geometry = self.geometry()
        if self.parent:
            self.parent_geometry = self.parent.geometry()
        
        # 隱藏視窗
        self.lower()
        if self.parent:
            self.parent.lower()
        
        self.update_idletasks()
        if self.parent:
            self.parent.update_idletasks()
        
        self.withdraw()
        if self.parent:
            self.parent.withdraw()
        
        self.update_idletasks()
        if self.parent:
            self.parent.update_idletasks()
        
        # 延遲後選擇範圍
        self.after(300, self._do_region_selection)
    
    def _do_region_selection(self):
        """執行範圍選擇"""
        try:
            # 創建範圍選擇視窗
            region_selector = RegionSelector(self, self._on_region_selected)
            region_selector.wait_window()
        except Exception as e:
            self._show_message("錯誤", f"範圍選擇失敗：{e}", "error")
            self._restore_windows()
    
    def _on_region_selected(self, region):
        """範圍選擇完成回調"""
        # 恢復視窗
        self._restore_windows()
        
        if region is None:
            return
        
        #  確保編輯器在最上層
        self.lift()
        self.focus_force()
        
        try:
            x1, y1, x2, y2 = region
            
            # 在游標位置插入範圍辨識指令
            # 格式: >辨識>pic01, 範圍(x1,y1,x2,y2), T=0s000
            current_time = self._get_next_available_time()
            
            # 插入範圍辨識指令和範圍結束標記
            command = f">辨識>pic01, 範圍({x1},{y1},{x2},{y2}), T={current_time}\n>範圍結束\n"
            
            self.text_editor.insert(tk.INSERT, command)
            
            # 更新狀態列
            self._update_status(f"已插入範圍辨識指令：({x1},{y1},{x2},{y2})", "success")
            
        except Exception as e:
            self._show_message("錯誤", f"插入指令失敗：{e}", "error")

    def _capture_region_for_ocr_input(self):
        """選擇範圍用於 OCR 辨識並輸入 (驗證碼專用)"""
        # 儲存視窗狀態
        self.editor_geometry = self.geometry()
        if self.parent:
            self.parent_geometry = self.parent.geometry()
        
        # 隱藏視窗
        self.lower()
        if self.parent:
            self.parent.lower()
        
        self.update_idletasks()
        if self.parent:
            self.parent.update_idletasks()
        
        self.withdraw()
        if self.parent:
            self.parent.withdraw()
        
        self.update_idletasks()
        if self.parent:
            self.parent.update_idletasks()
        
        # 延遲後選擇範圍
        self.after(300, self._do_ocr_input_region_selection)

    def _do_ocr_input_region_selection(self):
        """執行 OCR 輸入範圍選擇"""
        try:
            # 創建範圍選擇視窗
            from ui.text_script_editor import RegionSelector
            region_selector = RegionSelector(self, self._on_ocr_region_selected)
            region_selector.wait_window()
        except Exception as e:
            # 降級處理：如果導入失敗，嘗試直接調用
            try:
                region_selector = RegionSelector(self, self._on_ocr_region_selected)
                region_selector.wait_window()
            except:
                self._show_message("錯誤", f"範圍選擇失敗：{e}", "error")
                self._restore_windows()

    def _on_ocr_region_selected(self, region):
        """OCR 範圍選擇完成回調"""
        # 恢復視窗
        self._restore_windows()
        
        if region is None:
            return
        
        # 確保編輯器在最上層
        self.lift()
        self.focus_force()
        
        try:
            x1, y1, x2, y2 = region
            # 轉換為 (x, y, w, h) 格式，符合 OCR辨識輸入範圍 的預期
            w = x2 - x1
            h = y2 - y1
            
            current_time = self._get_next_available_time()
            # 格式: >OCR辨識輸入範圍(x,y,w,h), T=0s000
            command = f">OCR辨識輸入範圍({x1},{y1},{w},{h}), T={current_time}\n"
            
            self.text_editor.insert(tk.INSERT, command)
            self._update_status(f"已插入 OCR 辨識輸入：範圍({x1},{y1},{w},{h})", "success")
            
        except Exception as e:
            self._show_message("錯誤", f"插入指令失敗：{e}", "error")

    def _on_relative_text_click(self):
        """相對文字點擊對話框"""
        from tkinter import simpledialog
        anchor = simpledialog.askstring("相對文字點擊", "請輸入錨點文字（例如：驗證碼）:", parent=self)
        if not anchor: return
        
        offset = simpledialog.askstring("相對文字點擊", "請輸入偏移量 x,y (例如: 250,0):", initialvalue="250,0", parent=self)
        if not offset: return
        
        try:
            current_time = self._get_next_available_time()
            command = f">點擊文字>{anchor}, 偏移({offset}), T={current_time}\n"
            self.text_editor.insert(tk.INSERT, command)
        except:
            pass

    def _capture_region_relative_to_text(self):
        """相對 OCR 辨識區域選取"""
        from tkinter import simpledialog
        self.anchor_text = simpledialog.askstring("相對 OCR 辨識", "請輸入錨點文字（例如：驗證碼）:", parent=self)
        if not self.anchor_text: return
        
        # 隱藏視窗準備選取
        self.lower()
        self.withdraw()
        self.after(300, self._do_relative_ocr_selection)

    def _do_relative_ocr_selection(self):
        try:
            from ui.text_script_editor import RegionSelector
            # 使用 RegionSelector 取得螢幕座標，稍後再轉換為相對座標
            region_selector = RegionSelector(self, self._on_relative_ocr_selected)
            region_selector.wait_window()
        except:
            self._restore_windows()

    def _on_relative_ocr_selected(self, region):
        self._restore_windows()
        if not region: return
        
        # 由於我們需要錨點的實際座標來計算偏移，
        # 這裡我們需要執行一次快速 OCR 來定位錨點。
        try:
            from vision.ocr_trigger import OCRTrigger
            ocr = OCRTrigger(ocr_engine="auto")
            import mss
            import numpy as np
            import cv2
            
            with mss.mss() as sct:
                monitor = sct.monitors[1]
                screenshot = np.array(sct.grab(monitor))
                gray = cv2.cvtColor(screenshot, cv2.COLOR_BGRA2GRAY)
                pos = ocr.find_text_position(gray, self.anchor_text)
                
            if not pos:
                self._show_message("警告", f"當前畫面上找不到「{self.anchor_text}」，將使用絕對座標模式", "warning")
                self._on_ocr_region_selected(region)
                return
            
            ax, ay = pos
            x1, y1, x2, y2 = region
            dx, dy = x1 - ax, y1 - ay
            w, h = x2 - x1, y2 - y1
            
            current_time = self._get_next_available_time()
            command = f">相對OCR辨識輸入>{self.anchor_text}, 偏移({dx},{dy},{w},{h}), T={current_time}\n"
            self.text_editor.insert(tk.INSERT, command)
            self._update_status(f"已插入相對 OCR 指令", "success")
        except Exception as e:
            self._show_message("錯誤", f"計算相對座標失敗: {e}", "error")

    def _on_relative_image_click(self):
        """相對圖片點擊對話框"""
        from tkinter import simpledialog
        img_name = simpledialog.askstring("相對圖片點擊", "請輸入錨點圖片名稱 (例如: btn_captcha):", parent=self)
        if not img_name: return
        
        offset = simpledialog.askstring("相對圖片點擊", "請輸入偏移量 x,y (例如: 150,0):", initialvalue="150,0", parent=self)
        if not offset: return
        
        try:
            current_time = self._get_next_available_time()
            command = f">點擊文字>圖片:{img_name}, 偏移({offset}), T={current_time}\n"
            self.text_editor.insert(tk.INSERT, command)
        except:
            pass

    def _capture_region_relative_to_image(self):
        """相對圖片 OCR 辨識區域選取"""
        from tkinter import simpledialog
        self.anchor_img = simpledialog.askstring("相對圖片 OCR", "請輸入錨點圖片名稱 (例如: label_verify):", parent=self)
        if not self.anchor_img: return
        
        self.lower()
        self.withdraw()
        self.after(300, self._do_relative_image_ocr_selection)

    def _do_relative_image_ocr_selection(self):
        try:
            from ui.text_script_editor import RegionSelector
            region_selector = RegionSelector(self, self._on_relative_image_ocr_selected)
            region_selector.wait_window()
        except:
            self._restore_windows()

    def _on_relative_image_ocr_selected(self, region):
        self._restore_windows()
        if not region: return
        
        try:
            # 搜尋圖片錨點
            from core.recorder import CoreRecorder
            recorder = CoreRecorder() # 僅用於獲取圖片目錄
            img_path = os.path.join(recorder.image_dir, f"{self.anchor_img}.png")
            if not os.path.exists(img_path):
                img_path = os.path.join(recorder.image_dir, f"{self.anchor_img}.jpg")
                
            if not os.path.exists(img_path):
                self._show_message("警告", f"找不到圖片檔案「{self.anchor_img}」，將使用絕對座標模式", "warning")
                self._on_ocr_region_selected(region)
                return
            
            # 使用 OpenCV 尋找圖片中心
            import cv2
            import numpy as np
            import mss
            
            with mss.mss() as sct:
                monitor = sct.monitors[1]
                screenshot = np.array(sct.grab(monitor))
                template = cv2.imread(img_path)
                
                res = cv2.matchTemplate(screenshot[:,:,:3], template, cv2.TM_CCOEFF_NORMED)
                min_val, max_val, min_loc, max_loc = cv2.minMaxLoc(res)
                
                if max_val < 0.8:
                    self._show_message("警告", f"當前畫面上找不到圖片「{self.anchor_img}」，將使用絕對座標模式", "warning")
                    self._on_ocr_region_selected(region)
                    return
                
                # 錨點中心
                ax = max_loc[0] + template.shape[1] // 2
                ay = max_loc[1] + template.shape[0] // 2
                
            x1, y1, x2, y2 = region
            dx, dy = x1 - ax, y1 - ay
            w, h = x2 - x1, y2 - y1
            
            current_time = self._get_next_available_time()
            command = f">相對OCR辨識輸入>圖片:{self.anchor_img}, 偏移({dx},{dy},{w},{h}), T={current_time}\n"
            self.text_editor.insert(tk.INSERT, command)
            self._update_status(f"已插入相對圖片 OCR 指令", "success")
        except Exception as e:
            self._show_message("錯誤", f"計算相對座標失敗: {e}", "error")
    
    def _capture_and_ocr(self):
        """截圖並進行文字辨識（OCR），顯示結果並可插入指令"""
        # 儲存視窗狀態
        self.editor_geometry = self.geometry()
        if self.parent:
            self.parent_geometry = self.parent.geometry()
        
        # 隱藏視窗
        screen_width = self.winfo_screenwidth()
        screen_height = self.winfo_screenheight()
        
        self.geometry(f"+{screen_width + 100}+{screen_height + 100}")
        if self.parent:
            self.parent.geometry(f"+{screen_width + 200}+{screen_height + 200}")
        
        self.update_idletasks()
        if self.parent:
            self.parent.update_idletasks()
        
        self.withdraw()
        if self.parent:
            self.parent.withdraw()
        
        self.update_idletasks()
        if self.parent:
            self.parent.update_idletasks()
        
        # 延遲後執行截圖
        self.after(400, self._do_ocr_capture)
    
    def _do_ocr_capture(self):
        """執行 OCR 截圖"""
        try:
            capture_win = ScreenCaptureSelector(self, self._on_ocr_capture_complete)
            capture_win.wait_window()
        except Exception as e:
            self._show_message("錯誤", f"截圖失敗：{e}", "error")
            self._restore_windows()
    
    def _on_ocr_capture_complete(self, image_region):
        """OCR 截圖完成回調"""
        self._restore_windows()
        
        if image_region is None:
            return
        
        try:
            x1, y1, x2, y2 = image_region
            #  優化：使用 mss 截圖
            if MSS_AVAILABLE:
                try:
                    with mss.mss() as sct:
                        monitor = {"left": x1, "top": y1, "width": x2 - x1, "height": y2 - y1}
                        screenshot_mss = sct.grab(monitor)
                        screenshot = Image.frombytes('RGB', screenshot_mss.size, screenshot_mss.bgra, 'raw', 'BGRX')
                except Exception:
                    screenshot = ImageGrab.grab(bbox=(x1, y1, x2, y2))
            else:
                screenshot = ImageGrab.grab(bbox=(x1, y1, x2, y2))
            
            # 執行 OCR 辨識
            self._perform_ocr_and_show_result(screenshot)
            
        except Exception as e:
            self._show_message("錯誤", f"OCR 辨識失敗：{e}", "error")
    
    def _perform_ocr_and_show_result(self, screenshot):
        """執行 OCR 並顯示結果對話視窗"""
        try:
            import pytesseract
            
            # 創建結果對話視窗
            dialog = tk.Toplevel(self)
            apply_mimic_window_style(dialog, self)
            dialog.title("文字辨識結果 (OCR)")
            dialog.minsize(600, 700)
            dialog.resizable(True, True)
            dialog.attributes('-topmost', True)
            dialog.transient(self)
            dialog.grab_set()
            
            # 主框架
            main_frame = tk.Frame(dialog, bg=MIMIC_COLORS["panel"], padx=15, pady=15)
            main_frame.pack(fill="both", expand=True)
            
            # 標題
            title_label = tk.Label(
                main_frame,
                text=" 文字辨識結果",
                font=font_tuple(14, "bold"),
                bg=MIMIC_COLORS["panel"],
                fg=MIMIC_COLORS["foreground"]
            )
            title_label.pack(pady=(0, 10))
            
            # 圖片預覽區
            preview_frame = tk.LabelFrame(
                main_frame,
                text="截圖預覽",
                font=font_tuple(9, "bold"),
                bg=MIMIC_COLORS["panel"],
                fg=MIMIC_COLORS["foreground"]
            )
            preview_frame.pack(fill="x", pady=(0, 10))
            
            # 縮放圖片以適應預覽
            max_width, max_height = 550, 200
            img_width, img_height = screenshot.size
            ratio = min(max_width / img_width, max_height / img_height, 1.0)
            new_size = (int(img_width * ratio), int(img_height * ratio))
            preview_img = screenshot.resize(new_size, Image.Resampling.LANCZOS)
            photo = ImageTk.PhotoImage(preview_img)
            
            preview_label = tk.Label(preview_frame, image=photo, bg=MIMIC_COLORS["panel"])
            preview_label.image = photo  # 保持引用
            preview_label.pack(padx=5, pady=5)
            
            # 辨識結果區
            result_frame = tk.LabelFrame(
                main_frame,
                text="辨識結果",
                font=font_tuple(9, "bold"),
                bg=MIMIC_COLORS["panel"],
                fg=MIMIC_COLORS["foreground"]
            )
            result_frame.pack(fill="both", expand=True, pady=(0, 10))
            
            # 辨識進度提示
            progress_label = tk.Label(
                result_frame,
                text="正在辨識中，請稍候...",
                font=font_tuple(9),
                bg=MIMIC_COLORS["panel"],
                fg=MIMIC_COLORS["muted"]
            )
            progress_label.pack(pady=20)
            
            # 結果文字框（初始隱藏）
            result_text = scrolledtext.ScrolledText(
                result_frame,
                font=font_tuple(11, monospace=True),
                wrap="word",
                height=8,
                bg=MIMIC_COLORS["input"],
                fg=MIMIC_COLORS["foreground"],
                insertbackground=MIMIC_COLORS["foreground"]
            )
            result_text.vbar.configure(
                bg=MIMIC_COLORS["input"],
                troughcolor=MIMIC_COLORS["background"],
                activebackground=MIMIC_COLORS["primary"],
                highlightthickness=0,
                width=12,
            )
            
            # 按鈕區
            button_frame = tk.Frame(main_frame, bg=MIMIC_COLORS["panel"])
            button_frame.pack(fill="x", pady=(10, 0))
            
            result_data = {"text": ""}
            
            def insert_if_text():
                """插入 if文字 指令"""
                text = result_data["text"].strip()
                if text:
                    current_time = self._get_next_available_time()
                    command = f">if文字>{text}, T={current_time}\n>>#找到\n>>>#沒找到\n"
                    self.text_editor.insert(tk.INSERT, command)
                    self._update_status(f"已插入 OCR 條件判斷：{text}", "success")
                    dialog.destroy()
            
            def insert_wait_text():
                """插入 等待文字 指令"""
                text = result_data["text"].strip()
                if text:
                    current_time = self._get_next_available_time()
                    command = f">等待文字>{text}, 最長10s, T={current_time}\n"
                    self.text_editor.insert(tk.INSERT, command)
                    self._update_status(f"已插入 OCR 等待文字：{text}", "success")
                    dialog.destroy()
            
            def insert_click_text():
                """插入 點擊文字 指令"""
                text = result_data["text"].strip()
                if text:
                    current_time = self._get_next_available_time()
                    command = f">點擊文字>{text}, T={current_time}\n"
                    self.text_editor.insert(tk.INSERT, command)
                    self._update_status(f"已插入 OCR 點擊文字：{text}", "success")
                    dialog.destroy()
            
            def copy_to_clipboard():
                """複製到剪貼簿"""
                text = result_data["text"].strip()
                if text:
                    dialog.clipboard_clear()
                    dialog.clipboard_append(text)
                    self._update_status("已複製到剪貼簿", "success")
            
            # 按鈕（初始禁用，等待辨識完成）
            btn_if = tk.Button(
                button_frame,
                text="插入條件判斷",
                font=font_tuple(9, "bold"),
                bg="#00BCD4",
                fg="white",
                padx=10,
                pady=5,
                cursor="hand2",
                state="disabled",
                command=insert_if_text
            )
            btn_if.pack(side="left", padx=3)
            
            btn_wait = tk.Button(
                button_frame,
                text="插入等待文字",
                font=font_tuple(9, "bold"),
                bg="#009688",
                fg="white",
                padx=10,
                pady=5,
                cursor="hand2",
                state="disabled",
                command=insert_wait_text
            )
            btn_wait.pack(side="left", padx=3)
            
            btn_click = tk.Button(
                button_frame,
                text="插入點擊文字",
                font=font_tuple(9, "bold"),
                bg="#4CAF50",
                fg="white",
                padx=10,
                pady=5,
                cursor="hand2",
                state="disabled",
                command=insert_click_text
            )
            btn_click.pack(side="left", padx=3)
            
            btn_copy = tk.Button(
                button_frame,
                text="複製文字",
                font=font_tuple(9, "bold"),
                bg="#FF9800",
                fg="white",
                padx=10,
                pady=5,
                cursor="hand2",
                state="disabled",
                command=copy_to_clipboard
            )
            btn_copy.pack(side="left", padx=3)
            
            btn_close = tk.Button(
                button_frame,
                text="關閉",
                font=font_tuple(9),
                bg="#9E9E9E",
                fg="white",
                padx=15,
                pady=5,
                cursor="hand2",
                command=dialog.destroy
            )
            btn_close.pack(side="right", padx=3)
            
            # 在背景執行 OCR
            def do_ocr():
                try:
                    # 嘗試多種 OCR 配置
                    configs = [
                        ('基本辨識', ''),
                        ('單行模式', '--psm 7'),
                        ('單字模式', '--psm 8'),
                        ('限定字符', '--psm 7 --oem 3 -c tessedit_char_whitelist=0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'),
                    ]
                    
                    results = []
                    for name, config in configs:
                        try:
                            text = pytesseract.image_to_string(screenshot, lang='eng', config=config).strip()
                            if text:
                                results.append(f"【{name}】\n{text}\n")
                        except:
                            pass
                    
                    if results:
                        final_text = "\n".join(results)
                        # 取第一個結果作為主要結果
                        main_result = pytesseract.image_to_string(screenshot, lang='eng', config='--psm 7').strip()
                        result_data["text"] = main_result
                    else:
                        final_text = "無法辨識文字"
                        result_data["text"] = ""
                    
                    # 更新 UI（在主執行緒）
                    dialog.after(0, lambda: update_ui(final_text))
                    
                except Exception as e:
                    dialog.after(0, lambda: update_ui(f"辨識失敗：{e}"))
            
            def update_ui(text):
                """更新 UI 顯示辨識結果"""
                progress_label.pack_forget()
                result_text.pack(fill="both", expand=True, padx=5, pady=5)
                result_text.insert("1.0", text)
                result_text.config(state="disabled")
                
                # 啟用按鈕
                if result_data["text"]:
                    btn_if.config(state="normal")
                    btn_wait.config(state="normal")
                    btn_click.config(state="normal")
                    btn_copy.config(state="normal")
            
            # 啟動 OCR 執行緒
            import threading
            ocr_thread = threading.Thread(target=do_ocr, daemon=True)
            ocr_thread.start()
            
            # 置中顯示
            dialog.update_idletasks()
            x = (dialog.winfo_screenwidth() - dialog.winfo_width()) // 2
            y = (dialog.winfo_screenheight() - dialog.winfo_height()) // 2
            dialog.geometry(f"+{x}+{y}")
            
        except ImportError:
            self._show_message("錯誤", "未安裝 pytesseract\n請執行: pip install pytesseract", "error")
        except Exception as e:
            self._show_message("錯誤", f"OCR 處理失敗：{e}", "error")
    
    def _get_next_available_time(self):
        """獲取下一個可用的時間戳記"""
        return "0s000"
    
    # ==================== 已棄用：舊的彈窗式自訂模組管理器 ====================
    # 保留作為備份，但不再使用（已整合到右側面板）
    
    def _open_custom_module(self):
        """開啟自訂模組管理視窗（已棄用）"""
        # 此功能已整合到右側面板，不再需要彈窗
        pass
    
    # ==================== 圖片辨識指令解析 ====================
    
    def _find_pic_image_file(self, pic_name: str) -> str:
        """根據pic名稱查找對應的圖片檔案
        
        Args:
            pic_name: pic名稱（例如：pic01、pic王01、pic小怪、pic確定）
        
        Returns:
            圖片檔名（例如：pic01.png、pic王01.png），如果找不到則返回 pic_name.png
            
        支援格式：
            - pic01, pic02, pic999 (傳統數字編號)
            - pic王01, pic王02 (中文+數字)
            - pic小怪, pic確定, pic右上角 (純中文描述)
            - 任何以 pic 開頭的命名
        """
        image_path = resolve_image_path(pic_name, self.images_dir)
        if image_path:
            try:
                relative_path = os.path.relpath(image_path, self.images_dir)
                if os.path.commonpath((os.path.abspath(self.images_dir), os.path.abspath(image_path))) == os.path.abspath(self.images_dir):
                    return relative_path.replace("\\", "/")
            except (OSError, ValueError):
                pass
            return image_path
        return f"{pic_name}.png"
    
    # ==================== Workflow 流程圖相關方法 ====================
    
    def _draw_pcb_graph(self):
        """繪製 PCB 風格圖形"""
        self.workflow_canvas.configure(bg="#1e1e1e")
        
        # 1. 創建路由器 (v2.8.3: 傳入縮放比例)
        self.pcb_router = GlobalRouter(self.pcb_nodes, scale=getattr(self, "workflow_scale", 1.0))
        
        # 2. 繪製連線
        self._draw_pcb_connections()
        
        # 3. 繪製節點
        for idx, node in enumerate(self.pcb_nodes):
            self._draw_pcb_node(idx, node)
        
        # 4. 繪製群組框
        self._draw_pcb_groups()
        
        # 5. 調整層級
        self.workflow_canvas.tag_lower("pcb_connection")
        
        # 6. 更新滾動區域
        bbox = self.workflow_canvas.bbox("all")
        if bbox:
            padding = 100
            self.workflow_canvas.configure(scrollregion=(
                bbox[0] - padding,
                bbox[1] - padding,
                bbox[2] + padding,
                bbox[3] + padding
            ))
    
    def _draw_pcb_node(self, idx, node):
        """以精簡的 1px 節點樣式繪製單一動作。"""
        x, y = node["x"], node["y"]
        w, h = node["width"], node["height"]
        name = node["name"]
        node_type = node.get("type", "label")
        tag = node["tag"]
        
        # 根據類型設定樣式
        style = self._get_pcb_node_style(name, node_type)
        
        self.workflow_canvas.create_rectangle(
            x, y, x + w, y + h,
            fill=PCB_COLORS["card"], outline=style["border"], width=1,
            tags=(tag, "pcb_node", "pcb_card")
        )

        self.workflow_canvas.create_rectangle(
            x, y, x + 3, y + h,
            fill=style["icon_color"], outline="",
            tags=(tag, "pcb_node")
        )

        display_name = name.replace("#", "")
        if len(display_name) > 10:
            display_name = display_name[:9] + ".."

        self.workflow_canvas.create_text(
            x + 10, y + h // 2, text=display_name,
            fill=PCB_COLORS["text"], font=font_tuple(9),
            anchor="w", tags=(tag, "pcb_node", "pcb_text")
        )

        time_text = node.get("duration", "")
        if time_text:
            self.workflow_canvas.create_text(
                x + w - 10, y + h // 2, text=time_text,
                fill="#8b949e", font=font_tuple(8),
                anchor="e", tags=(tag, "pcb_node", "pcb_time")
            )
        
        # 綁定事件
        self.workflow_canvas.tag_bind(tag, "<Enter>",
            lambda e, n=node: self._show_node_tooltip(e, n["name"], n.get("commands", [])))
        self.workflow_canvas.tag_bind(tag, "<Leave>",
            lambda e: self._hide_node_tooltip())
        
        #  v2.8.0: 綁定拖曳事件
        self.workflow_canvas.tag_bind(tag, "<ButtonPress-1>",
            lambda e, t=tag, n=node: self._on_node_press(e, t, n))
        self.workflow_canvas.tag_bind(tag, "<B1-Motion>",
            lambda e, t=tag, n=node: self._on_node_drag(e, t, n))
        #  v2.8.1: 綁定釋放事件以清理拖曳狀態
        self.workflow_canvas.tag_bind(tag, "<ButtonRelease-1>",
            lambda e: self._on_node_release(e))
    
    def _get_pcb_node_style(self, name, node_type):
        """取得節點樣式"""
        #  v2.8.0: 新增特殊節點類型樣式
        if node_type == "start" or '[起點]' in name:
            return {"icon": "▶", "icon_color": "#3fb950", "border": "#3fb950"}
        elif node_type == "end" or '[終點]' in name:
            return {"icon": "■", "icon_color": "#6e7681", "border": "#6e7681"}  # 灰色，因為可能未連接
        elif node_type == "trigger" or '[監聽:' in name or '[定時:' in name or '[優先:' in name:
            return {"icon": "", "icon_color": "#f0883e", "border": "#f0883e"}  # 橘色
        elif node_type == "parallel" or '[並行區塊]' in name:
            return {"icon": "⫛", "icon_color": "#a371f7", "border": "#a371f7"}  # 紫色
        elif node_type == "thread" or '[執行緒:' in name:
            return {"icon": "∥", "icon_color": "#a371f7", "border": "#a371f7"}  # 紫色
        elif node_type == "state_machine" or '[狀態機:' in name:
            return {"icon": "⊚", "icon_color": "#ec6547", "border": "#ec6547"}  # 紅橘色
        elif node_type == "state" or '[狀態:' in name:
            return {"icon": "◉", "icon_color": "#ec6547", "border": "#ec6547"}  # 紅橘色
        #  v2.8.1: 滑鼠動作節點樣式
        elif node_type == "action" or '[左鍵點擊' in name or '[右鍵點擊' in name or '[中鍵點擊' in name or '[左鍵雙擊' in name:
            return {"icon": "", "icon_color": "#58a6ff", "border": "#58a6ff"}  # 藍色滑鼠
        elif node_type == "condition" or "檢查" in name or "驗證" in name:
            return {"icon": "?", "icon_color": "#8957e5", "border": "#8957e5"}
        elif "成功" in name:
            return {"icon": "", "icon_color": "#3fb950", "border": "#3fb950"}
        elif "失敗" in name:
            return {"icon": "", "icon_color": "#f85149", "border": "#f85149"}
        elif name.startswith("#"):
            return {"icon": "#", "icon_color": "#58a6ff", "border": "#58a6ff"}
        return {"icon": "●", "icon_color": "#6e7681", "border": "#6e7681"}
    
    def _on_node_press(self, event, tag, node):
        """節點按下事件"""
        #  v2.8.3: 使用畫布座標
        self._drag_data = {
            "tag": tag,
            "node": node,
            "x": self.workflow_canvas.canvasx(event.x),
            "y": self.workflow_canvas.canvasy(event.y)
        }
    
    def _on_node_drag(self, event, tag, node):
        """節點拖曳事件"""
        if not hasattr(self, '_drag_data') or self._drag_data is None:
            return
        
        #  v2.8.3: 使用畫布座標而非視窗座標，修復縮放後拖曳錯位問題
        canvas_x = self.workflow_canvas.canvasx(event.x)
        canvas_y = self.workflow_canvas.canvasy(event.y)
        
        dx = canvas_x - self._drag_data["x"]
        dy = canvas_y - self._drag_data["y"]
        
        self.workflow_canvas.move(tag, dx, dy)
        
        # 更新節點座標
        node["x"] += dx
        node["y"] += dy
        
        self._drag_data["x"] = canvas_x
        self._drag_data["y"] = canvas_y
        
        #  重新繪製所有連線 (v2.8.3: 傳入縮放比例)
        self.workflow_canvas.delete("pcb_connection")
        self.pcb_router = GlobalRouter(self.pcb_nodes, scale=getattr(self, "workflow_scale", 1.0))
        self._draw_pcb_connections()
    
    def _on_node_release(self, event):
        """ v2.8.1: 節點釋放事件 - 清理拖曳狀態"""
        self._drag_data = None
    
    def _draw_pcb_connections(self):
        """繪製 PCB 風格連線 (v2.8.3: 支援視覺縮放)"""
        scale = getattr(self, "workflow_scale", 1.0)
        
        for from_idx, to_idx, path_type in self.pcb_connections:
            if from_idx >= len(self.pcb_nodes) or to_idx >= len(self.pcb_nodes):
                continue
            
            from_node = self.pcb_nodes[from_idx]
            to_node = self.pcb_nodes[to_idx]
            
            # 計算路徑
            path = self.pcb_router.route(from_node, to_node, path_type, from_idx, to_idx)
            
            #  v2.8.1: 檢查目標節點是否無作用
            to_node_name = to_node.get("name", "")
            to_node_type = to_node.get("type", "")
            is_inactive_target = (to_node_type == "end" or '[終點]' in to_node_name)
            
            color = PCB_COLORS.get("inactive", "#6e7681") if (is_inactive_target and path_type == "main") else PCB_COLORS.get(path_type, PCB_COLORS["main"])
            
            if len(path) >= 2:
                points = []
                for px, py in path:
                    points.extend([px, py])
                
                #  縮放連線寬度
                self.workflow_canvas.create_line(
                    *points, fill=color, width=max(1, int(PCB_LINE_WIDTH * scale)),
                    capstyle="round", joinstyle="round",
                    tags=("pcb_connection",)
                )
            
            # 繪製標籤
            if path_type in ("success", "failure", "loop"):
                labels = {"success": "成功", "failure": "失敗", "loop": "重試"}
                lx, ly = self.pcb_router.find_label_position(path)
                
                #  縮放標籤尺寸與字體
                rw, rh = 16 * scale, 8 * scale
                f_size = max(5, int(7 * scale))
                
                self.workflow_canvas.create_rectangle(
                    lx - rw, ly - rh, lx + rw, ly + rh,
                    fill="#161b22", outline=color, width=max(1, int(1 * scale)),
                    tags=("pcb_connection", "pcb_label")
                )
                self.workflow_canvas.create_text(
                    lx, ly, text=labels.get(path_type, ""),
                    fill=color, font=font_tuple(f_size, "bold"),
                    tags=("pcb_connection", "pcb_label")
                )
            
            #  v2.8.1: 繪製軌跡標籤
            if hasattr(self, 'pcb_connection_labels') and (from_idx, to_idx) in self.pcb_connection_labels:
                trajectory_label = self.pcb_connection_labels[(from_idx, to_idx)]
                lx, ly = self.pcb_router.find_label_position(path)
                rw, rh = 18 * scale, 8 * scale
                f_size = max(5, int(7 * scale))
                
                self.workflow_canvas.create_rectangle(
                    lx - rw, ly - rh, lx + rw, ly + rh,
                    fill="#161b22", outline="#f0883e", width=max(1, int(1 * scale)),
                    tags=("pcb_connection", "pcb_label")
                )
                self.workflow_canvas.create_text(
                    lx, ly, text=trajectory_label,
                    fill="#f0883e", font=font_tuple(f_size, "bold"),
                    tags=("pcb_connection", "pcb_label")
                )
    
    def _draw_pcb_groups(self):
        """繪製 PCB 風格群組框"""
        padding = 15
        for group in self.pcb_groups:
            if not group.get("nodes"):
                continue
            
            group_nodes = [self.pcb_nodes[i] for i in group["nodes"] if i < len(self.pcb_nodes)]
            if not group_nodes:
                continue
            
            min_x = min(n["x"] for n in group_nodes) - padding
            min_y = min(n["y"] for n in group_nodes) - padding
            max_x = max(n["x"] + n["width"] for n in group_nodes) + padding
            max_y = max(n["y"] + n["height"] for n in group_nodes) + padding
            
            self.workflow_canvas.create_rectangle(
                min_x, min_y, max_x, max_y,
                outline=group["color"], width=1, fill="", dash=(4, 2),
                tags=("pcb_group",)
            )
            self.workflow_canvas.create_text(
                min_x + 4, min_y - 8, text=group.get("name", ""),
                fill=group["color"], font=font_tuple(8),
                anchor="w", tags=("pcb_group_label",)
            )
    
    def _calculate_workflow_layout(self, labels):
        """計算節點佈局位置"""
        if not labels:
            return
        
        # 簡單的層級佈局：從上到下排列
        start_x = 150
        start_y = 80
        x_spacing = 300
        y_spacing = 120
        
        # 統計每個節點的連接數量（入度+出度）
        connection_count = {label: 0 for label in labels}
        for from_label, to_label, conn_type in self.workflow_connections:
            if from_label in connection_count:
                connection_count[from_label] += 1
            if to_label in connection_count:
                connection_count[to_label] += 1
        
        # 建立標籤到層級的映射
        label_levels = {}
        visited = set()
        
        def get_level(label, level=0):
            if label in visited or label not in labels:
                return
            visited.add(label)
            label_levels[label] = max(label_levels.get(label, 0), level)
            
            # 查找此標籤的子節點
            for from_label, to_label, conn_type in self.workflow_connections:
                if from_label == label:
                    get_level(to_label, level + 1)
        
        # 從第一個標籤開始
        if labels:
            get_level(labels[0], 0)
        
        # 為未訪問的標籤分配層級
        for i, label in enumerate(labels):
            if label not in label_levels:
                label_levels[label] = i
        
        # 分配位置
        level_offsets = {}  # 記錄每層已使用的偏移
        for label in labels:
            level = label_levels[label]
            offset = level_offsets.get(level, 0)
            level_offsets[level] = offset + 1
            
            x = start_x + offset * x_spacing
            y = start_y + level * y_spacing
            
            self.workflow_nodes[label] = {
                'x': x,
                'y': y,
                'level': level,
                'connections': connection_count.get(label, 0),  # 連接數量
                'items': []  # 畫布元件 IDs
            }
    
    def _draw_workflow_node(self, label, commands):
        """繪製工作流節點（Mini Metro 風格 - 全部使用圓形）"""
        if label not in self.workflow_nodes:
            return
        
        node_data = self.workflow_nodes[label]
        x, y = node_data['x'], node_data['y']
        
        # 分析節點類型
        has_condition = any(c.startswith('>>>') for c in commands)
        is_start = label == list(self.workflow_nodes.keys())[0] if self.workflow_nodes else False
        is_end = not any(conn[0] == label for conn in self.workflow_connections)
        
        #  根據連接數量動態調整圓圈大小
        # 基礎半徑：45px（足夠容納4個中文字），每多一個連接增加3px
        connections = node_data.get('connections', 0)
        radius = 45 + min(connections * 3, 30)  # 基礎45px，最大75px
        node_data['radius'] = radius  # 儲存半徑供路徑計算使用
        
        # 根據類型設定顏色（參考 Mini Metro 的配色）
        if is_start:
            # 開始節點：鮮綠色
            fill_color = "#00b300"
            outline_color = "#ffffff"
            text_color = "#ffffff"
            line_width = 4
        elif is_end:
            # 結束節點：深紅色
            fill_color = "#e63946"
            outline_color = "#ffffff"
            text_color = "#ffffff"
            line_width = 4
        elif has_condition:
            # 條件節點：橙色
            fill_color = "#f77f00"
            outline_color = "#ffffff"
            text_color = "#ffffff"
            line_width = 4
        else:
            # 一般處理節點：藍色
            fill_color = "#0077be"
            outline_color = "#ffffff"
            text_color = "#ffffff"
            line_width = 4
        
        # 繪製正圓形節點（Metro 站點風格）
        #  確保圓形足夠圓滑（Tkinter的oval已經是抗鋸齒的）
        shape_id = self.workflow_canvas.create_oval(
            x - radius, y - radius,
            x + radius, y + radius,
            fill=fill_color,
            outline=outline_color,
            width=line_width,
            tags="node_shape"
        )
        node_data['items'].append(shape_id)
        
        #  繪製標籤文字（完整顯示，不縮短）
        label_text = label.replace('#', '')
        
        #  根據節點大小動態調整字體大小
        if radius < 55:
            font_size = 12
        elif radius < 65:
            font_size = 14
        else:
            font_size = 16
        
        text_id = self.workflow_canvas.create_text(
            x, y,
            text=label_text,
            fill=text_color,
            font=font_tuple(font_size, "bold"),
            tags="node_text",
            width=radius * 1.8  #  限制文字寬度，讓長文字自動換行
        )
        node_data['items'].append(text_id)
        
        #  綁定滑鼠停留事件（顯示浮動提示）
        for item_id in node_data['items']:
            self.workflow_canvas.tag_bind(item_id, "<Enter>", 
                lambda e, lbl=label, cmds=commands: self._show_node_tooltip(e, lbl, cmds))
            self.workflow_canvas.tag_bind(item_id, "<Leave>", 
                lambda e: self._hide_node_tooltip())
    
    def _create_rounded_rectangle(self, x1, y1, x2, y2, radius=25, **kwargs):
        """創建圓角矩形"""
        points = [
            x1+radius, y1,
            x1+radius, y1,
            x2-radius, y1,
            x2-radius, y1,
            x2, y1,
            x2, y1+radius,
            x2, y1+radius,
            x2, y2-radius,
            x2, y2-radius,
            x2, y2,
            x2-radius, y2,
            x2-radius, y2,
            x1+radius, y2,
            x1+radius, y2,
            x1, y2,
            x1, y2-radius,
            x1, y2-radius,
            x1, y1+radius,
            x1, y1+radius,
            x1, y1
        ]
        return self.workflow_canvas.create_polygon(points, **kwargs, smooth=True)
    
    def _draw_workflow_connections(self):
        """繪製工作流連接線（Mini Metro 風格：使用直線和45度角）
        
        Mini Metro 特點：
        1. 只使用水平線、垂直線、45度斜線
        2. 線路粗而明顯
        3. 顏色鮮艷，易於區分
        4. 避免重疊，使用偏移
        """
        # 通道管理
        channel_offset = 25  # Metro 風格需要更大的間距
        occupied_channels = {}
        
        # 預處理：分配通道
        connections_with_channels = []
        
        for idx, (from_label, to_label, conn_type) in enumerate(self.workflow_connections):
            if from_label not in self.workflow_nodes or to_label not in self.workflow_nodes:
                continue
            
            from_node = self.workflow_nodes[from_label]
            to_node = self.workflow_nodes[to_label]
            
            is_loop = to_node['level'] <= from_node['level']
            
            if is_loop:
                channel = self._allocate_channel(from_node, to_node, occupied_channels, positive=True)
            else:
                channel = self._allocate_channel(from_node, to_node, occupied_channels, positive=False)
            
            connections_with_channels.append((from_label, to_label, conn_type, channel, is_loop))
        
        #  多彩顏色系統（不限於紅綠）
        metro_colors = [
            "#00d084",  # 翠綠
            "#0077be",  # 寶藍
            "#f77f00",  # 橙色
            "#e63946",  # 紅色
            "#9d4edd",  # 紫色
            "#06ffa5",  # 青綠
            "#ffbe0b",  # 金黃
            "#fb5607",  # 橘紅
            "#8338ec",  # 深紫
            "#3a86ff",  # 亮藍
        ]
        
        # 繪製所有連接線
        for idx, (from_label, to_label, conn_type, channel, is_loop) in enumerate(connections_with_channels):
            from_node = self.workflow_nodes[from_label]
            to_node = self.workflow_nodes[to_label]
            
            #  使用多彩顏色，根據索引迴圈選擇
            color = metro_colors[idx % len(metro_colors)]
            width = 5
            
            #  使用節點的實際半徑
            from_radius = from_node.get('radius', 45)
            to_radius = to_node.get('radius', 45)
            
            #  智能計算最佳連接點（最短距離）
            start_x, start_y, end_x, end_y = self._calculate_optimal_connection_points(
                from_node['x'], from_node['y'], from_radius,
                to_node['x'], to_node['y'], to_radius
            )
            
            #  通道偏移 - 完全並行避免重疊
            offset = channel * 50  # 增加到50px確保完全分離
            
            # 使用 Metro 風格的路徑規劃（只用直線和45度角）
            points = self._calculate_metro_path(
                start_x, start_y, 
                end_x, end_y, 
                offset, is_loop
            )
            
            # 繪製線路（不使用 smooth，保持銳利的角度）
            self.workflow_canvas.create_line(
                *points,
                fill=color,
                width=width,
                capstyle=tk.ROUND,  # 圓形端點
                joinstyle=tk.ROUND,  # 圓形連接
                tags="connection"
            )
            
            # 在線路末端繪製箭頭（Metro 風格的小圓點）
            arrow_size = 6
            self.workflow_canvas.create_oval(
                end_x - arrow_size, end_y - arrow_size,
                end_x + arrow_size, end_y + arrow_size,
                fill=color,
                outline=color,
                tags="connection"
            )
    
    def _calculate_optimal_connection_points(self, x1, y1, r1, x2, y2, r2):
        """計算最佳連接點（最短距離原則）
        
        根據兩個節點的相對位置，選擇最佳的出發點和到達點。
        例如：如果目標在左上方，則從左上角出發
        
        Args:
            x1, y1: 起始節點中心
            r1: 起始節點半徑
            x2, y2: 目標節點中心
            r2: 目標節點半徑
        
        Returns:
            (start_x, start_y, end_x, end_y): 最佳連接點
        """
        import math
        
        # 計算方向角度
        dx = x2 - x1
        dy = y2 - y1
        distance = math.sqrt(dx*dx + dy*dy)
        
        if distance < 0.001:
            # 防止除零
            return (x1, y1 + r1, x2, y2 - r2)
        
        # 標準化方向向量
        nx = dx / distance
        ny = dy / distance
        
        # 起點：從圓心沿方向向量移動半徑距離
        start_x = x1 + nx * r1
        start_y = y1 + ny * r1
        
        # 終點：從圓心沿反方向移動半徑距離
        end_x = x2 - nx * r2
        end_y = y2 - ny * r2
        
        return (start_x, start_y, end_x, end_y)
    
    def _calculate_metro_path(self, x1, y1, x2, y2, offset, is_loop):
        """計算 Metro 風格路徑（支援斜線，完全並行）
        
        新特點：
        1. 支援45度斜線，更美觀清晰
        2. 完全並行，絕不重疊
        3. 每條線有獨立通道
        4. 智能選擇最佳路徑類型
        
        Returns:
            路徑點列表 [x1, y1, x2, y2, ...]
        """
        if is_loop:
            # 迴圈路徑：繞外側
            loop_offset = 150 + abs(offset)
            return [
                x1, y1,
                x1, y1 + 40,
                x1 + loop_offset, y1 + 40,
                x1 + loop_offset, y2 - 40,
                x2, y2 - 40,
                x2, y2
            ]
        
        dx = x2 - x1
        dy = y2 - y1
        abs_dx = abs(dx)
        abs_dy = abs(dy)
        
        #  完全並行策略：每條線在獨立通道中運行
        
        if offset == 0:
            # 中心線路：使用最簡潔的路徑
            if abs_dx < 20:
                # 垂直
                return [x1, y1, x2, y2]
            elif abs_dy < 20:
                # 水平
                return [x1, y1, x2, y2]
            elif abs(abs_dx - abs_dy) < 30:
                #  接近45度：使用斜線！
                return [x1, y1, x2, y2]
            else:
                # 正交三段式
                mid_y = (y1 + y2) / 2
                return [x1, y1, x1, mid_y, x2, mid_y, x2, y2]
        else:
            #  偏移線路：完全並行，永不重疊
            # 計算獨立通道位置
            channel_x = x1 + offset
            
            # 判斷路徑類型
            if abs_dy < 20:
                # 接近水平：使用上下偏移
                offset_y = offset * 0.5
                mid_y = (y1 + y2) / 2 + offset_y
                return [x1, y1, x1, mid_y, x2, mid_y, x2, y2]
            elif abs_dx < 20:
                # 接近垂直：使用左右偏移
                return [x1, y1, channel_x, y1, channel_x, y2, x2, y2]
            elif abs(abs_dx - abs_dy) < 50:
                #  可以用斜線：創建平行斜線
                # 偏移方向垂直於主方向
                angle = abs(dy) / abs_dx if abs_dx > 0 else 1
                perp_offset_x = offset / (1 + angle)
                perp_offset_y = offset * angle / (1 + angle)
                
                # 起點偏移
                start_offset_x = perp_offset_x if dy * dx > 0 else -perp_offset_x
                start_offset_y = -perp_offset_y
                
                return [
                    x1, y1,
                    x1 + start_offset_x, y1 + start_offset_y,
                    x2 + start_offset_x, y2 + start_offset_y,
                    x2, y2
                ]
            else:
                # 一般情況：四段式完全並行
                first_segment = min(abs_dy * 0.25, 40)
                mid_y = (y1 + y2) / 2
                
                return [
                    x1, y1,
                    channel_x, y1,
                    channel_x, y1 + first_segment,
                    channel_x, mid_y,
                    channel_x, y2 - first_segment,
                    channel_x, y2,
                    x2, y2
                ]
    
    def _allocate_channel(self, from_node, to_node, occupied, positive=False):
        """為連接線分配通道，智能避免重疊
        
        改進算法：
        1. 根據連接方向分配不同的通道組
        2. 優先使用中心通道（offset=0）
        3. 迴圈線路使用外側通道
        4. 考慮節點層級差異
        
        Args:
            from_node: 起始節點
            to_node: 目標節點
            occupied: 已占用的通道字典
            positive: True=使用正通道（外側），False=使用零或負通道（內側）
        
        Returns:
            分配的通道編號
        """
        key = (from_node['level'], to_node['level'])
        
        if key not in occupied:
            occupied[key] = set()
        
        # 尋找可用通道
        if positive:
            # 迴圈線路：從1開始往外找
            channel = 1
            while channel in occupied[key]:
                channel += 1
        else:
            # 正常線路：優先使用0，然後±1, ±2...
            channel = 0
            if channel in occupied[key]:
                for offset in range(1, 10):
                    if offset not in occupied[key]:
                        channel = offset
                        break
                    elif -offset not in occupied[key]:
                        channel = -offset
                        break
        
        occupied[key].add(channel)
        return channel
    
    #  已停用：點擊節點不再回到文字模式
    # def _on_workflow_node_click(self, label):
    #     """點擊節點時跳轉到對應的文字行 - 已停用"""
    #     pass
    
    def _on_workflow_canvas_click(self, event):
        """處理畫布點擊（支援節點拖曳和畫布平移）"""
        #  v2.8.3: 使用畫布座標而非視窗座標
        canvas_x = self.workflow_canvas.canvasx(event.x)
        canvas_y = self.workflow_canvas.canvasy(event.y)
        
        # 檢查是否點擊到 PCB 節點
        clicked_items = self.workflow_canvas.find_overlapping(
            canvas_x - 5, canvas_y - 5,
            canvas_x + 5, canvas_y + 5
        )
        
        # 檢查是否點擊到 pcb_node
        for item in clicked_items:
            tags = self.workflow_canvas.gettags(item)
            if "pcb_node" in tags:
                # 點擊到節點，不啟動畫布平移（讓 tag_bind 處理）
                self.workflow_is_panning = False
                return
        
        # 沒有點擊到節點，啟動畫布拖移
        self.workflow_is_panning = True
        self.workflow_pan_start_x = event.x
        self.workflow_pan_start_y = event.y
        self.workflow_canvas.config(cursor="fleur")
    
    def _on_workflow_canvas_drag(self, event):
        """處理畫布拖移（同步更新節點座標資料）"""
        #  v2.8.3: 如果正在拖曳節點（有 _drag_data），不執行畫布拖移
        if hasattr(self, '_drag_data') and self._drag_data is not None:
            return
        
        if hasattr(self, 'workflow_is_panning') and self.workflow_is_panning:
            # 拖移畫布
            dx = event.x - self.workflow_pan_start_x
            dy = event.y - self.workflow_pan_start_y
            
            # 移動所有視覺元素
            self.workflow_canvas.move("all", dx, dy)
            
            #  v2.8.1: 同步更新 pcb_nodes 座標資料
            if hasattr(self, 'pcb_nodes'):
                for node in self.pcb_nodes:
                    node["x"] += dx
                    node["y"] += dy
            
            #  v2.8.1: 同步更新 workflow_nodes 座標資料
            for label, node_data in self.workflow_nodes.items():
                node_data['x'] += dx
                node_data['y'] += dy
            
            self.workflow_pan_start_x = event.x
            self.workflow_pan_start_y = event.y
    
    def _on_workflow_canvas_release(self, event):
        """處理滑鼠釋放"""
        self.workflow_is_panning = False
        self.workflow_canvas.config(cursor="")
    
    def _show_node_tooltip(self, event, label, commands):
        """ 顯示節點浮動提示（顯示對應的程式碼）"""
        # 移除舊的提示框
        self._hide_node_tooltip()
        
        # 組合程式碼
        code_lines = [f"{label}"]
        for cmd in commands:
            code_lines.append(f"  {cmd}")
        code_text = "\n".join(code_lines)
        
        # 限制最大長度
        if len(code_text) > 500:
            code_text = code_text[:500] + "..."
        
        # 創建浮動提示框
        tooltip = tk.Toplevel(self)
        set_window_icon(tooltip)
        tooltip.wm_overrideredirect(True)  # 無邊框
        tooltip.wm_geometry(f"+{event.x_root + 15}+{event.y_root + 15}")
        
        # 背景框
        frame = tk.Frame(tooltip, bg="#2d2d30", relief=tk.SOLID, borderwidth=1)
        frame.pack()
        
        # 文字
        label_widget = tk.Label(
            frame,
            text=code_text,
            bg="#2d2d30",
            fg="#d4d4d4",
            font=font_tuple(9) if LINE_SEED_FONT_LOADED else font_tuple(9, monospace=True),
            justify=tk.LEFT,
            padx=10,
            pady=8
        )
        label_widget.pack()
        
        self.workflow_tooltip = tooltip
    
    def _hide_node_tooltip(self):
        """隱藏浮動提示"""
        if self.workflow_tooltip:
            self.workflow_tooltip.destroy()
            self.workflow_tooltip = None
    
    def _on_workflow_click(self, event):
        """處理畫布點擊事件"""
        # 檢查是否點擊到節點
        clicked_items = self.workflow_canvas.find_overlapping(
            event.x - 5, event.y - 5,
            event.x + 5, event.y + 5
        )
        
        # 尋找被點擊的節點
        clicked_node_label = None
        for label, node_data in self.workflow_nodes.items():
            for item_id in node_data.get('items', []):
                if item_id in clicked_items:
                    clicked_node_label = label
                    break
            if clicked_node_label:
                break
        
        if clicked_node_label:
            # 點擊到節點：準備拖移
            self.workflow_dragging_node = clicked_node_label
            self.workflow_drag_start_x = event.x
            self.workflow_drag_start_y = event.y
        else:
            # 點擊空白：準備拖移畫布
            self.workflow_is_panning = True
            self.workflow_pan_start_x = event.x
            self.workflow_pan_start_y = event.y
            self.workflow_canvas.config(cursor="fleur")
    
    def _on_workflow_drag(self, event):
        """處理拖移事件"""
        if self.workflow_dragging_node:
            # 拖移節點
            dx = event.x - self.workflow_drag_start_x
            dy = event.y - self.workflow_drag_start_y
            
            node_data = self.workflow_nodes[self.workflow_dragging_node]
            
            # 移動節點的所有元件
            for item_id in node_data.get('items', []):
                self.workflow_canvas.move(item_id, dx, dy)
            
            # 更新節點位置
            node_data['x'] += dx
            node_data['y'] += dy
            
            # 更新起點
            self.workflow_drag_start_x = event.x
            self.workflow_drag_start_y = event.y
            
            # 重繪連接線
            self.workflow_canvas.delete("connection")
            self._draw_workflow_connections()
            
        elif self.workflow_is_panning:
            # 拖移畫布
            dx = event.x - self.workflow_pan_start_x
            dy = event.y - self.workflow_pan_start_y
            
            self.workflow_canvas.move("all", dx, dy)
            
            self.workflow_pan_start_x = event.x
            self.workflow_pan_start_y = event.y
    
    def _on_workflow_release(self, event):
        """處理釋放事件"""
        self.workflow_dragging_node = None
        self.workflow_is_panning = False
        self.workflow_canvas.config(cursor="")
    
    def _on_workflow_zoom(self, event):
        """處理滾輪縮放"""
        if event.delta > 0:
            scale = 1.1
        else:
            scale = 0.9
        
        self.workflow_scale *= scale
        
        #  v2.8.3: 縮放時同步更新 pcb_nodes 座標
        # 計算縮放中心點（畫布座標）
        cx = self.workflow_canvas.canvasx(event.x)
        cy = self.workflow_canvas.canvasy(event.y)
        
        # 更新所有節點座標與尺寸
        if hasattr(self, 'pcb_nodes'):
            for node in self.pcb_nodes:
                # 套用縮放公式：new_pos = center + (old_pos - center) * scale
                node["x"] = cx + (node["x"] - cx) * scale
                node["y"] = cy + (node["y"] - cy) * scale
                #  確保寬高也同步更新，讓路由器計算正確
                node["width"] = node.get("width", 150) * scale
                node["height"] = node.get("height", 36) * scale
        
        # 更新 workflow_nodes 座標
        if hasattr(self, 'workflow_nodes'):
            for label, node_data in self.workflow_nodes.items():
                node_data['x'] = cx + (node_data['x'] - cx) * scale
                node_data['y'] = cy + (node_data['y'] - cy) * scale
        
        self.workflow_canvas.scale("all", event.x, event.y, scale, scale)
    
    def _show_workflow_context_menu(self, event):
        """顯示右鍵選單"""
        menu = tk.Menu(self, tearoff=0, bg="#2d2d30", fg="white")
        menu.add_command(label=" 恢復原始大小 (100%)", command=self._reset_workflow_zoom)
        menu.add_command(label=" 自動排列", command=self._auto_arrange_workflow)
        
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
    
    def _reset_workflow_zoom(self):
        """ 恢復原始大小 (100%) - 最有效的補救措施"""
        if not hasattr(self, 'workflow_scale') or self.workflow_scale == 1.0:
            return
            
        # 計算還原倍率 (目前的倒數)
        ratio = 1.0 / self.workflow_scale
        
        #  還原邏輯座標資料 (以 0,0 為準還原，確保座標系統回歸標準)
        if hasattr(self, 'pcb_nodes'):
            for node in self.pcb_nodes:
                node["x"] *= ratio
                node["y"] *= ratio
                # 強制重設為原始預設尺寸
                node["width"] = 150
                node["height"] = 36
        
        # 還原主節點資料
        if hasattr(self, 'workflow_nodes'):
            for label, node_data in self.workflow_nodes.items():
                node_data['x'] *= ratio
                node_data['y'] *= ratio
        
        # 重設全域倍率
        self.workflow_scale = 1.0
        
        #  清除畫布並以 1.0 倍率重繪所有內容 (這會讓所有線條與字體回歸精準)
        self.workflow_canvas.delete("all")
        self._draw_pcb_graph()
        
    def _auto_arrange_workflow(self):
        """自動重新排列節點"""
        # 重新解析和繪製
        text_content = self.text_editor.get("1.0", tk.END).strip()
        if text_content:
            self._parse_and_draw_workflow(text_content)

    # ==================== 結構化低代碼網格編輯器實作方法 (Structured Dropdown Grid - VS Code Premium Edition) ====================
    def _on_grid_inner_configure(self, event):
        # 更新滾動區域
        self.grid_canvas.configure(scrollregion=self.grid_canvas.bbox("all"))
        
    def _on_grid_canvas_configure(self, event):
        # 讓內部 Frame 寬度與 Canvas 一致
        self.grid_canvas.itemconfig(self.grid_canvas_window, width=event.width)
        
    def _on_grid_mousewheel(self, event):
        # 滑鼠滾輪控制滾動
        if hasattr(self, 'grid_mode') and self.grid_mode and hasattr(self, 'grid_canvas') and self.grid_canvas.winfo_exists():
            self.grid_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def _toggle_grid_mode(self):
        # 如果開啟了網格模式，關閉圖形模式
        if self.grid_mode_var.get():
            if self.workflow_mode_var.get():
                self.workflow_mode_var.set(False)
                self._toggle_workflow_mode()
            
            # 從文字編輯器載入數據到網格
            self._load_text_to_grid()
            
            # 隱藏文字編輯器，顯示網格編輯器
            self.text_editor.pack_forget()
            self.grid_frame.pack(fill="both", expand=True)
            self.grid_mode = True
        else:
            if self._grid_loading:
                self.grid_mode_var.set(True)
                self._update_status("網格仍在載入，完成後再切回文字模式。", "warning")
                return
            # 從網格儲存數據到文字編輯器
            self._save_grid_to_text()
            
            # 隱藏網格編輯器，顯示文字編輯器
            self.grid_frame.pack_forget()
            self.text_editor.pack(fill="both", expand=True)
            self.grid_mode = False

    def _update_grid_timestamps(self):
        for r in self.grid_rows:
            t_val = r["time_var"].get()
            if "time_label" in r and r["time_label"].winfo_exists():
                r["time_label"].config(text=f"T={t_val}")

    def _sync_and_reload(self):
        self._update_grid_timestamps()
        self._save_grid_to_text()

    def _on_grip_press(self, event, row_data):
        self.drag_start_idx = self.grid_rows.index(row_data)
        # 拖曳時高亮該行背景
        row_data["frame"].configure(bg="#3e3e42")
        for w in row_data["widgets_to_bg"]:
            if w.winfo_exists() and w != row_data["param_frame"]:
                w.configure(bg="#3e3e42")

    def _on_grip_motion(self, event, row_data):
        if not hasattr(self, 'drag_start_idx') or self.drag_start_idx is None:
            return
        current_idx = self.grid_rows.index(row_data)
        mouse_y = event.y_root
        
        target_idx = None
        for idx, r in enumerate(self.grid_rows):
            if idx == current_idx:
                continue
            if r.get("is_add_row"):
                continue
            f = r["frame"]
            if not f.winfo_exists():
                continue
            ry = f.winfo_rooty()
            rh = f.winfo_height()
            if ry <= mouse_y <= ry + rh:
                target_idx = idx
                break
                
        if target_idx is not None:
            self.grid_rows[current_idx], self.grid_rows[target_idx] = self.grid_rows[target_idx], self.grid_rows[current_idx]
            self._repack_all_rows()

    def _on_grip_release(self, event, row_data):
        self.drag_start_idx = None
        # 恢復背景顏色
        row_data["frame"].configure(bg="#252526")
        for w in row_data["widgets_to_bg"]:
            if w.winfo_exists() and w != row_data["param_frame"]:
                w.configure(bg="#252526")
        self._sync_and_reload()

    def _add_action_at_end(self):
        # 找出當前 is_add_row 的列的 index（通常是最後一個）
        add_row_idx = len(self.grid_rows) - 1
        for idx, r in enumerate(self.grid_rows):
            if r.get("is_add_row"):
                add_row_idx = idx
                break
        
        # 在新增列之前插入一個新的空白動作列
        empty_data = {"category": "空白", "sub_action": "", "target": "", "delay": 0, "timestamp": "0s000"}
        self._add_grid_row(empty_data, index=add_row_idx)
        self._sync_and_reload()

    def _add_grid_row(self, data, index=None, is_add_row=False):
        row_frame = tk.Frame(
            self.grid_inner,
            bd=0,
            relief="flat",
            highlightthickness=1,
            highlightbackground="#343438",
            highlightcolor=MIMIC_COLORS["primary"],
        )
        
        # 類別高亮系統 (VS Code 語法高亮前景配色)
        fg_colors = {
            "影像辨識": "#4ec9b0", # Teal / Aquamarine
            "滑鼠鍵盤": "#569cd6", # VS Blue
            "流程控制": "#dcdcaa", # VS Light Yellow
            "變數系統": "#c586c0", # VS Purple
            "註解": "#6a9955",     # Syntax Green
            "空白": "#808080"      # Dim Gray
        }
        
        category = data.get("category", "空白")
        row_bg = "#252526" # 與底色一致，完美融合透明感
        row_fg = fg_colors.get(category, "#ffffff")
        
        row_frame.configure(bg=row_bg)
        
        # 1. 最左邊拖曳手把 Grip (彩色的功能提示手把)
        if is_add_row:
            grip_label = tk.Label(row_frame, text=" ", bg=row_bg, fg=row_fg, font=font_tuple(9, "bold"), width=2)
        else:
            grip_label = tk.Label(row_frame, text="☰", bg=row_bg, fg=row_fg, font=font_tuple(9, "bold"), cursor="fleur", width=2)
        grip_label.pack(side="left", padx=2)
        
        # 2. 類別下拉
        cat_var = tk.StringVar(value=category)
        cat_combo = ttk.Combobox(row_frame, textvariable=cat_var, values=["影像辨識", "滑鼠鍵盤", "流程控制", "變數系統", "註解", "空白"], width=10, state="readonly", font=font_tuple(9))
        cat_combo.pack(side="left", padx=2, pady=1)
        if is_add_row:
            cat_combo.configure(state="disabled")
        
        # 3. 參數框
        param_frame = tk.Frame(row_frame, bg=row_bg)
        param_frame.pack(side="left", fill="x", expand=True, padx=2)
        
        # 4. 後置延遲
        delay_label = tk.Label(row_frame, text="延遲", bg=row_bg, fg="#d4d4d4", font=font_tuple(9))
        delay_label.pack(side="left", padx=(2, 1))
        
        delay_var = tk.StringVar(value=str(data.get("delay", 0)))
        delay_entry = tk.Entry(
            row_frame,
            textvariable=delay_var,
            width=5,
            justify="center",
            font=font_tuple(9),
            bg="#1e1e1e",
            fg="#ffffff",
            insertbackground="#ffffff",
            bd=0,
            relief="flat",
            highlightthickness=1,
            highlightbackground="#3c3c3c",
            highlightcolor=MIMIC_COLORS["primary"],
        )
        delay_entry.pack(side="left", padx=1)
        if is_add_row:
            delay_entry.configure(state="disabled")
        else:
            delay_entry.bind("<FocusOut>", lambda e: self._sync_and_reload())
            delay_entry.bind("<Return>", lambda e: self._sync_and_reload())
        
        ms_label = tk.Label(row_frame, text="ms", bg=row_bg, fg="#d4d4d4", font=font_tuple(9))
        ms_label.pack(side="left", padx=1)
            
        # 5. 右側控制區
        # 5. 右側控制區 (原本動作的最右邊只保留"x"的關閉按鈕，特殊新增列只保留"+"按鈕)
        right_btn_frame = tk.Frame(row_frame, bg=row_bg)
        right_btn_frame.pack(side="right", padx=2)
        
        time_var = tk.StringVar(value=data.get("timestamp", "0s000"))
        time_label = tk.Label(right_btn_frame, text=f"T={time_var.get()}", bg=row_bg, fg=row_fg, width=9, font=font_tuple(9, monospace=True))
        time_label.pack(side="right", padx=2)
        
        row_data = {
            "frame": row_frame,
            "category_var": cat_var,
            "category_combo": cat_combo,
            "param_frame": param_frame,
            "delay_var": delay_var,
            "time_var": time_var,
            "time_label": time_label,
            "grip_label": grip_label,
            "is_add_row": is_add_row,
            "source_line": data.get("_source_line"),
            "source_snapshot": data.get("_source_snapshot"),
            "preserved_lines_before": data.get("_preserved_lines_before", []),
            "preserved_lines_after": data.get("_preserved_lines_after", []),
            "preserved_trajectory_lines_after": data.get("_preserved_trajectory_lines_after", []),
            "widgets_to_bg": [row_frame, right_btn_frame, delay_label, ms_label, time_label, param_frame, grip_label]
        }
        
        if is_add_row:
            add_btn = tk.Label(right_btn_frame, text="＋", bg=row_bg, fg="#16a34a", font=font_tuple(9, "bold"), cursor="hand2", width=3)
            add_btn.pack(side="right", padx=5)
            add_btn.bind("<Enter>", lambda e, w=add_btn: w.configure(fg="#22c55e"))
            add_btn.bind("<Leave>", lambda e, w=add_btn: w.configure(fg="#16a34a"))
            add_btn.bind("<Button-1>", lambda e: self._add_action_at_end())
            row_data["widgets_to_bg"].append(add_btn)
        else:
            del_btn = tk.Label(right_btn_frame, text="✕", bg=row_bg, fg="#b91c1c", font=font_tuple(9, "bold"), cursor="hand2", width=3)
            del_btn.pack(side="right", padx=2)
            del_btn.bind("<Enter>", lambda e, w=del_btn: w.configure(fg="#ef4444"))
            del_btn.bind("<Leave>", lambda e, w=del_btn: w.configure(fg="#b91c1c"))
            del_btn.bind("<Button-1>", lambda e, rd=row_data: self._delete_grid_row(rd))
            row_data["widgets_to_bg"].append(del_btn)
        
        # 綁定拖曳事件
        if not is_add_row:
            grip_label.bind("<ButtonPress-1>", lambda e, rd=row_data: self._on_grip_press(e, rd))
            grip_label.bind("<B1-Motion>", lambda e, rd=row_data: self._on_grip_motion(e, rd))
            grip_label.bind("<ButtonRelease-1>", lambda e, rd=row_data: self._on_grip_release(e, rd))
        
        def on_category_changed(event):
            if is_add_row:
                return
            new_cat = cat_var.get()
            new_fg = fg_colors.get(new_cat, "#ffffff")
            grip_label.configure(fg=new_fg)
            time_label.configure(fg=new_fg)
            time_label.configure(text=f"T={time_var.get()}")
            self._update_param_widgets(row_data, new_cat, {"sub_action": "", "target": ""})
            self._sync_and_reload()
            
        cat_combo.bind("<<ComboboxSelected>>", on_category_changed)
        self._update_param_widgets(row_data, category, data)
        
        if index is None:
            row_frame.pack(fill="x", padx=1, pady=1, anchor="w")
            self.grid_rows.append(row_data)
        else:
            self.grid_rows.insert(index, row_data)
            self._repack_all_rows()

    def _update_param_widgets(self, row_data, category, data):
        param_frame = row_data["param_frame"]
        for w in param_frame.winfo_children():
            w.destroy()
            
        fg_colors = {
            "影像辨識": "#4ec9b0",
            "滑鼠鍵盤": "#569cd6",
            "流程控制": "#dcdcaa",
            "變數系統": "#c586c0",
            "註解": "#6a9955",
            "空白": "#808080"
        }
        row_bg = "#252526"
        row_fg = fg_colors.get(category, "#ffffff")
        
        sub_var = tk.StringVar(value=data.get("sub_action", ""))
        target_var = tk.StringVar(value=data.get("target", ""))
        
        row_data["sub_var"] = sub_var
        row_data["target_var"] = target_var
        
        if category == "空白":
            tk.Label(param_frame, text="( 空白行 )", bg=row_bg, fg="#888888", font=font_tuple(9)).pack(side="left", padx=5)
            
        elif category == "註解":
            tk.Label(param_frame, text="#", bg=row_bg, fg=row_fg, font=font_tuple(9, weight='bold')).pack(side="left", padx=2)
            comment_entry = tk.Entry(param_frame, textvariable=target_var, width=50, 
                                     bg="#1e1e1e", fg="#ffffff", insertbackground="#ffffff", bd=1, relief="solid", highlightthickness=0, font=font_tuple(9))
            comment_entry.pack(side="left", fill="x", expand=True, padx=5)
            comment_entry.bind("<FocusOut>", lambda e: self._sync_and_reload())
            comment_entry.bind("<Return>", lambda e: self._sync_and_reload())
            
        elif category == "影像辨識":
            sub_combo = ttk.Combobox(param_frame, textvariable=sub_var, values=["圖片辨識", "點擊圖片", "等待圖片", "如果存在", "辨識任一", "自動辨識輸入驗證碼", "OCR辨識輸入範圍", "相對OCR辨識輸入"], width=18, state="readonly", font=font_tuple(9))
            sub_combo.pack(side="left", padx=2)
            
            target_container = tk.Frame(param_frame, bg=row_bg)
            target_container.pack(side="left", fill="x", expand=True, padx=5)
            
            def rebuild_target_widgets(*args):
                for w in target_container.winfo_children():
                    w.destroy()
                sub = sub_var.get()
                
                if sub in ["圖片辨識", "點擊圖片", "等待圖片", "如果存在"]:
                    tk.Label(target_container, text="圖片名稱", bg=row_bg, fg="#d4d4d4", font=font_tuple(9)).pack(side="left", padx=2)
                    try:
                        pics = [os.path.splitext(f)[0] for f in os.listdir(self.images_dir) if f.endswith(('.png', '.jpg', '.jpeg', '.bmp'))]
                    except:
                        pics = []
                    pic_combo = ttk.Combobox(target_container, textvariable=target_var, values=pics, width=15, font=font_tuple(9))
                    pic_combo.pack(side="left", padx=2)
                    pic_combo.bind("<<ComboboxSelected>>", lambda e: self._sync_and_reload())
                    
                elif sub == "辨識任一":
                    tk.Label(target_container, text="圖片名稱 (用 | 分隔)", bg=row_bg, fg="#d4d4d4", font=font_tuple(9)).pack(side="left", padx=2)
                    pic_entry = tk.Entry(target_container, textvariable=target_var, width=25, 
                                         bg="#1e1e1e", fg="#ffffff", insertbackground="#ffffff", bd=1, relief="solid", highlightthickness=0, font=font_tuple(9))
                    pic_entry.pack(side="left", padx=2)
                    pic_entry.bind("<FocusOut>", lambda e: self._sync_and_reload())
                    pic_entry.bind("<Return>", lambda e: self._sync_and_reload())
                    
                elif sub == "OCR辨識輸入範圍":
                    tk.Label(target_container, text="範圍 (x,y,w,h)", bg=row_bg, fg="#d4d4d4", font=font_tuple(9)).pack(side="left", padx=2)
                    range_entry = tk.Entry(target_container, textvariable=target_var, width=15, 
                                           bg="#1e1e1e", fg="#ffffff", insertbackground="#ffffff", bd=1, relief="solid", highlightthickness=0, font=font_tuple(9))
                    range_entry.pack(side="left", padx=2)
                    range_entry.bind("<FocusOut>", lambda e: self._sync_and_reload())
                    range_entry.bind("<Return>", lambda e: self._sync_and_reload())
                    
                    def select_range():
                        self.withdraw()
                        selector = RegionSelector(self, lambda r: [target_var.set(f"{r[0]},{r[1]},{r[2]-r[0]},{r[3]-r[1]}"), self._sync_and_reload()])
                        self.wait_window(selector)
                        self.deiconify()
                    btn = tk.Button(target_container, text="🎯", bd=1, relief="solid", command=select_range, 
                                    bg="#1e1e1e", fg="#ffffff", activebackground="#2d2d30", activeforeground="#ffffff", font=font_tuple(8), cursor="hand2")
                    btn.pack(side="left", padx=2)
                    
                elif sub == "相對OCR辨識輸入":
                    tk.Label(target_container, text="目標文字與偏移", bg=row_bg, fg="#d4d4d4", font=font_tuple(9)).pack(side="left", padx=2)
                    rel_entry = tk.Entry(target_container, textvariable=target_var, width=25, 
                                         bg="#1e1e1e", fg="#ffffff", insertbackground="#ffffff", bd=1, relief="solid", highlightthickness=0, font=font_tuple(9))
                    rel_entry.pack(side="left", padx=2)
                    rel_entry.bind("<FocusOut>", lambda e: self._sync_and_reload())
                    rel_entry.bind("<Return>", lambda e: self._sync_and_reload())
                    
                elif sub == "自動辨識輸入驗證碼":
                    tk.Label(target_container, text="( 無參數 )", bg=row_bg, fg="#888888", font=font_tuple(9)).pack(side="left", padx=5)
            
            sub_combo.bind("<<ComboboxSelected>>", lambda e: [rebuild_target_widgets(), self._sync_and_reload()])
            rebuild_target_widgets()
            
        elif category == "滑鼠鍵盤":
            sub_combo = ttk.Combobox(param_frame, textvariable=sub_var, values=["左鍵點擊", "右鍵點擊", "滑鼠移動", "鍵盤按鍵", "按鍵按下", "按鍵放開", "按鍵鍵入", "雙擊", "連點"], width=12, state="readonly", font=font_tuple(9))
            sub_combo.pack(side="left", padx=2)
            
            target_container = tk.Frame(param_frame, bg=row_bg)
            target_container.pack(side="left", fill="x", expand=True, padx=5)
            
            def rebuild_mouse_key_widgets(*args):
                for w in target_container.winfo_children():
                    w.destroy()
                sub = sub_var.get()
                
                if sub in ["左鍵點擊", "右鍵點擊", "滑鼠移動", "雙擊", "連點"]:
                    tk.Label(target_container, text="座標(X,Y) 或 圖片名", bg=row_bg, fg="#d4d4d4", font=font_tuple(9)).pack(side="left", padx=2)
                    try:
                        pics = [os.path.splitext(f)[0] for f in os.listdir(self.images_dir) if f.endswith(('.png', '.jpg', '.jpeg', '.bmp'))]
                    except:
                        pics = []
                    target_combo = ttk.Combobox(target_container, textvariable=target_var, values=pics, width=15, font=font_tuple(9))
                    target_combo.pack(side="left", padx=2)
                    target_combo.bind("<<ComboboxSelected>>", lambda e: self._sync_and_reload())
                    
                    def select_coords():
                        self.withdraw()
                        btn_type = "left" if "左" in sub or "雙" in sub or "連" in sub or "移動" in sub else "right"
                        selector = CoordinateSelector(self, btn_type, lambda x, y: [target_var.set(f"{x},{y}"), self._sync_and_reload()])
                        self.wait_window(selector)
                        self.deiconify()
                    btn = tk.Button(target_container, text="🎯", bd=1, relief="solid", command=select_coords, 
                                    bg="#1e1e1e", fg="#ffffff", activebackground="#2d2d30", activeforeground="#ffffff", font=font_tuple(8), cursor="hand2")
                    btn.pack(side="left", padx=2)
                    
                else:
                    tk.Label(target_container, text="按鍵名稱 / 內容", bg=row_bg, fg="#d4d4d4", font=font_tuple(9)).pack(side="left", padx=2)
                    key_entry = tk.Entry(target_container, textvariable=target_var, width=15, 
                                         bg="#1e1e1e", fg="#ffffff", insertbackground="#ffffff", bd=1, relief="solid", highlightthickness=0, font=font_tuple(9))
                    key_entry.pack(side="left", padx=2)
                    key_entry.bind("<FocusOut>", lambda e: self._sync_and_reload())
                    key_entry.bind("<Return>", lambda e: self._sync_and_reload())
            
            sub_combo.bind("<<ComboboxSelected>>", lambda e: [rebuild_mouse_key_widgets(), self._sync_and_reload()])
            rebuild_mouse_key_widgets()
            
        elif category == "流程控制":
            sub_combo = ttk.Combobox(param_frame, textvariable=sub_var, values=["延遲等待", "重複N次", "迴圈結束", "新增迴圈標籤", "跳轉迴圈標籤", "條件失敗跳轉"], width=15, state="readonly", font=font_tuple(9))
            sub_combo.pack(side="left", padx=2)
            
            target_container = tk.Frame(param_frame, bg=row_bg)
            target_container.pack(side="left", fill="x", expand=True, padx=5)
            
            def rebuild_flow_widgets(*args):
                for w in target_container.winfo_children():
                    w.destroy()
                sub = sub_var.get()
                
                if sub == "延遲等待":
                    tk.Label(target_container, text="時間 (ms)", bg=row_bg, fg="#d4d4d4", font=font_tuple(9)).pack(side="left", padx=2)
                    time_entry = tk.Entry(target_container, textvariable=target_var, width=8, justify="center", 
                                          bg="#1e1e1e", fg="#ffffff", insertbackground="#ffffff", bd=1, relief="solid", highlightthickness=0, font=font_tuple(9))
                    time_entry.pack(side="left", padx=2)
                    time_entry.bind("<FocusOut>", lambda e: self._sync_and_reload())
                    time_entry.bind("<Return>", lambda e: self._sync_and_reload())
                    
                elif sub == "重複N次":
                    tk.Label(target_container, text="次數", bg=row_bg, fg="#d4d4d4", font=font_tuple(9)).pack(side="left", padx=2)
                    num_entry = tk.Entry(target_container, textvariable=target_var, width=5, justify="center", 
                                         bg="#1e1e1e", fg="#ffffff", insertbackground="#ffffff", bd=1, relief="solid", highlightthickness=0, font=font_tuple(9))
                    num_entry.pack(side="left", padx=2)
                    num_entry.bind("<FocusOut>", lambda e: self._sync_and_reload())
                    num_entry.bind("<Return>", lambda e: self._sync_and_reload())
                    
                elif sub in ["新增迴圈標籤", "跳轉迴圈標籤", "條件失敗跳轉"]:
                    tk.Label(target_container, text="標籤名稱", bg=row_bg, fg="#d4d4d4", font=font_tuple(9)).pack(side="left", padx=2)
                    label_entry = tk.Entry(target_container, textvariable=target_var, width=15, 
                                           bg="#1e1e1e", fg="#ffffff", insertbackground="#ffffff", bd=1, relief="solid", highlightthickness=0, font=font_tuple(9))
                    label_entry.pack(side="left", padx=2)
                    label_entry.bind("<FocusOut>", lambda e: self._sync_and_reload())
                    label_entry.bind("<Return>", lambda e: self._sync_and_reload())
                    
                elif sub == "迴圈結束":
                    tk.Label(target_container, text="( 無參數 )", bg=row_bg, fg="#888888", font=font_tuple(9)).pack(side="left", padx=5)
            
            sub_combo.bind("<<ComboboxSelected>>", lambda e: [rebuild_flow_widgets(), self._sync_and_reload()])
            rebuild_flow_widgets()
            
        elif category == "變數系統":
            sub_combo = ttk.Combobox(param_frame, textvariable=sub_var, values=["設定變數", "變數加1", "變數減1", "if變數"], width=12, state="readonly", font=font_tuple(9))
            sub_combo.pack(side="left", padx=2)
            
            target_container = tk.Frame(param_frame, bg=row_bg)
            target_container.pack(side="left", fill="x", expand=True, padx=5)
            
            def rebuild_var_widgets(*args):
                for w in target_container.winfo_children():
                    w.destroy()
                sub = sub_var.get()
                
                tk.Label(target_container, text="運算式 / 條件", bg=row_bg, fg="#d4d4d4", font=font_tuple(9)).pack(side="left", padx=2)
                var_entry = tk.Entry(target_container, textvariable=target_var, width=25, 
                                     bg="#1e1e1e", fg="#ffffff", insertbackground="#ffffff", bd=1, relief="solid", highlightthickness=0, font=font_tuple(9))
                var_entry.pack(side="left", padx=2)
                var_entry.bind("<FocusOut>", lambda e: self._sync_and_reload())
                var_entry.bind("<Return>", lambda e: self._sync_and_reload())
            
            sub_combo.bind("<<ComboboxSelected>>", lambda e: [rebuild_var_widgets(), self._sync_and_reload()])
            rebuild_var_widgets()

    def _repack_all_rows(self):
        for r in self.grid_rows:
            r['frame'].pack_forget()
        for r in self.grid_rows:
            r['frame'].pack(fill="x", padx=1, pady=1, anchor="w")
            
    def _delete_grid_row(self, row_data):
        row_data['frame'].destroy()
        if row_data in self.grid_rows:
            self.grid_rows.remove(row_data)
        self._repack_all_rows()
        self._sync_and_reload()
        
    def _insert_grid_row_after(self, row_data):
        idx = self.grid_rows.index(row_data)
        empty_data = {"category": "空白", "sub_action": "", "target": "", "delay": 0, "timestamp": "0s000"}
        self._add_grid_row(empty_data, index=idx+1)
        self._sync_and_reload()

    def _load_text_to_grid(self):
        self._cancel_grid_load()
        for r in self.grid_rows:
            r['frame'].destroy()
        self.grid_rows.clear()

        row_specs = []
        source_content = self.text_editor.get("1.0", "end-1c")
        source_lines = source_content.split("\n")
        self._grid_source_trailing_newline = source_content.endswith("\n")
        pending_blank_lines = []
        self._refresh_trajectory_display(fold_all=self.simplify_display_var.get())
        hidden_lines = set()
        preserved_after = {}
        if self.simplify_display_var.get():
            for start_line, end_line in self._trajectory_ranges.items():
                if self.trajectory_fold_state.get(start_line):
                    preserved_after[start_line] = source_lines[start_line:end_line - 1]
                    hidden_lines.update(range(start_line + 1, end_line))

        try:
            from parser.command_lang import translate_script_line_to_canonical
        except ImportError:
            translate_script_line_to_canonical = lambda value: value

        for line_number, line in enumerate(source_lines, start=1):
            if self._grid_source_trailing_newline and line_number == len(source_lines):
                continue
            if line_number in hidden_lines:
                continue
            if not line.strip():
                pending_blank_lines.append(line)
                continue
            parsed_line = translate_script_line_to_canonical(line.strip())
            data = self._parse_line_to_data(parsed_line)
            data["_source_line"] = line
            data["_source_snapshot"] = (
                data["category"], data["sub_action"], data["target"], str(data["delay"])
            )
            if line_number in preserved_after:
                data["_preserved_trajectory_lines_after"] = preserved_after[line_number]
            data["_preserved_lines_before"] = pending_blank_lines
            pending_blank_lines = []

            row_specs.append(data)

        if not row_specs:
            row_specs.append({
                "category": "空白", "sub_action": "", "target": "", "delay": 0,
                "timestamp": "0s000", "_preserved_lines_before": pending_blank_lines,
            })
        elif pending_blank_lines:
            row_specs[-1].setdefault("_preserved_lines_after", []).extend(pending_blank_lines)

        self._grid_load_generation += 1
        self._grid_load_specs = row_specs
        self._grid_load_index = 0
        self._grid_loading = True
        self.simplify_check.configure(state="disabled")
        self.eng_mode_check.configure(state="disabled")
        self.grid_loading_overlay.place(relx=0, rely=0, relwidth=1, relheight=1)
        self.grid_loading_overlay.lift()
        self._render_grid_load_chunk(self._grid_load_generation)

    def _render_grid_load_chunk(self, generation):
        if generation != self._grid_load_generation or not self._grid_loading or not self.winfo_exists():
            return

        chunk_end = min(self._grid_load_index + 40, len(self._grid_load_specs))
        while self._grid_load_index < chunk_end:
            self._add_grid_row(self._grid_load_specs[self._grid_load_index])
            self._grid_load_index += 1

        if self._grid_load_index < len(self._grid_load_specs):
            self._grid_load_after_id = self.after(1, lambda: self._render_grid_load_chunk(generation))
            return

        self._add_grid_row({"category": "空白", "sub_action": "", "target": "", "delay": 0, "timestamp": "0s000"}, is_add_row=True)
        self._grid_loading = False
        self._grid_load_after_id = None
        self.simplify_check.configure(state="normal")
        self.eng_mode_check.configure(state="normal")
        self.grid_loading_overlay.place_forget()

    def _cancel_grid_load(self):
        if self._grid_load_after_id is not None:
            try:
                self.after_cancel(self._grid_load_after_id)
            except tk.TclError:
                pass
        self._grid_load_after_id = None
        self._grid_load_generation += 1
        self._grid_loading = False
        self._grid_load_specs = []
        self._grid_load_index = 0
        if hasattr(self, "simplify_check") and self.simplify_check.winfo_exists():
            self.simplify_check.configure(state="normal")
        if hasattr(self, "eng_mode_check") and self.eng_mode_check.winfo_exists():
            self.eng_mode_check.configure(state="normal")
        if hasattr(self, "grid_loading_overlay") and self.grid_loading_overlay.winfo_exists():
            self.grid_loading_overlay.place_forget()

    def _save_grid_to_text(self):
        lines = []
        
        for r in self.grid_rows:
            if r.get("is_add_row"):
                continue
            lines.extend(line + "\n" for line in r.get("preserved_lines_before", []))
            cat = r["category_var"].get()
            sub = r["sub_var"].get() if "sub_var" in r else ""
            target = r["target_var"].get() if "target_var" in r else ""
            delay = r["delay_var"].get()
            
            delay_ms = int(delay) if delay.isdigit() else 0

            current_snapshot = (cat, sub, target, str(delay))
            if r.get("source_line") is not None and current_snapshot == r.get("source_snapshot"):
                lines.append(r["source_line"] + "\n")
                lines.extend(source_line + "\n" for source_line in r.get("preserved_trajectory_lines_after", []))
                lines.extend(line + "\n" for line in r.get("preserved_lines_after", []))
                continue
            
            time_var = r.get("time_var")
            if time_var:
                t_val = time_var.get().strip() or "0s000"
            else:
                timestamp_match = re.search(r",\s*T=([^,\s]+)", r.get("source_line", ""))
                t_val = timestamp_match.group(1) if timestamp_match else "0s000"
            
            if cat == "空白":
                lines.extend(line + "\n" for line in r.get("preserved_lines_after", []))
                continue
            elif cat == "註解":
                lines.append(f"#{target}\n")
                lines.extend(line + "\n" for line in r.get("preserved_lines_after", []))
                continue
                
            action_line = ""
            if cat == "影像辨識":
                if sub == "圖片辨識":
                    action_line = f">辨識>{target}"
                elif sub in ["等待圖片", "點擊圖片", "如果存在"]:
                    action_line = f">{sub}>{target}"
                elif sub == "辨識任一":
                    action_line = f">辨識任一>{target}"
                elif sub == "自動辨識輸入驗證碼":
                    action_line = f">自動辨識輸入驗證碼"
                elif sub == "OCR辨識輸入範圍":
                    action_line = f">OCR辨識輸入範圍({target})"
                elif sub == "相對OCR辨識輸入":
                    action_line = f">相對OCR辨識輸入>{target}"
            elif cat == "滑鼠鍵盤":
                if sub in ["左鍵點擊", "右鍵點擊", "滑鼠移動", "雙擊", "連點"]:
                    if "," in target and all(p.strip().isdigit() for p in target.split(",")):
                        action_line = f">{sub}({target})"
                    else:
                        action_line = f">{sub}>{target}"
                elif sub in ["按鍵按下", "按鍵放開", "按鍵鍵入", "鍵入"]:
                    kw = "按下" if sub == "按鍵按下" else "放開" if sub == "按鍵放開" else "鍵入"
                    action_line = f">{kw}{target}"
                elif sub == "鍵盤按鍵":
                    action_line = f">{target}"
            elif cat == "流程控制":
                if sub == "延遲等待":
                    action_line = f">等待 {target}ms"
                    if target.isdigit():
                        delay_ms = int(target)
                elif sub == "重複N次":
                    action_line = f">重複>{target}"
                elif sub == "迴圈結束":
                    action_line = f">重複結束"
                elif sub in ["新增迴圈標籤", "跳轉迴圈標籤", "條件失敗跳轉"]:
                    action_line = f">{sub}>{target}"
            elif cat == "變數系統":
                action_line = f">{sub}>{target}"
                
            if action_line:
                if delay_ms > 0 and cat in {"滑鼠鍵盤", "影像辨識"}:
                    action_line += f", 延遲{delay_ms}ms"
                if "T=" not in action_line:
                    action_line += f", T={t_val}"
                lines.append(action_line + "\n")
            lines.extend(line + "\n" for line in r.get("preserved_lines_after", []))
            
        content = "".join(lines)
        if not getattr(self, "_grid_source_trailing_newline", True) and content.endswith("\n"):
            content = content[:-1]
        self._replace_editor_text(content)



class ScreenCaptureSelector(tk.Toplevel):
    """螢幕截圖選取工具"""
    
    def __init__(self, parent, callback):
        super().__init__(parent)
        set_window_icon(self)
        
        self.callback = callback
        self.start_x = None
        self.start_y = None
        self.canvas_start_x = None
        self.canvas_start_y = None
        self.rect_id = None
        self.result = None
        self.ready = False  # 是否準備好截圖
        
        # 全螢幕置頂
        self.attributes('-fullscreen', True)
        self.attributes('-topmost', True)
        self.attributes('-alpha', 0.3)
        
        # 畫布
        self.canvas = tk.Canvas(self, cursor="cross", bg="gray")
        self.canvas.pack(fill="both", expand=True)
        
        # 說明文字
        self.text_id = self.canvas.create_text(
            self.winfo_screenwidth() // 2,
            50,
            text="正在準備截圖...",
            font=font_tuple(18, "bold"),
            fill="yellow"
        )
        
        # 綁定事件
        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Escape>", lambda e: self._cancel())
        
        self.focus_force()
        
        # 延遲100ms後才允許截圖(視窗已在螢幕外，不需要太長延遲)
        self.after(100, self._enable_capture)
    
    def _enable_capture(self):
        """啟用截圖功能"""
        self.ready = True
        self.canvas.itemconfig(self.text_id, text="拖曳滑鼠選取要辨識的區域 (ESC取消)")
    
    def _on_press(self, event):
        """滑鼠按下"""
        if not self.ready:  # 尚未準備好，忽略點擊
            return
        # 使用螢幕絕對座標
        self.start_x = event.x_root
        self.start_y = event.y_root
        
        # 轉換為canvas相對座標用於繪製
        canvas_x = event.x
        canvas_y = event.y
        
        if self.rect_id:
            self.canvas.delete(self.rect_id)
        
        self.rect_id = self.canvas.create_rectangle(
            canvas_x, canvas_y, canvas_x, canvas_y,
            outline="red", width=3
        )
        self.canvas_start_x = canvas_x
        self.canvas_start_y = canvas_y
    
    def _on_drag(self, event):
        """滑鼠拖曳"""
        if self.rect_id:
            self.canvas.coords(
                self.rect_id,
                self.canvas_start_x, self.canvas_start_y,
                event.x, event.y
            )
    
    def _on_release(self, event):
        """滑鼠放開"""
        # 使用螢幕絕對座標
        end_x = event.x_root
        end_y = event.y_root
        
        # 計算實際螢幕座標
        x1 = min(self.start_x, end_x)
        y1 = min(self.start_y, end_y)
        x2 = max(self.start_x, end_x)
        y2 = max(self.start_y, end_y)
        
        if x2 - x1 > 10 and y2 - y1 > 10:  # 最小10x10像素
            self.result = (x1, y1, x2, y2)
        
        self._finish()
    
    def _cancel(self):
        """取消截圖"""
        self.result = None
        self._finish()
    
    def _finish(self):
        """完成截圖"""
        self.destroy()
        if self.callback:
            self.callback(self.result)


class CoordinateSelector(tk.Toplevel):
    """座標捕捉工具（用於左鍵/右鍵點擊/拖曳）"""
    
    def __init__(self, parent, button_type, callback):
        super().__init__(parent)
        set_window_icon(self)
        
        self.callback = callback
        self.button_type = button_type  # "left", "right" or "drag"
        self.result = None
        self.ready = False
        
        self.coords = []          # [(x_root, y_root), ...]
        self.canvas_points = []   # [(x, y), ...]
        self.click_times = []     # [time.time(), ...]
        self.drag_line_id = None
        
        # 全螢幕置頂
        self.attributes('-fullscreen', True)
        self.attributes('-topmost', True)
        self.attributes('-alpha', 0.45)
        
        # 1. 畫布 (全螢幕，佔滿整個視窗)
        self.canvas = tk.Canvas(self, cursor="crosshair", bg="gray")
        self.canvas.pack(fill="both", expand=True)
        
        if button_type == "drag":
            prompt_text = "請點擊左鍵設定起點，點擊右鍵設定中繼點/終點，最後點擊「儲存路徑」按鈕或按 Enter 儲存"
        else:
            button_name = "左鍵" if button_type == "left" else "右鍵"
            prompt_text = f"請在畫面上點擊{button_name}以捕捉座標點，或點擊右側按鈕取消"
            
        # 2. 說明文字 (使用 24 大小、置中黃色)
        self.text_id = self.canvas.create_text(
            self.winfo_screenwidth() // 2,
            60,
            text=prompt_text,
            font=font_tuple(24, "bold"),
            fill="yellow",
            justify="center",
            width=self.winfo_screenwidth() - 600
        )
        
        # 3. 建立並嵌入實體按鈕
        # 取消按鈕
        self.cancel_btn = tk.Button(
            self.canvas, 
            text="取消 (ESC)", 
            command=self._cancel, 
            bg="#D32F2F", 
            fg="white", 
            activebackground="#B71C1C",
            activeforeground="white",
            font=font_tuple(11, "bold"),
            relief="flat",
            padx=15,
            pady=5
        )
        self.canvas.create_window(
            self.winfo_screenwidth() - 100, 
            60, 
            window=self.cancel_btn,
            anchor="center"
        )
        
        if button_type == "drag":
            # 儲存按鈕
            self.save_btn = tk.Button(
                self.canvas, 
                text="儲存路徑 (Enter)", 
                command=self._save_path, 
                bg="#388E3C", 
                fg="white", 
                activebackground="#1B5E20",
                activeforeground="white",
                font=font_tuple(11, "bold"),
                relief="flat",
                padx=15,
                pady=5
            )
            self.canvas.create_window(
                self.winfo_screenwidth() - 250, 
                60, 
                window=self.save_btn,
                anchor="center"
            )
            
        # 綁定事件
        if button_type == "left":
            self.canvas.bind("<ButtonPress-1>", self._on_click)
        elif button_type == "right":
            self.canvas.bind("<ButtonPress-3>", self._on_click)
        elif button_type == "drag":
            self.canvas.bind("<ButtonPress-1>", self._on_drag_left_click)
            self.canvas.bind("<ButtonPress-3>", self._on_drag_right_click)
            
        self.bind("<Escape>", lambda e: self._cancel())
        self.bind("<Return>", lambda e: self._save_path())
        self.bind("<KP_Enter>", lambda e: self._save_path())
        
        self.focus_force()
        self.after(100, self._enable_capture)
    
    def _enable_capture(self):
        """啟用座標捕捉功能"""
        self.ready = True

    def _on_click(self, event):
        """左鍵/右鍵單點捕捉"""
        if not self.ready:
            return
        
        # 使用螢幕絕對座標
        x = event.x_root
        y = event.y_root
        
        # 繪製綠色圈圈標記
        r = 10
        self.canvas.create_oval(
            event.x - r, event.y - r, event.x + r, event.y + r, 
            fill="green", outline="white", width=2
        )
        
        self.result = (x, y)
        self.after(300, self._finish)

    def _on_drag_left_click(self, event):
        if not self.ready:
            return
        
        if len(self.coords) == 0:
            # 記錄起點
            self.coords.append((event.x_root, event.y_root))
            self.canvas_points.append((event.x, event.y))
            self.click_times.append(time.time())
            
            # 繪製起點紅色圈圈標記
            r = 10
            self.canvas.create_oval(
                event.x - r, event.y - r, event.x + r, event.y + r, 
                fill="red", outline="white", width=2, tags="anchor_marker"
            )
            
            # 綁定滑鼠移動
            self.canvas.bind("<Motion>", self._on_drag_mouse_move)
            self.canvas.itemconfig(
                self.text_id,
                text="起點已設定！請將滑鼠移到下一點並點擊右鍵以新增中繼點/終點"
            )
        else:
            # 再次點擊左鍵來取消最後生成的紅線顯示
            if self.drag_line_id:
                self.canvas.delete(self.drag_line_id)
                self.drag_line_id = None
            self.canvas.unbind("<Motion>")
            self.canvas.itemconfig(
                self.text_id,
                text="跟隨紅線已取消。點擊「儲存路徑」按鈕完成，或點擊右鍵繼續新增中繼點"
            )

    def _on_drag_mouse_move(self, event):
        if len(self.coords) == 0:
            return
        
        # 畫一條跟隨滑鼠的紅線
        last_x, last_y = self.canvas_points[-1]
        
        if self.drag_line_id:
            self.canvas.delete(self.drag_line_id)
        
        # 使用實心紅線，寬度 4
        self.drag_line_id = self.canvas.create_line(
            last_x, last_y, event.x, event.y, 
            fill="red", width=4
        )

    def _on_drag_right_click(self, event):
        if not self.ready or len(self.coords) == 0:
            return
            
        # 如果滑鼠移動事件被取消了（例如之前點了左鍵），點右鍵時要重新綁定
        self.canvas.bind("<Motion>", self._on_drag_mouse_move)
        
        # 記錄中繼點/終點
        self.coords.append((event.x_root, event.y_root))
        self.canvas_points.append((event.x, event.y))
        self.click_times.append(time.time())
        
        # 繪製紅色圈圈標記
        r = 10
        self.canvas.create_oval(
            event.x - r, event.y - r, event.x + r, event.y + r, 
            fill="red", outline="white", width=2, tags="anchor_marker"
        )
        
        # 繪製與前一個點的實心紅線，寬度 4
        prev_x, prev_y = self.canvas_points[-2]
        self.canvas.create_line(
            prev_x, prev_y, event.x, event.y, 
            fill="red", width=4, tags="path_line"
        )
        
        # 刪除並重置臨時跟隨紅線
        if self.drag_line_id:
            self.canvas.delete(self.drag_line_id)
            self.drag_line_id = None
            
        # 觸發一次 mouse move 來產生下一段跟隨紅線
        self._on_drag_mouse_move(event)
        
        self.canvas.itemconfig(
            self.text_id,
            text=f"已設定 {len(self.coords)-1} 個段落。點擊「儲存路徑」完成，或點擊右鍵繼續新增中繼點 (ESC取消)"
        )

    def _save_path(self):
        if len(self.coords) < 2:
            return
            
        # 計算每段時間差
        durations = []
        for idx in range(1, len(self.click_times)):
            durations.append(self.click_times[idx] - self.click_times[idx - 1])
            
        self.result = {
            "points": self.coords,
            "durations": durations
        }
        
        self.canvas.itemconfig(
            self.text_id,
            text=f"路徑儲存成功！共 {len(self.coords)} 個點，正在返回編輯器..."
        )
        
        self.after(500, self._finish)

    def _cancel(self):
        """取消捕捉"""
        self.result = None
        self._finish()
    
    def _finish(self):
        """完成捕捉"""
        self.destroy()
        if self.callback:
            self.callback(self.result)


class RegionSelector(tk.Toplevel):
    """區域選擇工具（用於範圍辨識）"""
    
    def __init__(self, parent, callback):
        super().__init__(parent)
        set_window_icon(self)
        
        self.callback = callback
        self.start_x = None
        self.start_y = None
        self.canvas_start_x = None
        self.canvas_start_y = None
        self.rect_id = None
        self.result = None
        self.ready = False
        
        # 全螢幕置頂
        self.attributes('-fullscreen', True)
        self.attributes('-topmost', True)
        self.attributes('-alpha', 0.3)
        
        # 畫布
        self.canvas = tk.Canvas(self, cursor="cross", bg="gray")
        self.canvas.pack(fill="both", expand=True)
        
        # 說明文字
        self.text_id = self.canvas.create_text(
            self.winfo_screenwidth() // 2,
            50,
            text="正在準備選擇範圍...",
            font=font_tuple(18, "bold"),
            fill="yellow"
        )
        
        # 綁定事件
        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Escape>", lambda e: self._cancel())
        
        self.focus_force()
        
        # 延遲100ms後才允許選擇
        self.after(100, self._enable_selection)
    
    def _enable_selection(self):
        """啟用選擇功能"""
        self.ready = True
        self.canvas.itemconfig(self.text_id, text="拖曳滑鼠選取辨識範圍 (ESC取消)")
    
    def _on_press(self, event):
        """滑鼠按下"""
        if not self.ready:
            return
        
        self.start_x = event.x_root
        self.start_y = event.y_root
        
        canvas_x = event.x
        canvas_y = event.y
        
        if self.rect_id:
            self.canvas.delete(self.rect_id)
        
        self.rect_id = self.canvas.create_rectangle(
            canvas_x, canvas_y, canvas_x, canvas_y,
            outline="blue", width=3
        )
        self.canvas_start_x = canvas_x
        self.canvas_start_y = canvas_y
    
    def _on_drag(self, event):
        """滑鼠拖曳"""
        if self.rect_id:
            self.canvas.coords(
                self.rect_id,
                self.canvas_start_x, self.canvas_start_y,
                event.x, event.y
            )
    
    def _on_release(self, event):
        """滑鼠放開"""
        if not self.ready or not self.rect_id:
            return
        
        end_x = event.x_root
        end_y = event.y_root
        
        # 確保 x1 < x2, y1 < y2
        x1, x2 = min(self.start_x, end_x), max(self.start_x, end_x)
        y1, y2 = min(self.start_y, end_y), max(self.start_y, end_y)
        
        # 檢查範圍是否足夠大
        if (x2 - x1) < 10 or (y2 - y1) < 10:
            self.canvas.itemconfig(self.text_id, text="範圍太小，請重新選擇")
            self.canvas.delete(self.rect_id)
            self.rect_id = None
            return
        
        # 返回範圍座標 (x1, y1, x2, y2)
        self.result = (x1, y1, x2, y2)
        self._finish()
    
    def _cancel(self):
        """取消選擇"""
        self.result = None
        self._finish()
    
    def _finish(self):
        """完成選擇"""
        self.destroy()
        if self.callback:
            self.callback(self.result)


# ==================== 舊版彈出式模組管理器（已廢棄） ====================
# 現已改用內嵌式模組管理（在編輯器右側面板）
# 此類別保留供參考，但不再使用

# ==================== 舊版彈出式模組管理器（已移除） ====================
# 現已改用內嵌式模組管理（在編輯器右側面板）


# 測試用
if __name__ == "__main__":
    root = tk.Tk()
    root.withdraw()
    
    # 測試用腳本路徑
    test_script = r"c:\Users\Lucien\Documents\GitHub\scripts\2025_1117_1540_20.json"
    
    editor = TextCommandEditor(root, test_script)
    root.mainloop()



class ImageGalleryViewer(tk.Toplevel):
    def __init__(self, parent, editor):
        super().__init__(parent)
        apply_mimic_window_style(self, parent)
        self.editor = editor
        self.title("圖庫")
        
        # 視窗先套用最後使用的大小，避免載入期間先顯示預設小視窗再跳動。
        screen_width = self.winfo_screenwidth()
        screen_height = self.winfo_screenheight()
        parent_width = parent.winfo_width()
        w = min(max(800, int(parent_width * 0.8) if parent_width > 1000 else 800), int(screen_width * 0.92))
        h = min(720, int(screen_height * 0.88))
        x = parent.winfo_x() + (parent.winfo_width() - w) // 2
        y = parent.winfo_y() + (parent.winfo_height() - h) // 2
        restored = (
            hasattr(self.editor.parent, "restore_window_position")
            and self.editor.parent.restore_window_position("gallery_geometry", self)
        )
        if not restored:
            self.geometry(f"{w}x{h}+{x}+{y}")

        self.minsize(min(800, screen_width), min(600, h))
        self.configure(bg="#1e1e1e")
        self.transient(parent)
        set_window_icon(self)
        self.protocol("WM_DELETE_WINDOW", self._on_gallery_closing)
        
        self.images_root = getattr(self.editor, "images_dir", None)
        if not self.images_root:
            parent_script_dir = getattr(getattr(self.editor, "parent", None), "script_dir", None)
            base_script_dir = parent_script_dir or os.path.join(os.getcwd(), "scripts")
            self.images_root = os.path.join(base_script_dir, "images")
            
        if not os.path.exists(self.images_root):
            os.makedirs(self.images_root, exist_ok=True)
            
        self.db = GalleryDBManager(os.path.join(self.images_root, ".gallery.db"))
            
        self.current_folder = ""
        self.selected_image_path = None
        self.thumbnails = [] 
        
        import concurrent.futures
        self.executor = concurrent.futures.ThreadPoolExecutor(max_workers=2)
        self.load_id = 0
        self._thumbnail_updates = queue.Queue()
        self._thumbnail_poll_id = None
        self._thumbnail_pending_paths = set()
        self._gallery_files = []
        self._gallery_cards = {}
        self._gallery_cards_by_path = {}
        self._gallery_columns = 1
        self._gallery_cell_width = 150
        self._gallery_canvas_width = 0
        self._gallery_row_height = 174
        self._gallery_render_after_id = None
        self._empty_gallery_label = None
        
        # 主框架
        main_frame = tk.Frame(self, bg="#1e1e1e")
        main_frame.pack(fill="both", expand=True, padx=1, pady=(0, 1))
        
        # 建立 Grid 版面的 20% / 80% 左右分割
        main_frame.columnconfigure(0, weight=2)
        main_frame.columnconfigure(1, weight=8)
        main_frame.rowconfigure(0, weight=1)
        
        # 左側面板
        left_panel = tk.Frame(main_frame, bg="#252526")
        left_panel.grid(row=0, column=0, sticky="nsew", padx=(0, 1))
        
        # 搜尋圖片
        tk.Label(left_panel, text="搜尋圖片:", bg="#252526", fg="#ffffff", font=font_tuple(10)).pack(anchor="w", padx=1, pady=(0, 1))
        self.search_var = tk.StringVar()
        self._pending_image_reload = None
        self.search_var.trace_add("write", self._schedule_image_reload)
        search_entry = tk.Entry(left_panel, textvariable=self.search_var, bg="#3c3c3c", fg="#ffffff", insertbackground="white")
        search_entry.pack(fill="x", padx=1, pady=(0, 1))
        
        # 分類資料夾
        folder_header = tk.Frame(left_panel, bg="#252526")
        folder_header.pack(fill="x", padx=1, pady=(0, 1))
        tk.Label(folder_header, text="分類資料夾:", bg="#252526", fg="#ffffff", font=font_tuple(10)).pack(side="left")
        
        add_folder_btn = tb.Button(folder_header, text="＋", bootstyle="success", command=self._create_folder, padding=(2,0))
        add_folder_btn.pack(side="right")
        
        self.folder_listbox = tk.Listbox(left_panel, bg="#3c3c3c", fg="#ffffff", selectbackground="#094771", highlightthickness=0, borderwidth=1, height=10)
        self.folder_listbox.pack(fill="both", expand=True, padx=1, pady=(0, 1))
        self.folder_listbox.bind("<<ListboxSelect>>", self._on_folder_select)
        self.folder_listbox.bind("<Button-3>", self._on_folder_right_click)
        
        # 重新命名
        tk.Label(left_panel, text="重新命名 (選取圖片):", bg="#252526", fg="#ffffff", font=font_tuple(10)).pack(anchor="w", padx=1, pady=(0, 1))
        self.selected_img_name_var = tk.StringVar(value="未選擇")
        tk.Label(left_panel, textvariable=self.selected_img_name_var, bg="#252526", fg="#aaaaaa", font=font_tuple(9)).pack(anchor="w", padx=1, pady=(0, 1))
        
        self.rename_var = tk.StringVar()
        rename_entry = tk.Entry(left_panel, textvariable=self.rename_var, bg="#3c3c3c", fg="#ffffff", insertbackground="white")
        rename_entry.pack(fill="x", padx=1, pady=(0, 1))
        
        rename_btn = tb.Button(left_panel, text="確認修改", bootstyle="warning", command=self._rename_image)
        rename_btn.pack(fill="x", padx=1, pady=(0, 1))
        
        self.auto_close_var = tk.BooleanVar(value=True)
        auto_close_cb = tb.Checkbutton(left_panel, text="點擊自動關閉", variable=self.auto_close_var, bootstyle="round-toggle")
        auto_close_cb.pack(anchor="w", padx=1, pady=(0, 1))
        
        def _open_gallery_folder():
            import os
            if os.path.exists(self.images_root):
                os.startfile(self.images_root)
        
        open_folder_btn = tb.Button(left_panel, text="圖庫資料夾", bootstyle="info", command=_open_gallery_folder)
        open_folder_btn.pack(fill="x", side="bottom", padx=1, pady=(1, 0))
        
        # 右側面板
        right_panel = tk.Frame(main_frame, bg="#1e1e1e")
        right_panel.grid(row=0, column=1, sticky="nsew")
        
        # 排序控制區
        sort_frame = tk.Frame(right_panel, bg="#1e1e1e")
        sort_frame.pack(side="top", fill="x", pady=(0, 1))
        
        self.sort_by = "time"
        self.sort_asc = False
        try:
            if hasattr(self.editor, 'parent') and hasattr(self.editor.parent, 'user_config'):
                sort_cfg = self.editor.parent.user_config.get('gallery_sort', {'by': 'time', 'asc': False})
                self.sort_by = sort_cfg.get('by', 'time')
                self.sort_asc = sort_cfg.get('asc', False)
        except: pass
        
        self.btn_sort_time = tb.Button(sort_frame, text="時間順序", bootstyle="primary" if self.sort_by=="time" else "secondary", command=lambda: self._toggle_sort("time"))
        self.btn_sort_time.pack(side="left", padx=(0, 1))
        self.btn_sort_name = tb.Button(sort_frame, text="命名", bootstyle="primary" if self.sort_by=="name" else "secondary", command=lambda: self._toggle_sort("name"))
        self.btn_sort_name.pack(side="left", padx=(0, 1))

        gallery_style = tb.Style()
        gallery_button_styles = {
            "GalleryConfirm.TButton": MIMIC_COLORS["success"],
            "GalleryMove.TButton": MIMIC_COLORS["primary"],
            "GalleryDelete.TButton": MIMIC_COLORS["danger"],
            "GallerySelected.TButton": MIMIC_COLORS["warning"],
        }
        for style_name, color in gallery_button_styles.items():
            gallery_style.configure(
                style_name,
                font=font_tuple(9),
                padding=(10, 5),
                foreground=MIMIC_COLORS["foreground"],
                background=color,
                bordercolor=color,
                borderwidth=1,
                relief="flat",
            )
            gallery_style.map(
                style_name,
                foreground=[("disabled", "#888888"), ("!disabled", MIMIC_COLORS["foreground"])],
                background=[("pressed", color), ("active", color)],
            )

        self.confirm_move_btn = tb.Button(sort_frame, text="確認", style="GalleryConfirm.TButton", state="disabled", command=self._confirm_batch_move)
        self.confirm_move_btn.pack(side="right", padx=0)

        self.batch_move_btn = tb.Button(sort_frame, text="移動", style="GalleryMove.TButton", command=self._toggle_batch_mode)
        self.batch_move_btn.pack(side="right", padx=(0, 1))

        self.batch_delete_btn = tb.Button(sort_frame, text="刪除", style="GalleryDelete.TButton", command=self._toggle_batch_delete_mode)
        self.batch_delete_btn.pack(side="right", padx=(0, 1))
        
        self.status_var = tk.StringVar(value="等待指示 | 左鍵點擊複製指令")
        status_label = tk.Label(right_panel, textvariable=self.status_var, bg="#1e1e1e", fg="#4CAF50", font=font_tuple(9))
        status_label.pack(side="bottom", fill="x", pady=(1, 0))
        
        self.canvas = tk.Canvas(right_panel, bg="#1e1e1e", highlightthickness=0)
        self.canvas.pack(side="left", fill="both", expand=True)
        
        self.grid_frame = tk.Frame(self.canvas, bg="#1e1e1e")
        self.canvas_window = self.canvas.create_window((0, 0), window=self.grid_frame, anchor="nw")
        self.canvas.configure(yscrollcommand=self._on_gallery_yview)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self.canvas.bind("<MouseWheel>", self._on_mousewheel)
        
        self.status_var.set("正在載入圖庫...")
        _apply_mimic_control_style(self)
        self._start_initial_load()

    def _start_initial_load(self):
        self._thumbnail_poll_id = self.after(50, self._drain_thumbnail_updates)
        self._initial_scan_future = self.executor.submit(self._scan_gallery)
        self.after(20, self._finish_initial_load)

    def _drain_thumbnail_updates(self):
        self._thumbnail_poll_id = None
        if not self.winfo_exists():
            return

        while True:
            try:
                load_id, rel_path, image, error = self._thumbnail_updates.get_nowait()
            except queue.Empty:
                break

            if load_id != self.load_id:
                continue
            self._thumbnail_pending_paths.discard(rel_path)
            card = self._gallery_cards_by_path.get(rel_path)
            if card is None:
                continue
            _, img_lbl = card
            try:
                if not img_lbl.winfo_exists():
                    continue
                if error is not None:
                    img_lbl.configure(text="Error", fg="red")
                    continue
                photo = ImageTk.PhotoImage(image)
                img_lbl.configure(image=photo, text="", width=0, height=0)
                img_lbl.image = photo
            except tk.TclError:
                continue
            except Exception as exc:
                self.status_var.set(f"\u7e2e\u5716\u986f\u793a\u5931\u6557\uff1a{exc}")

        if self.winfo_exists():
            self._thumbnail_poll_id = self.after(50, self._drain_thumbnail_updates)

    def _schedule_image_reload(self, *trace_info):
        if not trace_info or trace_info[-1] != "write":
            return
        self._cancel_pending_image_reload()
        self._pending_image_reload = self.after(180, self._run_scheduled_image_reload)

    def _run_scheduled_image_reload(self):
        self._pending_image_reload = None
        if self.winfo_exists():
            self._load_images()

    def _cancel_pending_image_reload(self):
        pending_id = self._pending_image_reload
        self._pending_image_reload = None
        if pending_id:
            try:
                self.after_cancel(pending_id)
            except tk.TclError:
                pass

    def _scan_gallery(self):
        self.db.sync_directory(self.images_root)
        folders = {folder for folder in self.db.get_folders() if folder}
        for root, dirs, _ in os.walk(self.images_root):
            dirs[:] = [directory for directory in dirs if not directory.startswith(".")]
            for directory in dirs:
                path = os.path.join(root, directory)
                folder = os.path.relpath(path, self.images_root).replace("\\", "/")
                if folder:
                    folders.add(folder)
        return sorted(folders, key=str.casefold)

    def _finish_initial_load(self):
        if not self.winfo_exists():
            return
        future = self._initial_scan_future
        if not future.done():
            self.after(20, self._finish_initial_load)
            return
        try:
            folders = future.result()
        except Exception as exc:
            self.status_var.set(f"圖庫載入失敗：{exc}")
            return
        self._load_directories(folders=folders)
        self._load_images()
        
    def _bind_mousewheel_recursive(self, widget):
        widget.bind("<MouseWheel>", self._on_mousewheel)
        for child in widget.winfo_children():
            self._bind_mousewheel_recursive(child)
            
    def _toggle_sort(self, sort_type):
        if self.sort_by == sort_type:
            self.sort_asc = not self.sort_asc
        else:
            self.sort_by = sort_type
            # 預設: 名稱排序預設為順序(A->Z)，時間排序預設為由新到舊(降冪)
            self.sort_asc = True if sort_type == "name" else False
            
        self.btn_sort_time.configure(text="時間順序", bootstyle="primary" if self.sort_by=="time" else "secondary")
        self.btn_sort_name.configure(text="命名", bootstyle="primary" if self.sort_by=="name" else "secondary")
        
        try:
            if hasattr(self.editor, 'parent') and hasattr(self.editor.parent, 'user_config'):
                self.editor.parent.user_config['gallery_sort'] = {'by': self.sort_by, 'asc': self.sort_asc}
                if hasattr(self.editor.parent, 'save_config'):
                    self.editor.parent.save_config()
        except: pass
        self._load_images()
        
    def _on_gallery_closing(self):
        try:
            self._cancel_pending_image_reload()
            self.load_id += 1
            if self._gallery_render_after_id:
                self.after_cancel(self._gallery_render_after_id)
                self._gallery_render_after_id = None
            if self._thumbnail_poll_id:
                try:
                    self.after_cancel(self._thumbnail_poll_id)
                except tk.TclError:
                    pass
                self._thumbnail_poll_id = None
            if hasattr(self, 'executor'):
                self.executor.shutdown(wait=False)
            if hasattr(self.editor.parent, "save_window_position"):
                self.editor.parent.save_window_position("gallery_geometry", self)
        except:
            pass
        self.destroy()

    def _on_mousewheel(self, event):
        if self.winfo_exists():
            self.canvas.yview_scroll(int(-1*(event.delta/120)), "units")
            self._schedule_gallery_render()
            
    def _on_canvas_configure(self, event):
        self._update_gallery_geometry(event.width)
        self._schedule_gallery_render()

    def _on_gallery_yview(self, first, last):
        self._schedule_gallery_render()

    def _schedule_gallery_render(self):
        if self._gallery_render_after_id is None and self.winfo_exists():
            self._gallery_render_after_id = self.after_idle(self._render_visible_gallery_items)

    def _clear_gallery_cards(self):
        for frame, _ in self._gallery_cards.values():
            try:
                frame.destroy()
            except tk.TclError:
                pass
        self._gallery_cards.clear()
        self._gallery_cards_by_path.clear()
        if self._empty_gallery_label is not None:
            try:
                self._empty_gallery_label.destroy()
            except tk.TclError:
                pass
            self._empty_gallery_label = None

    def _update_gallery_geometry(self, canvas_width=None):
        canvas_width = max(1, int(canvas_width or self.canvas.winfo_width()))
        columns = max(1, min(6, canvas_width // 150))
        cell_width = canvas_width / columns

        if (
            columns != self._gallery_columns
            or abs(canvas_width - self._gallery_canvas_width) > 1
        ):
            self._clear_gallery_cards()

        self._gallery_columns = columns
        self._gallery_cell_width = cell_width
        self._gallery_canvas_width = canvas_width
        row_count = (len(self._gallery_files) + columns - 1) // columns
        canvas_height = max(self.canvas.winfo_height(), row_count * self._gallery_row_height, 1)
        self.canvas.itemconfigure(
            self.canvas_window,
            width=canvas_width,
            height=canvas_height,
        )
        self.grid_frame.configure(width=canvas_width, height=canvas_height)
        self.canvas.configure(scrollregion=(0, 0, canvas_width, canvas_height))

    def _render_visible_gallery_items(self):
        self._gallery_render_after_id = None
        if not self.winfo_exists() or not self._gallery_files:
            return

        row_count = (len(self._gallery_files) + self._gallery_columns - 1) // self._gallery_columns
        top = max(0, int(self.canvas.canvasy(0)))
        bottom = top + max(1, self.canvas.winfo_height())
        first_row = max(0, top // self._gallery_row_height - 1)
        end_row = min(
            row_count,
            (bottom + self._gallery_row_height - 1) // self._gallery_row_height + 1,
        )
        first_index = first_row * self._gallery_columns
        end_index = min(len(self._gallery_files), end_row * self._gallery_columns)
        wanted = set(range(first_index, end_index))

        for index in tuple(self._gallery_cards):
            if index not in wanted:
                frame, _ = self._gallery_cards.pop(index)
                rel_path = self._gallery_files[index]["rel_path"]
                self._gallery_cards_by_path.pop(rel_path, None)
                frame.destroy()

        thumbnail_jobs = []
        cache_dir = os.path.join(self.images_root, ".thumbnails")
        for index in sorted(wanted):
            if index in self._gallery_cards:
                continue

            item = self._gallery_files[index]
            rel_path = item["rel_path"]
            img_path = os.path.join(self.images_root, rel_path)
            row, column = divmod(index, self._gallery_columns)
            card_width = max(1, int(self._gallery_cell_width) - 2)
            frame = tk.Frame(
                self.grid_frame,
                bg="#2d2d2d",
                padx=5,
                pady=5,
                bd=1,
                relief="solid",
            )
            frame.img_path = img_path
            frame.place(
                x=int(column * self._gallery_cell_width) + 1,
                y=row * self._gallery_row_height + 1,
                width=card_width,
                height=self._gallery_row_height - 2,
            )
            frame.pack_propagate(False)

            preview_box = tk.Frame(frame, bg="#1e1e1e", width=120, height=120)
            preview_box.pack_propagate(False)
            preview_box.pack()
            img_lbl = tk.Label(
                preview_box,
                text="載入中...",
                bg="#1e1e1e",
                fg="#888888",
                cursor="hand2",
            )
            img_lbl.pack(fill="both", expand=True)

            display_name = os.path.splitext(os.path.basename(rel_path))[0]
            if display_name.lower().startswith("pic"):
                display_name = display_name[3:]

            name_lbl = tk.Label(
                frame,
                text=display_name,
                bg="#2d2d2d",
                fg="#ffffff",
                font=font_tuple(9),
                cursor="hand2",
                wraplength=max(80, card_width - 12),
                height=2,
            )
            name_lbl.pack(fill="x", pady=5)

            def on_click(event, fname=rel_path, fpath=img_path):
                if getattr(self, "is_batch_mode", False):
                    if not hasattr(self, "selected_batch_images"):
                        self.selected_batch_images = set()
                    if fpath in self.selected_batch_images:
                        self.selected_batch_images.remove(fpath)
                    else:
                        self.selected_batch_images.add(fpath)
                    self._update_batch_ui()
                    return

                image_name = normalize_image_reference(fname)
                cmd = f">辨識>{image_name}, T=0s000\n>左鍵點擊>{image_name}, T=0s000"
                self.clipboard_clear()
                self.clipboard_append(cmd)
                self.status_var.set(f"已複製: >辨識>{image_name}... (共2行)")
                self.selected_img_name_var.set(fname)
                self.selected_image_path = fpath
                if self.auto_close_var.get():
                    self._on_gallery_closing()
                else:
                    self.after(3000, lambda: self.status_var.set("等待指示 | 左鍵點擊複製指令"))

            def on_right_click(event, fpath=img_path):
                self.selected_image_path = fpath
                self.selected_img_name_var.set(os.path.basename(fpath))
                self.editor._edit_existing_image_sound(fpath)
                return "break"

            for widget in (img_lbl, name_lbl, frame):
                widget.bind("<Button-1>", on_click)
                widget.bind("<Button-3>", on_right_click)

            if (
                getattr(self, "is_batch_mode", False)
                and img_path in getattr(self, "selected_batch_images", set())
            ):
                frame.configure(bg="#007acc", bd=1)

            self._gallery_cards[index] = (frame, img_lbl)
            self._gallery_cards_by_path[rel_path] = (frame, img_lbl)
            self._bind_mousewheel_recursive(frame)
            if rel_path not in self._thumbnail_pending_paths:
                self._thumbnail_pending_paths.add(rel_path)
                thumbnail_jobs.append((rel_path, img_path))

        if thumbnail_jobs:
            self._submit_thumbnail_jobs(thumbnail_jobs, self.load_id, cache_dir)
        
    def _create_folder(self):
        import tkinter.simpledialog as sd
        folder_name = sd.askstring("新增資料夾", "請輸入新資料夾名稱:", parent=self)
        if not folder_name:
            return

        folder_name = folder_name.strip()
        if (
            not folder_name
            or folder_name in {".", ".."}
            or any(ord(char) < 32 or char in '<>:"/\\|?*' for char in folder_name)
            or folder_name.endswith((".", " "))
        ):
            self.status_var.set("資料夾名稱無效，請避免 Windows 保留字元與結尾空白。")
            return

        root_path = os.path.abspath(self.images_root)
        new_path = os.path.abspath(os.path.join(root_path, folder_name))
        if os.path.commonpath((root_path, new_path)) != root_path or new_path == root_path:
            self.status_var.set("資料夾名稱無效，不能離開圖庫目錄。")
            return

        try:
            os.makedirs(new_path, exist_ok=True)
            if not os.path.isdir(new_path):
                raise OSError("同名路徑不是資料夾。")
            self.current_folder = folder_name
            self._load_directories(selected_folder=folder_name)
            self._load_images()
            self.status_var.set(f"資料夾已建立：{new_path}")
        except (OSError, ValueError) as exc:
            self.status_var.set(f"建立資料夾失敗：{exc}")

    def _on_folder_right_click(self, event):
        index = self.folder_listbox.nearest(event.y)
        bounds = self.folder_listbox.bbox(index) if index >= 0 else None
        if not bounds or not bounds[1] <= event.y < bounds[1] + bounds[3]:
            return "break"
        folder_name = self.folder_listbox.get(index)
        if folder_name == "全部圖片":
            return "break"
        self.folder_listbox.selection_clear(0, "end")
        self.folder_listbox.selection_set(index)
        self._context_folder = folder_name

        menu = tk.Menu(self, tearoff=0)
        menu.add_command(label="重新命名", command=self._rename_folder)
        menu.add_command(label="刪除", command=self._delete_folder)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
        return "break"

    def _rename_folder(self):
        from tkinter import simpledialog

        old_name = getattr(self, "_context_folder", "")
        if not old_name:
            return
        new_name = simpledialog.askstring("重新命名資料夾", "請輸入新的資料夾名稱:", initialvalue=old_name, parent=self)
        if not new_name:
            return
        new_name = new_name.strip()
        if not new_name or new_name in {".", ".."} or "/" in new_name or "\\" in new_name:
            self.status_var.set("資料夾名稱無效。")
            return

        source = os.path.join(self.images_root, old_name)
        destination = os.path.join(self.images_root, new_name)
        if os.path.exists(destination):
            self.status_var.set("同名資料夾已存在。")
            return
        try:
            os.rename(source, destination)
            if self.current_folder == old_name:
                self.current_folder = new_name
            if getattr(self, "target_move_folder", None) == old_name:
                self.target_move_folder = new_name
            self.db.sync_directory(self.images_root)
            self._load_directories()
            self._load_images()
            self.status_var.set(f"資料夾已重新命名為「{new_name}」。")
        except OSError as exc:
            self.status_var.set(f"重新命名資料夾失敗：{exc}")

    def _delete_folder(self):
        import shutil

        folder_name = getattr(self, "_context_folder", "")
        if not folder_name or folder_name == "全部圖片":
            return
        root_path = os.path.abspath(self.images_root)
        folder_path = os.path.abspath(os.path.join(root_path, folder_name))
        if os.path.commonpath((root_path, folder_path)) != root_path or folder_path == root_path:
            return
        try:
            shutil.rmtree(folder_path)
            if self.current_folder == folder_name or self.current_folder.startswith(folder_name + os.sep):
                self.current_folder = ""
            if getattr(self, "target_move_folder", None) == folder_name:
                self.target_move_folder = None
            self.db.sync_directory(self.images_root)
            self._load_directories()
            self._load_images()
            self.status_var.set(f"資料夾「{folder_name}」已刪除。")
        except OSError as exc:
            self.status_var.set(f"刪除資料夾失敗：{exc}")
                
    def _update_batch_ui(self):
        is_batch = getattr(self, "is_batch_mode", False)
        batch_set = getattr(self, "selected_batch_images", set())
        for frame, _ in self._gallery_cards.values():
            fpath = getattr(frame, "img_path", None)
            if not fpath:
                continue
            if is_batch and fpath in batch_set:
                frame.configure(bg="#007acc", bd=1)
            else:
                frame.configure(bg="#2d2d2d", bd=1)

    def _toggle_batch_mode(self):
        self._toggle_batch_action("move")

    def _toggle_batch_delete_mode(self):
        self._toggle_batch_action("delete")

    def _toggle_batch_action(self, action):
        if getattr(self, "batch_action", None) == action:
            action = None
        self.batch_action = action
        self.is_batch_mode = action is not None
        self.selected_batch_images = set()
        self.target_move_folder = None
        self.confirm_move_btn.configure(state="normal" if self.is_batch_mode else "disabled")
        self.batch_move_btn.configure(style="GallerySelected.TButton" if action == "move" else "GalleryMove.TButton")
        self.batch_delete_btn.configure(style="GallerySelected.TButton" if action == "delete" else "GalleryDelete.TButton")
        if action == "move":
            self.status_var.set("移動模式：選取圖片，再選擇左側目標資料夾並按「確認」。")
        elif action == "delete":
            self.status_var.set("刪除模式：選取圖片後按「確認」刪除。")
        else:
            self.status_var.set("已取消批次操作。")
        self._update_batch_ui()

    def _confirm_batch_move(self):
        if not self.selected_batch_images:
            from tkinter import messagebox
            messagebox.showwarning("警告", "尚未選取任何圖片！")
            return
        action = getattr(self, "batch_action", "move")
        if action == "delete":
            deleted_count = 0
            errors = []
            for image_path in list(self.selected_batch_images):
                try:
                    os.remove(image_path)
                    deleted_count += 1
                except OSError as exc:
                    errors.append(str(exc))
            result_message = f"已刪除 {deleted_count} 張圖片。" if not errors else f"已刪除 {deleted_count} 張圖片，另有 {len(errors)} 張失敗。"
            self._toggle_batch_action(None)
            self.status_var.set(result_message)
            self.db.sync_directory(self.images_root)
            self._load_directories()
            self._load_images()
            return

        if action != "move":
            return
        if self.target_move_folder is None:
            from tkinter import messagebox
            messagebox.showwarning("警告", "請先在左側列表中點選目標分類資料夾！")
            return
            
        import shutil
        target_dir = self.images_root if not self.target_move_folder else os.path.join(self.images_root, self.target_move_folder)
        os.makedirs(target_dir, exist_ok=True)
        
        success_cnt = 0
        for src_path in list(self.selected_batch_images):
            if os.path.exists(src_path):
                fname = os.path.basename(src_path)
                dst_path = os.path.join(target_dir, fname)
                try:
                    shutil.move(src_path, dst_path)
                    success_cnt += 1
                except Exception as e:
                    print(f"Failed to move {src_path}: {e}")
                    
        result_message = f"成功移動了 {success_cnt} 張圖片到 [{self.target_move_folder or '全部圖片'}]。"
        
        self._toggle_batch_action(None)
        self.status_var.set(result_message)
        self.folder_listbox.selection_clear(0, 'end')
        
        self.db.sync_directory(self.images_root)
        self._load_directories()
        self._load_images()

    def _on_folder_select(self, event):
        selection = self.folder_listbox.curselection()
        if selection:
            item = self.folder_listbox.get(selection[0])
            if getattr(self, "batch_action", None) == "move":
                self.target_move_folder = "" if item == "全部圖片" else item
                self.status_var.set(f"移動目標設為 [{item}]，請按「確認」。")
                return
                
            if item == "全部圖片":
                self.current_folder = ""
            else:
                self.current_folder = item
            self._load_images()
            
    def _rename_image(self):
        new_name = self.rename_var.get().strip()
        if not new_name or not self.selected_image_path:
            return
        old_path = self.selected_image_path
        ext = os.path.splitext(old_path)[1]
        new_path = os.path.join(os.path.dirname(old_path), new_name + ext)
        try:
            os.rename(old_path, new_path)
            self.db.sync_directory(self.images_root)
            self._load_images()
            self.status_var.set(f"已重新命名為 {new_name}{ext}")
            self.selected_img_name_var.set("未選擇")
            self.rename_var.set("")
            self.selected_image_path = None
        except Exception as e:
            from tkinter import messagebox
            messagebox.showerror("錯誤", f"無法重新命名: {e}")
            
    def _load_directories(self, selected_folder=None, folders=None):
        self.folder_listbox.delete(0, tk.END)
        self.folder_listbox.insert(tk.END, "全部圖片")
        if folders is None:
            folders = set(self.db.get_folders())
            for root, dirs, _ in os.walk(self.images_root):
                dirs[:] = [directory for directory in dirs if not directory.startswith(".")]
                for directory in dirs:
                    path = os.path.join(root, directory)
                    relative_path = os.path.relpath(path, self.images_root).replace("\\", "/")
                    folders.add(relative_path)

                folders = {folder for folder in folders if folder}
        else:
            folders = {folder for folder in folders if folder}
        selected_folder = self.current_folder if selected_folder is None else selected_folder
        selected_index = 0 if not selected_folder else None
        for index, folder in enumerate(sorted(folders, key=str.casefold), start=1):
            self.folder_listbox.insert(tk.END, folder)
            if folder == selected_folder:
                selected_index = index
        if selected_index is not None:
            self.folder_listbox.selection_set(selected_index)
                    
    def _load_images(self):
        self._cancel_pending_image_reload()
        self.load_id += 1
        self._thumbnail_pending_paths.clear()
        self._clear_gallery_cards()
            
        folder = self.current_folder if self.current_folder is not None else None
        keyword = self.search_var.get().lower()
        
        self._gallery_files = self.db.search_images(
            folder,
            keyword,
            getattr(self, "sort_by", "time"),
            getattr(self, "sort_asc", False),
        )
        self._update_gallery_geometry()
        self.canvas.yview_moveto(0)
        if not self._gallery_files:
            self._empty_gallery_label = tk.Label(
                self.grid_frame,
                text="\u5716\u5eab\u7121\u5716\u7247",
                bg="#1e1e1e",
                fg="#ffffff",
                font=font_tuple(12),
            )
            self._empty_gallery_label.place(relx=0.5, rely=0.5, anchor="center")
            return
        self._schedule_gallery_render()
        return

    def _submit_thumbnail_jobs(self, jobs, load_id, cache_dir):
        worker_count = min(2, len(jobs))
        chunk_size = (len(jobs) + worker_count - 1) // worker_count
        for start in range(0, len(jobs), chunk_size):
            self.executor.submit(
                self._load_thumbnail_queue,
                jobs[start:start + chunk_size],
                load_id,
                cache_dir,
            )

    def _load_thumbnail_queue(self, jobs, load_id, cache_dir):
        for rel_path, img_path in jobs:
            if self.load_id != load_id:
                return
            self._load_single_thumbnail(rel_path, img_path, load_id, cache_dir)

    def _load_single_thumbnail(self, rel_path, img_path, load_id, cache_dir):
        if self.load_id != load_id:
            return
            
        try:
            import hashlib
            
            path_hash = hashlib.md5(rel_path.encode('utf-8')).hexdigest()
            cache_path = os.path.join(cache_dir, f"{path_hash}.png")
            
            use_cache = False
            if os.path.exists(cache_path):
                if os.path.getmtime(cache_path) >= os.path.getmtime(img_path):
                    use_cache = True
                    
            source_path = cache_path if use_cache else img_path
            with Image.open(source_path) as source:
                if not use_cache:
                    source.draft('RGB', (120, 120))
                    source.thumbnail((120, 120))
                thumbnail = source.copy() if source.mode in ('RGB', 'RGBA') else source.convert('RGBA')
                try:
                    if not use_cache:
                        thumbnail.save(cache_path, format="PNG")
                    image = thumbnail.copy()
                finally:
                    thumbnail.close()

            if self.load_id == load_id:
                self._thumbnail_updates.put((load_id, rel_path, image, None))
        except Exception as exc:
            if self.load_id == load_id:
                self._thumbnail_updates.put((load_id, rel_path, None, str(exc)))


class KeyCaptureDialog(tk.Toplevel):
    def __init__(self, parent, callback):
        super().__init__(parent)
        try:
            from utils.utils import set_window_icon
            set_window_icon(self)
        except:
            pass


            
        self.title("捕捉按鍵")
        self.callback = callback
        self.captured_key = ""
        self._pressed_keys = set()
        self._key_press_binding = None
        self._key_release_binding = None
        
        self.geometry("380x150")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        
        self.update_idletasks()
        bg_color = self.cget("bg")
        if not bg_color or bg_color == "SystemButtonFace":
            bg_color = "#2d2d30"
        self.configure(bg=bg_color)
        
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        
        try:
            ft_label = font_tuple(12)
            self.ft_display = font_tuple(18, "bold", monospace=True)
        except:
            ft_label = ("Arial", 12)
            self.ft_display = ("Consolas", 18, "bold")
            
        tk.Label(self, text="請按下欲捕捉的按鍵...", bg=bg_color, fg="white", font=ft_label).pack(pady=(15, 5))
        
        self.display_container = tk.Frame(self, bg=bg_color, relief="flat", borderwidth=0, width=380, height=40)
        self.display_container.pack_propagate(False)
        self.display_container.pack(pady=5)
        
        self.canvas = tk.Canvas(self.display_container, bg=bg_color, highlightthickness=0, width=380, height=40)
        self.canvas.place(relx=0.5, rely=0.5, anchor="center")
        
        btn_frame = tk.Frame(self, bg=bg_color)
        btn_frame.pack(pady=10)
        
        btn_reset = tk.Button(btn_frame, text="重設 (Reset)", command=self._reset, bg=bg_color, fg="white", bd=1, relief="solid", activebackground="#3d3d3d", activeforeground="white", padx=15, pady=2)
        btn_reset.pack(side="left", padx=10)
        btn_confirm = tk.Button(btn_frame, text="確認 (Confirm)", command=self._confirm, bg=bg_color, fg="white", bd=1, relief="solid", activebackground="#3d3d3d", activeforeground="white", padx=15, pady=2)
        btn_confirm.pack(side="left", padx=10)
        
        self._key_press_binding = self.bind("<KeyPress>", self._on_key_press, add="+")
        self._key_release_binding = self.bind("<KeyRelease>", self._on_key_release, add="+")
        self.focus_force()

    @staticmethod
    def _normalize_captured_key(keysym):
        key_map = {
            "Control_L": "ctrl", "Control_R": "ctrl",
            "Alt_L": "alt", "Alt_R": "alt",
            "Shift_L": "shift", "Shift_R": "shift",
            "Win_L": "win", "Win_R": "win",
            "Return": "enter", "Escape": "esc", "space": "space",
            "BackSpace": "backspace", "Delete": "delete", "Tab": "tab",
            "Prior": "page up", "Next": "page down",
        }
        return key_map.get(keysym, keysym.lower())

    def _on_key_press(self, event):
        key = self._normalize_captured_key(event.keysym)
        if key and key not in self._pressed_keys and len(self._pressed_keys) < 4:
            self._pressed_keys.add(key)
            self._update_captured_key()
        return "break"

    def _on_key_release(self, event):
        self._pressed_keys.discard(self._normalize_captured_key(event.keysym))
        return "break"

    def _update_captured_key(self):
        modifiers = [k for k in ['ctrl', 'alt', 'shift', 'win'] if k in self._pressed_keys]
        normals = [k for k in self._pressed_keys if k not in modifiers]
        self.captured_key = "+".join(modifiers + normals)
        self._render_keys()

    def _render_keys(self):
        self.canvas.delete("all")
        if not self.captured_key:
            return
            
        parts = self.captured_key.split('+')
        
        import tkinter.font as tkfont
        font_obj = tkfont.Font(font=self.ft_display)
        
        total_width = 0
        elements = []
        for i, part in enumerate(parts):
            color = "#c586c0"
            if part == "ctrl": color = "#569cd6"
            elif part == "alt": color = "#dcdcaa"
            elif part == "shift": color = "#4ec9b0"
            elif part == "win": color = "#9cdcfe"
            elif part == "+": color = "#d4d4d4"
            
            w = font_obj.measure(part)
            elements.append((part, color, w))
            total_width += w
            
            if i < len(parts) - 1:
                pw = font_obj.measure("+")
                elements.append(("+", "#d4d4d4", pw))
                total_width += pw
                
        start_x = (380 - total_width) // 2
        y = 20
        
        current_x = start_x
        for text, color, w in elements:
            self.canvas.create_text(current_x, y, text=text, fill=color, font=self.ft_display, anchor="w")
            current_x += w

    def _reset(self):
        self.captured_key = ""
        self._pressed_keys.clear()
        self._render_keys()
        self.focus_force()
        
    def _cleanup_hook(self):
        if self._key_press_binding:
            self.unbind("<KeyPress>", self._key_press_binding)
            self._key_press_binding = None
        if self._key_release_binding:
            self.unbind("<KeyRelease>", self._key_release_binding)
            self._key_release_binding = None

    def _on_close(self):
        self._cleanup_hook()
        self.destroy()

    def _confirm(self):
        self._cleanup_hook()
        self.destroy()
        if self.callback and self.captured_key:
            self.callback(self.captured_key)
