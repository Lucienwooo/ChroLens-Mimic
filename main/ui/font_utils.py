import os
import tkinter as tk
import tkinter.font as tkfont


LINE_SEED_FONT_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "TTF",
    "LINESeedTW_TTF_Rg.ttf",
)

LINE_SEED_FONT_LOADED = False
try:
    import pyglet
except ImportError:
    pass
else:
    if os.path.isfile(LINE_SEED_FONT_PATH):
        pyglet.font.add_file(LINE_SEED_FONT_PATH)
        LINE_SEED_FONT_LOADED = True


def font_tuple(size, weight=None, monospace=False):
    family = "Consolas" if monospace else "LINESeedTW_TTF_Rg"
    try:
        families = tkfont.families()
        for name in families:
            if name.lower().startswith("lineseed"):
                family = name
                break
        else:
            if not monospace:
                family = next(
                    (
                        name for name in families
                        if name.lower().startswith("microsoft jhenghei")
                    ),
                    family,
                )
    except (tk.TclError, RuntimeError):
        pass

    if weight:
        return (family, size, weight)
    return (family, size)
