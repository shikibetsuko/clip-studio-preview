import sys
import os
import json
import time
import zipfile
import io
import sqlite3
import re
import shutil
import subprocess
import hashlib
import mmap
import tempfile
import ctypes
from ctypes import wintypes
from pathlib import Path
from PIL import Image
from PyQt5.QtWidgets import (
    QApplication, QWidget, QLabel, QPushButton, QFileDialog,
    QVBoxLayout, QHBoxLayout, QScrollArea, QMessageBox, QLineEdit,
    QDialog, QFormLayout, QGridLayout, QProgressDialog, QMenu
)
from PyQt5.QtGui import QPixmap, QImage
from PyQt5.QtCore import Qt, QRunnable, QThreadPool, pyqtSignal, QObject

########################################################
### スレッドで.clipファイルを読み込むクラス
########################################################

class ClipLoaderSignals(QObject):
    # 第1引数の int は「世代番号」＝この読み込みが何回目の load_clips かを表す通し番号
    finished = pyqtSignal(int)
    progress = pyqtSignal(int, object)

class ClipLoader(QRunnable):
    def __init__(self, folder, exe_path, generation):
        super().__init__()
        self.folder = folder
        self.exe_path = exe_path
        self.signals = ClipLoaderSignals()
        self.generation = generation  # 自分が何世代目の読み込みかを覚えておく
        self.cancelled = False        # True になったら途中でも読み込みをやめる

    # 新しいフォルダが開かれたとき、古い読み込みを止めるために呼ばれる
    def cancel(self):
        self.cancelled = True

    def run(self):
        clip_files = sorted(self.folder.glob("*.clip"), key=natural_key)
        subfolders = [f for f in self.folder.iterdir() if f.is_dir()]

        # フォルダを先に emit（表示順はお好みで）
        for folder in subfolders:
            if self.cancelled:
                return
            self.signals.progress.emit(self.generation, ("folder", folder, None))

        # ファイルを emit
        for clip in clip_files:
            if self.cancelled:
                return
            # ① まずキャッシュを確認（あれば .clip 本体を読まずに済むので高速）
            centered = load_cached_thumbnail(clip)
            if centered is None:
                # ② キャッシュがなければ .clip から抽出してキャッシュに保存
                preview = extract_preview(clip)
                if preview:
                    centered = center_image_on_white(preview, size=(160, 160))
                    save_cached_thumbnail(clip, centered)
            self.signals.progress.emit(self.generation, ("file", clip, centered))

        self.signals.finished.emit(self.generation)

########################################################
### 以下関数とクラス
########################################################

SETTINGS_FILE = "settings.json"
HISTORY_FILE = "history.json"
CACHE_DIR = Path("thumb_cache")  # サムネイル画像の保存場所

# サムネイル1枚の大きさ（列数の自動計算にも使う）
ITEM_WIDTH = 160
ITEM_HEIGHT = 215
GRID_SPACING = 10
GRID_MARGIN = 10


# Windowsエクスプローラーの「プロパティ」画面を開く関数
# ShellExecuteExW というWindowsの機能を ctypes（＝PythonからWindowsの
# 内部機能を直接呼び出す標準ライブラリ）経由で使う
def show_file_properties(file_path):
    SEE_MASK_INVOKEIDLIST = 0x0000000C

    class SHELLEXECUTEINFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("fMask", ctypes.c_ulong),
            ("hwnd", wintypes.HWND),
            ("lpVerb", wintypes.LPCWSTR),
            ("lpFile", wintypes.LPCWSTR),
            ("lpParameters", wintypes.LPCWSTR),
            ("lpDirectory", wintypes.LPCWSTR),
            ("nShow", ctypes.c_int),
            ("hInstApp", wintypes.HINSTANCE),
            ("lpIDList", ctypes.c_void_p),
            ("lpClass", wintypes.LPCWSTR),
            ("hkeyClass", wintypes.HKEY),
            ("dwHotKey", wintypes.DWORD),
            ("hIconOrMonitor", wintypes.HANDLE),
            ("hProcess", wintypes.HANDLE),
        ]

    sei = SHELLEXECUTEINFO()
    sei.cbSize = ctypes.sizeof(sei)
    sei.fMask = SEE_MASK_INVOKEIDLIST
    sei.lpVerb = "properties"
    sei.lpFile = str(file_path)
    sei.nShow = 1
    if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(sei)):
        QMessageBox.warning(None, "エラー", "プロパティ画面を開けませんでした")


# ファイルの更新日時を「2026/08/04 15:30」の形式で返す関数
def format_mtime(file_path):
    try:
        return time.strftime("%Y/%m/%d %H:%M", time.localtime(Path(file_path).stat().st_mtime))
    except OSError:
        return ""


# .clipファイルごとのキャッシュファイルの場所を決める関数
# （ファイルのフルパスをハッシュ化＝短い固有の文字列に変換して名前にする）
def cache_path_for(clip_path):
    key = hashlib.md5(str(Path(clip_path).resolve()).encode("utf-8")).hexdigest()
    return CACHE_DIR / f"{key}.png"


# キャッシュ済みサムネイルを読み込む関数
# .clip本体が更新されていたらキャッシュは古いとみなして使わない
def load_cached_thumbnail(clip_path):
    cache_file = cache_path_for(clip_path)
    try:
        if cache_file.exists() and cache_file.stat().st_mtime >= clip_path.stat().st_mtime:
            return Image.open(cache_file).convert("RGBA")
    except Exception:
        pass
    return None


# 作ったサムネイルをキャッシュとして保存する関数
def save_cached_thumbnail(clip_path, pil_img):
    try:
        CACHE_DIR.mkdir(exist_ok=True)
        pil_img.save(cache_path_for(clip_path), "PNG")
    except Exception as e:
        print(f"キャッシュ保存失敗: {e}")

# ファイル名から数値を抽出して並べるキーを生成
def natural_key(path):
    name = path.name
    return [int(text) if text.isdigit() else text.lower() for text in re.split(r'(\d+)', name)]

# 設定ファイル(settings.json)を読み込む関数
def load_settings():
    if Path(SETTINGS_FILE).exists():
        with open(SETTINGS_FILE, "r") as f:
            return json.load(f)  # JSON形式で読み込んで辞書として返す
    return {} # ファイルがなければ空の辞書を返す

# 設定情報を保存する関数（ClipStudioの実行ファイルパスなど）
def save_settings(data):
    with open(SETTINGS_FILE, "w") as f:
        json.dump(data, f)  # 辞書をJSON形式で保存

# 最近開いた.clipファイルの履歴を保存する関数
def add_to_history(file_path):
    try:
        with open(HISTORY_FILE, "r") as f:
            history = json.load(f) # 履歴を読み込む
    except:
        history = []

    # 新しい履歴を先頭に追加
    history.insert(0, {"path": file_path, "timestamp": time.time()})
    history = history[:10] # 最大10件までに制限
    with open(HISTORY_FILE, "w") as f: # 履歴を保存

        json.dump(history, f)

# ClipStudioで.clipファイルを開く関数
def open_in_clipstudio(file_path, exe_path):
    if not confirm_open(file_path):
        return
    try:
        subprocess.Popen([exe_path, file_path])
        add_to_history(file_path)
    except Exception as e:
        QMessageBox.warning(None, "起動失敗", f"ClipStudioの起動に失敗しました:\n{e}")

# ファイルを開く前に確認ダイアログを表示
def confirm_open(file_path):
    reply = QMessageBox.question(None, "確認", f"{file_path} を開きますか？",
                                 QMessageBox.Yes | QMessageBox.No)
    return reply == QMessageBox.Yes


# .clipファイルからpreview.pngを抽出してPIL画像として返す
def extract_preview(clip_path):
    try:
        with zipfile.ZipFile(clip_path, 'r') as zip_ref:
            for name in zip_ref.namelist():
                if "preview.png" in name or "thumbnail.png" in name:
                    data = zip_ref.read(name)
                    return Image.open(io.BytesIO(data))
    except zipfile.BadZipFile:
        pass  # ZIP形式でなければ無視

    # ② SQLite形式で試す
    # mmap（＝ファイルを丸ごとメモリへコピーせず、必要な部分だけ覗ける仕組み）で
    # SQLiteセクションの開始位置を探す
    temp_path = None
    try:
        with open(clip_path, "rb") as f:
            with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
                index = mm.find(b"SQLite format 3")
                if index == -1:
                    print(f"{clip_path} にSQLiteセクションが見つかりません")
                    return None

                # SQLiteセクションだけを一時ファイルへ書き出す
                with tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False) as tmp:
                    temp_path = tmp.name
                    tmp.write(mm[index:])

        conn = sqlite3.connect(temp_path)
        cursor = conn.cursor()
        cursor.execute("SELECT ImageData FROM CanvasPreview")
        row = cursor.fetchone()
        cursor.close()
        conn.close()

        if row:
            # PILで読み込む
            return Image.open(io.BytesIO(row[0]))
        else:
            print(f"{clip_path} にプレビュー画像が見つかりません")
            return None

    except Exception as e:
        print(f"SQLite抽出失敗: {e}")
        return None
    finally:
        # 一時ファイルの後始末
        if temp_path:
            try:
                os.remove(temp_path)
            except OSError:
                pass
    
def center_image_on_white(pil_img, size=(160, 160)):
    # 元画像をキャンバスサイズに合わせて縮小（アスペクト比維持）
    img_w, img_h = pil_img.size
    canvas_w, canvas_h = size

    scale = min(canvas_w / img_w, canvas_h / img_h)
    new_w = int(img_w * scale)
    new_h = int(img_h * scale)
    resized_img = pil_img.resize((new_w, new_h), Image.LANCZOS)

    # 白背景のキャンバスを作成
    canvas = Image.new("RGBA", size, (255, 255, 255, 255))

    # 中央に配置する座標
    x = (canvas_w - new_w) // 2
    y = (canvas_h - new_h) // 2

    # キャンバスに貼り付け
    canvas.paste(resized_img, (x, y), resized_img if resized_img.mode == "RGBA" else None)
    return canvas

def pil_to_qpixmap(pil_img):
    pil_img = pil_img.convert("RGBA")
    data = pil_img.tobytes("raw", "RGBA")
    qimg = QImage(data, pil_img.width, pil_img.height, QImage.Format_RGBA8888)
    return QPixmap.fromImage(qimg)

class ClickableImage(QLabel):
    def __init__(self, file_path, exe_path):
        super().__init__()
        self.file_path = file_path
        self.exe_path = exe_path

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            open_in_clipstudio(str(self.file_path), self.exe_path)

class FolderThumbnail(QWidget):
    def __init__(self, folder_path, callback):
        super().__init__()
        self.folder_path = folder_path
        self.callback = callback
        self.size = (160, 160)

        layout = QVBoxLayout()
        layout.setSpacing(4)
        layout.setContentsMargins(0, 0, 0, 0)

        # フォルダ画像を表示するラベル
        image_label = QLabel()
        pixmap = QPixmap("folder_icon.png").scaled(
            *self.size, Qt.KeepAspectRatio, Qt.SmoothTransformation
        )
        image_label.setPixmap(pixmap)
        image_label.setFixedSize(*self.size)
        image_label.setAlignment(Qt.AlignCenter)

        # フォルダ名ラベル
        name_label = QLabel(folder_path.name)
        name_label.setAlignment(Qt.AlignCenter)
        name_label.setWordWrap(True)
        name_label.setStyleSheet("font-size: 13px; font-weight: bold; color: #333; border: none;")
        name_label.setAttribute(Qt.WA_TransparentForMouseEvents)

        layout.addWidget(image_label)
        layout.addWidget(name_label)
        self.setLayout(layout)
        self.setFixedSize(ITEM_WIDTH, ITEM_HEIGHT)

        # 自作ウィジェットで背景・枠線のスタイルを描画するために必要な設定
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet("""
            FolderThumbnail {
                background-color: white;
                border: 1px solid #ccc;
                border-radius: 8px;
            }
            FolderThumbnail:hover {
                background-color: #e0e0e0;
                border: 2px solid #666;
            }
        """)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.callback(self.folder_path)


# 1つの.clipファイルをサムネイルとして表示するラベル
class ClipItem(QWidget):
    def __init__(self, file_path, exe_path, centered_img=None):
        super().__init__()
        self.file_path = file_path
        self.exe_path = exe_path
        self.size = (160, 160)

        layout = QVBoxLayout()
        layout.setSpacing(2)
        layout.setContentsMargins(0, 0, 0, 4)

        # プレビュー画像（クリック可能）
        image_label = ClickableImage(file_path, exe_path)
        image_label.setFixedSize(*self.size)
        image_label.setAlignment(Qt.AlignCenter)

        if centered_img:
            pixmap = pil_to_qpixmap(centered_img)
            image_label.setPixmap(pixmap)
        else:
            image_label.setText("No Preview")

        # ファイル名ラベル（クリック不可）
        name_label = QLabel(file_path.name)
        name_label.setAlignment(Qt.AlignCenter)
        name_label.setWordWrap(True)
        name_label.setStyleSheet("font-size: 13px; font-weight: bold; color: #333; border: none;")
        name_label.setAttribute(Qt.WA_TransparentForMouseEvents)

        # 更新日時ラベル（クリック不可）
        date_label = QLabel(format_mtime(file_path))
        date_label.setAlignment(Qt.AlignCenter)
        date_label.setStyleSheet("font-size: 10px; color: #888; border: none;")
        date_label.setAttribute(Qt.WA_TransparentForMouseEvents)

        layout.addWidget(image_label)
        layout.addWidget(name_label)
        layout.addWidget(date_label)
        self.setLayout(layout)
        self.setFixedSize(ITEM_WIDTH, ITEM_HEIGHT)

        # 自作ウィジェットで背景・枠線のスタイルを描画するために必要な設定
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet("""
            ClipItem {
                background-color: white;
                border: 1px solid #ccc;
                border-radius: 8px;
            }
            ClipItem:hover {
                background-color: #e0e0e0;
                border: 2px solid #666;
            }
        """)

    # 右クリックでメニューを表示する（Qtが自動で呼んでくれるイベント関数）
    def contextMenuEvent(self, event):
        menu = QMenu(self)
        prop_action = menu.addAction("プロパティ")
        action = menu.exec_(event.globalPos())
        if action == prop_action:
            show_file_properties(self.file_path)

# 設定ダイアログ
class SettingsDialog(QDialog):
    def __init__(self, current_path):
        super().__init__()
        self.setWindowTitle("設定")
        self.layout = QFormLayout()
        self.path_input = QLineEdit(current_path)
        self.browse_btn = QPushButton("参照")
        self.browse_btn.clicked.connect(self.browse)
        hbox = QHBoxLayout()
        hbox.addWidget(self.path_input)
        hbox.addWidget(self.browse_btn)
        self.layout.addRow("ClipStudio実行ファイル:", hbox)
        self.save_btn = QPushButton("保存")
        self.save_btn.clicked.connect(self.accept)
        self.layout.addWidget(self.save_btn)
        self.setLayout(self.layout)

    # 参照ボタンがクリックされたときにファイルダイアログを開く
    def browse(self):
        path, _ = QFileDialog.getOpenFileName(self, "ClipStudio実行ファイルを選択")
        if path:
            self.path_input.setText(path)

    # 保存ボタンがクリックされたときに実行ファイルパスを取得
    def get_path(self):
        return self.path_input.text()

# メインウィンドウ
class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        # 履歴スタックの初期化
        self.folder_history = []
        self.history_index = -1

        # 表示中のサムネイル一覧（列数が変わったとき並べ直すために保持）
        self.thumb_items = []
        self._last_columns = None

        # 読み込みの世代番号（load_clips のたびに +1 して、古い読み込みの結果を見分ける）
        self.load_generation = 0
        self.current_loader = None

        # ウィンドウ設定
        self.setWindowTitle("ClipStudio作品ビューア")
        self.settings = load_settings()
        self.exe_path = self.settings.get("clipstudio_path", "")
        self.layout = QVBoxLayout()
        self.thread_pool = QThreadPool()
        self.setAcceptDrops(True)

        # 上部ボタンバー
        self.folder_btn = QPushButton("フォルダ選択")
        self.folder_btn.clicked.connect(self.select_folder)
        self.settings_btn = QPushButton("設定")
        self.settings_btn.clicked.connect(self.open_settings)

        # 戻る/進むボタン（self. を付けて保持し、後から有効/無効を切り替えられるようにする）
        self.back_button = QPushButton("← 戻る")
        self.forward_button = QPushButton("進む →")
        self.back_button.clicked.connect(self.go_back)
        self.forward_button.clicked.connect(self.go_forward)
        self.back_button.setEnabled(False)     # 起動直後は戻れない
        self.forward_button.setEnabled(False)  # 起動直後は進めない

        top_bar = QHBoxLayout()
        top_bar.addWidget(self.folder_btn)
        top_bar.addWidget(self.settings_btn)
        top_bar.addWidget(self.back_button)
        top_bar.addWidget(self.forward_button)
        self.layout.addLayout(top_bar)


        # スクロール領域とグリッドレイアウト
        self.scroll_area = QScrollArea()
        self.scroll_widget = QWidget()
        self.scroll_layout = QGridLayout()
        self.scroll_layout.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.scroll_layout.setSpacing(10)
        self.scroll_layout.setContentsMargins(10, 10, 10, 10)
        self.scroll_widget.setLayout(self.scroll_layout)
        self.scroll_area.setWidget(self.scroll_widget)
        self.scroll_area.setWidgetResizable(True)
        self.layout.addWidget(self.scroll_area)

        self.setLayout(self.layout)
        # 最後に開いたフォルダを自動で読み込む
        last_folder = self.settings.get("last_folder")
        if last_folder and Path(last_folder).exists():
            self.load_clips(Path(last_folder))

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            
    def dropEvent(self, event):
        urls = event.mimeData().urls()
        if not urls:
            return
            
        any_dropped = False
        for url in urls:
            file_path = Path(url.toLocalFile())
            if file_path.is_file() and file_path.suffix.lower() == ".clip":
                self.handle_dropped_file(file_path, update_view=False)
                any_dropped = True
                
        if any_dropped:
            folder = Path(self.settings.get("last_folder", ""))
            if folder.exists():
                self.load_clips(folder)

    def handle_dropped_file(self, file_path, update_view=True):
        folder = Path(self.settings.get("last_folder", ""))
        if not folder.exists():
            return

        # 既存ファイルから最大番号を取得
        existing = folder.glob("イラスト*.clip")
        numbers = []
        for f in existing:
            match = re.search(r"イラスト(\d+)", f.stem)
            if match:
                numbers.append(int(match.group(1)))
        next_num = max(numbers, default=0) + 1

        # 新しいファイル名を生成
        new_name = f"イラスト{next_num}.clip"
        new_path = folder / new_name

        # ファイルを保存（コピー）
        shutil.copy(file_path, new_path)

        # 表示を更新
        if update_view:
            self.load_clips(folder)

# スレッドで.clipファイルを読み込んでUIに追加
    def load_clips(self, folder, from_history=False):
        # 既にダイアログがあれば閉じておく（念のため）
        if hasattr(self, "progress_dialog") and self.progress_dialog:
            self.progress_dialog.close()

        if not from_history:
            # 新しい履歴として追加
            # （「進む」で行ける未来の履歴は捨てる＝エクスプローラーと同じ動き）
            self.folder_history = self.folder_history[:self.history_index + 1]
            self.folder_history.append(folder)
            self.history_index += 1

        self.update_nav_buttons()
        self.clear_thumbnails()

        # 読み込み中ダイアログを表示
        self.progress_dialog = QProgressDialog("読み込み中...", None, 0, 0, self)
        self.progress_dialog.setWindowTitle("読み込み中")
        self.progress_dialog.setWindowModality(Qt.ApplicationModal)
        self.progress_dialog.setCancelButton(None)
        self.progress_dialog.show()
        QApplication.processEvents()

        self.scroll_widget.setUpdatesEnabled(False)

        # 世代を1つ進め、前の読み込みが残っていたらキャンセルする
        # （キャンセルしても瞬時には止まらないので、届いた結果は世代番号で選別する）
        self.load_generation += 1
        if self.current_loader:
            self.current_loader.cancel()

        loader = ClipLoader(folder, self.exe_path, self.load_generation)
        loader.signals.progress.connect(self.add_clip_item)
        loader.signals.finished.connect(self.finish_loading)
        self.current_loader = loader
        self.thread_pool.start(loader)

    def go_back(self):
        if self.history_index > 0:
            self.history_index -= 1
            self.load_clips(self.folder_history[self.history_index], from_history=True)

    def go_forward(self):
        if self.history_index < len(self.folder_history) - 1:
            self.history_index += 1
            self.load_clips(self.folder_history[self.history_index], from_history=True)

    # 履歴の位置に応じて「戻る/進む」ボタンの有効・無効を切り替える
    def update_nav_buttons(self):
        self.back_button.setEnabled(self.history_index > 0)
        self.forward_button.setEnabled(self.history_index < len(self.folder_history) - 1)

# フォルダ選択ボタンがクリックされたときにフォルダダイアログを開く
    def select_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "フォルダを選択")
        if folder:
            self.settings["last_folder"] = folder  # ← 保存！
            save_settings(self.settings)
            self.load_clips(Path(folder))

# 読み込み完了時にダイアログを閉じる
    def finish_loading(self, generation):
        # 古い世代の「完了」通知なら無視する（新しい読み込みのダイアログを誤って閉じないため）
        if generation != self.load_generation:
            return
        if hasattr(self, "progress_dialog") and self.progress_dialog:
            self.progress_dialog.close()
            self.progress_dialog = None
        self.scroll_widget.setUpdatesEnabled(True)
        # 読み込み中にウィンドウ幅が変わっていた場合に備えて並べ直す
        self.relayout_thumbnails(force=True)

# 読み込んだサムネイルを1枚ずつグリッドに追加する関数
    def add_clip_item(self, generation, item):
        # 古い世代（＝前に開いていたフォルダ）のサムネイルが混ざらないように無視する
        if generation != self.load_generation:
            return
        if len(item) == 3:
            kind, path, img = item
        else:
            kind, path = item
            img = None

        if kind == "file":
            thumb = ClipItem(path, self.exe_path, img)
        elif kind == "folder":
            thumb = FolderThumbnail(path, callback=self.load_clips)

        # ウィンドウ幅から計算した列数で配置する
        columns = self.current_columns()
        index = len(self.thumb_items)
        self.thumb_items.append(thumb)
        self.scroll_layout.addWidget(thumb, index // columns, index % columns)

    # 今のウィンドウ幅に収まる列数を計算する関数
    def current_columns(self):
        usable = self.scroll_area.viewport().width() - GRID_MARGIN * 2
        return max(1, (usable + GRID_SPACING) // (ITEM_WIDTH + GRID_SPACING))

    # 列数が変わっていたら、サムネイルを新しい列数で並べ直す関数
    def relayout_thumbnails(self, force=False):
        columns = self.current_columns()
        if not force and columns == self._last_columns:
            return
        self._last_columns = columns

        # レイアウトから外して（削除はしない）、新しい位置に置き直す
        while self.scroll_layout.count():
            self.scroll_layout.takeAt(0)
        for i, widget in enumerate(self.thumb_items):
            self.scroll_layout.addWidget(widget, i // columns, i % columns)

    # ウィンドウサイズが変わるとQtが自動で呼んでくれるイベント関数
    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.relayout_thumbnails()

# サムネイルをクリアする関数
    def clear_thumbnails(self):
        self.thumb_items = []
        while self.scroll_layout.count():
            item = self.scroll_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()

# 設定ボタンがクリックされたときに設定ダイアログを開く
    def open_settings(self):
        dialog = SettingsDialog(self.exe_path)
        if dialog.exec_():
            self.exe_path = dialog.get_path()
            self.settings["clipstudio_path"] = self.exe_path
            save_settings(self.settings)

# アプリケーションのエントリーポイント
if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = MainWindow()
    window.resize(1000, 600)
    window.show()
    sys.exit(app.exec_())