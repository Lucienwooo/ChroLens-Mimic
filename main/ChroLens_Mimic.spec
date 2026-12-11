# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_submodules
from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_dynamic_libs
import importlib.util
import os
from pathlib import Path

datas = [('images', 'images'), ('TTF', 'TTF'), ('models', 'models'), ('data', 'data'), ('umi_奶茶色.ico', '.')]
agent_desktop_dir = os.environ.get("MIMIC_AGENT_DESKTOP_DIR")
if agent_desktop_dir:
    for name in ("agent-desktop.exe", "LICENSE"):
        source = Path(agent_desktop_dir) / name
        if not source.is_file():
            raise FileNotFoundError(source)
        datas.append((str(source), "agent-desktop"))
binaries = []
hiddenimports = ['ttkbootstrap', 'keyboard', 'mouse', 'mss', 'PIL', 'cv2', 'numpy', 'pynput', 'pynput.keyboard._win32', 'pynput.mouse._win32']
hiddenimports += collect_submodules('pynput')
tmp_ret = collect_all('ttkbootstrap')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
for package in ('torch', 'torchvision', 'onnxruntime'):
    datas += collect_data_files(package)
    binaries += collect_dynamic_libs(package)
for package in ('ultralytics', 'ddddocr', 'cnocr', 'rapidocr'):
    datas += collect_data_files(package)
hiddenimports += ['torch', 'torchvision', 'torchvision.ops', 'ultralytics',
                  'ddddocr', 'cnocr', 'rapidocr', 'onnxruntime', 'pytesseract']
if importlib.util.find_spec('vgamepad') is None:
    raise RuntimeError('vgamepad is required: install the project requirements before packaging')
gamepad_files = collect_all('vgamepad')
datas += gamepad_files[0]; binaries += gamepad_files[1]; hiddenimports += gamepad_files[2]
tmp_ret = collect_all('pystray')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    ['ChroLens_Mimic.py'],
    pathex=['.'],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='ChroLens_Mimic',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    version='version_info.txt',
    icon=['umi_奶茶色.ico'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='ChroLens_Mimic',
)
