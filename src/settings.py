# -*- coding: utf-8 -*-
"""
设置持久化模块
- 把用户配置（provider / api_key / base_url / model / prompt）保存到 settings.json
- 第一次启动时返回合理默认值
- 文件损坏时自动回退默认
"""

from __future__ import annotations

import json
from dataclasses import dataclass, asdict, field
from pathlib import Path
from typing import Optional

# 默认 settings.json 路径：和 translation_cache.json 同目录（cache 文件夹）
DEFAULT_SETTINGS_PATH = Path("cache") / "settings.json"

# 翻译服务商选项
PROVIDER_LOCAL = "local"          # Argo Translate（离线）
PROVIDER_GOOGLE = "google"        # Google Translate 网页版
PROVIDER_DEEPSEEK = "deepseek"    # DeepSeek（OpenAI 兼容）
PROVIDER_OPENAI_COMPAT = "openai_compat"  # 任意 OpenAI 兼容服务（自定义 base_url）

PROVIDERS = [
    (PROVIDER_DEEPSEEK, "DeepSeek（推荐）"),
    (PROVIDER_OPENAI_COMPAT, "OpenAI 兼容（自定义）"),
    (PROVIDER_LOCAL, "Argo Translate（离线）"),
    (PROVIDER_GOOGLE, "Google Translate（备用）"),
]

# 默认文学翻译 prompt —— 给 DeepSeek 这种 LLM 用的
DEFAULT_PROMPT = (
    "你是一位擅长英中文学翻译的译者。请将下列英文段落翻译成流畅、自然的中文，"
    "保持原文的语气、风格与节奏。专有名词（人名、地名、机构、武器型号等）"
    "首次出现时保留英文原文，后续可使用常见中文译法或继续保留英文。"
    "不要解释、不要加注，直接输出译文。\n\n原文："
)


@dataclass
class Settings:
    provider: str = PROVIDER_DEEPSEEK
    api_key: str = ""
    base_url: str = "https://api.deepseek.com"
    model: str = "deepseek-chat"
    prompt: str = DEFAULT_PROMPT
    from_lang: str = "en"
    to_lang: str = "zh"

    @classmethod
    def load(cls, path: Path | str = DEFAULT_SETTINGS_PATH) -> "Settings":
        p = Path(path)
        if not p.exists():
            return cls()
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                return cls()
            # 兜底：缺字段用默认
            defaults = cls()
            return cls(
                provider=data.get("provider", defaults.provider),
                api_key=data.get("api_key", defaults.api_key),
                base_url=data.get("base_url", defaults.base_url),
                model=data.get("model", defaults.model),
                prompt=data.get("prompt", defaults.prompt),
                from_lang=data.get("from_lang", defaults.from_lang),
                to_lang=data.get("to_lang", defaults.to_lang),
            )
        except Exception:
            return cls()

    def save(self, path: Path | str = DEFAULT_SETTINGS_PATH) -> None:
        p = Path(path)
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(
                json.dumps(asdict(self), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            # 配置写不进不影响程序运行，静默失败
            pass

    def update(
        self,
        provider: Optional[str] = None,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        prompt: Optional[str] = None,
        from_lang: Optional[str] = None,
        to_lang: Optional[str] = None,
    ) -> None:
        if provider is not None:
            self.provider = provider
        if api_key is not None:
            self.api_key = api_key
        if base_url is not None:
            self.base_url = base_url
        if model is not None:
            self.model = model
        if prompt is not None:
            self.prompt = prompt
        if from_lang is not None:
            self.from_lang = from_lang
        if to_lang is not None:
            self.to_lang = to_lang