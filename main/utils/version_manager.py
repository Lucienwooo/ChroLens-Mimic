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
from pathlib import Path
from typing import Optional, Dict, Callable
from packaging import version as pkg_version



def report_updated_app_ready(ready_path: str, app_version: str, log: Callable) -> None:
    """Confirm that the newly installed Windows EXE started its main event loop."""
    if not getattr(sys, "frozen", False):
        return
    expected = Path(sys.executable).parent / ".mimic-update" / "app.ready"
    if Path(ready_path) != expected or not expected.parent.is_dir():
        return
    try:
        pending = expected.with_suffix(".pending")
        pending.write_text(app_version, encoding="ascii")
        pending.replace(expected)
    except OSError as exc:
        log(f"無法回報更新啟動結果：{exc}")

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
                    if asset["name"] == "ChroLens_Mimic.zip" and asset.get("state") == "uploaded":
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
        extract_dir = None
        try:
            self.log(f"正在解壓縮: {zip_path}")
            
            extract_dir = tempfile.mkdtemp(prefix="extracted-", dir=os.path.dirname(zip_path))
            
            with zipfile.ZipFile(zip_path, 'r') as zip_ref:
                zip_ref.extractall(extract_dir)
            
            self.log(f"解壓縮完成: {extract_dir}")
            return extract_dir
            
        except Exception as e:
            if extract_dir is not None:
                shutil.rmtree(extract_dir, ignore_errors=True)
            self.log(f"解壓縮失敗: {e}")
            return None
    
    def apply_update(self, extract_dir: str, restart_after: bool = True,
                     expected_version: str = "", download_path: Optional[str] = None) -> bool:
        """Stage the runtime and wait for the installer to accept the handoff."""
        if restart_after and not re.fullmatch(r"[0-9]+(?:\.[0-9]+){2}", expected_version):
            self.log("缺少有效的更新版本，已停止安裝")
            return False
        stage = Path(self.app_dir) / ".mimic-update"
        try:
            source = self._find_update_source(extract_dir)
            if not source:
                self.log("更新套件缺少主程式或必要的執行依賴")
                return False
            stage.mkdir()
        except OSError as exc:
            self.log(f"無法建立更新暫存目錄：{exc}")
            return False

        worker = None
        try:
            shutil.copy2(Path(source) / "ChroLens_Mimic.exe", stage)
            shutil.copytree(Path(source) / "_internal", stage / "_internal")
            if not self._is_valid_update_source(stage):
                raise ValueError("更新暫存檔缺少必要執行依賴")

            if download_path:
                download_dir = Path(download_path).parent
                if not download_dir.name.startswith("chrolens_update_") or Path(extract_dir).parent != download_dir:
                    raise ValueError("更新下載目錄與解壓縮位置不符")
                shutil.rmtree(download_dir, ignore_errors=True)

            script_path = stage / "install.ps1"
            script_path.write_text(self._UPDATE_INSTALL_SCRIPT, encoding="utf-8-sig")
            powershell = os.path.join(
                os.environ.get("SystemRoot", r"C:\Windows"),
                "System32", "WindowsPowerShell", "v1.0", "powershell.exe",
            )
            command = [powershell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                       "-File", str(script_path), "-Target", self.app_dir, "-AppPid", str(os.getpid()),
                       "-RestartApp", str(int(restart_after))]
            if restart_after:
                command.extend(["-ExpectedVersion", expected_version])
            worker = subprocess.Popen(command, cwd=self.app_dir, creationflags=subprocess.CREATE_NO_WINDOW)
            worker_ready = stage / "worker.ready"
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline and worker.poll() is None:
                if worker_ready.is_file():
                    self.log("安裝程式已接手，待本次執行結束後安裝")
                    return True
                time.sleep(0.1)
            raise RuntimeError("安裝程式沒有回應，請查看 update_log.txt")
        except Exception as exc:
            if worker is not None and worker.poll() is None:
                worker.terminate()
                worker.wait()
            self.log(f"準備更新失敗：{exc}")
            shutil.rmtree(stage, ignore_errors=True)
            return False

    _UPDATE_INSTALL_SCRIPT = r"""
param(
    [Parameter(Mandatory=$true)][string]$Target,
    [Parameter(Mandatory=$true)][int]$AppPid,
    [int]$RestartApp = 1,
    [string]$ExpectedVersion
)
$ErrorActionPreference = 'Stop'
$log = Join-Path $Target 'update_log.txt'
$stage = $PSScriptRoot
$backup = Join-Path $stage 'backup'
$exe = Join-Path $Target 'ChroLens_Mimic.exe'
$names = @('_internal', 'ChroLens_Mimic.exe')
$saved = @()
$installed = @()
$keepBackup = $false
$appClosed = $false
$newApp = $null

function Write-UpdateLog([string]$Message) {
    Add-Content -LiteralPath $log -Value "[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] $Message" -ErrorAction SilentlyContinue
}

function Move-RuntimeItem([string]$Source, [string]$Destination) {
    for ($attempt = 0; $attempt -lt 8; $attempt++) {
        try {
            Move-Item -LiteralPath $Source -Destination $Destination -ErrorAction Stop
            return
        } catch {
            if ($attempt -eq 7) { throw }
            Start-Sleep -Milliseconds 250
        }
    }
}

if ([IO.Path]::GetFullPath($stage) -ne [IO.Path]::GetFullPath((Join-Path $Target '.mimic-update'))) {
    throw 'Unexpected update staging directory.'
}
try {
    $process = Get-Process -Id $AppPid
    if ($process.Path -ne $exe) { throw 'The waiting process does not match the installed EXE.' }
    [IO.File]::WriteAllText((Join-Path $stage 'worker.ready'), 'waiting')
    if (!$process.WaitForExit(45000)) { throw 'Mimic did not exit within 45 seconds.' }
    $appClosed = $true

    New-Item -ItemType Directory -Path $backup | Out-Null
    foreach ($name in $names) {
        $live = Join-Path $Target $name
        if (Test-Path -LiteralPath $live) {
            Move-RuntimeItem $live (Join-Path $backup $name)
            $saved += $name
        }
    }
    foreach ($name in $names) {
        Move-RuntimeItem (Join-Path $stage $name) (Join-Path $Target $name)
        $installed += $name
    }

    if ($RestartApp) {
        $ready = Join-Path $stage 'app.ready'
        $env:PYINSTALLER_RESET_ENVIRONMENT = '1'
        $env:MIMIC_UPDATE_READY_PATH = $ready
        try {
            $newApp = Start-Process -FilePath $exe -WorkingDirectory $Target -PassThru
        } finally {
            Remove-Item Env:\MIMIC_UPDATE_READY_PATH -ErrorAction SilentlyContinue
        }

        $timer = [Diagnostics.Stopwatch]::StartNew()
        while (!(Test-Path -LiteralPath $ready) -and $timer.Elapsed.TotalSeconds -lt 90 -and !$newApp.HasExited) {
            Start-Sleep -Milliseconds 200
        }
        if ($newApp.HasExited -or !(Test-Path -LiteralPath $ready) -or
            (Get-Content -LiteralPath $ready -Raw).Trim() -ne $ExpectedVersion) {
            throw "The installed application did not confirm startup as version $ExpectedVersion."
        }
    }
    Write-UpdateLog "Update completed. Version: $ExpectedVersion"
} catch {
    Write-UpdateLog "Update failed: $_"
    if ($appClosed) {
        try {
            if ($newApp -and !$newApp.HasExited) {
                $newApp.Kill()
                if (!$newApp.WaitForExit(5000)) { throw 'The failed launch could not be closed.' }
            }
            foreach ($name in $installed) {
                Move-RuntimeItem (Join-Path $Target $name) (Join-Path $stage $name)
            }
            foreach ($name in $saved) {
                Move-RuntimeItem (Join-Path $backup $name) (Join-Path $Target $name)
            }
            Write-UpdateLog 'Previous version restored.'
        } catch {
            $keepBackup = $true
            Write-UpdateLog "Rollback failed. Backup: $backup. $_"
        }
        if (!$keepBackup -and $RestartApp -and (Test-Path -LiteralPath $exe)) {
            $env:PYINSTALLER_RESET_ENVIRONMENT = '1'
            try {
                Start-Process -FilePath $exe -WorkingDirectory $Target
            } catch {
                Write-UpdateLog "Could not reopen the previous version: $_"
            }
        }
    }
    exit 1
} finally {
    if (!$keepBackup) {
        Remove-Item -LiteralPath $stage -Recurse -Force -ErrorAction SilentlyContinue
    }
}
"""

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
        from pathlib import Path

        root = Path(path)
        runtime = root / "_internal"
        required = (
            (root, "ChroLens_Mimic.exe"),
            (runtime, "python3??.dll"),
            (runtime, "base_library.zip"),
            (runtime / "numpy" / "_core", "_multiarray_umath*.pyd"),
            (runtime / "cv2", "cv2*.pyd"),
        )
        return all(any(file.is_file() and file.stat().st_size for file in directory.glob(pattern))
                   for directory, pattern in required)
    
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
