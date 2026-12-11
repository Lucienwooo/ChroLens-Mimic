@echo off
setlocal EnableExtensions EnableDelayedExpansion
pushd "%~dp0" || exit /b 1
REM ===================================================================
REM ChroLens_Mimic Auto Package Tool
REM ChroLens_Mimic v2.9.3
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
"%PYTHON_EXE%" -m PyInstaller --noconfirm "ChroLens_Mimic.spec"
if errorlevel 1 goto BUILD_FAILED
goto CHECK_RESULT

:FULL_BUILD
echo ERROR: ChroLens_Mimic.spec is missing; restore it before packaging.
goto FAILED

:CHECK_RESULT
if not exist "dist\ChroLens_Mimic\ChroLens_Mimic.exe" goto EXECUTABLE_MISSING
if defined MIMIC_SIGN_CERT_SHA1 (
    call :SIGN_EXECUTABLE
    if errorlevel 1 goto SIGN_FAILED
) else (
    echo [INFO] No signing certificate configured. Output will be unsigned.
)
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

:SIGN_EXECUTABLE
if not defined MIMIC_SIGNTOOL set "MIMIC_SIGNTOOL=signtool.exe"
if not defined MIMIC_SIGN_TIMESTAMP_URL set "MIMIC_SIGN_TIMESTAMP_URL=http://timestamp.digicert.com"
"%MIMIC_SIGNTOOL%" sign /fd SHA256 /sha1 "%MIMIC_SIGN_CERT_SHA1%" /tr "%MIMIC_SIGN_TIMESTAMP_URL%" /td SHA256 "dist\ChroLens_Mimic\ChroLens_Mimic.exe"
if errorlevel 1 exit /b 1
"%MIMIC_SIGNTOOL%" verify /pa /tw "dist\ChroLens_Mimic\ChroLens_Mimic.exe"
exit /b %ERRORLEVEL%

:SIGN_FAILED
echo ERROR: Authenticode signing or timestamp verification failed.
goto FAILED

:PYTHON_MISSING
color 0C
echo ERROR: Python not found!
goto FAILED

:PYINSTALLER_MISSING
color 0C
echo ERROR: PyInstaller is not installed for this Python environment.
echo Install it with: "%PYTHON_EXE%" -m pip install pyinstaller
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
echo.
echo Package failed. Review the error details above.
if /i not "%~1"=="/nopause" pause
popd
exit /b 1
