"""阶段 5b：生成 / 同步 Obsidian 笔记，按主题 / 分类落盘。

笔记 = frontmatter + 受管区域（<!-- folio:managed:start --> … <!-- folio:managed:end -->）+ 用户自由书写区。
同步规则：
- 只替换受管区域，区域外的手写内容原样保留；
- 受管正文包含当前选用的摘要（手改优先）、证据核对状态、个人笔记与生成版本附录；
- 每次同步记录基线（整文件 sha256 与受管正文），据此判断外部修改 / 同名旧文件冲突；
- policy=merge（默认）：保留外部修改并另存旧文件备份；policy=overwrite：备份后覆盖；
  policy=abort：检测到外部修改时不写文件（原文件字节不变），抛 NoteConflict 交给界面确认。
"""

from __future__ import annotations

import difflib
import hashlib
import shutil
from datetime import datetime
from pathlib import Path

import yaml

from . import notes
from .config import Config
from . import rules

MARK_START = "<!-- folio:managed:start -->"
MARK_END = "<!-- folio:managed:end -->"


class NoteConflict(RuntimeError):
    """Obsidian 笔记检测到外部修改，且策略为中止同步。"""

    def __init__(self, message: str, path: str, diff: str, backup: str = "") -> None:
        super().__init__(message)
        self.path = path
        self.diff = diff
        self.backup = backup


def _split_front(text: str) -> tuple[dict, str]:
    if not text.startswith("---"):
        return {}, text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}, text
    try:
        meta = yaml.safe_load(parts[1]) or {}
    except yaml.YAMLError:
        return {}, text
    return (meta if isinstance(meta, dict) else {}), parts[2].lstrip("\n")


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _now() -> str:
    return datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S")


def vault_target(cfg: Config, category: str) -> Path:
    vault = cfg.path_value("obsidian.vault")
    if vault is None:
        raise ValueError("config.toml 的 [obsidian] 里没填 vault 路径")
    if not vault.is_dir():
        raise ValueError(f"Obsidian vault 路径不存在：{vault}（在 config.toml 的 [obsidian] vault 里改成你的库路径）")
    root = str(cfg.get("obsidian.root", "文献库"))
    parts = rules.parts(cfg, "obsidian", category)
    target = (vault / root).joinpath(*parts)
    if not target.resolve().is_relative_to(vault.resolve()):
        raise ValueError("归档路径必须位于当前 Obsidian 库内")
    return target


def note_path(cfg: Config, slug: str, paper: dict) -> Path:
    folder = vault_target(cfg, paper.get("category") or "其他")
    vault = cfg.path_value("obsidian.vault").resolve()
    previous = notes.vault_state(cfg, slug).get("path") or paper.get("note_path")
    if previous:
        old = Path(previous)
        if old.suffix == ".md" and old.is_file() and old.resolve().is_relative_to(vault):
            return old
    stem = rules.stem(cfg, paper.get("title") or slug, paper.get("author") or "")
    candidate = folder / f"{stem}.md"
    serial = 1
    while candidate.exists():
        if not candidate.resolve().is_relative_to(vault):
            raise ValueError("笔记路径超出当前 Obsidian 库")
        meta, _ = _split_front(candidate.read_text(encoding="utf-8"))
        if meta.get("folio_slug") in (None, slug):
            return candidate
        serial += 1
        candidate = folder / f"{stem}-{serial}.md"
    if not candidate.resolve().is_relative_to(vault):
        raise ValueError("笔记路径超出当前 Obsidian 库")
    return candidate


def split_managed(body: str) -> tuple[str, str, str] | None:
    start = body.find(MARK_START)
    if start == -1:
        return None
    end = body.find(MARK_END, start + len(MARK_START))
    if end == -1:
        return None
    before = body[:start]
    managed = body[start + len(MARK_START) : end]
    after = body[end + len(MARK_END) :]
    return before, managed, after


def _outside_content(before: str, after: str) -> str:
    if not before.strip() and not after.strip():
        return ""
    parts = []
    if before.strip("\n"):
        parts.append(before.strip("\n"))
    if after.strip("\n"):
        parts.append(after.strip("\n"))
    return "\n\n".join(parts)


def _diff_added(baseline: str, existing: str) -> str:
    """从「基线正文 → 现有正文」的差异里取出用户新增 / 改写的文本，用于保留。"""
    sm = difflib.SequenceMatcher(None, baseline, existing)
    pieces = []
    for tag, _i1, _i2, j1, j2 in sm.get_opcodes():
        if tag in ("insert", "replace"):
            piece = existing[j1:j2].strip("\n")
            if piece.strip():
                pieces.append(piece)
    return "\n\n".join(pieces)


def _write_backup(folder: Path, stem: str, text: str) -> Path:
    """另存旧文件备份；内容相同的备份已存在时直接复用，避免重复同步产生一堆副本。"""
    existing = sorted(folder.glob(f"{stem}.folio-backup-*.md"))
    for path in existing:
        try:
            if path.read_text(encoding="utf-8") == text:
                return path
        except OSError:
            continue
    stamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M%S")
    target = folder / f"{stem}.folio-backup-{stamp}.md"
    serial = 2
    while target.exists():
        target = folder / f"{stem}.folio-backup-{stamp}-{serial}.md"
        serial += 1
    target.write_text(text, encoding="utf-8")
    return target


def _front_and_full(cfg: Config, slug: str, paper: dict, zotero_key: str | None, pdf_link: str | None, existing_meta: dict, body: str) -> str:
    meta = dict(existing_meta or {})
    summary = cfg.md_path(slug, paper, "summary")
    if summary.exists():
        try:
            smeta, _ = _split_front(summary.read_text(encoding="utf-8"))
            meta.update(smeta)
        except OSError:
            pass
    meta.update(
        {
            "zotero_key": zotero_key,
            "pdf": pdf_link,
            "tags": list(dict.fromkeys([cfg.topic, paper.get("category") or "其他"])),
            "folio_slug": slug,
        }
    )
    meta = {k: v for k, v in meta.items() if v not in (None, "", [])}
    front = yaml.safe_dump(meta, allow_unicode=True, sort_keys=False, width=100, default_flow_style=False)
    text = f"---\n{front.strip()}\n---\n\n{body.lstrip()}"
    return text if text.endswith("\n") else text + "\n"


def _analyze_existing(cfg: Config, slug: str, existing_text: str) -> dict:
    """判断现有笔记是否与上次同步基线一致；返回外部内容与冲突信息。"""
    existing_meta, existing_body = _split_front(existing_text)
    vs = notes.vault_state(cfg, slug)
    baseline_sha = str(vs.get("baseline_sha") or "")
    baseline_body = vs.get("baseline_body")
    sha_now = _sha(existing_text)
    parts = split_managed(existing_body)
    if parts is not None:
        before, _managed, after = parts
        outside = _outside_content(before, after)
        external = bool(outside.strip()) or (bool(baseline_sha) and sha_now != baseline_sha) or not baseline_sha
        return {
            "meta": existing_meta,
            "body": existing_body,
            "external_edit": external,
            "legacy": False,
            "preserved": outside,
            "reason": "受管区域外有手写内容或文件在同步后被修改" if external else "",
        }
    if baseline_body is not None and existing_body.strip() == str(baseline_body).strip():
        return {"meta": existing_meta, "body": existing_body, "external_edit": False, "legacy": False, "preserved": "", "reason": ""}
    if baseline_body is not None:
        return {
            "meta": existing_meta,
            "body": existing_body,
            "external_edit": True,
            "legacy": False,
            "preserved": _diff_added(str(baseline_body), existing_body),
            "reason": "同名笔记在同步后被修改（受管区域标记缺失或改动）",
        }
    # 没有基线：旧版笔记或用户手写的同名文件 → 不并入新正文，旧文件另存备份
    return {
        "meta": existing_meta,
        "body": existing_body,
        "external_edit": True,
        "legacy": True,
        "preserved": "",
        "reason": "同名笔记不是 Folio 最近一次同步的版本（旧版笔记或手写文件），旧文件会另存备份",
    }


def check_note(cfg: Config, slug: str, paper: dict, zotero_key: str | None = None) -> dict:
    """归档前检查：目标位置是否已有笔记、是否有外部修改、差异预览。不写任何文件。"""
    path = note_path(cfg, slug, paper)
    if not path.exists():
        return {"exists": False, "path": str(path), "external_edit": False, "legacy": False, "diff": "", "reason": ""}
    try:
        existing_text = path.read_text(encoding="utf-8")
    except OSError as exc:
        return {"exists": True, "path": str(path), "external_edit": True, "legacy": False, "diff": "", "reason": f"读不了已有笔记：{exc}"}
    info = _analyze_existing(cfg, slug, existing_text)
    preview = ""
    if info["external_edit"]:
        managed = notes.vault_body(cfg, slug, paper, zotero_key)
        preview = "".join(
            difflib.unified_diff(
                info["body"].splitlines(True),
                managed.splitlines(True),
                fromfile="当前笔记（你的内容）",
                tofile="Folio 将同步的受管内容",
            )
        )[:6000]
    return {
        "exists": True,
        "path": str(path),
        "external_edit": bool(info["external_edit"]),
        "legacy": bool(info["legacy"]),
        "diff": preview,
        "reason": info["reason"],
    }


def sync_note(
    cfg: Config,
    slug: str,
    paper: dict,
    zotero_key: str | None = None,
    *,
    policy: str = "merge",
    managed_body: str | None = None,
) -> dict:
    """同步 Obsidian 笔记。返回写入结果与冲突信息（不抛异常，除非 policy=abort 且有冲突）。"""
    policy = policy if policy in ("merge", "overwrite", "abort") else "merge"
    path = note_path(cfg, slug, paper)
    folder = path.parent
    existing_text = path.read_text(encoding="utf-8") if path.exists() else None
    info = _analyze_existing(cfg, slug, existing_text) if existing_text is not None else {
        "meta": {}, "body": "", "external_edit": False, "legacy": False, "preserved": "", "reason": "",
    }

    pdf_link = None
    pdf = paper.get("pdf_path")
    if pdf and Path(pdf).exists():
        if cfg.get("obsidian.copy_pdf", True):
            folder.mkdir(parents=True, exist_ok=True)
            attach = folder / "附件"
            attach.mkdir(parents=True, exist_ok=True)
            target = attach / Path(pdf).name
            if not attach.resolve().is_relative_to(cfg.path_value("obsidian.vault").resolve()):
                raise ValueError("附件目录超出当前 Obsidian 库")
            if not target.exists():
                shutil.copyfile(pdf, target)
            pdf_link = str(target.relative_to(folder))
        else:
            pdf_link = str(pdf)

    if managed_body is None:
        managed_body = notes.vault_body(cfg, slug, paper, zotero_key, pdf_link)
    block = f"{MARK_START}\n{managed_body.strip()}\n{MARK_END}\n"
    external = info["preserved"] if (info["external_edit"] and policy != "overwrite") else ""
    new_body = block + ("\n" + external.strip("\n") + "\n" if external.strip() else "")
    full_text = _front_and_full(cfg, slug, paper, zotero_key, pdf_link, info["meta"], new_body)

    result = {
        "path": str(path),
        "created": existing_text is None,
        "updated": False,
        "unchanged": False,
        "external_edit": bool(info["external_edit"]),
        "conflict": bool(info["external_edit"]),
        "legacy_file": bool(info["legacy"]),
        "preserved_external": bool(external.strip()),
        "backup": "",
        "diff": "",
        "reason": info["reason"],
    }
    if existing_text is not None and existing_text == full_text:
        result["unchanged"] = True
        if info["external_edit"]:
            if policy == "abort":
                raise NoteConflict(f"Obsidian 笔记有外部修改：{path}", str(path), "", "")
            # 内容一致（外部修改已保留在同一位置）也另存一份旧文件，并在结果里给出差异预览
            folder.mkdir(parents=True, exist_ok=True)
            backup = _write_backup(folder, path.stem, existing_text)
            result["backup"] = str(backup)
            result["diff"] = "".join(
                difflib.unified_diff(
                    info["body"].splitlines(True),
                    managed_body.splitlines(True),
                    fromfile="当前笔记（含你的内容）",
                    tofile="Folio 受管内容",
                )
            )[:6000]
        return result

    diff_text = ""
    if existing_text is not None:
        diff_text = "".join(
            difflib.unified_diff(existing_text.splitlines(True), full_text.splitlines(True), fromfile="同步前", tofile="同步后")
        )[:6000]

    if info["external_edit"] and policy == "abort":
        raise NoteConflict(f"Obsidian 笔记有外部修改（{info['reason']}）：{path}", str(path), diff_text, "")

    folder.mkdir(parents=True, exist_ok=True)
    if info["external_edit"] and existing_text is not None:
        backup = _write_backup(folder, path.stem, existing_text)
        result["backup"] = str(backup)
        result["diff"] = diff_text

    path.write_text(full_text, encoding="utf-8")
    notes.save_vault_state(
        cfg,
        slug,
        path=str(path),
        baseline_sha=_sha(full_text),
        baseline_body=new_body,
        synced_at=_now(),
    )
    result["updated"] = True
    return result


def write_note(cfg: Config, slug: str, paper: dict, zotero_key: str | None = None, **kwargs) -> Path:
    """兼容旧调用：写入 / 同步笔记并返回路径。"""
    return Path(sync_note(cfg, slug, paper, zotero_key, **kwargs)["path"])
