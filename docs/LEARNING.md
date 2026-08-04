# 教育用説明書 — コードリーディングガイド

このドキュメントは `clipstudiopreview.py` を読んで学ぶためのガイドです。
イラスト制作にたとえながら、初心者向けに説明します。

## 0. まず全体像をつかむ

このアプリを「画廊(ギャラリー)」にたとえると:

| コード上の登場人物 | 画廊でいうと |
|---|---|
| `MainWindow` | 画廊の建物そのもの |
| `ClipItem` | 額縁に入った 1 枚の絵 |
| `FolderThumbnail` | 別の展示室への扉 |
| `ClipLoader` | 倉庫から絵を運んでくる裏方スタッフ |
| `thumb_cache/` | 絵の「複製画」置き場(本物より軽い) |

## 1. クラスとインスタンス化

```python
window = MainWindow()
```

`MainWindow` は**設計図**(クラス)で、`MainWindow()` と括弧を付けて呼ぶと
**実体**(インスタンス)が 1 つ作られます。
イラストでいえば「キャラクターデザイン設定画」がクラスで、
その設定画を見て実際に描いた 1 枚の絵がインスタンスです。

`ClipItem` はファイルの数だけインスタンス化されます。
同じ額縁(デザイン)で、中の絵(`file_path`)だけが違う、というわけです。

## 2. リストと辞書の実例

このコードには、あなたが学びたい「リスト」と「辞書」の実用例が両方あります。

### リスト = 順番のある棚 (`folder_history`)

```python
self.folder_history = []          # 空の棚を用意
self.folder_history.append(folder) # 棚の右端に追加
self.folder_history[self.history_index]  # ◯番目を取り出す
self.folder_history[:self.history_index + 1]  # 先頭〜現在位置まで切り取る(スライス)
```

「戻る/進む」は、この棚の上で**しおり(`history_index`)を左右に動かしているだけ**です。
音楽でいえば、プレイリスト(リスト)と「今何曲目か」(インデックス)の関係です。

### 辞書 = ラベル付きの引き出し (`settings`)

```python
self.settings = {"clipstudio_path": "C:/...", "last_folder": "C:/..."}
self.settings.get("last_folder")   # ラベルで取り出す(なければ None)
self.settings["last_folder"] = folder  # ラベルを付けてしまう
```

リストは「順番」で取り出し、辞書は「名前(キー)」で取り出す。
これが 2 つの一番大きな違いです。

## 3. シグナルとスロット(Qt 流の連絡方法)

```python
self.back_button.clicked.connect(self.go_back)
```

これは「ボタンがクリックされたら `go_back` を呼んでね」という**予約**です。
音楽にたとえると、指揮者(Qt)が「この合図(シグナル)が出たら、
あなた(スロット=関数)が演奏を始めてください」と決めておく感じです。

裏方スレッドの `ClipLoader` も同じ仕組みで UI と連絡します:

```python
loader.signals.progress.connect(self.add_clip_item)  # 1枚できるたびに追加
loader.signals.finished.connect(self.finish_loading) # 全部終わったら通知
```

**なぜ直接呼ばずにシグナルを使うのか?**
別スレッドから UI 部品を直接いじると壊れることがあるためです。
シグナル経由なら Qt が安全に UI スレッドへ橋渡ししてくれます。

## 4. 高速化のポイント: キャッシュ

修正前は、フォルダを開くたびに全 `.clip` ファイル(1つ数十MBもある)を
解析し直していました。ラフから毎回描き直しているようなものです。

修正後の流れ:

```
サムネイルが欲しい
  ├─ 複製画置き場(thumb_cache)にある? ── ある → それを使う(速い!)
  └─ ない → .clip を解析して作る → 複製画置き場に保存しておく
```

該当コードは `ClipLoader.run()` の中です:

```python
centered = load_cached_thumbnail(clip)   # ① まずキャッシュ確認
if centered is None:
    preview = extract_preview(clip)      # ② なければ本体から抽出
    if preview:
        centered = center_image_on_white(preview, size=(160, 160))
        save_cached_thumbnail(clip, centered)  # ③ 次回のために保存
```

**鮮度チェック**にも注目してください(`load_cached_thumbnail` 内):

```python
if cache_file.stat().st_mtime >= clip_path.stat().st_mtime:
```

`st_mtime` は「最終更新日時」。複製画が本物より新しいときだけ使う、
つまり絵を描き直したらサムネイルも作り直す、という仕組みです。

## 5. `.clip` ファイルの中身を覗く技術

`.clip` ファイルは実は「独自ヘッダ + SQLite データベース」という構造です。
SQLite とは、1 ファイルで完結する小さなデータベースのことです。

```python
index = mm.find(b"SQLite format 3")
```

`SQLite format 3` という文字列(マジックバイト=形式の目印)を探して、
そこから後ろだけを取り出せばデータベースとして開けます。
画集の途中に挟まった「奥付ページ」を目次を使わずに探すイメージです。

`mmap` を使っているのは、巨大なファイルを丸ごとメモリに読み込まずに
中身を探せるからです(これも軽量化の 1 つ)。

## 6. 自分で改造してみよう(練習課題)

1. **易**: サムネイルのサイズを 160×160 から 200×200 に変えてみる
   (ヒント: `size=(160, 160)` を検索)
2. **中**: 履歴の最大件数を 10 件から 20 件に変えてみる
   (ヒント: `history[:10]`)
3. **中**: 列数 5 を設定ファイルから変えられるようにしてみる
   (ヒント: `columns = 5` と `settings` 辞書を組み合わせる)
4. **難**: 「↑ 上のフォルダへ」ボタンを追加してみる
   (ヒント: `Path` オブジェクトの `.parent` が親フォルダを返します)
