# -*- coding: utf-8 -*-
"""
翻译引擎模块
优先级（按 settings.provider）：
  - PROVIDER_DEEPSEEK / PROVIDER_OPENAI_COMPAT：OpenAI 兼容 ChatCompletion API
  - PROVIDER_LOCAL：本地 Argo Translate（完全离线）
  - PROVIDER_GOOGLE：Google Translate 网页版（备用）

DeepSeek 调用失败时自动降级到 Argo / Google。
"""

from __future__ import annotations

import json
import os
import ssl
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from .settings import Settings

try:
    import httpx
    _HTTPX_AVAILABLE = True
except ImportError:
    _HTTPX_AVAILABLE = False

try:
    import argostranslate.translate as argo_translate
    _ARGO_AVAILABLE = True
except ImportError:
    _ARGO_AVAILABLE = False

# Google Translate API 映射
_GOOGLE_LANG_MAP = {
    "en": "en",
    "zh": "zh-CN",
    "ja": "ja",
    "ko": "ko",
    "fr": "fr",
    "de": "de",
    "es": "es",
    "it": "it",
    "ru": "ru",
    "pt": "pt",
    "ar": "ar",
    "th": "th",
    "vi": "vi",
    "tr": "tr",
    "pl": "pl",
    "nl": "nl",
    "id": "id",
    "ms": "ms",
    "hi": "hi",
    "bn": "bn",
    "ur": "ur",
    "fa": "fa",
    "he": "iw",
    "uk": "uk",
    "cs": "cs",
    "sv": "sv",
    "da": "da",
    "no": "no",
    "fi": "fi",
    "el": "el",
}


def _to_google_lang(code: str) -> str:
    return _GOOGLE_LANG_MAP.get(code, code)


class Translator:
    """
    翻译引擎：优先 Argo Translate 本地离线翻译，备用 Google Translate API。
    - Argo 完全离线，翻译质量好
    - Google API 需网络连接，自动走系统代理
    - 内置翻译缓存（JSON 文件持久化）
    - 支持批量翻译，自动限速
    """

    _BASE_URL = "https://translate.google.com/translate_a/single"
    _HEADERS = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "*/*",
        "Accept-Language": "en-US,en;q=0.9",
    }

    def __init__(
        self,
        cache_dir: str | Path = "cache",
        settings: Optional["Settings"] = None,
    ):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(exist_ok=True)
        self._cache_file = self.cache_dir / "translation_cache.json"
        self._cache: dict[str, str] = self._load_cache()
        self._init_status = "就绪"
        self._current_from_lang: Optional[str] = None
        self._current_to_lang: Optional[str] = None
        self._httpx_available = _HTTPX_AVAILABLE
        self._argo_available = _ARGO_AVAILABLE
        self._proxy = self._detect_proxy()
        self._argo_translation = None  # Argo translation object
        # 延迟加载 settings，避免循环依赖
        self._settings = settings
        if self._settings is None:
            try:
                from .settings import Settings
                self._settings = Settings.load(self.cache_dir / "settings.json")
            except Exception:
                self._settings = None

    def _detect_proxy(self) -> Optional[str]:
        """检测系统代理：优先读环境变量，自动扫描常用端口"""
        for key in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
            val = os.environ.get(key)
            if val:
                return val
        # 常见代理端口自动检测
        import socket
        for port in (5747, 7890, 7891, 1080, 10808, 10809, 8080, 8118, 9090):
            try:
                sock = socket.create_connection(("127.0.0.1", port), timeout=1)
                sock.close()
                return f"http://127.0.0.1:{port}"
            except (OSError, TimeoutError):
                continue
        return None

    def _load_cache(self) -> dict[str, str]:
        if self._cache_file.exists():
            try:
                return json.loads(self._cache_file.read_text(encoding="utf-8"))
            except Exception:
                return {}
        return {}

    def _save_cache(self) -> None:
        try:
            self._cache_file.write_text(
                json.dumps(self._cache, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass

    @property
    def init_status(self) -> str:
        return self._init_status

    def setup(self, from_lang: str, to_lang: str) -> bool:
        self._current_from_lang = from_lang
        self._current_to_lang = to_lang
        self._argo_translation = None
        self._init_status = f"就绪 {from_lang} → {to_lang}"
        return True

    def update_settings(self, settings: "Settings") -> None:
        """设置面板保存后调用，让翻译器切到新的 provider / api_key"""
        self._settings = settings
        # 切 provider 后把 Argo 的延迟句柄清掉，下次再按 provider 路由
        self._argo_translation = None
        self._init_status = f"就绪 {settings.from_lang} → {settings.to_lang} ({settings.provider})"

    def _llm_translate(self, text: str) -> Optional[str]:
        """
        用 OpenAI 兼容 ChatCompletion API 翻译（DeepSeek / 自定义兼容服务）。
        返回译文；失败抛异常，让调用方降级到 Argo / Google。
        """
        if not self._settings:
            raise RuntimeError("settings 未初始化")
        api_key = self._settings.api_key.strip()
        if not api_key:
            raise RuntimeError("API Key 为空，请在设置中填写")

        provider = self._settings.provider
        base_url = self._settings.base_url.rstrip("/")
        model = self._settings.model.strip() or "deepseek-chat"

        # 组装请求体
        user_content = self._settings.prompt + text
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": "You are a professional literary translator."},
                {"role": "user", "content": user_content},
            ],
            "temperature": 0.3,
            "stream": False,
        }
        url = f"{base_url}/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

        body = json.dumps(payload).encode("utf-8")

        if self._httpx_available:
            with httpx.Client(
                timeout=60.0,
                follow_redirects=True,
                trust_env=False,
                proxy=self._proxy,
            ) as client:
                resp = client.post(url, headers=headers, content=body)
        else:
            req = urllib.request.Request(url, data=body, headers=headers, method="POST")
            ctx = ssl.create_default_context()
            with urllib.request.urlopen(req, timeout=60, context=ctx) as response:
                raw = response.read().decode("utf-8")
                resp = type("R", (), {"status_code": 200, "text": raw, "raise_for_status": lambda self: None})()

        if resp.status_code != 200:
            raise RuntimeError(f"HTTP {resp.status_code}: {getattr(resp, 'text', '')[:200]}")

        try:
            data = json.loads(resp.text if hasattr(resp, "text") else resp.read().decode("utf-8"))
        except Exception as e:
            raise RuntimeError(f"解析响应失败: {e}")

        if "error" in data:
            raise RuntimeError(f"API 错误: {data['error']}")
        choices = data.get("choices") or []
        if not choices:
            raise RuntimeError(f"API 返回无 choices: {json.dumps(data)[:200]}")
        msg = choices[0].get("message") or {}
        result = (msg.get("content") or "").strip()
        if not result:
            raise RuntimeError("API 返回内容为空")
        return result

    def _ensure_argo(self) -> bool:
        """延迟初始化 Argo，只在真正需要翻译时调用"""
        if self._argo_translation is not None:
            return True
        if not self._argo_available:
            return False

        from_lang = self._current_from_lang or "en"
        to_lang = self._current_to_lang or "zh"

        try:
            langs = argo_translate.get_installed_languages()
            lang_from = next((l for l in langs if l.code == from_lang), None)
            lang_to = next((l for l in langs if l.code == to_lang), None)
            if lang_from and lang_to:
                self._argo_translation = lang_from.get_translation(lang_to)
                return True
        except Exception:
            pass
        return False

    def translate(self, text: str) -> str:
        if not text or not text.strip():
            return text

        # A 方案 key：len(text) + sha256(text).hex[:16]
        # 短段不撞 key；超长段也几乎不会出现"前 N 字符相同"。
        # 旧缓存 key = text[:200]，本次运行命中失败后会自然失效并重新翻译。
        import hashlib
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
        cache_key = f"sha256:{len(text)}:{digest}"

        if cache_key in self._cache:
            return self._cache[cache_key]

        if not self._current_from_lang:
            self._current_from_lang = "en"
        if not self._current_to_lang:
            self._current_to_lang = "zh"

        # 1) 优先按用户配置走 LLM（DeepSeek / OpenAI 兼容）
        provider = self._settings.provider if self._settings else None
        if provider in ("deepseek", "openai_compat"):
            try:
                result = self._llm_translate(text)
                if result:
                    self._cache[cache_key] = result
                    self._save_cache()
                    return result
            except Exception as e:
                # 失败时不要立刻 return，继续走 Argo / Google 兜底
                llm_err = f"[LLM {provider} 失败: {e}]"
            else:
                llm_err = None
        else:
            llm_err = None

        # 2) Argo 本地离线兜底
        if self._argo_available and self._argo_translation is None:
            self._ensure_argo()

        if self._argo_translation:
            try:
                result = self._argo_translation.translate(text)
                if result:
                    self._cache[cache_key] = result
                    self._save_cache()
                    return result
            except Exception:
                pass

        # 备用 Google Translate API
        try:
            sl = _to_google_lang(self._current_from_lang)
            tl = _to_google_lang(self._current_to_lang)
            params = urllib.parse.urlencode({
                "q": text,
                "sl": sl,
                "tl": tl,
                "dt": "t",
                "client": "gtx",
            })
            url = f"{self._BASE_URL}?{params}"

            if self._httpx_available:
                with httpx.Client(timeout=15.0, follow_redirects=True, trust_env=False, proxy=self._proxy) as client:
                    resp = client.get(url, headers=self._HEADERS)
                    resp.raise_for_status()
                    data = resp.json()
            else:
                ctx = ssl.create_default_context()
                req = urllib.request.Request(url, headers=self._HEADERS)
                with urllib.request.urlopen(req, timeout=15, context=ctx) as response:
                    data = json.loads(response.read().decode("utf-8"))

            if isinstance(data, list) and len(data) >= 2:
                translated_text = "".join(
                    segment[0] for segment in data[0] if isinstance(segment, list)
                )
            else:
                translated_text = str(data)

            if not translated_text or translated_text == "null":
                return "[翻译失败: 空响应]"

            self._cache[cache_key] = translated_text
            self._save_cache()
            return translated_text

        except Exception as e:
            msg = f"[翻译出错: {e}]"
            if llm_err:
                msg += f"（{llm_err}）"
            return msg

    def translate_batch(self, texts: list[str]) -> list[str]:
        results = []
        for text in texts:
            results.append(self.translate(text))
            time.sleep(0.5)
        return results

    def lookup_word(self, word: str) -> dict:
        """查询单词：返回 {translation, collocations}

        - translation: 单词翻译（用 prompt 引导只回译文）
        - collocations: 常用搭配列表（3-5 条）
        - 不支持 LLM 时返回原始 translate() 结果 + 空搭配
        """
        word = (word or "").strip()
        result = {"word": word, "translation": "", "collocations": []}

        if not word:
            return result

        # 缓存 key：用 word 本身（小写）当 key，不带 hash；这样同一词多次查就命中
        cache_key = f"word:{word.lower()}"
        if cache_key in self._cache:
            try:
                cached = json.loads(self._cache[cache_key])
                if isinstance(cached, dict) and cached.get("translation"):
                    return cached
            except Exception:
                pass

        provider = self._settings.provider if self._settings else None

        # 1) LLM 查词（DeepSeek / OpenAI 兼容）—— 让模型直接返回 JSON
        if provider in ("deepseek", "openai_compat"):
            try:
                data = self._llm_lookup(word)
                if data and data.get("translation"):
                    self._cache[cache_key] = json.dumps(data, ensure_ascii=False)
                    self._save_cache()
                    return data
            except Exception:
                pass

        # 2) 兜底：用普通 translate 跑一次，搭配合空
        try:
            result["translation"] = self.translate(word)
        except Exception:
            result["translation"] = "[查词失败]"

        self._cache[cache_key] = json.dumps(result, ensure_ascii=False)
        self._save_cache()
        return result

    def _llm_lookup(self, word: str) -> dict | None:
        """用 LLM 查单词，返回 {translation, collocations}"""
        if not self._settings:
            return None
        api_key = self._settings.api_key.strip()
        if not api_key:
            return None

        base_url = self._settings.base_url.rstrip("/")
        model = self._settings.model.strip() or "deepseek-chat"

        target_lang = self._current_to_lang or "zh"
        target_name = self._lang_name(target_lang)

        system_prompt = (
            "You are a dictionary assistant. "
            "Given a word/phrase, respond ONLY with a JSON object in this exact shape, "
            "no markdown, no extra text:\n"
            '{"translation": "<meaning in target language>", '
            '"collocations": ["<phrase 1>", "<phrase 2>", "<phrase 3>"]}\n'
            f"- translation: concise meaning(s) in {target_name}, separated by '; '\n"
            "- collocations: 3-5 common collocations/phrases using this word, "
            "  each formatted as '<phrase> — <meaning>' if translation is helpful, "
            "  or just the phrase\n"
            "- Keep collocations short and natural\n"
            "- If the word is not a real word, set translation to empty string"
        )

        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": word},
            ],
            "temperature": 0.2,
            "stream": False,
        }

        url = f"{base_url}/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        body = json.dumps(payload).encode("utf-8")

        if self._httpx_available:
            with httpx.Client(
                timeout=30.0,
                follow_redirects=True,
                trust_env=False,
                proxy=self._proxy,
            ) as client:
                resp = client.post(url, headers=headers, content=body)
        else:
            req = urllib.request.Request(url, data=body, headers=headers, method="POST")
            ctx = ssl.create_default_context()
            with urllib.request.urlopen(req, timeout=30, context=ctx) as response:
                raw = response.read().decode("utf-8")
                resp = type("R", (), {"status_code": 200, "text": raw, "raise_for_status": lambda self: None})()

        if resp.status_code != 200:
            raise RuntimeError(f"HTTP {resp.status_code}")

        data = json.loads(resp.text if hasattr(resp, "text") else resp.read().decode("utf-8"))
        choices = data.get("choices") or []
        if not choices:
            return None
        msg = choices[0].get("message") or {}
        content = (msg.get("content") or "").strip()
        if not content:
            return None

        # 容错：有时模型会包 ```json ... ```，剥掉
        if content.startswith("```"):
            content = content.strip("`")
            if content.startswith("json"):
                content = content[4:]
            content = content.strip()

        try:
            parsed = json.loads(content)
        except Exception:
            # 兜底：当作普通翻译返回
            return {"word": word, "translation": content, "collocations": []}

        translation = (parsed.get("translation") or "").strip()
        collocations = parsed.get("collocations") or []
        if not isinstance(collocations, list):
            collocations = []
        # 过滤空
        collocations = [str(c).strip() for c in collocations if str(c).strip()][:5]

        return {"word": word, "translation": translation, "collocations": collocations}

    @staticmethod
    def _lang_name(code: str) -> str:
        return {
            "zh": "中文",
            "en": "English",
            "ja": "日本語",
            "ko": "한국어",
            "fr": "Français",
            "de": "Deutsch",
            "es": "Español",
        }.get(code, code)


# 常用语言对预设
COMMON_LANG_PAIRS = [
    ("en", "zh", "English → 中文"),
    ("en", "ja", "English → 日本語"),
    ("en", "ko", "English → 한국어"),
    ("en", "fr", "English → Français"),
    ("en", "de", "English → Deutsch"),
    ("en", "es", "English → Español"),
    ("ja", "zh", "日本語 → 中文"),
    ("ko", "zh", "한국어 → 中文"),
    ("de", "zh", "Deutsch → 中文"),
    ("fr", "zh", "Français → 中文"),
]
