"""命令行入口。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import cnki, stages
from .archive import archive as archive_stage
from .config import Config, ConfigError, load
from .state import State
from .summarize import summarize as summarize_stage
from .translate import translate as translate_stage

STAGE_ORDER = ("download", "convert", "translate", "summarize", "archive")


def _setup(args) -> tuple[Config, State]:
    created: list[str] = []
    cfg = load(Path(args.config) if args.config else None, created)
    cfg.ensure_dirs()
    if created:
        print("第一次运行，已经替你生成这些文件：")
        for path in created:
            print(f"  {path}")
        print("先把 config.toml 里的 library_root、topic 改成你自己的，")
        print("再在 .env 里填 DEEPSEEK_API_KEY（翻译和摘要要用），其余可以留空。")
        print("改完跑 folio doctor 体检。\n")
    return cfg, State.load(cfg.state_path)


def _mark(state: State, slug: str, stage: str) -> str:
    entry = state.stage(slug, stage)
    return " " if entry is None else ("✓" if entry.get("ok") else "!")


def report(cfg: Config, state: State) -> None:
    if not state.papers:
        print("清单是空的：先跑 folio cnki 下载，或把 PDF 放进 pdf/ 目录再跑 folio scan。")
        return
    buckets: dict[str, list[str]] = {}
    for slug, paper in state.papers.items():
        buckets.setdefault(paper.get("category") or "其他", []).append(slug)
    print(f"主题：{cfg.topic}｜库：{cfg.library_root}")
    print(f"{'下载':<3}{'转换':<3}{'翻译':<3}{'摘要':<3}{'归档':<3}题名")
    for category in cfg.categories:
        slugs = buckets.pop(category, [])
        if not slugs:
            continue
        print(f"\n[{category}] {len(slugs)} 篇")
        for slug in slugs:
            title = state.papers[slug].get("title") or slug
            marks = "".join(f"{_mark(state, slug, s):<3}" for s in STAGE_ORDER[:5])
            print(f"{marks}{title[:58]}")
    for category, slugs in buckets.items():
        print(f"\n[{category}] {len(slugs)} 篇")
        for slug in slugs:
            print(f"{''.join(f'{_mark(state, slug, s):<3}' for s in STAGE_ORDER[:5])}{state.papers[slug].get('title', slug)[:58]}")


def _picked(state: State, slugs: list[str]) -> list[str]:
    if not slugs:
        return list(state.papers)
    unknown = [s for s in slugs if s not in state.papers]
    if unknown:
        raise ConfigError(f"清单里没有：{', '.join(unknown)}")
    return slugs


def _stats(label: str, stats: dict) -> None:
    parts = [f"{k} {v}" for k, v in stats.items() if v]
    print(f"{label}：{'，'.join(parts) if parts else '没有需要处理的'}")


def cmd_cnki(args) -> int:
    cfg, state = _setup(args)
    if args.open:
        info = cnki.open_home(cfg)
        print(f"已在 {info['label']} 新标签页打开知网：自己登录、检索、勾选，然后回来跑 folio cnki --checked")
        return 0
    if args.checked:
        found = cnki.collect_checked(cfg)
        print(f"读到 {found['found']} 篇勾选条目")
        for row in found["rows"]:
            print(f"  · [{row.get('category') or '其他'}] {str(row['title'])[:56]}")
        if not found["rows"]:
            print(found.get("note") or "这一页没有勾选任何条目")
            return 1
        if args.dry_run:
            return 0
        picked = cnki.pick([row["title"] for row in found["rows"]], cfg, state, interval=args.interval)
        print(f"下载成功 {picked.get('downloaded', 0)} 篇")
        return 0
    if not args.keyword:
        print("要么给检索词自动检索，要么加 --open / --checked 走手动勾选流程", file=sys.stderr)
        return 2
    result = cnki.run(
        args.keyword,
        cfg,
        state,
        pages=args.pages,
        limit=args.limit,
        dry_run=args.dry_run,
        databases=args.databases,
        interval=args.interval,
    )
    print(f"检索到 {result['found']} 条，符合条件 {result['wanted']} 条，下载成功 {result['downloaded']} 篇")
    failed = [row for row in result["rows"] if row["status"] == "失败"]
    for row in failed[:10]:
        print(f"  失败：{row['title'][:40]}｜{row['reason']}")
    if len(failed) > 10:
        print(f"  还有 {len(failed) - 10} 条失败，见清单：{result['csv']}")
    return 0


def cmd_scan(args) -> int:
    cfg, state = _setup(args)
    stages.scan(cfg, state)
    report(cfg, state)
    return 0


def cmd_status(args) -> int:
    cfg, state = _setup(args)
    report(cfg, state)
    return 0


def cmd_convert(args) -> int:
    cfg, state = _setup(args)
    _stats("转换", stages.convert(cfg, state, _picked(state, args.slug), force=args.force))
    return 0


def cmd_translate(args) -> int:
    cfg, state = _setup(args)
    _stats("翻译", translate_stage(cfg, state, _picked(state, args.slug), force=args.force, refresh_glossary=args.refresh_glossary))
    return 0


def cmd_summarize(args) -> int:
    cfg, state = _setup(args)
    _stats("摘要", summarize_stage(cfg, state, _picked(state, args.slug), force=args.force))
    return 0


def cmd_archive(args) -> int:
    cfg, state = _setup(args)
    _stats("归档", archive_stage(cfg, state, _picked(state, args.slug), force=args.force))
    return 0


def cmd_run(args) -> int:
    cfg, state = _setup(args)
    stages.scan(cfg, state)
    _stats("转换", stages.convert(cfg, state, None, force=args.force))
    if cfg.get("translate.enabled", False):
        _stats("翻译", translate_stage(cfg, state, None, force=args.force))
    else:
        print("翻译：默认跳过（[translate] enabled = false）。摘要直接读原文；要全文对照再跑 folio translate")
    _stats("摘要", summarize_stage(cfg, state, None, force=args.force))
    _stats("归档", archive_stage(cfg, state, None, force=args.force))
    report(cfg, state)
    return 0


def cmd_doctor(args) -> int:
    from . import llm, paths
    from .server import health_payload

    cfg, _state = _setup(args)
    print(f"配置文件：{cfg.path}")
    print(f"密钥文件：{cfg.env_path()}")
    print(f"文献库　：{cfg.library_root}")
    print(f"主题　　：{cfg.topic}")
    print(f"随包资源：{paths.bundle_root()}")
    print()
    marks = {"ok": "✓", "warn": "!", "bad": "×", "off": "-"}
    problems = 0
    try:
        items = health_payload(str(cfg.path))["items"]
    except Exception as exc:  # 体检本身不能崩
        print(f"× 体检失败：{exc}")
        return 1
    for item in items:
        mark = marks.get(item["status"], "?")
        if item["status"] in {"warn", "bad"}:
            problems += 1
        print(f"{mark} {item['label']}：{item['detail']}")
    print()
    if not llm.key_ready(cfg):
        print(f"→ 还差模型 key：在 {cfg.env_path()} 里填 DEEPSEEK_API_KEY，或把 [deepseek] base_url 换成本机 Ollama")
    if not paths.detect_vault() and cfg.get("obsidian.enabled", True):
        print("→ 没找到 Obsidian vault：在 config.toml 的 [obsidian] vault 填你的库路径，不用 Obsidian 就设 enabled = false")
    if problems == 0 and llm.key_ready(cfg):
        print("一切就绪：folio ui 打开界面，或 folio run 直接跑全流程")
    return 0


def cmd_ui(args) -> int:
    from .server import serve

    serve(args.config, host=args.host, port=args.port, open_browser=not args.no_open)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="folio", description="Folio · 文献全流程：知网下载 → Markdown → 中文 → 摘要 → Zotero/Obsidian")
    parser.add_argument("--config", help="配置文件路径，默认用户目录里的 config.toml")
    # 子命令后面也允许写 --config，两种顺序都认；SUPPRESS 避免子命令的默认值盖掉全局值
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--config", default=argparse.SUPPRESS, help="配置文件路径")

    def new(name: str, **kwargs):
        return sub.add_parser(name, parents=[common], **kwargs)

    sub = parser.add_subparsers(dest="command")

    cnki_parser = new("cnki", help="阶段 1：知网检索并下载 PDF（需要 Safari 已登录）")
    cnki_parser.add_argument("keyword", nargs="?", help="检索词，例如 神经美学；手动勾选流程可以省略")
    cnki_parser.add_argument("--open", action="store_true", help="只在新标签页打开知网首页，登录/检索/勾选由你自己做")
    cnki_parser.add_argument("--checked", action="store_true", help="读取知网页面里勾选的条目（不自动检索、不翻页）")
    cnki_parser.add_argument("--pages", type=int, default=1, help="读几页检索结果")
    cnki_parser.add_argument("--limit", type=int, default=10, help="最多下载几篇")
    cnki_parser.add_argument("--dry-run", action="store_true", help="只列清单不下载")
    cnki_parser.add_argument("--databases", nargs="*", help="只下载这些库，例如 学术期刊 学位论文；省略则用 config 里的 cnki.databases")
    cnki_parser.add_argument("--interval", type=float, help="下载间隔秒数，省略则用 config 里的 cnki.interval")
    cnki_parser.set_defaults(func=cmd_cnki)

    new("scan", help="登记 pdf/ 目录里已有的 PDF").set_defaults(func=cmd_scan)
    new("status", help="看每篇走到哪一步").set_defaults(func=cmd_status)
    new("doctor", help="体检：配置、模型 key、浏览器、Zotero、Obsidian 逐项检查").set_defaults(func=cmd_doctor)

    def stage(name: str, help_text: str, func) -> argparse.ArgumentParser:
        item = new(name, help=help_text)
        item.add_argument("slug", nargs="*", help="只处理指定标识，省略则全部")
        item.add_argument("--force", action="store_true", help="已完成也重跑")
        item.set_defaults(func=func)
        return item

    stage("convert", "阶段 2：PDF 转 Markdown", cmd_convert)
    stage("translate", "阶段 3：英文转中文", cmd_translate).add_argument("--refresh-glossary", action="store_true")
    stage("summarize", "阶段 4：结构化摘要", cmd_summarize)
    stage("archive", "阶段 5：写 Zotero + Obsidian", cmd_archive)

    run = new("run", help="scan → convert → translate → summarize → archive")
    run.add_argument("--force", action="store_true", help="已完成也重跑")
    run.set_defaults(func=cmd_run)

    ui = new("ui", help="打开本地网页界面（也可给 App 当本地 API）")
    ui.add_argument("--host", help="监听地址，默认取 config.toml 的 ui.host（127.0.0.1）")
    ui.add_argument("--port", type=int, help="监听端口，默认取 config.toml 的 ui.port（8788）")
    ui.add_argument("--no-open", action="store_true", help="不自动打开浏览器")
    ui.set_defaults(func=cmd_ui)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        print("\n第一次用？先跑 folio doctor 体检，再 folio ui 打开界面。")
        return 0
    try:
        return args.func(args)
    except ConfigError as exc:
        print(f"配置问题：{exc}", file=sys.stderr)
        return 1
    except cnki.CNKIError as exc:
        print(f"知网操作失败：{exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\n已中断。", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
