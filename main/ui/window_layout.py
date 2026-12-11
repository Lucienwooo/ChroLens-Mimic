import re

import win32api


_GEOMETRY = re.compile(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)")


def fit_window_to_work_area(window, preferred, minimum, saved=None, owner=None):
    anchor = owner or window
    match = _GEOMETRY.fullmatch(saved) if isinstance(saved, str) else None
    if match:
        width, height, x, y = map(int, match.groups())
    else:
        width, height = preferred
        x, y = anchor.winfo_rootx(), anchor.winfo_rooty()
    try:
        monitor = win32api.MonitorFromPoint((x, y), 2)
        left, top, right, bottom = win32api.GetMonitorInfo(monitor)["Work"]
    except win32api.error:
        left, top = 0, 0
        right, bottom = window.winfo_screenwidth(), window.winfo_screenheight()

    scale = float(window.tk.call("tk", "scaling")) / (96 / 72)
    border, caption = round(20 * scale), round(52 * scale)
    max_width = max(1, right - left - border)
    max_height = max(1, bottom - top - caption)
    min_width = min(minimum[0], max_width)
    min_height = min(minimum[1], max_height)
    width = min(max_width, max(min_width, width))
    height = min(max_height, max(min_height, height))
    x = max(left, min(x, right - width - border))
    y = max(top, min(y, bottom - height - caption))
    window.minsize(min_width, min_height)
    window.geometry(f"{width}x{height}+{x}+{y}")
    return width, height


def flow_columns(controls, width):
    return max(1, min(len(controls), width // max(control.winfo_reqwidth() + 1 for control in controls)))


def grid_flow(controls, columns, start_row=0):
    for index, control in enumerate(controls):
        row, column = divmod(index, columns)
        control.grid(row=start_row + row, column=column, sticky="nsew", padx=(0, 1))


def allow_toolbar_wrap(frame):
    controls = frame.pack_slaves()
    original = [control.pack_info() for control in controls]
    columns = 0

    def on_resize(event):
        nonlocal columns
        if event.width <= 1:
            return
        required = sum(control.winfo_reqwidth() + 1 for control in controls)
        next_columns = flow_columns(controls, event.width) if required > event.width else 0
        if columns == next_columns:
            return
        for control in controls:
            if columns:
                control.grid_forget()
            else:
                control.pack_forget()
        columns = next_columns
        if columns:
            grid_flow(controls, columns)
        else:
            for control, options in zip(controls, original):
                control.pack(**options)

    frame.bind("<Configure>", on_resize, add="+")
