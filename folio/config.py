"""配置与环境变量。"""

from __future__ import annotations

import os
import shutil
import tomllib
from pathlib import Path

from . import paths
from .util import display_stem

BUNDLE_ROOT = paths.bundle_root()


MD_SUFFIX = {"md": ".md", "zh": ".zh.md", "summary": ".summary.md"}


class ConfigError(RuntimeError):
    pass


def _load_env(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip().strip("\"'")
        if not value:  # 模板里的空值不写进环境，免得挡住别处的真实配置
            continue
        os.environ.setdefault(key.strip(), value)


class Config:
    def __init__(self, data: dict, path: Path) -> None:
        self.data = data
        self.path = path

    def get(self, dotted: str, default=None):
        node = self.data
        for part in dotted.split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return node

    def require(self, dotted: str, hint: str = ""):
        value = self.get(dotted)
        if value in (None, "", []):
            raise ConfigError(f"配置项 {dotted} 没填。{hint}")
        return value

    def path_value(self, dotted: str, default: str | None = None) -> Path | None:
        """读路径配置；相对路径按配置文件所在目录解析，不依赖当前工作目录。"""
        raw = self.get(dotted, default)
        if raw in (None, ""):
            return None
        path = Path(str(raw)).expanduser()
        if not path.is_absolute():
            path = (self.path.parent / path).resolve()
        return path

    @property
    def library_root(self) -> Path:
        path = self.path_value("library_root")
        if path is None:
            raise ConfigError("配置项 library_root 没填。填文献库根目录，PDF 和产物都会放进去。")
        return path

    @property
    def topic(self) -> str:
        return str(self.require("topic", "填这批文献的主题名。")).strip()

    @property
    def categories(self) -> list[str]:
        return list(self.get("categories.names", []))

    @property
    def work_dir(self) -> Path:
        return self.library_root / "_work"

    @property
    def pdf_dir(self) -> Path:
        return self.library_root / "pdf"

    @property
    def md_dir(self) -> Path:
        return self.work_dir / "md"

    def md_path(self, slug: str, paper: dict | None = None, kind: str = "md", fresh: bool = False) -> Path:
        """md 文件路径：新名字是「题名_第一作者」，旧库里的 {slug}.md 继续认。"""
        suffix = MD_SUFFIX[kind]
        stem = display_stem((paper or {}).get("title") or slug, (paper or {}).get("author") or "")
        new = self.md_dir / f"{stem}{suffix}"
        if fresh or new.exists() or not paper:
            return new
        old = self.md_dir / f"{slug}{suffix}"
        return old if old.exists() else new

    def cleanup_legacy(self, slug: str, kind: str, target: Path) -> None:
        # On case-insensitive or Unicode-normalizing volumes two spellings can
        # reference the same file. Only remove a distinct legacy artifact.
        suffix = MD_SUFFIX[kind]
        legacy = self.md_dir / f"{slug}{suffix}"
        if legacy.is_file() and not legacy.samefile(target):
            legacy.unlink(missing_ok=True)

    @property
    def meta_dir(self) -> Path:
        return self.work_dir / "meta"

    @property
    def figure_dir(self) -> Path:
        return self.work_dir / "figures"

    @property
    def state_path(self) -> Path:
        return self.work_dir / "state.json"

    @property
    def glossary_path(self) -> Path:
        # 可在 [translate] glossary 里指定术语表路径（测试 / 多配置隔离用）；未指定时放用户目录
        raw = str(self.get("translate.glossary", "") or "").strip()
        if not raw:
            return paths.seed_glossary()
        target = Path(raw).expanduser()
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.is_file():
            template = BUNDLE_ROOT / "glossary.yaml"
            if template.is_file():
                shutil.copyfile(template, target)
            else:
                target.write_text("# 术语表：英文 → 中文，翻译时强制使用。\nterms:\n", encoding="utf-8")
        return target

    def prompt(self, name: str) -> str:
        path = BUNDLE_ROOT / "prompts" / f"{name}.md"
        if not path.exists():
            raise ConfigError(f"程序缺少内置提示词 {name}.md（安装包不完整，请重新下载）")
        return path.read_text(encoding="utf-8")

    def env(self, key: str, hint: str = "") -> str:
        value = os.environ.get(key, "").strip()
        if not value:
            raise ConfigError(f"缺少环境变量 {key}。{hint}")
        return value

    def env_path(self) -> Path:
        """提示用户去哪里填 key：返回真正在用的那一份。"""
        for path in paths.env_files():
            if path.is_file():
                return path
        return paths.env_files()[0]

    def ensure_dirs(self) -> None:
        for path in (self.library_root, self.work_dir, self.pdf_dir, self.md_dir, self.meta_dir, self.figure_dir):
            path.mkdir(parents=True, exist_ok=True)


def load(path: Path | None = None, created: list[str] | None = None) -> Config:
    """读配置。第一次运行会自动在用户目录生成一份，并把路径记进 created。"""
    if path:
        config_path = Path(path).expanduser()
        if not config_path.exists():
            raise ConfigError(f"找不到配置文件：{config_path}")
    else:
        config_path = paths.ensure_config(created)

    created_env: list[str] = []
    paths.ensure_env(created_env)
    for env_file in paths.env_files():
        _load_env(env_file)
    if created is not None:
        created.extend(created_env)

    with config_path.open("rb") as handle:
        return Config(tomllib.load(handle), config_path)
