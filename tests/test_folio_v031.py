"""v0.3.1 回归测试：把二轮验收单 A–I 九个问题固化为带断言的用例。

A 归档安全同步（受管区域 / 基线 / 外部修改 / 备份 / 中止 / 幂等 / 含修订与笔记）
B 引文匹配（精确 vs 相似候选 vs 未定位；否定词、数值、单位差异；相似默认待核对）
C 人工核对状态（稳定 key；换引文撤销；调顺序不串条；旧序号迁移降级）
D 摘要有效性（缺原文 / 仅标题 / 仅元数据 / 空结论；合法短结论不被误拒）
G 翻译策略（全流程 / 单段 / 显式补译共享筛选；只译新增 0 次模型调用；中文跳过原因）
H RIS 题录补件（保留原信息；重复附件不新增；多候选需选择）
I 查重（DOI 冲突 / 缺作者 / 作者子串 / 同名修订版不静默判重；合并保护）

不访问网络：模型用假实现替换。原有 26 项测试在 test_folio_v03.py 中保持不变。
"""

from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from folio import archive as archive_mod
from folio import dedupe, evidence, imports, notes, obsidian
from folio import summarize as summarize_mod
from folio import translate as translate_mod
from test_folio_v03 import RAW_MD, VALID_SUMMARY, add_paper, make_cfg, make_state, summarize_with_fake


def quiet(*_args, **_kwargs):
    return None


def pdf_bytes(tag: str = "a") -> bytes:
    return b"%PDF-1.4\n% " + tag.encode("utf-8") + b"\n%%EOF\n"


class ArchiveSyncTests(unittest.TestCase):
    """A：Obsidian 同步只更新受管区域，包含修订 / 笔记 / 证据；外部修改保留并另存。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "vault").mkdir(parents=True, exist_ok=True)
        self.cfg = make_cfg(self.root)
        self.state = make_state(self.root)
        add_paper(self.cfg, self.state, "p1", with_summary=True)

    def tearDown(self):
        self.tmp.cleanup()

    def _archive(self, **kwargs):
        return archive_mod.archive(self.cfg, self.state, ["p1"], force=True, log=quiet, **kwargs)

    def _note_path(self) -> Path:
        paper = self.state.papers["p1"]
        return obsidian.note_path(self.cfg, "p1", paper)

    def test_sync_includes_edit_notes_and_evidence_in_vault_and_export(self):
        notes.save_user(self.cfg, "p1", summary_edit="# 修订\n\nUSER_EDIT 关键结论。", notes="我的阅读笔记 NOTE_LINE")
        notes.save_user(self.cfg, "p1", evidence={"0": "verified"})
        res = self._archive()
        self.assertEqual(res["ok"], 1)
        note_text = self._note_path().read_text(encoding="utf-8")
        self.assertIn("USER_EDIT", note_text)
        self.assertIn("NOTE_LINE", note_text)
        self.assertIn("人工确认", note_text)
        self.assertIn(obsidian.MARK_START, note_text)
        self.assertIn("附录：模型生成版本", note_text)
        export = notes.export_markdown(self.cfg, self.state, "p1")
        self.assertIn("USER_EDIT", export)
        self.assertIn("NOTE_LINE", export)

    def test_external_edit_is_preserved_backed_up_and_retry_does_not_duplicate(self):
        self._archive()
        note_path = self._note_path()
        original = note_path.read_text(encoding="utf-8")
        note_path.write_text(original + "\nEXTERNAL_EDIT\n", encoding="utf-8")

        # 重新生成摘要 → 笔记待同步
        summarize_with_fake(self.cfg, self.state, ["p1"])
        self.assertTrue(self.state.papers["p1"].get("note_stale"))

        res = self._archive()
        self.assertEqual(res["ok"], 1)
        targets = self.state.papers["p1"]["stages"]["archive"]["targets"]
        obs = targets["obsidian"]
        self.assertTrue(obs.get("conflict"))
        self.assertTrue(obs.get("external_edit"))
        self.assertTrue(obs.get("preserved_external"))
        backup = Path(obs["backup"])
        self.assertTrue(backup.exists())
        self.assertIn("EXTERNAL_EDIT", backup.read_text(encoding="utf-8"))
        after = note_path.read_text(encoding="utf-8")
        self.assertEqual(after.count("EXTERNAL_EDIT"), 1)
        self.assertIn(obsidian.MARK_START, after)

        # 再同步一次（模拟重试）：不重复追加外部内容、不重复写
        info = obsidian.sync_note(self.cfg, "p1", self.state.papers["p1"], None, policy="merge")
        self.assertTrue(info["unchanged"])
        self.assertEqual(note_path.read_text(encoding="utf-8").count("EXTERNAL_EDIT"), 1)

    def test_abort_policy_leaves_original_bytes_untouched(self):
        self._archive()
        note_path = self._note_path()
        edited = note_path.read_text(encoding="utf-8") + "\nKEEP_ME\n"
        note_path.write_text(edited, encoding="utf-8")
        before = note_path.read_bytes()
        summarize_with_fake(self.cfg, self.state, ["p1"])
        res = self._archive(conflict_policy="abort")
        self.assertEqual(res["failed"], 1)
        self.assertEqual(note_path.read_bytes(), before)
        obs = self.state.papers["p1"]["stages"]["archive"]["targets"]["obsidian"]
        self.assertFalse(obs["ok"])
        self.assertTrue(obs.get("conflict"))
        self.assertIn("中止", obs["error"])

    def test_overwrite_policy_backs_up_old_file_first(self):
        self._archive()
        note_path = self._note_path()
        note_path.write_text(note_path.read_text(encoding="utf-8") + "\nOLD_EXTERNAL\n", encoding="utf-8")
        summarize_with_fake(self.cfg, self.state, ["p1"])
        res = self._archive(conflict_policy="overwrite")
        self.assertEqual(res["ok"], 1)
        obs = self.state.papers["p1"]["stages"]["archive"]["targets"]["obsidian"]
        self.assertTrue(Path(obs["backup"]).exists())
        self.assertIn("OLD_EXTERNAL", Path(obs["backup"]).read_text(encoding="utf-8"))
        self.assertNotIn("OLD_EXTERNAL", note_path.read_text(encoding="utf-8"))
        self.assertIn(obsidian.MARK_START, note_path.read_text(encoding="utf-8"))

    def test_legacy_note_without_baseline_is_backed_up_not_silently_lost(self):
        note_path = self._note_path()
        note_path.parent.mkdir(parents=True, exist_ok=True)
        note_path.write_text("---\ntitle: 旧版手写\n---\n\nLEGACY_HANDWRITTEN\n", encoding="utf-8")
        res = self._archive()
        self.assertEqual(res["ok"], 1)
        obs = self.state.papers["p1"]["stages"]["archive"]["targets"]["obsidian"]
        self.assertTrue(obs.get("conflict"))
        self.assertTrue(Path(obs["backup"]).exists())
        self.assertIn("LEGACY_HANDWRITTEN", Path(obs["backup"]).read_text(encoding="utf-8"))

    def test_check_note_reports_external_edit_and_diff_preview(self):
        self._archive()
        note_path = self._note_path()
        clean = obsidian.check_note(self.cfg, "p1", self.state.papers["p1"])
        self.assertFalse(clean["external_edit"])
        note_path.write_text(note_path.read_text(encoding="utf-8") + "\nDIFF_MARK\n", encoding="utf-8")
        dirty = obsidian.check_note(self.cfg, "p1", self.state.papers["p1"])
        self.assertTrue(dirty["external_edit"])
        self.assertTrue(dirty["diff"])
        self.assertTrue(dirty["reason"])


class EvidenceMatchTests(unittest.TestCase):
    """B：否定词、数字、小数点、正负号、单位差异不能当成已核对；相似候选默认待核对。"""

    def test_added_negation_is_similar_pending_with_warning(self):
        hit = evidence.locate(RAW_MD, "表现证据不能让能力目标从口号变成可观察的学习结果。")
        self.assertEqual(hit["kind"], "similar")
        self.assertEqual(hit["page"], 2)
        self.assertTrue(any("否定词" in w and "不能" in w for w in hit["warnings"]))
        out = evidence.verify_quotes(RAW_MD, [{"text": "表现证据不能让能力目标从口号变成可观察的学习结果。", "page": 2}])
        self.assertEqual(out[0]["status"], "pending")
        self.assertEqual(out[0]["match_kind"], "similar")
        self.assertEqual(out[0]["sentence"], "研究表明，表现证据让能力目标从口号变成可观察的学习结果。")

    def test_removed_negation_is_not_exact(self):
        hit = evidence.locate(RAW_MD, "跨媒介是媒介的叠加，而是意义在不同媒介之间的转译。")
        self.assertNotEqual(hit["kind"], "exact")
        out = evidence.verify_quotes(RAW_MD, [{"text": "跨媒介是媒介的叠加，而是意义在不同媒介之间的转译。"}])
        self.assertEqual(out[0]["status"], "pending")
        self.assertTrue(any("否定词" in w for w in out[0]["warnings"]))

    def test_number_decimal_sign_and_unit_differences_are_not_exact(self):
        md = "<!-- 第 1 页 -->\n实验组效果提升 0.5，对照组提升 10%，斜率 -0.25，剂量 5 mg。\n"
        for quote in ("实验组效果提升 5", "对照组提升 10。", "斜率 0.25", "剂量 5 g"):
            hit = evidence.locate(md, quote)
            self.assertNotEqual(hit["kind"], "exact", quote)
            out = evidence.verify_quotes(md, [{"text": quote}])
            self.assertEqual(out[0]["status"], "pending", quote)
        # 原文逐字一致才算 exact
        same = evidence.locate(md, "实验组效果提升 0.5，对照组提升 10%")
        self.assertEqual(same["kind"], "exact")

    def test_verify_quotes_exact_verified_and_similar_pending(self):
        out = evidence.verify_quotes(
            RAW_MD,
            [
                {"text": "跨媒介不是媒介的叠加，而是意义在不同媒介之间的转译。", "page": 1},
                {"text": "表现证据不能让能力目标从口号变成可观察的学习结果。", "page": 2},
                {"text": "完全不存在的一句引文。", "page": 2},
            ],
        )
        self.assertEqual([x["status"] for x in out], ["verified", "pending", "pending"])
        self.assertEqual([x["match_kind"] for x in out], ["exact", "similar", "none"])
        self.assertEqual(len({x["key"] for x in out}), 3)

    def test_summary_render_marks_similar_as_pending_with_hint(self):
        summary = copy.deepcopy(VALID_SUMMARY)
        summary["quotes"] = [{"text": "表现证据不能让能力目标从口号变成可观察的学习结果。", "page": 2}]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = make_cfg(root)
            state = make_state(root)
            add_paper(cfg, state, "p1")
            summarize_with_fake(cfg, state, ["p1"], replies=[summary])
            md = cfg.md_path("p1", state.papers["p1"], "summary").read_text(encoding="utf-8")
            self.assertIn("相似候选，待核对", md)
            self.assertIn("否定词不一致", md)
            self.assertEqual(state.papers["p1"]["stages"]["summarize"]["evidence"], {"verified": 0, "pending": 1})


class EvidenceKeyTests(unittest.TestCase):
    """C：人工核对按稳定 key 绑定；引文替换撤销旧确认；顺序变化不串条；旧序号迁移降级。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.cfg = make_cfg(self.root)
        self.state = make_state(self.root)
        add_paper(self.cfg, self.state, "p1", with_summary=True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_replaced_quote_revokes_old_confirmation(self):
        notes.save_user(self.cfg, "p1", evidence={"0": "verified"})
        meta_path = self.cfg.meta_dir / "p1.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        self.assertEqual(meta["evidence"][0]["status"], "verified")
        replaced = copy.deepcopy(VALID_SUMMARY)
        replaced["quotes"] = [
            {"text": "这条新引文在原文中完全不存在，不能沿用人工核对结果。", "page": 2},
            {"text": "表现证据让能力目标从口号变成可观察的学习结果。", "page": 2},
            {"text": "这句引文在正文里根本不存在。", "page": 2},
        ]
        summarize_with_fake(self.cfg, self.state, ["p1"], replies=[replaced])
        new_meta = json.loads(meta_path.read_text(encoding="utf-8"))
        user = notes.load_user(self.cfg, "p1")
        item = new_meta["evidence"][0]
        self.assertEqual(notes.evidence_override(user, item), "")
        self.assertIsNone(item["page"])
        self.assertEqual(item["status"], "pending")

    def test_reorder_keeps_confirmation_on_same_quote(self):
        notes.save_user(self.cfg, "p1", evidence={"0": "verified"})
        reordered = copy.deepcopy(VALID_SUMMARY)
        reordered["quotes"] = [VALID_SUMMARY["quotes"][1], VALID_SUMMARY["quotes"][0], VALID_SUMMARY["quotes"][2]]
        summarize_with_fake(self.cfg, self.state, ["p1"], replies=[reordered])
        meta = json.loads((self.cfg.meta_dir / "p1.json").read_text(encoding="utf-8"))
        user = notes.load_user(self.cfg, "p1")
        self.assertEqual(notes.evidence_override(user, meta["evidence"][1]), "verified")
        self.assertEqual(notes.evidence_override(user, meta["evidence"][0]), "")

    def test_legacy_index_mapping_on_disk_cannot_confirm_replaced_quote(self):
        # 模拟旧版文件：直接写入数字序号，不经过 save_user 迁移
        notes_dir = self.cfg.work_dir / "notes"
        notes_dir.mkdir(parents=True, exist_ok=True)
        (notes_dir / "p1.json").write_text(json.dumps({"notes": "", "summary_edit": "", "evidence": {"0": "verified"}}), encoding="utf-8")
        replaced = copy.deepcopy(VALID_SUMMARY)
        replaced["quotes"] = [{"text": "这条新引文在原文中完全不存在，不能沿用人工核对结果。", "page": 2}]
        summarize_with_fake(self.cfg, self.state, ["p1"], replies=[replaced])
        meta = json.loads((self.cfg.meta_dir / "p1.json").read_text(encoding="utf-8"))
        user = notes.load_user(self.cfg, "p1")
        self.assertEqual(notes.evidence_override(user, meta["evidence"][0]), "")
        self.assertEqual(meta["evidence"][0]["status"], "pending")
        export = notes.export_markdown(self.cfg, self.state, "p1")
        self.assertNotIn("[人工确认]", export)

    def test_stable_key_changes_when_source_page_changes(self):
        a = {"text": "同一句引文。", "page": 1, "sentence": "同一句引文。"}
        b = {"text": "同一句引文。", "page": 2, "sentence": "同一句引文。"}
        c = {"text": "同一句引文。", "page": 1, "sentence": "不同的命中句。"}
        self.assertNotEqual(evidence.evidence_key(a), evidence.evidence_key(b))
        self.assertNotEqual(evidence.evidence_key(a), evidence.evidence_key(c))


class SummaryValidationTests(unittest.TestCase):
    """D：缺原文、仅标题、仅元数据、空结论都不能归档；合法短结论不被误拒。"""

    def _cfg_and_state(self, root: Path):
        (root / "vault").mkdir(parents=True, exist_ok=True)
        cfg = make_cfg(root)
        state = make_state(root)
        return cfg, state

    def _write_summary(self, cfg, paper, slug, text):
        path = cfg.md_path(slug, paper, "summary")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def test_missing_original_md_cannot_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg, state = self._cfg_and_state(Path(tmp))
            paper = add_paper(cfg, state, "p1", with_md=False)
            self._write_summary(cfg, paper, "p1", "---\ntitle: 有摘要但没原文\n---\n\n## 主要结论\n\n- 结论内容有效。\n")
            ok, reason = notes.summary_status(cfg, "p1", paper)
            self.assertTrue(ok)
            res = archive_mod.archive(cfg, state, ["p1"], force=True, log=quiet)
            self.assertEqual(res["ok"], 0)
            self.assertEqual(res["failed"], 1)
            self.assertIn("缺少原文", state.papers["p1"]["stages"]["archive"]["error"])
            self.assertFalse(obsidian.note_path(cfg, "p1", state.papers["p1"]).exists())

    def test_title_only_summary_is_invalid(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg, state = self._cfg_and_state(Path(tmp))
            paper = add_paper(cfg, state, "p1")
            self._write_summary(cfg, paper, "p1", "---\ntitle: " + "这是一个非常非常长的标题" * 4 + "\n---\n\n# 标题\n")
            ok, reason = notes.summary_status(cfg, "p1", paper)
            self.assertFalse(ok)
            self.assertIn("没有正文", reason)
            res = archive_mod.archive(cfg, state, ["p1"], force=True, log=quiet)
            self.assertEqual(res["failed"], 1)
            self.assertFalse(obsidian.note_path(cfg, "p1", state.papers["p1"]).exists())

    def test_metadata_only_or_empty_conclusion_is_invalid(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg, state = self._cfg_and_state(Path(tmp))
            paper = add_paper(cfg, state, "p1")
            meta = {"one_sentence": "", "findings": [], "method": "", "quotes": []}
            (cfg.meta_dir / "p1.json").parent.mkdir(parents=True, exist_ok=True)
            (cfg.meta_dir / "p1.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
            text = (
                "---\ntitle: 元数据\n---\n\n# 跨媒介美术教学研究\n\n"
                "- **作者**：朱琰；黄秋野\n- **来源**：美术教育研究\n- **年份**：2025\n\n"
                "> \n\n## 主要结论\n\n- 原文未说明。\n\n## 局限\n\n- 原文未说明。\n"
            )
            self._write_summary(cfg, paper, "p1", text)
            ok, reason = notes.summary_status(cfg, "p1", paper)
            self.assertFalse(ok)
            self.assertIn("有效结论", reason)
            res = archive_mod.archive(cfg, state, ["p1"], force=True, log=quiet)
            self.assertEqual(res["failed"], 1)

    def test_short_valid_conclusion_is_accepted_and_archived(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg, state = self._cfg_and_state(Path(tmp))
            paper = add_paper(cfg, state, "p1")
            meta = {"one_sentence": "干预提升了 12%。", "findings": ["干预提升了 12%"], "quotes": []}
            (cfg.meta_dir / "p1.json").parent.mkdir(parents=True, exist_ok=True)
            (cfg.meta_dir / "p1.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
            self._write_summary(cfg, paper, "p1", "---\ntitle: 短摘要\n---\n\n# 短摘要\n\n## 主要结论\n\n- 提升了 12%\n")
            ok, reason = notes.summary_status(cfg, "p1", paper)
            self.assertTrue(ok, reason)
            res = archive_mod.archive(cfg, state, ["p1"], force=True, log=quiet)
            self.assertEqual(res["ok"], 1)
            note = obsidian.note_path(cfg, "p1", state.papers["p1"]).read_text(encoding="utf-8")
            self.assertIn("提升了 12%", note)


class TranslatePolicyTests(unittest.TestCase):
    """G：只译新增 / 补译 / 中文跳过 / 显式单篇补译共享筛选条件。"""

    def _setup(self, *, enabled=True, backfill=False, lang="en", with_summary=True):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        cfg = make_cfg(root, translate={"enabled": enabled, "backfill": backfill})
        state = make_state(root)
        add_paper(cfg, state, "p1", with_md=False, with_summary=False)
        md = cfg.md_path("p1", state.papers["p1"], "md")
        md.parent.mkdir(parents=True, exist_ok=True)
        if lang == "zh":
            md.write_text("<!-- 第 1 页 -->\n这是一篇中文论文的正文，用来验证中文原文会被跳过并标明原因。\n", encoding="utf-8")
        else:
            md.write_text("<!-- 第 1 页 -->\nThis study examines the effect of visual cues on attention allocation in learning tasks.\n", encoding="utf-8")
        state.mark("p1", "convert", ok=True, artifact=str(md), pages=1)
        if with_summary:
            summarize_with_fake(cfg, state, ["p1"])
        state.save()
        return cfg, state

    def _fake_translate(self, cfg, state, **kwargs):
        calls = {"chat": 0}

        class FakeLLM:
            model = "fake-model"

            def chat(self, *args, **_kw):
                calls["chat"] += 1
                return "这是翻译后的中文段落。"

        with mock.patch.object(translate_mod.DeepSeek, "from_config", return_value=FakeLLM()), \
                mock.patch("folio.paths.seed_glossary", return_value=Path(cfg.work_dir) / "glossary.yaml"), \
                mock.patch.object(translate_mod, "load_glossary", return_value={"术语": "term"}), \
                mock.patch.object(translate_mod, "save_glossary", lambda *a, **k: None):
            stats = translate_mod.translate(cfg, state, log=quiet, **kwargs)
        return stats, calls

    def test_old_summarized_paper_not_translated_when_only_new(self):
        cfg, state = self._setup(enabled=True, backfill=False, with_summary=True)
        stats, calls = self._fake_translate(cfg, state)
        self.assertEqual(calls["chat"], 0)
        self.assertEqual(stats["ok"], 0)
        self.assertEqual(stats["skipped"], 1)

    def test_backfill_translates_once(self):
        cfg, state = self._setup(enabled=True, backfill=True, with_summary=True)
        stats, calls = self._fake_translate(cfg, state)
        self.assertEqual(stats["ok"], 1)
        self.assertGreaterEqual(calls["chat"], 1)
        self.assertTrue(cfg.md_path("p1", state.papers["p1"], "zh").exists())
        first_calls = calls["chat"]
        stats2, calls2 = self._fake_translate(cfg, state)
        self.assertEqual(stats2["ok"], 0)
        self.assertEqual(calls2["chat"], 0)
        self.assertEqual(calls["chat"], first_calls)

    def test_new_paper_is_translated_even_when_only_new(self):
        cfg, state = self._setup(enabled=True, backfill=False, with_summary=False)
        stats, calls = self._fake_translate(cfg, state)
        self.assertEqual(stats["ok"], 1)
        self.assertGreaterEqual(calls["chat"], 1)

    def test_chinese_source_is_skipped_with_reason_and_no_model_call(self):
        cfg, state = self._setup(enabled=True, backfill=True, lang="zh", with_summary=True)
        stats, calls = self._fake_translate(cfg, state)
        self.assertEqual(calls["chat"], 0)
        self.assertEqual(stats["chinese"], 1)
        stage = state.papers["p1"]["stages"]["translate"]
        self.assertTrue(stage["ok"])
        self.assertTrue(stage.get("skipped"))
        self.assertEqual(stage.get("reason"), "原文已是中文")

    def test_disabled_translate_does_nothing(self):
        cfg, state = self._setup(enabled=False, backfill=True, with_summary=False)
        stats, calls = self._fake_translate(cfg, state)
        self.assertEqual(calls["chat"], 0)
        self.assertEqual(stats["ok"], 0)

    def test_explicit_single_paper_backfill_ignores_backfill_filter(self):
        cfg, state = self._setup(enabled=True, backfill=False, with_summary=True)
        stats, calls = self._fake_translate(cfg, state, slugs=["p1"])
        self.assertEqual(stats["ok"], 1)
        self.assertGreaterEqual(calls["chat"], 1)


class RisAttachTests(unittest.TestCase):
    """H：RIS 题录通过同名 PDF 补全；保留原信息；重复附件不新增；多候选需选择。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.cfg = make_cfg(self.root)
        self.state = make_state(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def _ris(self, doi="10.1234/one", title="Testing", author="Wang, San"):
        return f"TY  - JOUR\nTI  - {title}\nAU  - {author}\nPY  - 2025\nJO  - Journal\nDO  - {doi}\nER  - \n"

    def test_pdf_attaches_to_existing_record_and_keeps_metadata_and_notes(self):
        imports.import_ris(self.cfg, self.state, self._ris(), log=quiet)
        slug = next(iter(self.state.papers))
        notes.save_user(self.cfg, slug, notes="RIS_NOTE")
        res = imports.import_pdf_bytes(self.cfg, self.state, "Testing_Wang.pdf", pdf_bytes("a"), log=quiet)
        self.assertTrue(res["attached"])
        self.assertFalse(res["duplicate"])
        self.assertEqual(res["slug"], slug)
        self.assertEqual(len(self.state.papers), 1)
        paper = self.state.papers[slug]
        self.assertTrue(Path(paper["pdf_path"]).exists())
        self.assertEqual(paper["doi"], "10.1234/one")
        self.assertEqual(paper["source"], "Journal")
        self.assertTrue(paper["stages"]["download"]["ok"])
        self.assertEqual(notes.load_user(self.cfg, slug)["notes"], "RIS_NOTE")

    def test_duplicate_upload_of_same_attachment_adds_nothing(self):
        imports.import_ris(self.cfg, self.state, self._ris(), log=quiet)
        imports.import_pdf_bytes(self.cfg, self.state, "Testing_Wang.pdf", pdf_bytes("a"), log=quiet)
        again = imports.import_pdf_bytes(self.cfg, self.state, "Testing_Wang.pdf", pdf_bytes("a"), log=quiet)
        self.assertTrue(again["duplicate"])
        self.assertEqual(len(self.state.papers), 1)

    def test_multiple_candidates_require_choice(self):
        imports.import_ris(self.cfg, self.state, self._ris("10.1234/one"), log=quiet)
        imports.import_ris(self.cfg, self.state, self._ris("10.1234/two"), log=quiet)
        self.assertEqual(len(self.state.papers), 2)
        res = imports.import_pdf_bytes(self.cfg, self.state, "Testing_Wang.pdf", pdf_bytes("a"), log=quiet)
        self.assertTrue(res.get("needs_choice"))
        self.assertEqual(len(res["candidates"]), 2)
        self.assertTrue(all(not p.get("pdf_path") for p in self.state.papers.values()))
        target = res["candidates"][1]["slug"]
        attached = imports.import_pdf_bytes(self.cfg, self.state, "Testing_Wang.pdf", pdf_bytes("a"), log=quiet, attach_to=target)
        self.assertTrue(attached["attached"])
        self.assertTrue(Path(self.state.papers[target]["pdf_path"]).exists())
        other = next(s for s in self.state.papers if s != target)
        self.assertFalse(self.state.papers[other].get("pdf_path"))


class DedupeConflictTests(unittest.TestCase):
    """I：DOI 冲突、缺作者、作者子串、同名修订版都不静默判重；合并受保护。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.cfg = make_cfg(self.root)
        self.state = make_state(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def _seed(self, **fields):
        pdf = self.cfg.pdf_dir / "其他" / "Testing_Wang.pdf"
        pdf.parent.mkdir(parents=True, exist_ok=True)
        if not pdf.exists():
            pdf.write_bytes(pdf_bytes("original"))
        base = {
            "title": "Testing", "author": "Wang, San", "doi": "10.1234/one", "category": "其他",
            "sha256": "sha-1", "pdf_path": str(pdf),
        }
        base.update(fields)
        self.state.upsert("testing_wang", **base)
        return self.state.papers["testing_wang"]

    def test_doi_conflict_is_possible_not_exact_and_coexists(self):
        self._seed()
        hit = dedupe.check(self.state, title="Testing", author="Wang", doi="10.1234/two")
        self.assertEqual(hit["kind"], "possible")
        self.assertIn("doi_conflict", hit["reasons"])
        res = imports.import_pdf_bytes(self.cfg, self.state, "Testing_Wang.pdf", pdf_bytes("different"), log=quiet)
        self.assertFalse(res["duplicate"])
        self.assertNotEqual(res["slug"], "testing_wang")
        self.assertIn("testing_wang", res["possible"])
        self.assertEqual(len(self.state.papers), 2)

    def test_missing_author_and_author_substring_are_possible(self):
        self._seed(author="Wang Xiaoming")
        missing = dedupe.check(self.state, title="Testing", author="")
        self.assertEqual(missing["kind"], "possible")
        self.assertIn("missing_author", missing["reasons"])
        partial = dedupe.check(self.state, title="Testing", author="Wang")
        self.assertEqual(partial["kind"], "possible")
        self.assertIn("author_partial", partial["reasons"])

    def test_same_title_author_different_file_is_revision_not_exact(self):
        self._seed()
        hit = dedupe.check(self.state, title="Testing", author="Wang", sha256="sha-2")
        self.assertEqual(hit["kind"], "possible")
        self.assertIn("file_diff", hit["reasons"])

    def test_same_file_or_same_doi_is_exact(self):
        self._seed()
        self.assertEqual(dedupe.check(self.state, sha256="sha-1")["kind"], "exact")
        self.assertEqual(dedupe.check(self.state, doi="https://doi.org/10.1234/ONE")["kind"], "exact")

    def test_ris_with_conflicting_doi_is_added_not_skipped(self):
        self._seed()
        text = "TY  - JOUR\nTI  - Testing\nAU  - Wang, San\nDO  - 10.1234/two\nER  - \n"
        res = imports.import_ris(self.cfg, self.state, text, log=quiet)
        self.assertEqual(res["added"], 1)
        self.assertEqual(res["skipped"], 0)
        self.assertEqual(len(self.state.papers), 2)
        self.assertTrue(res["possible"])

    def test_merge_blocked_on_doi_conflict_and_duplicates_do_not_group_conflicts(self):
        self._seed(doi="10.1234/one")
        self.state.upsert("testing_wang-2", title="Testing", author="Wang, San", doi="10.1234/two", category="其他")
        self.assertEqual(dedupe.duplicates(self.state), [])
        with self.assertRaises(ValueError):
            dedupe.merge_into(self.state, "testing_wang", "testing_wang-2")
        self.assertEqual(len(self.state.papers), 2)


if __name__ == "__main__":
    unittest.main()
