"""路径层：把「随包只读资源」和「用户可写目录」分开。

打包成独立程序后，程序本体所在的目录是临时解包的只读目录，
配置、.env、术语表这些需要用户改的东西必须落在系统标准的用户目录里，
否则换个电脑、换个用户就直接跑不起来。
"""

from __future__ import annotations

import os
import json
import shutil
import sys
from pathlib import Path

DEFAULT_TOPIC = "我的研究主题"
ENV_TEMPLATE = """# Folio 的密钥文件。在等号后面填真实值，留空表示不用这个功能。

# 翻译和摘要用的模型 key（OpenAI 兼容服务）。
# 用官方 DeepSeek 时才需要；换成自己部署的 Ollama / vLLM / one-api 通常不用 key。
DEEPSEEK_API_KEY=

# 归档到 Zotero 才需要，在 zotero.org/settings/keys 新建。
ZOTERO_API_KEY=
ZOTERO_USER_ID=
"""


def bundle_root() -> Path:
    """随包的只读资源：提示词、术语表模板、示例配置、网页静态文件。"""
    frozen = getattr(sys, "_MEIPASS", None)  # PyInstaller 解包目录
    if frozen:
        return Path(frozen)
    return Path(__file__).resolve().parent.parent


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def user_dir() -> Path:
    """用户可写的配置目录，可用环境变量 FOLIO_HOME 覆盖。"""
    override = (os.environ.get("FOLIO_HOME") or "").strip()
    if override:
        return Path(override).expanduser()
    home = Path.home()
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / "Folio"
    if os.name == "nt":
        return Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming") / "Folio"
    return Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config") / "folio"


def default_library_root() -> Path:
    return Path.home() / "Documents" / "Folio"


def detect_vault() -> Path | None:
    """找一个已经存在的 Obsidian vault，找不到就返回 None。"""
    home = Path.home()
    candidates: list[Path] = []
    if sys.platform == "darwin":
        icloud = home / "Library" / "Mobile Documents" / "iCloud~md~obsidian" / "Documents"
        if icloud.is_dir():
            candidates += sorted(path for path in icloud.iterdir() if path.is_dir())
    candidates += [home / "Documents" / "Obsidian", home / "Obsidian", home / "ObsidianVault"]
    for path in candidates:
        if (path / ".obsidian").is_dir():
            return path
    return None


def config_candidates() -> list[Path]:
    """配置查找顺序：--config > FOLIO_CONFIG > 用户目录 > 随包目录（源码运行时的项目根）。"""
    items: list[Path] = []
    env = (os.environ.get("FOLIO_CONFIG") or "").strip()
    if env:
        items.append(Path(env).expanduser())
    items.append(user_dir() / "config.toml")
    items.append(bundle_root() / "config.toml")
    return items


def _set_section_flag(text: str, section: str, key: str, value: str) -> str:
    """在指定 [section] 里把 key 改成 value，模板改版也不会失效。"""
    lines = text.splitlines()
    inside = False
    for index, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            inside = stripped == f"[{section}]"
            continue
        if inside and stripped.split("=", 1)[0].strip() == key:
            lines[index] = f"{key} = {value}"
            break
    return "\n".join(lines)


def _render_example(template: str) -> str:
    vault = detect_vault()
    text = template.replace('"LIBRARY_ROOT_PLACEHOLDER"', json.dumps(str(default_library_root()), ensure_ascii=False))
    if vault:
        return text.replace('"VAULT_PLACEHOLDER"', json.dumps(str(vault), ensure_ascii=False))
    text = text.replace('"VAULT_PLACEHOLDER"', json.dumps(str(Path.home() / "Documents" / "Obsidian"), ensure_ascii=False))
    # 没检测到 vault 就先关掉 Obsidian，免得在别人电脑上凭空建一堆空目录
    return _set_section_flag(text, "obsidian", "enabled", "false")


def ensure_config(created: list[str] | None = None) -> Path:
    """返回可用的配置文件路径；一份都没有就按模板生成到用户目录。"""
    for path in config_candidates():
        if path.is_file():
            return path
    target = user_dir() / "config.toml"
    template_path = bundle_root() / "config.example.toml"
    target.parent.mkdir(parents=True, exist_ok=True)
    text = template_path.read_text(encoding="utf-8") if template_path.is_file() else f'library_root = "{default_library_root()}"\ntopic = "{DEFAULT_TOPIC}"\n'
    target.write_text(_render_example(text), encoding="utf-8")
    if created is not None:
        created.append(str(target))
    return target


def env_files() -> list[Path]:
    """密钥文件查找顺序：用户目录优先，其次随包目录（源码运行时的项目根）。"""
    items = [user_dir() / ".env"]
    root = bundle_root() / ".env"
    if root not in items:
        items.append(root)
    return items


def ensure_env(created: list[str] | None = None) -> Path:
    """没有任何 .env 时，在用户目录生成一个空的模板，方便用户直接编辑。"""
    for path in env_files():
        if path.is_file():
            return path
    target = user_dir() / ".env"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(ENV_TEMPLATE, encoding="utf-8")
    if created is not None:
        created.append(str(target))
    return target


def user_glossary() -> Path:
    """术语表放用户目录：手改的译法不会因为程序升级被覆盖。"""
    return user_dir() / "glossary.yaml"


def seed_glossary() -> Path:
    """首次运行时把随包的术语表模板复制到用户目录。"""
    target = user_glossary()
    if target.is_file():
        return target
    template = bundle_root() / "glossary.yaml"
    target.parent.mkdir(parents=True, exist_ok=True)
    if template.is_file():
        shutil.copyfile(template, target)
    else:
        target.write_text("# 术语表：英文 → 中文，翻译时强制使用。\nterms:\n", encoding="utf-8")
    return target
