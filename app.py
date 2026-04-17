#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import QEvent, QTimer, Qt, QUrl
from PySide6.QtGui import QAction
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtPdf import QPdfDocument
from PySide6.QtPdfWidgets import QPdfView
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QPushButton,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

SUPPORTED_EXTENSIONS = {".pdf", ".mp4"}


@dataclass(frozen=True)
class NavItem:
    name: str
    path: Path
    kind: str  # dir | pdf | mp4


class BrowserPage(QWidget):
    def __init__(self, on_open_item, on_back, on_home) -> None:
        super().__init__()
        self._on_open_item = on_open_item

        self.title = QLabel("Главный экран")
        self.title.setObjectName("titleLabel")

        self.list_widget = QListWidget()
        self.list_widget.setObjectName("navList")
        self.list_widget.itemClicked.connect(self._item_clicked)

        controls = QHBoxLayout()
        self.back_btn = QPushButton("Назад")
        self.back_btn.clicked.connect(on_back)
        self.home_btn = QPushButton("На главный экран")
        self.home_btn.clicked.connect(on_home)
        controls.addWidget(self.back_btn)
        controls.addWidget(self.home_btn)

        layout = QVBoxLayout(self)
        layout.addWidget(self.title)
        layout.addWidget(self.list_widget, stretch=1)
        layout.addLayout(controls)

    def set_screen_title(self, value: str) -> None:
        self.title.setText(value)

    def set_items(self, items: List[NavItem]) -> None:
        self.list_widget.clear()
        for item in items:
            prefix = "📁" if item.kind == "dir" else "📄" if item.kind == "pdf" else "🎬"
            widget_item = QListWidgetItem(f"{prefix}  {item.name}")
            widget_item.setData(Qt.UserRole, item)
            self.list_widget.addItem(widget_item)

    def _item_clicked(self, item: QListWidgetItem) -> None:
        nav_item = item.data(Qt.UserRole)
        if nav_item:
            self._on_open_item(nav_item)


class PdfPage(QWidget):
    def __init__(self, on_back, on_home) -> None:
        super().__init__()
        self.document = QPdfDocument(self)

        self.title = QLabel("Документ")
        self.title.setObjectName("titleLabel")

        self.viewer = QPdfView()
        self.viewer.setPageMode(QPdfView.PageMode.MultiPage)
        self.viewer.setZoomMode(QPdfView.ZoomMode.FitToWidth)
        self.viewer.setDocument(self.document)

        controls = QHBoxLayout()
        self.back_btn = QPushButton("Назад")
        self.back_btn.clicked.connect(on_back)
        self.home_btn = QPushButton("На главный экран")
        self.home_btn.clicked.connect(on_home)
        controls.addWidget(self.back_btn)
        controls.addWidget(self.home_btn)

        layout = QVBoxLayout(self)
        layout.addWidget(self.title)
        layout.addWidget(self.viewer, stretch=1)
        layout.addLayout(controls)

    def open_pdf(self, file_path: Path) -> None:
        self.title.setText(file_path.stem)
        self.document.load(str(file_path))


class VideoPage(QWidget):
    def __init__(self, on_back, on_home, on_playing_changed) -> None:
        super().__init__()
        self.on_playing_changed = on_playing_changed

        self.player = QMediaPlayer(self)
        self.audio_output = QAudioOutput(self)
        self.video_widget = QVideoWidget(self)

        self.player.setAudioOutput(self.audio_output)
        self.player.setVideoOutput(self.video_widget)

        self.title = QLabel("Видео")
        self.title.setObjectName("titleLabel")

        self.play_pause_btn = QPushButton("Пуск")
        self.play_pause_btn.clicked.connect(self.toggle_play)

        self.position_slider = QSlider(Qt.Orientation.Horizontal)
        self.position_slider.sliderMoved.connect(self.player.setPosition)

        self.back_btn = QPushButton("Назад")
        self.home_btn = QPushButton("На главный экран")
        self.back_btn.clicked.connect(on_back)
        self.home_btn.clicked.connect(on_home)

        controls = QHBoxLayout()
        controls.addWidget(self.play_pause_btn)
        controls.addWidget(self.position_slider, stretch=1)
        controls.addWidget(self.back_btn)
        controls.addWidget(self.home_btn)

        layout = QVBoxLayout(self)
        layout.addWidget(self.title)
        layout.addWidget(self.video_widget, stretch=1)
        layout.addLayout(controls)

        self.player.positionChanged.connect(self._position_changed)
        self.player.durationChanged.connect(self._duration_changed)
        self.player.playbackStateChanged.connect(self._playback_state_changed)

    def open_video(self, file_path: Path) -> None:
        self.title.setText(file_path.stem)
        self.player.setSource(QUrl.fromLocalFile(str(file_path)))
        self.player.play()

    def stop(self) -> None:
        self.player.stop()

    def toggle_play(self) -> None:
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def _position_changed(self, position: int) -> None:
        if not self.position_slider.isSliderDown():
            self.position_slider.setValue(position)

    def _duration_changed(self, duration: int) -> None:
        self.position_slider.setRange(0, duration)

    def _playback_state_changed(self, state: QMediaPlayer.PlaybackState) -> None:
        is_playing = state == QMediaPlayer.PlaybackState.PlayingState
        self.play_pause_btn.setText("Пауза" if is_playing else "Пуск")
        self.on_playing_changed(is_playing)


class KioskWindow(QMainWindow):
    def __init__(self, root_dir: Path, idle_seconds: int) -> None:
        super().__init__()
        self.root_dir = root_dir
        self.current_dir = root_dir
        self.nav_stack: List[Path] = []
        self.video_is_playing = False

        self.setWindowTitle("Информационный терминал")

        self.stack = QStackedWidget(self)
        self.setCentralWidget(self.stack)

        self.browser_page = BrowserPage(self._open_item, self.go_back, self.go_home)
        self.pdf_page = PdfPage(self.go_back, self.go_home)
        self.video_page = VideoPage(self.go_back, self.go_home, self._on_video_playing_changed)

        self.stack.addWidget(self.browser_page)
        self.stack.addWidget(self.pdf_page)
        self.stack.addWidget(self.video_page)

        self.idle_timer = QTimer(self)
        self.idle_timer.setInterval(idle_seconds * 1000)
        self.idle_timer.timeout.connect(self._handle_idle_timeout)
        self.idle_timer.start()

        QApplication.instance().installEventFilter(self)

        self._render_dir(self.root_dir)
        self._apply_styles()
        self.showFullScreen()

        exit_action = QAction(self)
        exit_action.setShortcut("Alt+F4")
        exit_action.triggered.connect(self.close)
        self.addAction(exit_action)

    def _apply_styles(self) -> None:
        self.setStyleSheet(
            """
            QWidget {
                font-size: 24px;
            }
            QLabel#titleLabel {
                font-size: 30px;
                font-weight: 700;
                margin: 10px;
            }
            QPushButton {
                min-height: 72px;
                min-width: 220px;
                font-size: 22px;
                padding: 10px;
            }
            QListWidget#navList::item {
                min-height: 64px;
                padding: 12px;
            }
            """
        )

    def _get_items(self, directory: Path) -> List[NavItem]:
        dirs: List[NavItem] = []
        files: List[NavItem] = []

        for entry in directory.iterdir():
            if entry.is_dir():
                dirs.append(NavItem(entry.name, entry, "dir"))
                continue
            ext = entry.suffix.lower()
            if ext not in SUPPORTED_EXTENSIONS:
                continue
            kind = "pdf" if ext == ".pdf" else "mp4"
            files.append(NavItem(entry.stem, entry, kind))

        sort_key = lambda x: x.name.casefold()
        dirs.sort(key=sort_key)
        files.sort(key=sort_key)
        return dirs + files

    def _render_dir(self, directory: Path) -> None:
        self.current_dir = directory
        if directory == self.root_dir:
            self.browser_page.set_screen_title("Главный экран")
        else:
            self.browser_page.set_screen_title(directory.name)
        self.browser_page.set_items(self._get_items(directory))
        self.browser_page.back_btn.setEnabled(len(self.nav_stack) > 0)
        self.stack.setCurrentWidget(self.browser_page)

    def _open_item(self, item: NavItem) -> None:
        if item.kind == "dir":
            self.nav_stack.append(self.current_dir)
            self._render_dir(item.path)
            return

        if item.kind == "pdf":
            self.pdf_page.open_pdf(item.path)
            self.stack.setCurrentWidget(self.pdf_page)
            return

        if item.kind == "mp4":
            self.video_page.open_video(item.path)
            self.stack.setCurrentWidget(self.video_page)

    def _on_video_playing_changed(self, is_playing: bool) -> None:
        self.video_is_playing = is_playing

    def _handle_idle_timeout(self) -> None:
        if self.video_is_playing:
            return
        self.go_home()

    def go_back(self) -> None:
        current = self.stack.currentWidget()
        if current == self.pdf_page:
            self._render_dir(self.current_dir)
            return
        if current == self.video_page:
            self.video_page.stop()
            self._on_video_playing_changed(False)
            self._render_dir(self.current_dir)
            return
        if self.nav_stack:
            prev = self.nav_stack.pop()
            self._render_dir(prev)

    def go_home(self) -> None:
        if self.stack.currentWidget() == self.video_page:
            self.video_page.stop()
            self._on_video_playing_changed(False)
        self.nav_stack.clear()
        self._render_dir(self.root_dir)

    def eventFilter(self, watched, event):
        if event.type() in (
            QEvent.Type.MouseButtonPress,
            QEvent.Type.MouseButtonRelease,
            QEvent.Type.MouseMove,
            QEvent.Type.TouchBegin,
            QEvent.Type.TouchUpdate,
            QEvent.Type.TouchEnd,
            QEvent.Type.KeyPress,
        ):
            self.idle_timer.start()
        return super().eventFilter(watched, event)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Информационно-справочный терминал (киоск)")
    parser.add_argument(
        "content_dir",
        type=Path,
        help="Путь к локальному каталогу с материалами",
    )
    parser.add_argument(
        "--idle-timeout",
        type=int,
        default=120,
        help="Таймаут бездействия в секундах (по умолчанию: 120)",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    content_dir = args.content_dir.expanduser().resolve()
    if not content_dir.exists() or not content_dir.is_dir():
        print(f"Ошибка: каталог не найден: {content_dir}", file=sys.stderr)
        return 1

    app = QApplication(sys.argv)
    window = KioskWindow(content_dir, idle_seconds=max(5, args.idle_timeout))
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
