# -*- coding: utf-8 -*-
"""
读书翻译器 - 主入口

Usage:
    python app.py

首次运行会自动下载 Argos-Translate 翻译模型（约几十 MB），请保持网络连接。
"""

import sys
import warnings

# 忽略 Flet 的一些不必要警告
warnings.filterwarnings("ignore", category=DeprecationWarning)
warnings.filterwarnings("ignore", category=UserWarning, module="flet")

from src.ui import TranslatorApp

if __name__ == "__main__":
    TranslatorApp.run()
