# ChroLens Mimic

Windows の操作を記録し、編集して、繰り返し実行できます。マウス・キーボードマクロ、画像照合、OCR を使って日常の定型作業を自動化するツールです。

[![最新リリース](https://img.shields.io/github/v/release/Lucienwooo/ChroLens-Mimic?label=release)](https://github.com/Lucienwooo/ChroLens-Mimic/releases/latest)

[Windows 版をダウンロード](https://github.com/Lucienwooo/ChroLens-Mimic/releases/latest) · [公式サイト](https://lucienwooo.github.io/ChroLens-Mimic/) · [Discord](https://discord.gg/72Kbs4WPPn)

[English](README.md) · [繁體中文](README.zh-TW.md) · **日本語**

![ChroLens Mimic 2.9.1 の日本語メインウィンドウ](pic/clm2.9.1-ja.png)

## はじめに

1. [GitHub Releases](https://github.com/Lucienwooo/ChroLens-Mimic/releases/latest) から Windows 用 ZIP をダウンロードし、すべて展開します。
2. 展開先の `ChroLens_Mimic.exe` を起動します。`_internal` フォルダーは実行ファイルと同じ場所に置いてください。
3. テスト用の文書や自分で管理するアプリを開き、短い操作を記録して停止し、一度再生します。ホットキーや繰り返し回数は Mimic で設定できます。

更新で展開先を入れ替える前に、スクリプト、画像ライブラリ、設定をバックアップしてください。

## 主な機能

| 機能 | できること |
| --- | --- |
| 操作の記録と再生 | マウスやキーボードの操作を記録し、再生速度や回数を調整してホットキーで実行します。 |
| 手順の編集 | コマンドエディターで記録を手直しし、待機、ループ、条件分岐を追加できます。 |
| 画面に応じた処理 | 保存した画像を画面と照合したり、OCR で文字を読み取ったりして、次の処理を決めます。 |
| スクリプトの整理 | サブフォルダーの画像を再利用し、複数のスクリプトを再生キューにまとめられます。 |

たとえば、テスト用フォームの入力操作を記録し、指定した画面が表示されてから次へ進むように、画像の表示を待つコマンドを追加できます。

## ドキュメントとサポート

- [コマンドリファレンス](COMMAND_SYNTAX.md)
- [キーボードとホットキーのガイド](KEYBOARD_GUIDE.md)
- [不具合を報告する](https://github.com/Lucienwooo/ChroLens-Mimic/issues) ときは、アプリのバージョン、Windows の表示倍率、再現手順を添えてください。

役に立ったら、[GitHub で Star を付ける](https://github.com/Lucienwooo/ChroLens-Mimic)か、[Ko-fi で開発を支援](https://ko-fi.com/B0B51FBVA8)していただけるとうれしいです。

## GitHub スター数の推移

<a href="https://www.star-history.com/#Lucienwooo/ChroLens-Mimic&amp;Date">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=lucienwooo%2Fchrolens-mimic&amp;type=Date&amp;theme=dark">
    <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/svg?repos=lucienwooo%2Fchrolens-mimic&amp;type=Date">
    <img alt="ChroLens Mimic の GitHub スター数の推移を示すグラフ" src="https://api.star-history.com/svg?repos=lucienwooo%2Fchrolens-mimic&amp;type=Date">
  </picture>
</a>

## ライセンス

利用条件は [LICENSE](LICENSE) をご覧ください。
