# -*- coding: utf-8 -*-
"""
主界面模块（Flet UI）
提供：打开书籍 / 章节导航 / 段落翻译 / 双语对照 / 生词本 等交互
"""

from __future__ import annotations

import time
from pathlib import Path

import flet as ft
from pypinyin import lazy_pinyin

from .epub_parser import EpubBook, EpubChapter, load_epub
from .progress_manager import ReadingProgress, VocabularyBook
from .settings import PROVIDERS, Settings, DEFAULT_PROMPT
from .translator import COMMON_LANG_PAIRS, Translator


# ---------------------------------------------------------------------------
# 配色 & 样式（暖色奶油 / 经典书页风）
# 原则：大面积走奶油米色，少量酒红点缀，译文紫、不抢戏，绝不要突兀黑框。
# ---------------------------------------------------------------------------


def _phonetic(word: str) -> str:
    """返回汉字词的拼音注音（不带声调），用于查词结果显示"""
    if not word or not any("\u4e00" <= c <= "\u9fff" for c in word):
        return ""
    return "".join(lazy_pinyin(word))


def _show_dialog(dlg: ft.DialogControl) -> None:
    """统一弹 DialogControl"""
    page = TranslatorApp._active_page
    if not page:
        return
    page.show_dialog(dlg)


def _pop_dialog() -> None:
    """关最上层弹窗"""
    page = TranslatorApp._active_page
    if not page:
        return
    page.pop_dialog()
COLOR_BG = "#faf6ed"            # 米白底（页面/阅读区）
COLOR_SURFACE = "#fffaf0"       # 顶栏 / 侧栏（花白）
COLOR_CARD = "#f3eada"          # 段落卡片（奶米，比 BG 略深）
COLOR_ACCENT = "#8b2e2e"        # 酒红（按钮、当前章节高亮）
COLOR_ACCENT_BG = "#fbe9eb"     # 选中态/淡粉背景（替换突兀黑条）
COLOR_TEXT = "#000000"          # 原文：纯黑
COLOR_TRANSLATION = "#5d3a7e"   # 译文：沉紫（书卷气，不偏红）
COLOR_MUTED = "#8a7a6a"         # 次要文字（暖灰棕，比之前略亮，避免"像没了"）
COLOR_BORDER = "#d9c9b3"        # 浅卡其边框
READING_WIDTH = 700

FONT_BOOK_TITLE = ft.TextThemeStyle.HEADLINE_MEDIUM
FONT_CHAPTER = ft.TextThemeStyle.TITLE_LARGE
FONT_PARAGRAPH = ft.TextThemeStyle.BODY_LARGE
FONT_TRANSLATION = ft.TextThemeStyle.BODY_MEDIUM


# ---------------------------------------------------------------------------
# 子组件
# ---------------------------------------------------------------------------

class TranslationBubble(ft.Container):
    """单个段落：原文 + 译文气泡"""

    def __init__(self, original: str, translation: str | None, para_idx: int,
                 on_save_word=None, on_lookup_word=None):
        self.original = original
        self.translation = translation
        self.para_idx = para_idx
        self.on_save_word = on_save_word
        self.on_lookup_word = on_lookup_word  # 新增：查词回调
        self._translated = translation is not None

        self._save_btn = ft.TextButton(
            content=ft.Text("🔖", text_align="center"),
            tooltip="保存到生词本",
            on_click=self._save_word,
        )
        self._lookup_btn = ft.TextButton(
            content=ft.Text("🔍", text_align="center"),
            tooltip="点击查词（先在原文里选中一个词）",
            on_click=self._lookup_click,
        )
        self._copy_btn = ft.TextButton(
            content=ft.Text("📝", text_align="center"),
            tooltip="复制译文",
            on_click=self._copy_translation,
        )
        self._copy_btn.visible = bool(translation)
        self._save_btn.visible = bool(translation)
        self._lookup_btn.visible = bool(translation)  # 译文存在才能用查词功能

        self._trans_text = ft.Text(
            translation or "点击翻译",
            color=COLOR_TRANSLATION if translation else COLOR_MUTED,
            size=14 if translation else 13,
            font_family="Microsoft YaHei" if translation else None,
            selectable=bool(translation),
            italic=not translation,
            overflow=ft.TextOverflow.VISIBLE,
        )

        super().__init__(
            padding=10,
            border_radius=8,
            bgcolor=COLOR_CARD,
            border=ft.Border(
                ft.BorderSide(1, COLOR_BORDER),
                ft.BorderSide(1, COLOR_BORDER),
                ft.BorderSide(1, COLOR_BORDER),
                ft.BorderSide(1, COLOR_BORDER),
            ),
            animate_opacity=300,
            on_click=self._on_click,
        )

        self.content = ft.Column([
            ft.Text(
                original,
                color=COLOR_TEXT,
                size=15,
                font_family="Microsoft YaHei",
                selectable=True,
                overflow=ft.TextOverflow.VISIBLE,
            ),
            ft.Divider(height=4, color="transparent"),
            ft.Text(
                translation or "点击翻译",
                color=COLOR_TRANSLATION if translation else COLOR_MUTED,
                size=14 if translation else 13,
                font_family="Microsoft YaHei" if translation else None,
                selectable=bool(translation),
                italic=not translation,
                overflow=ft.TextOverflow.VISIBLE,
            ),
            ft.Row([self._copy_btn, self._save_btn], spacing=6),
        ], spacing=2)

    def _update_content(self) -> None:
        if self._translated:
            content_controls = [
                ft.Text(
                    self.original,
                    color=COLOR_TEXT,
                    size=15,
                    font_family="Microsoft YaHei",
                    selectable=True,
                    overflow=ft.TextOverflow.VISIBLE,
                ),
                ft.Divider(height=4, color="transparent"),
                ft.Text(
                    self.translation,
                    color=COLOR_TRANSLATION,
                    size=14,
                    font_family="Microsoft YaHei",
                    selectable=True,
                    overflow=ft.TextOverflow.VISIBLE,
                ),
                ft.Row([self._copy_btn, self._save_btn, self._lookup_btn], spacing=6),
            ]
        else:
            content_controls = [
                ft.Text(
                    self.original,
                    color=COLOR_TEXT,
                    size=15,
                    font_family="Microsoft YaHei",
                    selectable=True,
                    overflow=ft.TextOverflow.VISIBLE,
                ),
                ft.Divider(height=4, color="transparent"),
                ft.Text(
                    "点击翻译",
                    color=COLOR_MUTED,
                    size=13,
                    italic=True,
                    overflow=ft.TextOverflow.VISIBLE,
                ),
            ]

        self.content = ft.Column(content_controls, spacing=2)
        self._translation_row.controls = []

    def set_translation(self, translation: str) -> None:
        self.translation = translation
        self._translated = True
        self._trans_text.value = translation
        self._trans_text.color = COLOR_TRANSLATION
        self._trans_text.size = 14
        self._trans_text.font_family = "Microsoft YaHei"
        self._trans_text.selectable = True
        self._trans_text.italic = False
        self._copy_btn.visible = True
        self._save_btn.visible = True
        self._lookup_btn.visible = True
        if self.page:
            self.page.update()

    def _on_click(self, e: ft.ControlEvent) -> None:
        if self.on_save_word:
            self.on_save_word(self.original, self.translation or "")

    def _save_word(self, e: ft.ControlEvent) -> None:
        if not self.page or not self.original:
            return

        word_input = ft.TextField(
            value=self.original[:100],
            label="单词",
            autofocus=True,
        )
        context_input = ft.TextField(
            value=self.original[:300],
            label="语境（可选）",
        )

        def on_save_click(ev):
            word = word_input.value.strip()
            if word and self.on_save_word:
                context = context_input.value.strip() if context_input.value else ""
                self.on_save_word(word, context)
                _pop_dialog()
                _show_dialog(ft.SnackBar(ft.Text("已保存到生词本"), duration=1))

        dlg = ft.AlertDialog(
            modal=True,
            title=ft.Text("保存生词", color=COLOR_ACCENT),
            content=ft.Column([word_input, context_input], spacing=8),
            actions=[
                ft.TextButton("取消", on_click=lambda ev: _pop_dialog()),
                ft.TextButton("保存", on_click=on_save_click),
            ],
        )
        _show_dialog(dlg)

    def _copy_translation(self, e: ft.ControlEvent) -> None:
        if self.translation and self.page:
            self.page.run_task(self.page.clipboard.set, self.translation)
            _show_dialog(ft.SnackBar(ft.Text("译文已复制"), duration=1))

    def _lookup_click(self, e: ft.ControlEvent) -> None:
        """查词按钮：先用 prompt 让用户在原文里选一个词，再回调 on_lookup_word"""
        if not self.page or not self.on_lookup_word:
            return

        word_input = ft.TextField(
            label="输入要查的单词（或短语）",
            hint_text=f"例如：{self._pick_sample_word(self.original)}",
            autofocus=True,
        )

        def on_ok(ev):
            word = word_input.value.strip()
            if word and self.on_lookup_word:
                self.on_lookup_word(word, self.original[:300])
                _pop_dialog()

        dlg = ft.AlertDialog(
            modal=True,
            title=ft.Text("🔍 查询单词", color=COLOR_ACCENT),
            content=ft.Container(
                content=ft.Column([word_input], spacing=8, tight=True),
                width=380,
            ),
            actions=[
                ft.TextButton("取消", on_click=lambda ev: _pop_dialog()),
                ft.TextButton("查询", on_click=on_ok),
            ],
        )
        _show_dialog(dlg)

    @staticmethod
    def _pick_sample_word(text: str) -> str:
        """从段落里挑一个长一点的英文词当提示示例"""
        import re
        words = re.findall(r"[A-Za-z]{4,}", text or "")
        return words[0] if words else "vocabulary"


class ChapterListView(ft.ListView):
    """章节列表（左侧边栏）"""

    def __init__(self, chapters: list[EpubChapter], on_chapter_select):
        self.chapters = chapters
        self.on_chapter_select = on_chapter_select
        super().__init__(
            expand=True,
            spacing=4,
            padding=8,
        )
        self._build_items()

    def _build_items(self) -> None:
        self.controls.clear()
        for ch in self.chapters:
            btn = ft.Container(
                content=ft.Text(
                    ch.title,
                    color=COLOR_TEXT,
                    size=13,
                    font_family="Microsoft YaHei",
                    max_lines=2,
                    overflow=ft.TextOverflow.ELLIPSIS,
                ),
                padding=ft.Padding(8, 6, 8, 6),
                border_radius=6,
                bgcolor=COLOR_CARD,
                on_click=lambda e, idx=ch.index: self.on_chapter_select(idx),
                animate_opacity=200,
            )
            self.controls.append(btn)

    def highlight_chapter(self, idx: int) -> None:
        for i, ctrl in enumerate(self.controls):
            if hasattr(ctrl, "bgcolor"):
                ctrl.bgcolor = COLOR_ACCENT_BG if i == idx else COLOR_CARD
                ctrl.update()


# ---------------------------------------------------------------------------
# 主应用
# ---------------------------------------------------------------------------

class TranslatorApp:
    _active_page: ft.Page | None = None

    def __init__(self, page: ft.Page):
        TranslatorApp._active_page = page
        self.page = page
        self.page.title = "读书翻译器"
        self.page.theme_mode = ft.ThemeMode.LIGHT
        self.page.bgcolor = COLOR_BG
        self.page.padding = 0
        self.page.fonts = {
            "Microsoft YaHei": "C:\\Windows\\Fonts\\msyh.ttc",
        }

        # 捕获所有未处理异常，打印到 stderr，防止 Flet 内置 error dialog 死循环
        def on_exc(e: ft.ErrorEvent):
            import traceback
            traceback.print_exc()
        self.page.on_exception = on_exc

        self._book: EpubBook | None = None
        self._current_chapter_idx = 0
        self._settings = Settings.load(Path("cache") / "settings.json")
        self._translator = Translator(settings=self._settings)
        self._progress_manager = ReadingProgress()
        self._vocab_book = VocabularyBook()
        self._is_translating = False
        self._para_widgets: list[TranslationBubble] = []

        self._build_ui()

    # ------------------------------------------------------------------
    # UI 构建
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        # --- 顶栏 ---
        self._top_bar = ft.Container(
            content=ft.Row(
                [
                    ft.TextButton(
                        content=ft.Text("📖", text_align="center"),
                        on_click=self._open_file,
                        tooltip="打开 EPUB 文件",
                    ),
                    ft.Text("读书翻译器", color=COLOR_TEXT, size=18, weight=ft.FontWeight.W_600),
                    ft.Container(expand=True),
                    self._build_lang_selector(),
                    self._status_text(),
                    ft.TextButton(
                        content=ft.Text("⚙️", text_align="center"),
                        tooltip="翻译设置", on_click=self._open_settings
                    ),
                    ft.TextButton(
                        content=ft.Text("🔖", text_align="center"),
                        tooltip="生词本", on_click=self._show_vocab
                    ),
                ],
                alignment=ft.MainAxisAlignment.CENTER,
                spacing=12,
            ),
            bgcolor=COLOR_SURFACE,
            padding=ft.Padding(16, 8, 16, 8),
            border=ft.Border(
                ft.BorderSide(0, "transparent"),
                ft.BorderSide(0, "transparent"),
                ft.BorderSide(0, "transparent"),
                ft.BorderSide(1, COLOR_BORDER),
            ),
        )

        # --- 左侧：章节列表 ---
        self._chapter_list_col = ft.ListView(
            expand=True,
            spacing=4,
            padding=8,
        )
        self._chapter_list = ft.Container(
            content=self._chapter_list_col,
            width=220,
            bgcolor=COLOR_BG,
            border=ft.Border(
                ft.BorderSide(0, "transparent"),
                ft.BorderSide(0, "transparent"),
                ft.BorderSide(1, COLOR_BORDER),
                ft.BorderSide(0, "transparent"),
            ),
        )

        # --- 右侧：阅读区域 ---
        self._reading_col = ft.Column(
            [
                ft.Text("欢迎使用读书翻译器", color=COLOR_MUTED, size=16),
                ft.Text("请先打开一本 EPUB 书籍", color=COLOR_MUTED, size=13),
            ],
            scroll=ft.ScrollMode.AUTO,
            expand=True,
            spacing=10,
        )
        self._reading_area = ft.Container(
            content=self._reading_col,
            expand=True,
            padding=ft.Padding(8, 8, 8, 8),
            bgcolor=COLOR_BG,
        )

        # --- 底部状态栏 ---
        self._bottom_bar = ft.Container(
            content=ft.Row(
                [
                    self._book_info_text(),
                    ft.Container(expand=True),
                    ft.Text("点击段落右侧「📖 查词」按钮选词查询", color=COLOR_MUTED, size=12),
                ],
                alignment=ft.MainAxisAlignment.CENTER,
                spacing=12,
            ),
            bgcolor=COLOR_SURFACE,
            padding=ft.Padding(16, 6, 16, 6),
            border=ft.Border(
                ft.BorderSide(1, COLOR_BORDER),
                ft.BorderSide(0, "transparent"),
                ft.BorderSide(0, "transparent"),
                ft.BorderSide(0, "transparent"),
            ),
        )

        # --- 组装 ---
        self.page.add(
            ft.Row(
                [
                    self._chapter_list,
                    ft.VerticalDivider(width=1, color=COLOR_BORDER),
                    self._reading_area,
                ],
                expand=True,
                spacing=0,
                run_spacing=0,
            )
        )
        self.page.add(self._bottom_bar)
        self.page.add(self._top_bar)

    def _build_lang_selector(self) -> ft.Row:
        self._from_lang_dd = ft.Dropdown(
            width=120,
            hint_text="源语言",
            options=[ft.dropdown.Option(p[0], p[2]) for p in COMMON_LANG_PAIRS],
            value="en",
            text_size=12,
        )
        self._to_lang_dd = ft.Dropdown(
            width=120,
            hint_text="目标语言",
            options=[ft.dropdown.Option(p[1], p[2].split(" → ")[1]) for p in COMMON_LANG_PAIRS],
            value="zh",
            text_size=12,
        )
        self._apply_lang_btn = ft.TextButton(
            content=ft.Text("应用"),
            on_click=self._apply_language,
            style=ft.ButtonStyle(color=COLOR_ACCENT),
        )
        return ft.Row(
            [self._from_lang_dd, ft.Text("→", color=COLOR_MUTED), self._to_lang_dd, self._apply_lang_btn],
            spacing=6,
        )

    def _status_text(self) -> ft.Text:
        self._status_label = ft.Text("", color=COLOR_MUTED, size=12)
        return self._status_label

    def _book_info_text(self) -> ft.Text:
        self._book_info_label = ft.Text("", color=COLOR_MUTED, size=12)
        return self._book_info_label

    # ------------------------------------------------------------------
    # 事件处理
    # ------------------------------------------------------------------

    def _open_file(self, e: ft.ControlEvent) -> None:
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        path = filedialog.askopenfilename(
            title="选择 EPUB 文件",
            filetypes=[("EPUB 文件", "*.epub"), ("所有文件", "*.*")]
        )
        root.destroy()

        if path:
            self._load_book(path)

    def _open_settings(self, e: ft.ControlEvent) -> None:
        """打开翻译设置对话框"""
        s = self._settings

        # Provider 下拉
        provider_dd = ft.Dropdown(
            label="翻译服务",
            value=s.provider,
            options=[ft.dropdown.Option(key=k, text=v) for k, v in PROVIDERS],
            width=420,
            color=COLOR_TEXT,
        )

        api_key_tf = ft.TextField(
            label="API Key",
            value=s.api_key,
            password=True,
            can_reveal_password=True,
            width=420,
            color=COLOR_TEXT,
            hint_text="如 DeepSeek 申请的 sk-...",
        )

        base_url_tf = ft.TextField(
            label="API Base URL",
            value=s.base_url,
            width=420,
            color=COLOR_TEXT,
            hint_text="DeepSeek: https://api.deepseek.com",
        )

        model_tf = ft.TextField(
            label="模型名",
            value=s.model,
            width=420,
            color=COLOR_TEXT,
            hint_text="DeepSeek: deepseek-chat",
        )

        prompt_tf = ft.TextField(
            label="系统提示词（控制翻译风格）",
            value=s.prompt,
            multiline=True,
            min_lines=4,
            max_lines=10,
            width=420,
            color=COLOR_TEXT,
        )

        info_text = ft.Text(
            "DeepSeek 注册送 5 元额度，输入 API Key 后会自动启用。\n"
            "其他字段仅在切换服务商时需要修改。",
            color=COLOR_MUTED, size=12,
        )

        def save_and_close(_e):
            new_settings = Settings(
                provider=provider_dd.value or "deepseek",
                api_key=(api_key_tf.value or "").strip(),
                base_url=(base_url_tf.value or "").strip() or "https://api.deepseek.com",
                model=(model_tf.value or "").strip() or "deepseek-chat",
                prompt=prompt_tf.value or DEFAULT_PROMPT,
                from_lang=s.from_lang,
                to_lang=s.to_lang,
            )
            new_settings.save()
            self._settings = new_settings
            self._translator.update_settings(new_settings)
            self._snackbar(f"已保存：{new_settings.provider}")
            dlg.open = False
            self.page.update()

        def reset_prompt(_e):
            prompt_tf.value = DEFAULT_PROMPT
            self.page.update()

        dlg = ft.AlertDialog(
            modal=True,
            title=ft.Text("翻译设置", color=COLOR_TEXT),
            content=ft.Container(
                content=ft.Column(
                    [
                        provider_dd,
                        api_key_tf,
                        base_url_tf,
                        model_tf,
                        prompt_tf,
                        ft.Row(
                            [
                                ft.TextButton("恢复默认提示词", on_click=reset_prompt),
                            ],
                            alignment=ft.MainAxisAlignment.END,
                        ),
                        info_text,
                    ],
                    tight=True,
                    spacing=12,
                    scroll=ft.ScrollMode.AUTO,
                ),
                width=460,
                bgcolor=COLOR_SURFACE,
            ),
            actions=[
                ft.TextButton("取消", on_click=lambda _e: (setattr(dlg, "open", False), self.page.update())),
                ft.TextButton("保存", on_click=save_and_close),
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        self.page.overlay.append(dlg)
        dlg.open = True
        self.page.update()

    def _snackbar(self, msg: str) -> None:
        try:
            sb = ft.SnackBar(content=ft.Text(msg, color=COLOR_TEXT))
            self.page.overlay.append(sb)
            sb.open = True
            self.page.update()
        except Exception:
            pass

    def _load_book(self, epub_path: str) -> None:
        self._set_status("正在加载书籍...")
        try:
            book = load_epub(epub_path)
            self._book = book
            self._current_chapter_idx = 0
            self._translator._cache.clear()
            self._set_status(f"已加载: {book.title} ({book.total_paragraphs} 段)")

            # 恢复进度
            saved = self._progress_manager.get_progress(epub_path)
            if saved:
                self._current_chapter_idx = saved.get("chapter_idx", 0)

            self._update_chapter_list()
            self._show_chapter(self._current_chapter_idx)
            self._update_book_info()

        except Exception as ex:
            self._set_status(f"加载失败: {ex}")
            _show_dialog(ft.SnackBar(ft.Text(f"加载失败: {ex}"), bgcolor=COLOR_ACCENT))

    def _apply_language(self, e: ft.ControlEvent) -> None:
        from_lang = self._from_lang_dd.value or "en"
        to_lang = self._to_lang_dd.value or "zh"

        def do_setup():
            self._set_status(f"正在初始化 {from_lang} → {to_lang}...")
            ok = self._translator.setup(from_lang, to_lang)
            self._set_status(self._translator.init_status)

        self.page.run_thread(do_setup)

    def _update_chapter_list(self) -> None:
        if not self._book:
            return

        self._chapter_list_col.controls.clear()

        for ch in self._book.chapters:
            btn = ft.Container(
                content=ft.Text(
                    ch.title,
                    color=COLOR_ACCENT if ch.index == self._current_chapter_idx else COLOR_TEXT,
                    size=13,
                    max_lines=2,
                    overflow=ft.TextOverflow.ELLIPSIS,
                ),
                padding=ft.Padding(8, 6, 8, 6),
                border_radius=6,
                bgcolor=COLOR_ACCENT_BG if ch.index == self._current_chapter_idx else COLOR_CARD,
                on_click=lambda ev, idx=ch.index: self._show_chapter(idx),
            )
            self._chapter_list_col.controls.append(btn)

        self._chapter_list_col.update()

    def _show_chapter(self, idx: int) -> None:
        if not self._book or idx < 0 or idx >= len(self._book.chapters):
            return

        def do():
            self._current_chapter_idx = idx
            chapter = self._book.chapters[idx]
            self._para_widgets.clear()

            header = ft.Container(
                content=ft.Text(
                    chapter.title,
                    color=COLOR_ACCENT,
                    size=20,
                    weight=ft.FontWeight.W_600,
                ),
                padding=ft.Padding(0, 0, 0, 12),
            )

            translate_all_btn = ft.Container(
                content=ft.ElevatedButton(
                    content=ft.Text("✨ 翻译全章"),
                    bgcolor=COLOR_ACCENT,
                    color=ft.Colors.WHITE,
                    on_click=lambda e: self.page.run_thread(self._translate_chapter_all),
                ),
                padding=ft.Padding(0, 0, 0, 12),
            )

            paragraphs: list[ft.Control] = []
            for p_idx, para_text in enumerate(chapter.paragraphs):
                # 原文：内层 Text（给 GestureDetector 包）
                orig_inner = ft.Text(
                    para_text,
                    color=COLOR_TEXT,
                    size=15,
                    font_family="Microsoft YaHei",
                    selectable=True,
                    overflow=ft.TextOverflow.VISIBLE,
                )

                # 段落容器
                orig_block = ft.Container(
                    content=orig_inner,
                    padding=0,
                )
                # 译文占位 Text
                trans_t_inner = ft.Text(
                    "点击翻译",
                    color=COLOR_MUTED,
                    size=13,
                    italic=True,
                    overflow=ft.TextOverflow.VISIBLE,
                )

                # 🔍 查词按钮（fallback：手动输入查询）
                lookup_btn = ft.TextButton(
                    content=ft.Text("📖 查词", size=12),
                    tooltip="查词：弹出这段所有英文词，点哪个查哪个",
                    on_click=lambda ev, pt=para_text: (
                        self._set_status(f"已点查词按钮（段落 {len(pt)} 字）"),
                        self._pick_word_from_para(pt),
                    ),
                )
                action_row = ft.Row([lookup_btn], spacing=6)

                # 原文用 GestureDetector 包：
                # - on_tap → 翻译（_do_translate 在已翻译时自动 return）
                # - on_double_tap → 自动取段里最长的英文单词送查
                orig_t = ft.GestureDetector(
                    content=orig_block,
                    mouse_cursor=ft.MouseCursor.CLICK,
                    # 单击 → 翻译整段
                    on_tap=lambda e, idx=p_idx, tti=trans_t_inner, lb=lookup_btn: (
                        self._do_translate(idx, tti, lb, e)
                    ),
                    # 双击 / 右键 / 长按 → 改由 Text.selectable + Container.on_secondary_tap
                    # / on_long_press 接管（浏览器模式下 GestureDetector 的双击不可靠）
                )

                # "点击翻译"那行：用 Container 包一下，Container 有 on_click
                trans_t = ft.Container(
                    content=trans_t_inner,
                    on_click=lambda e, idx=p_idx, tti=trans_t_inner, lb=lookup_btn: (
                        self._do_translate(idx, tti, lb, e)
                    ),
                )

                para_ctl = ft.Container(
                    border_radius=8,
                    bgcolor=COLOR_CARD,
                    border=ft.Border(
                        ft.BorderSide(1, COLOR_BORDER),
                        ft.BorderSide(1, COLOR_BORDER),
                        ft.BorderSide(1, COLOR_BORDER),
                        ft.BorderSide(1, COLOR_BORDER),
                    ),
                    content=ft.Column([orig_t, trans_t, action_row], spacing=4),
                    padding=10,
                )
                self._para_widgets.append((para_ctl, trans_t_inner, lookup_btn))
                paragraphs.append(para_ctl)

            all_ctls = [header, translate_all_btn] + paragraphs
            self._reading_col.controls.clear()
            self._reading_col.controls.extend(all_ctls)
            self._reading_col.update()

            # 保存进度
            self._progress_manager.save_progress(str(self._book.raw_path), idx, 0)

            # 更新章节高亮
            self._update_chapter_list()

        self.page.run_thread(do)

    def _do_translate(self, p_idx: int, trans_t: ft.Text, lookup_btn: ft.TextButton | None, e: ft.ControlEvent) -> None:
        """用户点击段落时翻译"""
        if self._is_translating:
            return
        if trans_t.color == COLOR_TRANSLATION:  # 已有译文
            return

        self._is_translating = True
        chapter = self._book.chapters[self._current_chapter_idx]
        para_text = chapter.paragraphs[p_idx]

        def do():
            translation = self._translator.translate(para_text)
            trans_t.value = translation
            trans_t.color = COLOR_TRANSLATION
            trans_t.size = 14
            trans_t.font_family = "Microsoft YaHei"
            trans_t.italic = False
            trans_t.selectable = True
            trans_t.overflow = ft.TextOverflow.VISIBLE
            if lookup_btn is not None:
                lookup_btn.visible = True
            self._is_translating = False
            self.page.update()

        self.page.run_thread(do)

    def _translate_single(self, bubble: TranslationBubble) -> None:
        pass  # 不再使用

    def _translate_chapter_all(self) -> None:
        if not self._book:
            return
        self._is_translating = True
        chapter = self._book.chapters[self._current_chapter_idx]
        self._set_status(f"正在翻译《{chapter.title}》...")

        for i in range(len(self._para_widgets)):
            # _para_widgets[i] 可能是 (Container, ft.Text, ft.TextButton) 或裸 Container
            entry = self._para_widgets[i]
            if isinstance(entry, tuple):
                ctl, trans_t, lookup_btn = entry
                # 找 trans_t 是当前 Container 的内容里"译文 Text"控件
                # 注意：trans_t 这个 Container 里包的是 trans_t_inner
                # trans_t_inner 是当前 entry[1]
            else:
                ctl = entry
                trans_t = ctl.content.controls[1]
            # 兼容两种结构
            try:
                if isinstance(entry, tuple):
                    # 第1个是译文 Container，包的是 entry[1] text
                    if trans_t.color != COLOR_TRANSLATION:
                        translation = self._translator.translate(chapter.paragraphs[i])
                        trans_t.value = translation
                        trans_t.color = COLOR_TRANSLATION
                        trans_t.size = 14
                        trans_t.font_family = "Microsoft YaHei"
                        trans_t.italic = False
                        trans_t.selectable = True
                        trans_t.overflow = ft.TextOverflow.VISIBLE
                        # 把 🔍 查词按钮显示出来
                        if lookup_btn is not None:
                            lookup_btn.visible = True
                else:
                    if trans_t.color != COLOR_TRANSLATION:
                        translation = self._translator.translate(chapter.paragraphs[i])
                        trans_t.value = translation
                        trans_t.color = COLOR_TRANSLATION
                        trans_t.size = 14
                        trans_t.font_family = "Microsoft YaHei"
                        trans_t.italic = False
                        trans_t.selectable = True
                        trans_t.overflow = ft.TextOverflow.VISIBLE
                        try:
                            action_row = ctl.content.controls[2]
                            if action_row.controls and isinstance(action_row.controls[0], ft.TextButton):
                                action_row.controls[0].visible = True
                        except Exception:
                            pass
            except Exception as ex:
                self._set_status(f"段落 {i} 翻译失败: {ex}")
                self._set_status(f"翻译进度: {i + 1}/{len(self._para_widgets)}")
                self.page.update()
                time.sleep(0.03)

        self._is_translating = False
        self._set_status(f"《{chapter.title}》翻译完成 ({len(self._para_widgets)} 段)")

    def _on_save_word(self, word: str, context: str) -> None:
        if not self._book or not word:
            return
        self._vocab_book.add_word(
            word=word,
            context=context,
            translation="",  # 初始为空，点了再翻译
            book_title=self._book.title,
        )

    def _find_word_at_position(self, para_text: str, x_in_widget: float) -> str | None:
        """根据 x 坐标，找出点击位置对应的英文单词

        关键：中文/英文渲染宽度差很多 —— 中文一个字约等于 1.8 个英文小写字母宽度。
        直接用字符索引归一化会严重偏差（中英混排段里，前面 50% 像素只占 20% 字符）。

        用加权累计宽度估算每个英文单词中心在 X 轴上的相对位置。
        """
        if not para_text:
            return None
        import re

        # 列出所有英文单词
        matches = list(re.finditer(r"[A-Za-z]+", para_text))
        if not matches:
            return None

        # 字符宽度权重：
        #   - 大写字母 ≈ 1.2
        #   - 小写字母 ≈ 1.0
        #   - 其它字符（中文/标点/空格）≈ 1.8
        # （近似经验值，相对比例合理即可）
        def char_weight(ch: str) -> float:
            if "a" <= ch <= "z":
                return 1.0
            if "A" <= ch <= "Z":
                return 1.2
            return 1.8

        weights = [char_weight(c) for c in para_text]
        total_w = sum(weights) or 1.0

        # 归一化点击 x：[0, 1]
        norm_x = max(0.0, min(1.0, x_in_widget / 600.0))

        # 每个英文单词中心的归一化位置
        # cum_w 走到当前单词前的累计宽度（包含之前的所有字符）
        best_idx = 0
        best_dist = float("inf")
        cum_w = 0.0
        prev_end = 0
        for idx, m in enumerate(matches):
            s, e = m.start(), m.end()
            # 把 [prev_end, s) 之间的非英文字符也累加
            if s > prev_end:
                cum_w += sum(weights[prev_end:s])
            word_w = sum(weights[s:e])
            # 单词中心 = cum_w（前面累计） + word_w/2
            center = (cum_w + word_w / 2) / total_w
            dist = abs(center - norm_x)
            if dist < best_dist:
                best_dist = dist
                best_idx = idx
            cum_w += word_w
            prev_end = e

        word = matches[best_idx].group()
        return word if len(word) >= 2 else None

    def _on_selection_change(self, e, para_text: str) -> None:
        """用户双击词 → 触发查词（100% 准确，因为浏览器原生双击选词）

        只有 cause == DOUBLE_TAP 时才弹窗 —— 避免拖动选择时也被触发。
        """
        if not self.page:
            return

        # 只在双击选词时弹 —— 不响应单击 / 拖动 / 长按
        try:
            cause = e.cause
        except Exception:
            cause = None
        # cause.value 形如 'doubleTap'
        is_double_tap = False
        if cause is not None:
            cval = getattr(cause, "value", str(cause))
            is_double_tap = cval in ("doubleTap", "DOUBLE_TAP")
        if not is_double_tap:
            return

        # 直接用 e.selected_text 拿选中的字符串
        try:
            selected = (e.selected_text or "").strip()
        except Exception:
            selected = ""
        if not selected:
            return

        # 提取首个英文单词
        import re
        m = re.search(r"[A-Za-z][A-Za-z'.\-]*", selected)
        if not m:
            self._set_status(f"双击选中的不是英文词: {selected[:20]!r}")
            return
        word = m.group(0).strip("'.-")
        if len(word) < 2:
            return

        self._set_status(f"双击取词: {word}")
        self._prompt_lookup(para_text, prefill=word)

    def _pick_word_from_para(self, para_text: str) -> None:
        """点查词按钮 → 直接弹输入框（预填段落第一个英文词），一步查完"""
        import re
        words = re.findall(r"[A-Za-z]{3,}", para_text or "")
        prefill = words[0] if words else ""
        self._prompt_lookup(para_text, prefill=prefill)

    def _on_double_tap_down(self, e: ft.ControlEvent, para_text: str) -> None:
        """双击按下（带 local_position）→ 精确定位词

        拿 local_position.x，比例映射到段落字符，定位最近英文单词。
        找不到时退回启发式（最长词）。
        """
        if not self.page:
            return

        local_x = 0.0
        try:
            if e.local_position is not None:
                local_x = float(e.local_position.x)
        except Exception:
            pass

        word = self._find_word_at_position(para_text, local_x)
        if not word:
            import re
            words = [w for w in re.findall(r"[A-Za-z]+", para_text or "") if len(w) >= 3]
            if not words:
                self._set_status("这段没有可查的英文单词")
                return
            word = max(words, key=len)

        self._set_status(f"双击取词: {word}（可改）")
        # 弹预填输入框，用户可以改一个字就查
        self._prompt_lookup(para_text, prefill=word)

    def _prompt_lookup(self, sample_context: str, prefill: str = "") -> None:
        """弹出输入框让用户填要查的单词（也支持粘贴 / 预填）"""
        if not self.page:
            return

        import re
        sample_words = re.findall(r"[A-Za-z]{3,}", sample_context or "")
        hint = sample_words[0] if sample_words else "vocabulary"

        word_input = ft.TextField(
            label="要查询的单词 / 短语",
            hint_text=f"示例：{hint}",
            value=prefill or hint,
            autofocus=True,
            width=380,
            on_submit=lambda e: on_ok(e),
        )

        result_container = ft.Container(visible=False, width=420)
        lookup_btn = ft.ElevatedButton(
            "🔍 查询",
            bgcolor=COLOR_ACCENT,
            color=ft.Colors.WHITE,
        )
        status_text = ft.Text("", color=COLOR_MUTED, size=12, visible=False)

        def on_ok(_ev):
            word = word_input.value.strip()
            if not word:
                return
            lookup_btn.disabled = True
            lookup_btn.text = "查询中..."
            word_input.disabled = True
            status_text.value = f"正在查询「{word}」..."
            status_text.visible = True
            self.page.update()

            def do_lookup():
                try:
                    result = self._translator.lookup_word(word)
                    translation = result.get("translation") or ""
                    collocations = result.get("collocations") or []
                except Exception as e:
                    translation = f"[查询失败: {e}]"
                    collocations = []

                self._vocab_book.update_lookup(word, translation, collocations)

                phonetic = _phonetic(word)
                rows = []
                if phonetic:
                    rows.append(ft.Text(
                        spans=[
                            ft.TextSpan(word, ft.TextStyle(color=COLOR_ACCENT, size=18, weight=ft.FontWeight.BOLD)),
                            ft.TextSpan(f"  [{phonetic}]",
                                        ft.TextStyle(color=COLOR_MUTED, size=13,
                                                     font_family="Courier New")),
                        ]
                    ))
                else:
                    rows.append(ft.Text(word, color=COLOR_ACCENT, size=18, weight=ft.FontWeight.BOLD))
                rows.append(ft.Divider(height=8, color=COLOR_BORDER))

                if translation:
                    rows.append(ft.Text("释义", color=COLOR_MUTED, size=12, weight=ft.FontWeight.W_600))
                    rows.append(ft.Text(translation, color=COLOR_TEXT, size=14, selectable=True))
                else:
                    rows.append(ft.Text("（未查询到释义）", color=COLOR_MUTED, size=12, italic=True))

                if collocations:
                    rows.append(ft.Divider(height=12, color=COLOR_BORDER))
                    rows.append(ft.Text("常用搭配", color=COLOR_MUTED, size=12, weight=ft.FontWeight.W_600))
                    for c in collocations:
                        rows.append(ft.Container(
                            content=ft.Text(f"• {c}", color=COLOR_TRANSLATION, size=13, selectable=True),
                            padding=ft.Padding(8, 4, 8, 4),
                            border_radius=4,
                            bgcolor=COLOR_SURFACE,
                            margin=2,
                        ))
                else:
                    rows.append(ft.Divider(height=12, color=COLOR_BORDER))
                    rows.append(ft.Text("常用搭配：暂无", color=COLOR_MUTED, size=12, italic=True))

                result_container.content = ft.Column(rows, spacing=4, scroll=ft.ScrollMode.AUTO)
                result_container.height = 280
                result_container.visible = True
                word_input.visible = False
                status_text.visible = False
                lookup_btn.visible = False

                self.page.update()

            self.page.run_thread(do_lookup)

        lookup_btn.on_click = on_ok

        dlg = ft.AlertDialog(
            modal=True,
            title=ft.Text("查词", color=COLOR_ACCENT),
            content=ft.Container(
                content=ft.Column(
                    [word_input, status_text, result_container, lookup_btn],
                    spacing=8, tight=True,
                ),
                width=440,
                height=400,
            ),
            actions=[
                ft.TextButton("取消", on_click=lambda ev: _pop_dialog()),
            ],
        )
        _show_dialog(dlg)

    def _translate_vocab_word(self, word: str, trans_text: ft.Text, container: ft.Container, row: ft.Row) -> None:
        """翻译生词本中的单词（后台线程）"""
        trans_text.value = "翻译中..."
        self.page.update()

        def do_translate():
            try:
                result = self._translator.lookup_word(word)
                translation = result.get("translation") or ""
                collocations = result.get("collocations") or []
                # 更新生词本（同时存搭配）
                self._vocab_book.update_lookup(word, translation, collocations)
                trans_text.value = translation or "[无结果]"
            except Exception as e:
                trans_text.value = f"[出错: {e}]"
            self.page.update()

        self.page.run_thread(do_translate)

    def _show_vocab(self, e: ft.ControlEvent) -> None:
        words = self._vocab_book.get_all()
        content_rows = []

        for w in reversed(words[-50:]):  # 最近 50 条
            word_text = ft.Text(w["word"], color=COLOR_ACCENT, size=14, weight=ft.FontWeight.W_600)
            word_value = w["word"]
            word_ctx = w.get("context", "")

            trans_text = ft.Text(
                w["translation"] or "点击翻译",
                color=COLOR_TRANSLATION if w["translation"] else COLOR_MUTED,
                size=13,
                italic=not w["translation"],
            )
            word_btn = ft.TextButton(
                content=word_text,
                on_click=lambda ev, wv=word_value, ctx=word_ctx: self._prompt_lookup(ctx, prefill=wv),
            )

            # 子控件：单词行 + 翻译 + 搭配 + 语境
            children = [
                ft.Row([word_btn], spacing=6),
                trans_text,
            ]

            # 常用搭配（如果有）
            collocations = w.get("collocations") or []
            if collocations:
                collo_text = "🔗 搭配：" + " · ".join(collocations[:3])
                children.append(
                    ft.Text(
                        collo_text,
                        color=COLOR_MUTED,
                        size=11,
                        selectable=True,
                        max_lines=2,
                        overflow=ft.TextOverflow.ELLIPSIS,
                    )
                )

            if word_ctx:
                children.append(
                    ft.Text(
                        f"语境: {word_ctx[:100]}",
                        color=COLOR_MUTED,
                        size=11,
                        italic=True,
                        max_lines=2,
                        overflow=ft.TextOverflow.ELLIPSIS,
                    )
                )

            if w.get("book"):
                children.append(
                    ft.Text(
                        f"📚 {w['book']}",
                        color=COLOR_MUTED,
                        size=10,
                    )
                )

            container = ft.Container(
                content=ft.Column(children, spacing=2),
                padding=8,
                border_radius=6,
                bgcolor=COLOR_CARD,
                margin=2,
            )
            content_rows.append(container)

        if not content_rows:
            content_rows.append(ft.Text("生词本为空，长按段落可保存生词", color=COLOR_MUTED))

        export_btn = ft.ElevatedButton(
            content=ft.Text("⬇️ 导出生词本"),
            on_click=lambda ev: self._export_vocab(ev),
        )

        vocab_dlg = ft.AlertDialog(
            modal=True,
            title=ft.Text("生词本", color=COLOR_ACCENT),
            content=ft.Container(
                content=ft.Column([export_btn] + content_rows, scroll=ft.ScrollMode.AUTO, spacing=4),
                width=520,
                height=460,
            ),
            actions=[
                ft.TextButton(content=ft.Text("关闭"), on_click=lambda ev: _pop_dialog()),
            ],
        )
        _show_dialog(vocab_dlg)

    def _export_vocab(self, e: ft.ControlEvent) -> None:
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        path = filedialog.asksaveasfilename(
            title="导出生词本",
            defaultextension=".txt",
            filetypes=[("文本文件", "*.txt"), ("所有文件", "*.*")],
            initialfile="生词本.txt",
        )
        root.destroy()

        if path:
            self._vocab_book.export_to_text(path)
            _show_dialog(ft.SnackBar(ft.Text(f"已导出到: {path}")))

    def _update_book_info(self) -> None:
        if self._book:
            info = f"{self._book.title} · {self._book.author} · {len(self._book.chapters)} 章"
            self._book_info_label.value = info
            self._book_info_label.update()

    def _set_status(self, msg: str) -> None:
        self._status_label.value = msg
        if self._status_label.page:
            self._status_label.update()

    # ------------------------------------------------------------------
    # 启动
    # ------------------------------------------------------------------

    @staticmethod
    def run():
        ft.run(
            main=TranslatorApp,
            assets_dir="data",
            view=ft.AppView.FLET_APP,
        )
