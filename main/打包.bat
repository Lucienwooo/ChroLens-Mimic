@echo off
setlocal EnableExtensions EnableDelayedExpansion
pushd "%~dp0" || exit /b 1
REM ===================================================================
REM ChroLens_Mimic Auto Package Tool
REM ChroLens_Mimic v2.8.9
REM ===================================================================
chcp 65001 >nul
title ChroLens_Mimic Package Tool
color 0A

echo.
echo ===================================================================
echo    ChroLens_Mimic Auto Package Tool
echo ===================================================================
echo.

REM [Step 1]
echo [1/4] Checking Python Environment...
set "PYTHON_EXE=python"
if exist "%~dp0..\..\.venv\Scripts\python.exe" set "PYTHON_EXE=%~dp0..\..\.venv\Scripts\python.exe"

"%PYTHON_EXE%" --version >nul 2>&1
if errorlevel 1 goto PYTHON_MISSING
"%PYTHON_EXE%" -m PyInstaller --version >nul 2>&1
if errorlevel 1 goto PYINSTALLER_MISSING
"%PYTHON_EXE%" -c "from ttkbootstrap.style import Bootstyle; Bootstyle.update_ttk_widget_style(None, 'CompactParameter.TEntry')" >nul 2>&1
if errorlevel 1 goto TTKBOOTSTRAP_INCOMPATIBLE
"%PYTHON_EXE%" -c "import torch; from torchvision.ops import nms; nms(torch.tensor([[0.,0.,1.,1.]]), torch.tensor([1.]), 0.5)" >nul 2>&1
if errorlevel 1 goto TORCHVISION_INCOMPATIBLE
if not exist "ChroLens_Mimic.py" goto SOURCE_MISSING
if not exist "version_info.txt" goto VERSION_INFO_MISSING

set "ICON_PARAM="
if exist "umi_奶茶色.ico" set "ICON_PARAM=--icon ""umi_奶茶色.ico"""

REM [Step 2]
echo [2/4] Checking cache...
if exist "dist\ChroLens_Mimic" rd /s /q "dist\ChroLens_Mimic"
if exist "dist\ChroLens_Mimic" goto CLEAN_FAILED
echo OK: Cleaned old output.

REM [Step 3]
echo [3/4] Running PyInstaller...
echo -------------------------------------------------------------------

if exist "ChroLens_Mimic.spec" goto USE_CACHE
goto FULL_BUILD

:USE_CACHE
echo [INFO] Found spec file, building from spec...
"%PYTHON_EXE%" -m PyInstaller --clean --noconfirm "ChroLens_Mimic.spec"
if errorlevel 1 goto BUILD_FAILED
goto CHECK_RESULT

:FULL_BUILD
echo [INFO] Full build mode...
set "PYST_OPTS=--clean --onedir --windowed --name ChroLens_Mimic"
set "DATA_OPTS=--add-data ""images;images"" --add-data ""TTF;TTF"" --add-data ""models;models"" --add-data ""data;data"""
if exist "umi_奶茶色.ico" set "DATA_OPTS=!DATA_OPTS! --add-data ""umi_奶茶色.ico;."""
set "PATH_OPTS=--paths ."
set "HIDDEN_LIBS=--hidden-import ttkbootstrap --hidden-import keyboard --hidden-import mouse --hidden-import mss --hidden-import PIL --hidden-import cv2 --hidden-import numpy --hidden-import pynput --hidden-import pynput.keyboard._win32 --hidden-import pynput.mouse._win32"
set "COLLECT_OPTS=--collect-all ttkbootstrap --collect-all torch --collect-all torchvision --collect-submodules pynput"

for %%M in (ultralytics ddddocr cnocr onnxruntime pystray) do (
    "%PYTHON_EXE%" -c "import importlib.util,sys; sys.exit(0 if importlib.util.find_spec('%%M') else 1)" >nul 2>&1
    if not errorlevel 1 set "COLLECT_OPTS=!COLLECT_OPTS! --collect-all %%M"
)

"%PYTHON_EXE%" -m PyInstaller !PYST_OPTS! !DATA_OPTS! !PATH_OPTS! !HIDDEN_LIBS! !COLLECT_OPTS! --noconfirm !ICON_PARAM! --version-file "version_info.txt" "ChroLens_Mimic.py"
if errorlevel 1 goto BUILD_FAILED

:CHECK_RESULT
if not exist "dist\ChroLens_Mimic\ChroLens_Mimic.exe" goto EXECUTABLE_MISSING
echo -------------------------------------------------------------------
echo OK: PyInstaller build completed.
echo.

REM [Step 4]
echo [4/4] Creating ZIP archive...
echo -------------------------------------------------------------------
call "壓縮.bat"
if errorlevel 1 goto ZIP_FAILED

color 0A
echo.
echo ===================================================================
echo    Package Complete! 
echo ===================================================================
echo Output Directory: dist\
echo.
if /i not "%~1"=="/nopause" pause
popd
exit /b 0

:PYTHON_MISSING
color 0C
echo ERROR: Python not found!
goto FAILED

:PYINSTALLER_MISSING
color 0C
echo ERROR: PyInstaller is not installed for this Python environment.
echo Install it with: "%PYTHON_EXE%" -m pip install pyinstaller
goto FAILED

:TTKBOOTSTRAP_INCOMPATIBLE
color 0C
echo ERROR: This ttkbootstrap version cannot build the CompactParameter.TEntry style.
echo Run this batch file with the workspace .venv or install a compatible ttkbootstrap version.
goto FAILED

:TORCHVISION_INCOMPATIBLE
color 0C
echo ERROR: PyTorch and torchvision cannot run the required NMS operator.
echo Install matching torch and torchvision builds in the selected Python environment.
goto FAILED

:SOURCE_MISSING
color 0C
echo ERROR: ChroLens_Mimic.py was not found beside this batch file.
goto FAILED

:VERSION_INFO_MISSING
color 0C
echo ERROR: version_info.txt was not found beside this batch file.
goto FAILED

:CLEAN_FAILED
color 0C
echo ERROR: Could not remove the previous build output.
goto FAILED

:BUILD_FAILED
color 0C
echo ERROR: PyInstaller build failed.
goto FAILED

:EXECUTABLE_MISSING
color 0C
echo ERROR: Build completed without the expected executable.
goto FAILED

:ZIP_FAILED
color 0C
echo ERROR: ZIP archive creation failed.

:FAILED
popd
exit /b 1
