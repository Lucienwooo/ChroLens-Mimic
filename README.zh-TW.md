# ChroLens Mimic

錄製、編輯並重播 Windows 工作流程。用鍵鼠巨集、圖片辨識及 OCR 處理日常重複操作。

[![最新版本](https://img.shields.io/github/v/release/Lucienwooo/ChroLens-Mimic?label=release)](https://github.com/Lucienwooo/ChroLens-Mimic/releases/latest)

[下載 Windows 版](https://github.com/Lucienwooo/ChroLens-Mimic/releases/latest) · [專案網站](https://lucienwooo.github.io/ChroLens-Mimic/) · [Discord](https://discord.gg/72Kbs4WPPn)

[English](README.md) · **繁體中文** · [日本語](README.ja.md)

![ChroLens Mimic 2.9.1 繁體中文主視窗](pic/clm2.9.1-zh-tw.png)

## 快速上手

1. 從 [GitHub Releases](https://github.com/Lucienwooo/ChroLens-Mimic/releases/latest) 下載 Windows ZIP，完整解壓縮。
2. 從解壓縮的資料夾開啟 `ChroLens_Mimic.exe`，將 `_internal` 保留在同一層。
3. 開啟測試文件或你管理的應用程式，錄一小段操作、停止錄製，再重播一次。快捷鍵與重複次數可在 Mimic 裡調整。

更換安裝資料夾前，請先備份腳本、圖庫和設定。

## 主要功能

| 功能 | 使用方式 |
| --- | --- |
| 錄製與播放 | 記錄鍵盤和滑鼠操作，調整播放速度或次數，透過快捷鍵執行腳本。 |
| 編輯工作流程 | 在指令編輯器微調錄製內容，加入等待、迴圈或條件分支。 |
| 依畫面判斷 | 以儲存的圖片比對畫面，或用 OCR 讀取文字，決定腳本接下來怎麼做。 |
| 整理腳本 | 重用子資料夾裡的圖片，把多份腳本排成播放佇列。 |

例如，可以先錄下測試表單的幾個操作，再加一個等待圖片的指令，讓腳本等指定畫面出現才繼續。

## 文件與支援

- [指令語法](COMMAND_SYNTAX.md)
- [鍵盤與快捷鍵指南](KEYBOARD_GUIDE.md)
- [回報問題](https://github.com/Lucienwooo/ChroLens-Mimic/issues) 時，請附上程式版本、Windows 縮放比例與重現步驟。

如果 Mimic 幫你省下時間，歡迎到 [GitHub 按 Star](https://github.com/Lucienwooo/ChroLens-Mimic)，也可以在 [Ko-fi 支持開發](https://ko-fi.com/B0B51FBVA8)。

## GitHub 星數走勢

<a href="https://www.star-history.com/#Lucienwooo/ChroLens-Mimic&amp;Date">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=lucienwooo%2Fchrolens-mimic&amp;type=Date&amp;theme=dark">
    <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/svg?repos=lucienwooo%2Fchrolens-mimic&amp;type=Date">
    <img alt="ChroLens Mimic 的 GitHub 星數走勢圖" src="https://api.star-history.com/svg?repos=lucienwooo%2Fchrolens-mimic&amp;type=Date">
  </picture>
</a>

## 授權

授權條款請見 [LICENSE](LICENSE)。
