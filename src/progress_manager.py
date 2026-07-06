# -*- coding: utf-8 -*-
"""
阅读进度 + 生词本 管理模块
使用 JSON 文件持久化，纯 Python 标准库，无需额外依赖
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any


class ReadingProgress:
    """记录阅读进度"""

    def __init__(self, storage_dir: str | Path = "data"):
        self.storage_dir = Path(storage_dir)
        self.storage_dir.mkdir(exist_ok=True)
        self._progress_file = self.storage_dir / "reading_progress.json"
        self._data: dict[str, dict] = self._load()

    def _load(self) -> dict[str, dict]:
        if self._progress_file.exists():
            try:
                return json.loads(self._progress_file.read_text(encoding="utf-8"))
            except Exception:
                return {}
        return {}

    def _save(self) -> None:
        self._progress_file.write_text(
            json.dumps(self._data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def get_progress(self, book_path: str) -> dict[str, Any] | None:
        """获取一本书的阅读进度"""
        key = str(Path(book_path).resolve())
        return self._data.get(key)

    def save_progress(self, book_path: str, chapter_idx: int, para_idx: int) -> None:
        """保存阅读进度"""
        key = str(Path(book_path).resolve())
        self._data[key] = {
            "chapter_idx": chapter_idx,
            "para_idx": para_idx,
            "timestamp": time.time(),
        }
        self._save()

    def mark_as_read(self, book_path: str) -> None:
        """标记整本书已读完"""
        key = str(Path(book_path).resolve())
        self._data[key] = {
            "chapter_idx": -1,
            "para_idx": -1,
            "timestamp": time.time(),
            "finished": True,
        }
        self._save()


class VocabularyBook:
    """生词本"""

    def __init__(self, storage_dir: str | Path = "data"):
        self.storage_dir = Path(storage_dir)
        self.storage_dir.mkdir(exist_ok=True)
        self._vocab_file = self.storage_dir / "vocabulary.json"
        self._words: list[dict] = self._load()

    def _load(self) -> list[dict]:
        if self._vocab_file.exists():
            try:
                return json.loads(self._vocab_file.read_text(encoding="utf-8"))
            except Exception:
                return []
        return []

    def _save(self) -> None:
        self._vocab_file.write_text(
            json.dumps(self._words, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def add_word(self, word: str, context: str, translation: str, book_title: str) -> None:
        """添加一个生词"""
        entry = {
            "word": word,
            "context": context,
            "translation": translation,
            "book": book_title,
            "added_at": time.time(),
        }
        # 避免重复
        if not any(w.get("word") == word for w in self._words):
            self._words.append(entry)
            self._save()

    def get_all(self) -> list[dict]:
        return self._words

    def export_to_text(self, output_path: str | Path) -> None:
        """导出生词本为纯文本"""
        lines = []
        for w in self._words:
            lines.append(f"【{w['word']}】  {w['translation']}")
            if w.get("context"):
                lines.append(f"  语境: {w['context']}")
            lines.append(f"  出处: {w.get('book', '未知')}")
            lines.append("")
        Path(output_path).write_text("\n".join(lines), encoding="utf-8")

    def search(self, keyword: str) -> list[dict]:
        return [w for w in self._words if keyword.lower() in w["word"].lower()]

    def update_translation(self, word: str, translation: str) -> None:
        """更新某个单词的翻译"""
        for w in self._words:
            if w.get("word") == word:
                w["translation"] = translation
                break
        self._save()
