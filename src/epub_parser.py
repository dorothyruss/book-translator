# -*- coding: utf-8 -*-
"""
EPUB 解析模块
支持：
1. 多文件型：每个章节一个 HTML 文件
2. 单文件型：整本书只有一个 HTML，按章节标题内部分段
"""

from __future__ import annotations

import re
import warnings
from pathlib import Path
from typing import Optional

from bs4 import BeautifulSoup
from bs4 import XMLParsedAsHTMLWarning
from ebooklib import epub

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)


class EpubChapter:
    def __init__(self, index: int, title: str, paragraphs: list[str]):
        self.index = index
        self.title = title
        self.paragraphs = paragraphs

    def __repr__(self) -> str:
        return f"<Chapter {self.index}: {self.title!r} ({len(self.paragraphs)} 段)>"


class EpubBook:
    def __init__(
        self,
        title: str,
        author: str,
        language: str,
        chapters: list[EpubChapter],
        cover_image: bytes | None,
        raw_path: Path,
    ):
        self.title = title
        self.author = author
        self.language = language
        self.chapters = chapters
        self.cover_image = cover_image
        self.raw_path = raw_path

    @property
    def total_paragraphs(self) -> int:
        return sum(len(c.paragraphs) for c in self.chapters)

    def get_paragraph_ref(self, chapter_idx: int, para_idx: int) -> str:
        return f"{self.raw_path.stem}::{chapter_idx}::{para_idx}"


# 章节标题模式（英文为主，也支持中文）
_CHAPTER_TITLE_RE = re.compile(
    r"^(Chapter|Part|Introduction|Preface|Foreword|Appendix|"
    r"Prologue|Epilogue|Afterword|Conclusion|"
    r"Acknowledgments|Note to|Glossary|Index|Bibliography|"
    r"第[一二三四五六七八九十\d]+[章节部篇]|序[言章]?|导[言章]?|"
    r"尾声|跋|后记|引言|开篇|序幕|补遗|注[释记])[\s:].*",
    re.IGNORECASE,
)


def _is_chapter_boundary(text: str) -> tuple[bool, str]:
    """
    判断一段文本是否像正文章节标题。
    返回 (is_boundary, title_type)。
    title_type: 'chapter' | 'frontmatter' | 'none'
    """
    text = text.strip()
    if len(text) < 3 or len(text) > 150:
        return False, "none"

    skip_prefixes = (
        "table of contents", "acknowledgments", "about the author",
        "also by", "copyright", "isbn", "published by",
        "dedication", "epigraph", "notes", "preface to",
        "author's note", "about this book", "how to read",
        "part i:", "part ii:", "part iii:", "part iv:", "part v:",
    )
    t_lower = text.lower()
    for p in skip_prefixes:
        if t_lower.startswith(p) or t_lower == p:
            return False, "frontmatter"

    if bool(_CHAPTER_TITLE_RE.match(text)):
        return True, "chapter"

    return False, "none"


def _skip_toc_region(blocks: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """
    跳过 HTML 开头的目录区域。
    识别启发式：
      - 段落长度很短 (<30) 且常常跟着数字（比如 "1  Chapter One" / "Chapter 1.... 5"）
      - 当遇到第一个明显长的段落（>=80）就当作正文起点
      - 找不到则原样返回
    """
    if not blocks:
        return blocks

    def _looks_like_toc_entry(text: str) -> bool:
        if len(text) > 60:
            return False
        # 出现连点 "."（TOC 内常见 "...... 12"）或末尾页码 → 目录条目
        if "...." in text or "... " in text:
            return True
        # 末尾是纯数字
        return bool(re.search(r"\d+\s*$", text)) and len(text) < 40

    # 如果开头就是一个长段落（>80），直接认为没有 TOC
    if len(blocks[0][1]) >= 80:
        return blocks

    # 跳过前导若干"TOC 风格"的短段落
    for i, (tag, text) in enumerate(blocks):
        if not _looks_like_toc_entry(text):
            # 找到正文起点
            return blocks[i:]
    return blocks[1:]  # 全部都是目录也至少丢掉一段


def _extract_blocks(soup: BeautifulSoup) -> list[tuple[str, str]]:
    """提取 body 下所有有意义文本块，(tag_name, text)"""
    body = soup.find("body")
    root = body if body else soup
    blocks = []
    for tag in root.find_all(
        ["p", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote"]
    ):
        text = tag.get_text(" ", strip=True)
        # 合并 <br> 等造成的中间空白
        text = re.sub(r"\s+", " ", text).strip()
        if text and len(text) >= 5:
            # 保留完整正文，不截断
            blocks.append((tag.name, text))
    return blocks


def _split_blocks_into_chapters(
    blocks: list[tuple[str, str]], fallback_title: str
) -> list[EpubChapter]:
    """把文本块列表按章节标题分段，返回章节列表（索引待填充）"""
    chapters: list[EpubChapter] = []
    current_paras: list[str] = []
    current_title = fallback_title

    i = 0
    while i < len(blocks):
        tag, text = blocks[i]
        is_boundary, _ = _is_chapter_boundary(text)
        is_tag_header = tag in ("h1", "h2", "h3")

        if (is_boundary or is_tag_header) and current_paras:
            chapters.append(EpubChapter(-1, current_title, current_paras[:]))
            current_paras.clear()

        if is_boundary or is_tag_header:
            current_title = text
        else:
            if len(text) >= 10:
                current_paras.append(text)

        i += 1

    if current_paras:
        chapters.append(EpubChapter(-1, current_title, current_paras[:]))

    return chapters


def _clean_html_text(html_content: str) -> list[str]:
    """把一段 HTML 转成清洗后的段落列表"""
    soup = BeautifulSoup(html_content, "lxml")

    for tag in soup.find_all(["sup", "span", "em", "i", "b", "strong"]):
        tag.unwrap()

    raw = soup.get_text(separator="\n", strip=True)
    lines = [ln.strip() for ln in raw.splitlines()]
    paragraphs: list[str] = []

    for line in lines:
        if len(line) < 3:
            continue
        # 长段落只在翻译引擎一次性吃不下时再做软拆分；
        # 这里不强制拆，保留完整段落。
        paragraphs.append(line)

    return paragraphs


def _split_long_paragraph(text: str, max_len: int = 50) -> list[str]:
    # 英文句子结尾标点
    pattern = re.compile(r"(?<=[.!?])\s+")
    parts = []
    start = 0
    for match in pattern.finditer(text):
        # 在句子结束后切，但不要超过 max_len
        if match.end() - start > max_len:
            # 句子太长，找逗号或空格切
            mid = start + max_len
            space_pos = text.rfind(" ", start, mid)
            if space_pos > start:
                parts.append(text[start:space_pos].strip())
                start = space_pos + 1
        else:
            parts.append(text[start:match.end()].strip())
            start = match.end()

    remaining = text[start:].strip()
    if remaining:
        if len(remaining) <= max_len or not parts:
            parts.append(remaining)
        else:
            # 继续按空格切剩余部分
            pos = start
            while pos < len(text):
                end = min(pos + max_len, len(text))
                if end < len(text):
                    space = text.rfind(" ", pos, end)
                    if space > pos:
                        parts.append(text[pos:space].strip())
                        pos = space + 1
                    else:
                        parts.append(text[pos:end].strip())
                        pos = end
                else:
                    parts.append(text[pos:].strip())
                    break

    return [p for p in parts if p]


def _flatten_toc(items) -> list[tuple[str, str]]:
    result = []
    for item in items:
        if isinstance(item, tuple):
            result.extend(_flatten_toc([item]))
        else:
            attrs = getattr(item, "attributes", {}) or {}
            href = attrs.get("href", "")
            title = getattr(item, "title", None) or ""
            if href:
                result.append((title, href))
            result.extend(_flatten_toc(getattr(item, "children", [])))
    return result


def _is_nav_file(name: str) -> bool:
    n = name.lower()
    return (
        n in ("nav.xhtml", "nav.html", "toc.xhtml", "toc.html", "toc.ncx")
        or n.startswith("nav.")
        or n.endswith(".ncx")
    )


def load_epub(epub_path: str | Path) -> EpubBook:
    path = Path(epub_path)
    if not path.exists():
        raise FileNotFoundError(f"EPUB 文件不存在: {path}")

    try:
        book = epub.read_epub(str(path))
    except Exception as e:
        raise ValueError(f"无法解析 EPUB 文件: {e}")

    # --- 元数据 ---
    def _meta(book, key: str) -> str:
        raw = book.get_metadata("DC", key)
        if not raw:
            return "未知"
        val = raw[0][0] if isinstance(raw, list) else str(raw)
        import re as _re
        val = _re.sub(r"^\[|\]$", "", val)
        val = _re.sub(r"^\(|\)$", "", val)
        return val.strip() or "未知"

    title = _meta(book, "title")
    author = _meta(book, "creator")
    language = _meta(book, "language")

    # --- 封面 ---
    cover_image: bytes | None = None
    for item in book.get_items():
        if item.get_name() == "cover.xhtml":
            continue
        if item.get_type() == 9:  # IMAGE
            if cover_image is None:
                cover_image = item.get_content()
                break

    # --- 建立 href → EpubHtml 映射 ---
    href_to_item: dict[str, epub.EpubHtml] = {}
    for item in book.get_items():
        if isinstance(item, epub.EpubHtml):
            name = item.get_name()
            href_to_item[name] = item
            if "/" in name:
                short = name.rsplit("/", 1)[-1]
                href_to_item[short] = item

    def _resolve_href(href: str) -> Optional[epub.EpubHtml]:
        base = href.split("#")[0]
        if base in href_to_item:
            return href_to_item[base]
        if "/" in base:
            short = base.rsplit("/", 1)[-1]
            if short in href_to_item:
                return href_to_item[short]
        return None

    # --- 按 spine 顺序收集所有正文 HTML ---
    spine_htmls: list[epub.EpubHtml] = []
    for item_ref in book.spine:
        item = book.get_item_with_id(item_ref[0])
        if isinstance(item, epub.EpubHtml) and not _is_nav_file(item.get_name()):
            spine_htmls.append(item)

    # --- 策略 1：TOC 有 href，直接用 TOC ---
    toc_entries = _flatten_toc(book.toc) if book.toc else []
    toc_has_hrefs = any(href for _, href in toc_entries)

    chapters: list[EpubChapter] = []
    used_files: set[str] = set()

    if toc_has_hrefs:
        for toc_title, toc_href in toc_entries:
            item = _resolve_href(toc_href)
            if item is None:
                continue
            href = item.get_name()
            if href in used_files:
                continue

            content = item.get_content().decode("utf-8", errors="replace")
            soup = BeautifulSoup(content, "lxml")
            blocks = _extract_blocks(soup)

            if len(blocks) > 15:
                # 单文件多章节型：跳过 TOC 区域后内部分段
                blocks = _skip_toc_region(blocks)
                raw_chs = _split_blocks_into_chapters(blocks, toc_title.strip() or f"第 {len(chapters) + 1} 章")
                for ch in raw_chs:
                    if ch.paragraphs:
                        chapters.append(ch)
                        used_files.add(href)
            else:
                # 多文件单章节型：直接用全文
                paragraphs = _clean_html_text(content)
                if paragraphs:
                    chapter_title = toc_title.strip() if toc_title else f"第 {len(chapters) + 1} 章"
                    chapters.append(EpubChapter(-1, chapter_title, paragraphs))
                    used_files.add(href)

    # --- 策略 2：按 spine 顺序内部分段 ---
    if not chapters:
        for item in spine_htmls:
            href = item.get_name()
            if href in used_files:
                continue

            content = item.get_content().decode("utf-8", errors="replace")
            soup = BeautifulSoup(content, "lxml")
            blocks = _extract_blocks(soup)

            if len(blocks) > 15:
                blocks = _skip_toc_region(blocks)
                raw_chs = _split_blocks_into_chapters(blocks, title)
                for ch in raw_chs:
                    if ch.paragraphs:
                        chapters.append(ch)
                        used_files.add(href)
            elif blocks:
                paragraphs = _clean_html_text(content)
                if paragraphs:
                    soup2 = BeautifulSoup(content, "lxml")
                    title_tag = soup2.find(["h1", "h2", "h3", "title"])
                    chapter_title = (
                        title_tag.get_text(strip=True) if title_tag else f"第 {len(chapters) + 1} 章"
                    )
                    chapters.append(EpubChapter(-1, chapter_title, paragraphs))
                    used_files.add(href)

    # --- 策略 3：扫描所有 HTML（兜底） ---
    if not chapters:
        for item in book.get_items():
            if not isinstance(item, epub.EpubHtml):
                continue
            href = item.get_name()
            if _is_nav_file(href) or href in used_files:
                continue

            content = item.get_content().decode("utf-8", errors="replace")
            soup = BeautifulSoup(content, "lxml")
            blocks = _extract_blocks(soup)

            if len(blocks) > 5:
                blocks = _skip_toc_region(blocks)
                raw_chs = _split_blocks_into_chapters(blocks, title)
                for ch in raw_chs:
                    if ch.paragraphs:
                        chapters.append(ch)
                        used_files.add(href)
                if chapters:
                    break

    if not chapters:
        raise ValueError("EPUB 中未找到可解析的章节内容")

    # --- 填充连续索引 ---
    for i, ch in enumerate(chapters):
        ch.index = i

    return EpubBook(
        title=title,
        author=author,
        language=language,
        chapters=chapters,
        cover_image=cover_image,
        raw_path=path,
    )
