"""把界面上的设置写回 config.toml 与 .env，尽量保留用户原有的注释。"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

from . import llm, paths, rules
from .config import Config


def _toml_raw(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    return json.dumps(str(value), ensure_ascii=False)


def toml_set(text: str, section: str | None, key: str, raw: str) -> str:
    """在指定 [section] 里改一行；没有这个键就加，没有这个段就补。注释原样保留。"""
    lines = text.splitlines()
    header = f"[{section}]" if section else None
    first_section = next((i for i, line in enumerate(lines) if line.strip().startswith("[")), len(lines))

    if header is None:  # 顶层键只可能出现在第一个 [section] 之前
        for i in range(first_section):
            stripped = lines[i].strip()
            if not stripped.startswith("#") and stripped.split("=", 1)[0].strip() == key:
                lines[i] = f"{key} = {raw}"
                return "\n".join(lines) + "\n"
        lines.insert(first_section, f"{key} = {raw}")
        return "\n".join(lines) + "\n"

    start = next((i for i in range(first_section, len(lines)) if lines[i].strip() == header), None)
    if start is None:
        while lines and not lines[-1].strip():
            lines.pop()
        lines += ["", header, f"{key} = {raw}"]
        return "\n".join(lines) + "\n"

    end = next((i for i in range(start + 1, len(lines)) if lines[i].strip().startswith("[")), len(lines))
    for i in range(start + 1, end):
        stripped = lines[i].strip()
        if stripped.startswith("#") or "=" not in stripped:
            continue
        if stripped.split("=", 1)[0].strip() == key:
            lines[i] = f"{key} = {raw}"
            return "\n".join(lines) + "\n"
    lines.insert(end, f"{key} = {raw}")
    return "\n".join(lines) + "\n"


def env_set(text: str, key: str, value: str) -> str:
    lines = text.splitlines()
    pattern = re.compile(rf"^\s*{re.escape(key)}\s*=")
    for index, line in enumerate(lines):
        if pattern.match(line):
            lines[index] = f"{key}={value}"
            break
    else:
        lines.append(f"{key}={value}")
    return "\n".join(lines) + "\n"


def mask(value: str) -> str:
    value = (value or "").strip()
    if not value:
        return ""
    if len(value) <= 8:
        return "•" * len(value)
    return f"{value[:4]}{'•' * 8}{value[-4:]}"


def read(cfg: Config) -> dict:
    return {
        "config_path": str(cfg.path),
        "env_path": str(cfg.env_path()),
        "library_root": str(cfg.path_value("library_root") or ""),
        "topic": cfg.topic,
        "rules": rules.read(cfg),
        "collection_root": cfg.get("zotero.collection_root", ""),
        "base_url": llm.endpoint(cfg),
        "model": llm.model_name(cfg),
        "api_key_hint": mask(llm.api_key(cfg)),
        "has_api_key": bool(llm.api_key(cfg)),
        "zotero_enabled": bool(cfg.get("zotero.enabled")),
        "zotero_user_id": (os.environ.get("ZOTERO_USER_ID") or "").strip(),
        "zotero_key_hint": mask(os.environ.get("ZOTERO_API_KEY") or ""),
        "has_zotero_key": bool((os.environ.get("ZOTERO_API_KEY") or "").strip()),
        "obsidian_enabled": bool(cfg.get("obsidian.enabled", True)),
        "obsidian_vault": str(cfg.path_value("obsidian.vault") or ""),
        "obsidian_root": str(cfg.get("obsidian.root", "文献库") or "文献库"),
        "translate_enabled": bool(cfg.get("translate.enabled", False)),
        "translate_backfill": bool(cfg.get("translate.backfill", False)),
        "summary_template": str(cfg.get("summary.template", "general") or "general"),
        "detected_vault": str(paths.detect_vault() or ""),
    }


def apply(cfg: Config, data: dict) -> dict:
    """把界面传上来的字段写回文件；只写传了的字段，空字符串表示不改。"""
    config_text = cfg.path.read_text(encoding="utf-8")
    env_text = cfg.env_path().read_text(encoding="utf-8") if cfg.env_path().is_file() else paths.ENV_TEMPLATE
    saved: list[str] = []

    def put(section: str | None, key: str, value, label: str) -> None:
        nonlocal config_text
        config_text = toml_set(config_text, section, key, _toml_raw(value))
        saved.append(label)

    if "rules" in data:
        rules.validate(data["rules"])
        original = rules.read(cfg)
        for field, value in data["rules"].items():
            if original[field] != value:
                put("rules", field, value, "命名与归档规则")
        saved = list(dict.fromkeys(saved))

    library_root = str(data.get("library_root") or "").strip()
    if library_root:
        put(None, "library_root", str(Path(library_root).expanduser()), "文献库目录")
    topic = str(data.get("topic") or "").strip()
    if topic:
        put(None, "topic", topic, "主题名")

    base_url = str(data.get("base_url") or "").strip()
    if base_url:
        target = urlsplit(base_url)
        if (target.scheme not in ("http", "https") or not target.hostname or target.username
                or target.password or target.query or target.fragment):
            raise ValueError("请填模型的接口根地址，密钥仅填入 API Key")
        old = urlsplit(llm.endpoint(cfg))
        if ((target.scheme, target.netloc.lower()) != (old.scheme, old.netloc.lower())
                and llm.api_key(cfg) and not str(data.get("api_key") or "").strip()
                and not llm.is_local_endpoint(base_url)):
            raise ValueError("已更换服务地址。请填入新服务的 API Key，以免误用原密钥。")
        put("deepseek", "base_url", base_url.rstrip("/"), "模型地址")
    model = str(data.get("model") or "").strip()
    if model:
        put("deepseek", "model", model, "模型名")

    api_key = str(data.get("api_key") or "").strip()
    if base_url and llm.is_local_endpoint(base_url):
        if api_key or not llm.is_local_endpoint(llm.endpoint(cfg)):
            put("deepseek", "no_local_key", not bool(api_key), "本机认证")
    if api_key:
        env_text = env_set(env_text, "DEEPSEEK_API_KEY", api_key)
        saved.append("模型 key")

    if "zotero_enabled" in data:
        put("zotero", "enabled", bool(data.get("zotero_enabled")), "Zotero 开关")
    zotero_user = str(data.get("zotero_user_id") or "").strip()
    if zotero_user:
        env_text = env_set(env_text, "ZOTERO_USER_ID", zotero_user)
        saved.append("Zotero userID")
    zotero_key = str(data.get("zotero_key") or "").strip()
    if zotero_key:
        env_text = env_set(env_text, "ZOTERO_API_KEY", zotero_key)
        saved.append("Zotero key")

    if "obsidian_enabled" in data:
        put("obsidian", "enabled", bool(data.get("obsidian_enabled")), "Obsidian 开关")
    vault = str(data.get("obsidian_vault") or "").strip()
    if vault:
        put("obsidian", "vault", str(Path(vault).expanduser()), "Obsidian 库路径")
    obsidian_root = str(data.get("obsidian_root") or "").strip()
    if obsidian_root:
        relative = Path(obsidian_root)
        if relative.is_absolute() or relative.drive or ".." in relative.parts:
            raise ValueError("Obsidian 库内目录请使用相对路径，例如 文献库/论文")
        put("obsidian", "root", obsidian_root, "Obsidian 目录名")
    if "translate_enabled" in data:
        put("translate", "enabled", bool(data.get("translate_enabled")), "全文翻译开关")
    if "translate_backfill" in data:
        put("translate", "backfill", bool(data.get("translate_backfill")), "旧文献补译策略")
    template = str(data.get("summary_template") or "").strip()
    if template:
        from .summarize import TEMPLATES

        if template not in TEMPLATES:
            raise ValueError(f"未知的摘要模板：{template}")
        put("summary", "template", template, "默认摘要模板")

    cfg.path.write_text(config_text, encoding="utf-8")
    env_path = cfg.env_path()
    if paths.is_frozen() and str(env_path).startswith(str(paths.bundle_root())):
        env_path = paths.user_dir() / ".env"  # 打包后程序目录只读，密钥只能写用户目录
    env_path.parent.mkdir(parents=True, exist_ok=True)
    env_path.write_text(env_text, encoding="utf-8")
    try:
        env_path.chmod(0o600)  # 里面是密钥，只给自己读
    except OSError:
        pass

    # 立刻生效：同进程里后面的阶段要能读到新 key
    if api_key:
        os.environ["DEEPSEEK_API_KEY"] = api_key
    if zotero_user:
        os.environ["ZOTERO_USER_ID"] = zotero_user
    if zotero_key:
        os.environ["ZOTERO_API_KEY"] = zotero_key

    return {"saved": saved, "config_path": str(cfg.path), "env_path": str(env_path)}
