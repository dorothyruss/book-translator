# 读书翻译器 (Book Translator)

一个基于 Python + Flet 的桌面双语阅读工具，支持 EPUB 电子书 + DeepSeek AI 翻译，提供清爽的暖色奶油界面。

> 个人使用项目。在新机器上拉下来 → 装依赖 → 填一个 API key → 跑。

## 功能特性

- **EPUB 文件阅读**：自动解析章节、段落
- **AI 翻译（DeepSeek）**：基于 DeepSeek 大模型的中英互译，支持自定义 prompt
- **双语对照**：原文 + 译文并排显示
- **整章翻译**：一键翻译整章
- **阅读进度记忆**：自动保存/恢复每本书的位置
- **生词本**：点击段落旁的书签图标保存，可导出为 TXT
- **本地缓存**：翻译结果缓存到 `cache/translation_cache.json`，二次阅读零开销

## 系统要求

- Python 3.10+
- Windows / macOS / Linux
- 首次运行需要联网（调用 DeepSeek API 翻译）

## 安装与运行

### 1. 克隆仓库

```bash
git clone https://github.com/<你的用户名>/translator.git
cd translator
```

### 2. 安装依赖

```bash
pip install -r requirements.txt
```

### 3. 配置 API Key

首次运行前，**手动创建** `cache/settings.json`：

```json
{
  "provider": "deepseek",
  "api_key": "把你的 DeepSeek API key 填在这里",
  "base_url": "https://api.deepseek.com",
  "model": "deepseek-chat",
  "prompt": "你是一位擅长英中文学翻译的译者。请将下列英文段落翻译成流畅、自然的中文，保持原文的语气、风格与节奏。专有名词（人名、地名、机构、武器型号等）首次出现时保留英文原文，后续可使用常见中文译法或继续保留英文。不要解释、不要加注，直接输出译文。\n\n原文：",
  "from_lang": "en",
  "to_lang": "zh"
}
```

> **注意**：本仓库的 `.gitignore` 已过滤 `cache/` 目录，**不会**上传你的 key、设置、生词本、翻译缓存。

### 4. 运行

```bash
python app.py
```

## 使用方法

1. **打开书籍**：点击左上角书本图标，选择 `.epub` 文件
2. **选择语言**：顶部选源语言 / 目标语言 → 点"应用"
3. **翻译段落**：双击任意段落获取译文
4. **整章翻译**：章节标题下方点"✨ 翻译全章"
5. **保存生词**：段落旁边的 🔖 图标 → 弹出保存框
6. **查看生词本**：右上角 🔖 图标

## 项目结构

```
translator/
├── app.py              # 入口
├── requirements.txt    # 依赖清单
├── .gitignore          # 过滤 cache/、*.epub、测试脚本等
├── src/
│   ├── ui.py              # Flet 主界面
│   ├── epub_parser.py     # EPUB 解析
│   ├── translator.py      # 翻译封装（DeepSeek）
│   ├── progress_manager.py# 阅读进度 + 生词本
│   └── settings.py        # 设置加载
└── README.md
```

> 运行后会自动创建 `cache/` 和 `data/` 目录，**不需要**预先存在。

## 换电脑步骤

1. `git clone` 拉项目（见上）
2. `pip install -r requirements.txt`
3. 在新机器上手动填一份 `cache/settings.json`（含 API key）
4. `python app.py`
5. 翻译缓存、生词本、进度**不会**跟着过来 —— 它们在本地 cache 里，从零开始

> 旧机器的 `cache/translation_cache.json` **可以手动复制**过来复用（但 key 不要共用）。

## 常见问题

**Q: 翻译模型下载失败？**
A: Argos 模型相关问题已废弃 —— 当前用 DeepSeek API，需要 API key 和网络。

**Q: API key 安全？**
A: `cache/settings.json` 在 `.gitignore` 里，**不会**被推送到 GitHub。

**Q: 支持 PDF？**
A: 当前仅 EPUB。

## License

MIT（个人项目，按你的需要使用）