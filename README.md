# ClipStudio作品ビューア (Clipstudio-preview)

CLIP STUDIO PAINT の作品ファイル(`.clip`)を、サムネイル付きで一覧表示できる Windows 向けデスクトップツールです。
エクスプローラーでは中身が見えない `.clip` ファイルを、絵を見ながら管理できます。

## 主な機能

| 機能 | 説明 |
|---|---|
| サムネイル一覧表示 | 指定フォルダ内の `.clip` ファイルのプレビュー画像をグリッド表示します |
| フォルダ移動 | サブフォルダをダブルクリックで移動できます |
| 戻る / 進む | エクスプローラーと同じように閲覧履歴を行き来できます(移動できないときはボタンが無効になります) |
| ダブルクリックで起動 | サムネイルをダブルクリックすると CLIP STUDIO PAINT でそのファイルを開きます |
| ドラッグ&ドロップで自動採番 | `.clip` ファイルをウィンドウへドロップすると「イラスト◯◯.clip」(◯◯は既存の最大番号+1)という名前で管理フォルダへコピーされます |
| サムネイルキャッシュ | 一度表示したサムネイルは `thumb_cache/` に保存され、2回目以降の表示が高速になります |

## 動作環境

- Windows 10 / 11
- Python 3.9 以上
- CLIP STUDIO PAINT がインストールされていること(ファイルを開く機能を使う場合)

## インストール

```bash
git clone https://github.com/<あなたのユーザー名>/Clipstudio-preview.git
cd Clipstudio-preview
pip install -r requirements.txt
```

## 使い方

1. 起動します。

   ```bash
   python clipstudiopreview.py
   ```

2. **初回設定**: 「設定」ボタンから CLIP STUDIO PAINT の実行ファイル(`CLIPStudioPaint.exe`)の場所を指定します。
   (例: `C:\Program Files\CELSYS\CLIP STUDIO 1.5\CLIP STUDIO PAINT\CLIPStudioPaint.exe`)
3. 「フォルダ選択」ボタンで `.clip` ファイルが入っているフォルダを選びます。
4. サムネイルが一覧表示されます。
   - **ダブルクリック** → CLIP STUDIO PAINT でファイルを開く(確認ダイアログあり)
   - **フォルダをダブルクリック** → そのフォルダへ移動
   - **← 戻る / 進む →** → 閲覧履歴を移動
5. 新しい `.clip` ファイルをウィンドウへ**ドラッグ&ドロップ**すると、
   「イラスト◯◯.clip」という連番の名前で現在の管理フォルダへコピーされます。

## 生成されるファイル

ツールが動作中に自動で作るファイルです(リポジトリには含まれません)。

| ファイル/フォルダ | 役割 |
|---|---|
| `settings.json` | CLIP STUDIO のパスと最後に開いたフォルダを記憶 |
| `history.json` | 最近開いたファイルの履歴(最大10件) |
| `thumb_cache/` | サムネイル画像のキャッシュ |

サムネイルの表示がおかしくなった場合は、`thumb_cache/` フォルダを削除すれば再生成されます。

## ドキュメント

- [設計書](docs/DESIGN.md) — どんな構成で、なぜその設計にしたか
- [教育用説明書](docs/LEARNING.md) — コードリーディングのためのガイド

## ライセンス

未設定(公開時に MIT License などの追加を推奨)
