# -*- coding: utf-8 -*-
"""
版本管理器 - ChroLens_Mimic
負責檢查更新和版本資訊顯示

更新機制：基於 GitHub Releases + 獨立更新程式
"""

import os
import sys
import json
import concurrent.futures
import hashlib
import re
import urllib.request
import urllib.error
import zipfile
import tempfile
import shutil
import subprocess
import threading
import time
from typing import Optional, Dict, Callable
from packaging import version as pkg_version


class VersionManager:
    """版本管理器"""

    DOWNLOAD_WORKERS = 4
    DOWNLOAD_CHUNK_SIZE = 8 * 1024 * 1024
    DOWNLOAD_READ_SIZE = 256 * 1024
    
    # GitHub 資訊
    GITHUB_REPO = "Lucienwooo/ChroLens-Mimic"
    API_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
    CHANGELOG_URL = "https://lucienwooo.github.io/ChroLens_Mimic/"
    
    def __init__(self, current_version: str, logger: Optional[Callable] = None):
        """
        初始化版本管理器
        
        Args:
            current_version: 當前版本號（如 "2.7.2"）
            logger: 日誌函數
        """
        self.current_version = current_version
        self._logger = logger or (lambda msg: print(f"[VersionManager] {msg}"))
        
        # 取得應用程式目錄
        if getattr(sys, 'frozen', False):
            self.app_dir = os.path.dirname(sys.executable)
        else:
            # 取得目前的檔案目錄並往上一層 (v2.7.8 Reorganization)
            current_file_dir = os.path.dirname(os.path.abspath(__file__))
            if os.path.basename(current_file_dir) == 'modules':
                self.app_dir = os.path.dirname(current_file_dir)
            else:
                self.app_dir = current_file_dir
    
    def log(self, msg: str):
        """記錄日誌"""
        self._logger(msg)
    
    def check_for_updates(self) -> Optional[Dict]:
        """
        檢查是否有新版本
        
        Returns:
            如果有更新，返回更新資訊字典，否則返回 None
        """
        try:
            self.log("正在檢查更新...")
            
            # 發送請求到 GitHub API
            req = urllib.request.Request(
                self.API_URL,
                headers={'User-Agent': 'ChroLens-Mimic-App'}
            )
            
            with urllib.request.urlopen(req, timeout=10) as response:
                data = json.loads(response.read().decode('utf-8'))
            
            # 解析版本資訊
            latest_version = data['tag_name'].lstrip('v')  # 移除 'v' 前綴
            
            # 比較版本
            if self._is_newer_version(latest_version, self.current_version):
                # 尋找下載連結（找 .zip 檔案）
                download_asset = None
                for asset in data.get('assets', []):
                    if asset['name'].endswith('.zip'):
                        download_asset = asset
                        break
                
                if not download_asset:
                    self.log("找不到下載連結")
                    return None
                
                update_info = {
                    'version': latest_version,
                    'download_url': download_asset['browser_download_url'],
                    'download_size': download_asset.get('size'),
                    'download_digest': download_asset.get('digest'),
                    'release_notes': data.get('body', '無更新說明'),
                    'published_at': data.get('published_at', ''),
                    'html_url': data.get('html_url', '')
                }
                
                self.log(f"發現新版本: {latest_version}")
                return update_info
            else:
                self.log("目前已是最新版本")
                return None
                
        except urllib.error.HTTPError as e:
            self.log(f"HTTP 錯誤: {e.code} - {e.reason}")
            return None
        except urllib.error.URLError as e:
            self.log(f"網路錯誤: {e.reason}")
            return None
        except Exception as e:
            self.log(f"檢查更新失敗: {e}")
            return None
    
    def _is_newer_version(self, latest: str, current: str) -> bool:
        """比較版本號"""
        try:
            return pkg_version.parse(latest) > pkg_version.parse(current)
        except Exception:
            # 簡單的字串比較作為備援
            return latest > current
    
    def download_update(
        self,
        download_url: str,
        progress_callback: Optional[Callable] = None,
        expected_size: Optional[int] = None,
        expected_digest: Optional[str] = None,
    ) -> Optional[str]:
        """下載更新檔案"""
        temp_dir = None
        try:
            self.log(f"開始下載: {download_url}")
            temp_dir = tempfile.mkdtemp(prefix='chrolens_update_')
            zip_path = os.path.join(temp_dir, 'update.zip')

            request_headers = {'User-Agent': 'ChroLens-Mimic-Updater', 'Accept-Encoding': 'identity'}
            range_supported = False
            total_size = int(expected_size) if expected_size else 0
            probe = urllib.request.Request(
                download_url,
                headers={**request_headers, 'Range': 'bytes=0-0'},
            )
            try:
                with urllib.request.urlopen(probe, timeout=30) as response:
                    content_range = response.headers.get('Content-Range', '')
                    match = re.fullmatch(r'bytes 0-0/(\d+)', content_range)
                    range_supported = response.status == 206 and bool(match)
                    if match:
                        response_size = int(match.group(1))
                        if total_size and total_size != response_size:
                            raise ValueError(
                                f'更新檔大小不符：GitHub API={total_size}，伺服器={response_size}'
                            )
                        total_size = response_size
                    elif not total_size:
                        total_size = int(response.headers.get('Content-Length') or 0)
            except ValueError:
                raise
            except Exception as probe_error:
                self.log(f'Range 探測失敗，改用一般下載：{probe_error}')

            downloaded = 0
            if progress_callback:
                progress_callback(0, total_size)

            if range_supported and total_size > 0:
                ranges = [
                    (start, min(start + self.DOWNLOAD_CHUNK_SIZE, total_size) - 1)
                    for start in range(0, total_size, self.DOWNLOAD_CHUNK_SIZE)
                ]
                range_progress = [0] * len(ranges)
                progress_lock = threading.Lock()
                file_lock = threading.Lock()

                with open(zip_path, 'wb') as output_file:
                    output_file.truncate(total_size)

                    def download_range(index, byte_range):
                        start, end = byte_range
                        for attempt in range(3):
                            received = 0
                            try:
                                request = urllib.request.Request(
                                    download_url,
                                    headers={
                                        **request_headers,
                                        'Range': f'bytes={start}-{end}',
                                    },
                                )
                                with urllib.request.urlopen(request, timeout=60) as response:
                                    expected_range = f'bytes {start}-{end}/{total_size}'
                                    if response.status != 206 or response.headers.get('Content-Range') != expected_range:
                                        raise ValueError('更新伺服器未回傳預期的分段資料。')
                                    position = start
                                    while True:
                                        block = response.read(self.DOWNLOAD_READ_SIZE)
                                        if not block:
                                            break
                                        if position + len(block) > end + 1:
                                            raise ValueError('更新伺服器回傳超出要求範圍的資料。')
                                        with file_lock:
                                            output_file.seek(position)
                                            output_file.write(block)
                                        position += len(block)
                                        received += len(block)
                                        with progress_lock:
                                            range_progress[index] = received
                                            current_total = sum(range_progress)
                                        if progress_callback:
                                            progress_callback(current_total, total_size)
                                    if position != end + 1:
                                        raise IOError('更新分段內容不完整。')
                                return
                            except Exception:
                                with progress_lock:
                                    range_progress[index] = 0
                                    current_total = sum(range_progress)
                                if progress_callback:
                                    progress_callback(current_total, total_size)
                                if attempt == 2:
                                    raise
                                time.sleep(2 ** attempt)

                    with concurrent.futures.ThreadPoolExecutor(max_workers=self.DOWNLOAD_WORKERS) as executor:
                        futures = [
                            executor.submit(download_range, index, byte_range)
                            for index, byte_range in enumerate(ranges)
                        ]
                        for future in concurrent.futures.as_completed(futures):
                            future.result()
                downloaded = total_size
            else:
                request = urllib.request.Request(download_url, headers=request_headers)
                with urllib.request.urlopen(request, timeout=60) as response, open(zip_path, 'wb') as output_file:
                    response_size = int(response.headers.get('Content-Length') or 0)
                    if total_size and response_size and total_size != response_size:
                        raise ValueError(
                            f'更新檔大小不符：預期 {total_size} bytes，伺服器回報 {response_size} bytes'
                        )
                    total_size = total_size or response_size
                    while True:
                        block = response.read(self.DOWNLOAD_READ_SIZE)
                        if not block:
                            break
                        output_file.write(block)
                        downloaded += len(block)
                        if progress_callback:
                            progress_callback(downloaded, total_size)

            if total_size and downloaded != total_size:
                raise ValueError(f'更新檔下載不完整：{downloaded}/{total_size} bytes')

            digest = (expected_digest or '').strip()
            if digest:
                algorithm, separator, expected_hash = digest.partition(':')
                if not separator or algorithm.lower() != 'sha256':
                    raise ValueError(f'不支援的更新檔雜湊格式：{digest}')
                hasher = hashlib.sha256()
                with open(zip_path, 'rb') as downloaded_file:
                    for block in iter(lambda: downloaded_file.read(1024 * 1024), b''):
                        hasher.update(block)
                if hasher.hexdigest().lower() != expected_hash.lower():
                    raise ValueError('更新檔 SHA-256 驗證失敗，已拒絕安裝。')
            if progress_callback:
                progress_callback(downloaded, total_size)

            self.log(f"下載完成: {zip_path}")
            return zip_path
        except Exception as e:
            self.log(f"下載失敗: {e}")
            if temp_dir:
                shutil.rmtree(temp_dir, ignore_errors=True)
            return None
    
    def extract_update(self, zip_path: str) -> Optional[str]:
        """解壓縮更新檔案"""
        try:
            self.log(f"正在解壓縮: {zip_path}")
            
            extract_dir = os.path.join(os.path.dirname(zip_path), 'extracted')
            os.makedirs(extract_dir, exist_ok=True)
            
            with zipfile.ZipFile(zip_path, 'r') as zip_ref:
                zip_ref.extractall(extract_dir)
            
            self.log(f"解壓縮完成: {extract_dir}")
            return extract_dir
            
        except Exception as e:
            self.log(f"解壓縮失敗: {e}")
            return None
    
    def apply_update(self, extract_dir: str, restart_after: bool = True) -> bool:
        """
        應用更新(使用簡單可靠的 BAT 批次腳本)
        
        Args:
            extract_dir: 解壓縮目錄
            restart_after: 是否在更新後重新啟動
            
        Returns:
            是否成功創建並啟動更新腳本
        """
        try:
            self.log("準備應用更新...")
            
            # 尋找解壓縮後的實際程式目錄
            actual_source_dir = self._find_update_source(extract_dir)
            if not actual_source_dir:
                self.log("錯誤: 找不到有效的更新來源目錄")
                return False
            
            self.log(f"找到更新來源: {actual_source_dir}")
            
            # 創建批次更新腳本
            bat_script = os.path.join(self.app_dir, 'update_now.bat')
            log_path = os.path.join(self.app_dir, 'update_log.txt')
            
            # 先創建初始日誌
            try:
                with open(log_path, 'w', encoding='utf-8') as f:
                    f.write("="*60 + "\n")
                    f.write("ChroLens_Mimic 更新程式\n")
                    f.write(f"時間: {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
                    f.write("="*60 + "\n")
                    f.write(f"來源: {actual_source_dir}\n")
                    f.write(f"目標: {self.app_dir}\n")
                    f.write(f"腳本: {bat_script}\n")
                    f.write("\n")
            except Exception as e:
                self.log(f"警告: 無法創建日誌檔案: {e}")
            
            exe_path = os.path.join(self.app_dir, "ChroLens_Mimic.exe")
            
            # BAT 批次腳本內容 (簡單可靠,使用 robocopy)
            script_content = f'''@echo off
title ChroLens_Mimic 更新程式

set "LOG_FILE={log_path}"
set "SOURCE_DIR={actual_source_dir}"
set "TARGET_DIR={self.app_dir}"
set "EXE_PATH={exe_path}"

echo ======================================== >> "%LOG_FILE%"
echo 批次腳本開始執行 >> "%LOG_FILE%"
echo 時間: %DATE% %TIME% >> "%LOG_FILE%"
echo ======================================== >> "%LOG_FILE%"
echo. >> "%LOG_FILE%"

echo.
echo ========================================
echo ChroLens_Mimic 更新程式
echo ========================================
echo.

REM 等待主程式完全關閉
echo 等待主程式關閉...
echo 等待主程式關閉... >> "%LOG_FILE%"

timeout /t 3 /nobreak >nul

REM 強制終止所有相關程式
taskkill /F /IM ChroLens_Mimic.exe >nul 2>&1

REM 再等待一下確保資源釋放
timeout /t 2 /nobreak >nul

echo 主程式已關閉 >> "%LOG_FILE%"
echo.

REM 創建備份標記
echo 創建備份標記...
echo 創建備份標記... >> "%LOG_FILE%"
if not exist "%TARGET_DIR%\\backup" mkdir "%TARGET_DIR%\\backup"
echo {self.current_version} > "%TARGET_DIR%\\backup\\pre_update_version.txt"

echo.
echo 開始複製檔案...
echo 開始複製檔案... >> "%LOG_FILE%"
echo 使用 robocopy 複製... >> "%LOG_FILE%"

REM 使用 robocopy 複製檔案 (更可靠)
REM /E = 包含子目錄(含空目錄)
REM /IS = 包含相同檔案
REM /IT = 包含已調整的檔案  
REM /R:3 = 重試3次
REM /W:1 = 每次重試等待1秒
REM /NP = 不顯示進度百分比
REM /NFL = 不記錄檔案清單
REM /NDL = 不記錄目錄清單

robocopy "%SOURCE_DIR%" "%TARGET_DIR%" /E /IS /IT /R:3 /W:1 /NP /NFL /NDL >> "%LOG_FILE%" 2>&1

REM robocopy 的返回碼: 0-7 是成功, >7 是錯誤
if %ERRORLEVEL% LEQ 7 (
    echo 檔案複製成功 >> "%LOG_FILE%"
    echo.
    echo 更新完成!
    echo 更新完成! >> "%LOG_FILE%"
) else (
    echo 檔案複製失敗，錯誤碼: %ERRORLEVEL% >> "%LOG_FILE%"
    echo.
    echo 更新失敗! 錯誤碼: %ERRORLEVEL%
    echo 請查看日誌: %LOG_FILE%
    pause
    exit /b 1
)

REM 驗證主程式是否存在
if not exist "%EXE_PATH%" (
    echo 錯誤: 找不到執行檔 >> "%LOG_FILE%"
    echo.
    echo 錯誤: 找不到執行檔!
    echo 路徑: %EXE_PATH%
    pause
    exit /b 1
)

echo 執行檔驗證通過 >> "%LOG_FILE%"

REM 清理臨時檔案
echo 清理臨時檔案... >> "%LOG_FILE%"
rd /S /Q "{os.path.dirname(extract_dir)}" >nul 2>&1

'''

            if restart_after:
                script_content += f'''
REM 重新啟動程式
echo.
echo 正在啟動程式...
echo 正在啟動程式... >> "%LOG_FILE%"

timeout /t 2 /nobreak >nul

cd /d "%TARGET_DIR%"
start "" "%EXE_PATH%"

if %ERRORLEVEL% EQU 0 (
    echo 程式已啟動 >> "%LOG_FILE%"
    echo 程式已啟動!
) else (
    echo 啟動失敗，錯誤碼: %ERRORLEVEL% >> "%LOG_FILE%"
    echo 啟動失敗!
    echo 請手動執行: %EXE_PATH%
    pause
    exit /b 1
)
'''
            
            script_content += '''
REM 完成
echo. >> "%LOG_FILE%"
echo ======================================== >> "%LOG_FILE%"
echo 更新流程完成 >> "%LOG_FILE%"
echo ======================================== >> "%LOG_FILE%"

timeout /t 2 /nobreak >nul

REM 非同步刪除自己並關閉視窗
start /b "" cmd /c "timeout /t 1 /nobreak >nul & del "%~f0""
exit
'''
            
            # 寫入批次腳本 (改用系統預設編碼，避免 cmd 解析 utf-8 換行錯誤)
            with open(bat_script, 'w', encoding='mbcs', errors='ignore') as f:
                f.write(script_content)
            
            self.log(f"更新腳本已創建: {bat_script}")
            
            # 記錄到日誌
            try:
                with open(log_path, 'a', encoding='utf-8') as f:
                    f.write(f"批次腳本已創建: {bat_script}\n")
                    f.write("準備啟動更新腳本並關閉主程式...\n\n")
            except:
                pass
            
            # 啟動批次腳本 (使用 cmd /c start 確保非同步執行)
            try:
                subprocess.Popen(
                    ['cmd', '/c', 'start', '', '/min', bat_script],
                    shell=True,
                    cwd=self.app_dir
                )
                self.log("✓ 更新腳本已啟動，主程式即將關閉")
                return True
            except Exception as e:
                self.log(f"啟動批次腳本失敗: {e}")
                try:
                    with open(log_path, 'a', encoding='utf-8') as f:
                        f.write(f"✗ 啟動批次腳本失敗: {e}\n")
                except:
                    pass
                return False
            
        except Exception as e:
            self.log(f"創建更新腳本失敗: {e}")
            import traceback
            self.log(f"詳細錯誤: {traceback.format_exc()}")
            return False

    def _find_update_source(self, extract_dir: str) -> Optional[str]:
        """尋找更新檔案來源目錄"""

        # 檢查根目錄
        if self._is_valid_update_source(extract_dir):
            return extract_dir
        
        # 檢查子目錄（一層）
        for item in os.listdir(extract_dir):
            item_path = os.path.join(extract_dir, item)
            if os.path.isdir(item_path):
                if self._is_valid_update_source(item_path):
                    return item_path
        
        # 檢查子目錄的子目錄（兩層，處理 GitHub zip 結構）
        for item in os.listdir(extract_dir):
            item_path = os.path.join(extract_dir, item)
            if os.path.isdir(item_path):
                for subitem in os.listdir(item_path):
                    subitem_path = os.path.join(item_path, subitem)
                    if os.path.isdir(subitem_path) and self._is_valid_update_source(subitem_path):
                        return subitem_path
        
        return None
    
    def _is_valid_update_source(self, path: str) -> bool:
        """檢查目錄是否包含有效的更新檔案"""
        try:
            if getattr(sys, 'frozen', False):
                # 打包後：檢查是否有 .exe
                return any(f.endswith('.exe') and 'ChroLens_Mimic' in f 
                          for f in os.listdir(path))
            else:
                # 開發環境：檢查是否有主要的 .py 檔案
                return os.path.exists(os.path.join(path, 'ChroLens_Mimic.py'))
        except:
            return False
    
    def fetch_changelog(self) -> str:
        """從官網獲取更新日誌"""
        try:
            self.log(f"正在獲取更新日誌: {self.CHANGELOG_URL}")
            
            req = urllib.request.Request(
                self.CHANGELOG_URL,
                headers={'User-Agent': 'ChroLens-Mimic-App'}
            )
            
            with urllib.request.urlopen(req, timeout=10) as response:
                html_content = response.read().decode('utf-8')
            
            # 簡單解析 HTML 提取更新日誌
            changelog = self._parse_changelog_from_html(html_content)
            
            return changelog
            
        except Exception as e:
            self.log(f"獲取更新日誌失敗: {e}")
            return "無法載入更新日誌，請訪問官網查看。"
    
    def _parse_changelog_from_html(self, html: str) -> str:
        """從 HTML 中提取更新日誌（簡單解析）"""
        try:
            # 尋找更新日誌區塊（根據實際網頁結構調整）
            import re
            
            # 嘗試找到版本資訊區塊
            pattern = r'<h[23].*?>(.*?v?\d+\.\d+\.\d+.*?)</h[23]>(.*?)(?=<h[23]|$)'
            matches = re.findall(pattern, html, re.DOTALL | re.IGNORECASE)
            
            if matches:
                changelog = ""
                for title, content in matches[:10]:  # 最多取 10 個版本
                    # 清理 HTML 標籤
                    clean_title = re.sub(r'<[^>]+>', '', title).strip()
                    clean_content = re.sub(r'<[^>]+>', '\n', content).strip()
                    clean_content = re.sub(r'\n+', '\n', clean_content)
                    
                    changelog += f"\n{'='*50}\n{clean_title}\n{'='*50}\n{clean_content}\n"
                
                return changelog if changelog else "更新日誌格式不符，請訪問官網查看。"
            else:
                return "無法解析更新日誌，請訪問官網查看。"
                
        except Exception as e:
            self.log(f"解析更新日誌失敗: {e}")
            return "解析失敗，請訪問官網查看。"
