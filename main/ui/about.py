import os
import re
import sys
import tkinter as tk
import webbrowser
from urllib.parse import urlparse

import ttkbootstrap as tb

from utils.utils import MIMIC_COLORS, apply_mimic_window_style, make_window_remember_position
from utils.lang import ui_text


BAHA_URL = "https://home.gamer.com.tw/artwork.php?sn=6329425"
DISCORD_URL = "https://discord.gg/72Kbs4WPPn"
SHOPEE_URL = "https://s.shopee.tw/3qLtXtL3XE"
MOMO_URL = "https://s.momoshop.com.tw/s/TtvTDUeB"
PAYPAL_CHECKOUT_URL = "https://www.paypal.com/ncp/payment/EZ3B823665D82"
QR_IMAGE = "images/qr_code.png"
PRESET_AMOUNTS = (50, 100)
DEFAULT_AMOUNT = 50
MIN_AMOUNT = 50
CURRENCY_SYMBOL = "NT$"
AUTHOR = "Lucienwooo"
_PAYPAL_PATH = re.compile(r"^/ncp/payment/[a-zA-Z0-9]+$")


def valid_paypal_url(url: str) -> str:
    try:
        parsed = urlparse(url)
    except ValueError:
        return ""
    valid = (
        parsed.scheme == "https"
        and parsed.netloc == "www.paypal.com"
        and _PAYPAL_PATH.fullmatch(parsed.path)
        and not parsed.query
        and not parsed.fragment
    )
    return url if valid else ""


class AboutDialog(tb.Toplevel):
    def __init__(self, parent, app_version: str):
        super().__init__(parent)
        self._ui = lambda text: ui_text(text, getattr(parent, "actual_language", "繁體中文"))
        apply_mimic_window_style(self, parent)
        self.title(self._ui("關於 ChroLens Mimic"))
        self.minsize(460, 700)
        self.resizable(False, False)
        parent.update_idletasks()
        x = parent.winfo_x() + (parent.winfo_width() - 460) // 2
        y = parent.winfo_y() + 40
        self.geometry(f"+{x}+{y}")
        make_window_remember_position(self, "toplevel_about_15", parent)
        self.grab_set()

        self._amount = DEFAULT_AMOUNT
        self._custom = False
        self._amount_buttons = {}
        self._build(app_version)

    def _section(self, parent, title: str) -> tk.Frame:
        box = tk.Frame(parent, bg=MIMIC_COLORS["panel"], padx=10, pady=8)
        box.pack(fill=tk.X, pady=(0, 8))
        tk.Label(
            box,
            text=self._ui(title),
            font=("Microsoft JhengHei", 10, "bold"),
            bg=MIMIC_COLORS["panel"],
            fg=MIMIC_COLORS["success"],
        ).pack(anchor=tk.W)
        return box

    def _text(self, parent, text: str) -> tk.Label:
        label = tk.Label(
            parent,
            text=self._ui(text),
            font=("Microsoft JhengHei", 9),
            bg=MIMIC_COLORS["panel"],
            fg=MIMIC_COLORS["muted"],
            wraplength=400,
            justify=tk.LEFT,
        )
        label.pack(anchor=tk.W, pady=(2, 0))
        return label

    def _link(self, parent, text: str, url: str, color: str, font_size: int = 9):
        label = tk.Label(
            parent,
            text=self._ui(text),
            font=("Microsoft JhengHei", font_size, "underline"),
            bg=MIMIC_COLORS["panel"],
            fg=color,
            cursor="hand2",
        )
        label.bind("<Button-1>", lambda _event: webbrowser.open(url))
        return label

    def _build(self, app_version: str):
        main = tk.Frame(self, bg=MIMIC_COLORS["background"], padx=12, pady=12)
        main.pack(fill=tk.BOTH, expand=True)

        tk.Label(
            main,
            text=f"ChroLens Mimic  v{app_version}",
            font=("Microsoft JhengHei", 14, "bold"),
            bg=MIMIC_COLORS["background"],
            fg=MIMIC_COLORS["info"],
        ).pack(anchor=tk.W, pady=(0, 8))

        community = self._section(main, "教學與社群")
        self._link(community, "簡易教學網頁（巴哈）", BAHA_URL, "#1E90FF", 10).pack(
            anchor=tk.W, pady=(4, 2)
        )
        self._link(
            community,
            "任何問題歡迎加入 DC 伺服器詢問",
            DISCORD_URL,
            "#5865F2",
            10,
        ).pack(anchor=tk.W)

        free = self._section(main, "免費贊助方案 [推薦]")
        self._text(free, "點擊分潤連結，購買任何商品或下單自己的購物車，即可贊助到我，不需要額外花錢。")
        links = tk.Frame(free, bg=MIMIC_COLORS["panel"])
        links.pack(anchor=tk.W, pady=(6, 0))
        for text, url, color in (
            ("前往蝦皮分潤連結", SHOPEE_URL, "#EE4D2D"),
            ("前往 MOMO 分潤", MOMO_URL, "#E60012"),
        ):
            link_box = tk.Frame(
                links,
                bg=MIMIC_COLORS["panel"],
                highlightbackground="#555b63",
                highlightthickness=1,
                padx=8,
                pady=4,
            )
            link_box.pack(side=tk.LEFT, padx=(0, 8))
            self._link(link_box, text, url, color).pack()

        qr = self._section(main, "贊助方案 [A]")
        self._text(qr, "Line Pay / PayPal / Apple Pay / Google Pay")
        self._load_qr(qr)
        self._build_paypal(main)

        tk.Label(
            main,
            text=f"By {AUTHOR}",
            font=("Microsoft JhengHei", 9),
            bg=MIMIC_COLORS["background"],
            fg=MIMIC_COLORS["muted"],
        ).pack(anchor=tk.W)
        tb.Button(
            main,
            text=self._ui("關閉"),
            command=self.destroy,
            width=8,
            bootstyle="secondary-outline",
        ).pack(side=tk.BOTTOM, anchor=tk.E)

    def _load_qr(self, parent):
        if getattr(sys, "frozen", False):
            base_path = sys._MEIPASS
        else:
            base_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        path = os.path.join(base_path, QR_IMAGE)
        if not os.path.exists(path):
            self._text(parent, f"(尚未放置贊助圖片 {QR_IMAGE})")
            return
        try:
            self._qr_img = tk.PhotoImage(file=path)
            factor = max(1, self._qr_img.width() // 200)
            self._qr_img = self._qr_img.subsample(factor, factor)
            tk.Label(parent, image=self._qr_img, bg="#ffffff").pack(pady=6)
        except tk.TclError as error:
            self._text(parent, f"(圖片載入失敗: {error})")

    def _build_paypal(self, parent):
        box = self._section(parent, "贊助方案 [B]")
        self._text(box, "PayPal / Apple Pay")

        row = tk.Frame(box, bg=MIMIC_COLORS["panel"])
        row.pack(anchor=tk.W, pady=6)
        for amount in PRESET_AMOUNTS:
            button = tb.Button(
                row,
                text=f"{CURRENCY_SYMBOL}{amount}",
                width=8,
                bootstyle="secondary-outline",
                command=lambda value=amount: self._select(value),
            )
            button.pack(side=tk.LEFT, padx=(0, 6))
            self._amount_buttons[amount] = button
        self._custom_btn = tb.Button(
            row,
            text=self._ui("自訂金額"),
            width=8,
            bootstyle="secondary-outline",
            command=lambda: self._select(None),
        )
        self._custom_btn.pack(side=tk.LEFT)

        self._custom_var = tk.StringVar()
        self._custom_entry = tb.Entry(box, textvariable=self._custom_var, width=16)
        self._custom_var.trace_add("write", lambda *_args: self._refresh())
        self._amount_label = self._text(box, "")
        self._pay_btn = tb.Button(
            box,
            text=self._ui("使用 PayPal 贊助"),
            bootstyle="info-outline",
            command=self._open_paypal,
        )
        self._pay_btn.pack(anchor=tk.W, pady=(6, 0))
        self._status = self._text(box, "")
        self._text(box, "PayPal 付款頁需再次輸入上方選擇的金額，並確認以新台幣（TWD）付款。")
        self._select(DEFAULT_AMOUNT)

    def _select(self, amount):
        self._custom = amount is None
        if amount is not None:
            self._amount = amount
            self._custom_entry.pack_forget()
        else:
            self._custom_entry.pack(anchor=tk.W, pady=(0, 4))
            self._custom_entry.focus_set()
        for key, button in self._amount_buttons.items():
            selected = not self._custom and key == amount
            button.configure(bootstyle="success" if selected else "secondary-outline")
        self._custom_btn.configure(
            bootstyle="success" if self._custom else "secondary-outline"
        )
        self._refresh()

    def _current_amount(self):
        if not self._custom:
            return self._amount, ""
        raw = self._custom_var.get().strip()
        if not raw:
            return None, ""
        if not re.fullmatch(r"\d+", raw):
            return None, f"請輸入整數金額（最低 {CURRENCY_SYMBOL}{MIN_AMOUNT}）"
        value = int(raw)
        if value < MIN_AMOUNT:
            return None, f"最低贊助金額為 {CURRENCY_SYMBOL}{MIN_AMOUNT}"
        return value, ""

    def _refresh(self):
        amount, error = self._current_amount()
        self._amount_label.config(
            text=f"贊助金額：{CURRENCY_SYMBOL}{amount:,}"
            if amount
            else "贊助金額：尚未輸入"
        )
        url = valid_paypal_url(PAYPAL_CHECKOUT_URL)
        status = error or ("" if url else "PayPal 付款連結設定無效，請聯絡作者。")
        self._status.config(text=status)
        self._pay_url = url
        self._pay_btn.config(state=tk.NORMAL if amount and url else tk.DISABLED)

    def _open_paypal(self):
        if self._pay_url:
            webbrowser.open(self._pay_url)


def show_about(parent, app_version: str):
    AboutDialog(parent, app_version)
