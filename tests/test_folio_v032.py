"""v0.3.2 回归测试：任务书剩余模块（BibTeX 导入、RIS/BibTeX 导出、打开请求与失败兜底）。

- BibTeX 解析（article / inproceedings / phdthesis / 引号值 / and 作者 / DOI URL / 嵌套花括号）
- BibTeX 导入：登记为待补 PDF、查重跳过、DOI 冲突并存、空文本报错、后续同名 PDF 可补件
- RIS / BibTeX 导出：字段完整、类型映射、往返可解析、单篇与全部文件名
- /api/open 后端逻辑：目标不存在报错、Obsidian 笔记路径校验、成功时返回「已请求打开」
不访问网络、不实际打开外部应用（subprocess 用 mock）。
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from folio import imports, server
from test_folio_v03 import add_paper, make_cfg, make_state

BIB = r"""
@article{wang2025reading,
  title = {生成式人工智能时代的学术阅读：工具、能力与边界},
  author = {张敏 and 李思远},
  year = {2025},
  journal = {图书情报工作},
  doi = {https://doi.org/10.9001/bib.1},
  url = {https://example.org/a},
}

@inproceedings{vaswani2017,
  title = "Attention Is All {You} Need",
  author = "Vaswani, Ashish and Shazeer, Noam",
  year = 2017,
  booktitle = {NeurIPS},
}

@phdthesis{li2025eye,
  title = {跨媒介叙事中的视觉注意力分配机制},
  author = {李思远},
  year = {2025},
  school = {华东师范大学},
}

@misc{broken, note = {没有标题的记录}}
"""


def pdf_bytes(tag: str = "a") -> bytes:
    return b"%PDF-1.4\n% " + tag.encode("utf-8") + b"\n%%EOF\n"


class BibtexParseTests(unittest.TestCase):
    def test_parse_article_fields_and_author_split(self):
        recs = imports.parse_bibtex(BIB)
        first = recs[0]
        self.assertEqual(first["title"], "生成式人工智能时代的学术阅读：工具、能力与边界")
        self.assertEqual(first["author"], "张敏; 李思远")
        self.assertEqual(first["date"], "2025")
        self.assertEqual(first["source"], "图书情报工作")
        self.assertEqual(first["doi"], "10.9001/bib.1")
        self.assertEqual(first["url"], "https://example.org/a")

    def test_parse_inproceedings_quotes_braces_and_and(self):
        recs = imports.parse_bibtex(BIB)
        conf = [r for r in recs if r["source"] == "NeurIPS"][0]
        self.assertEqual(conf["title"], "Attention Is All You Need")
        self.assertEqual(conf["author"], "Vaswani, Ashish; Shazeer, Noam")
        self.assertEqual(conf["date"], "2017")

    def test_parse_thesis_uses_school(self):
        recs = imports.parse_bibtex(BIB)
        thesis = [r for r in recs if r["title"].startswith("跨媒介叙事")][0]
        self.assertEqual(thesis["source"], "华东师范大学")
        self.assertEqual(thesis["author"], "李思远")

    def test_entries_without_title_are_dropped(self):
        recs = imports.parse_bibtex(BIB)
        self.assertEqual(len(recs), 3)
        self.assertTrue(all(r["title"] for r in recs))

    def test_empty_or_invalid_text_returns_empty(self):
        self.assertEqual(imports.parse_bibtex("not bibtex at all"), [])
        self.assertEqual(imports.parse_bibtex(""), [])


class BibtexImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "vault").mkdir(parents=True, exist_ok=True)
        self.cfg = make_cfg(self.root)
        self.state = make_state(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_import_registers_records_as_waiting_for_pdf(self):
        res = imports.import_bibtex(self.cfg, self.state, BIB, log=lambda *a: None)
        self.assertEqual(res["parsed"], 3)
        self.assertEqual(res["added"], 3)
        self.assertEqual(res["skipped"], 0)
        papers = list(self.state.papers.values())
        self.assertEqual(len(papers), 3)
        for p in papers:
            self.assertEqual(p.get("source_type"), "bibtex")
            self.assertFalse(p.get("pdf_path"))
            self.assertFalse(p["stages"]["download"]["ok"])
            self.assertIn("待补 PDF", p["stages"]["download"]["error"])

    def test_reimport_same_bib_is_skipped(self):
        imports.import_bibtex(self.cfg, self.state, BIB, log=lambda *a: None)
        res = imports.import_bibtex(self.cfg, self.state, BIB, log=lambda *a: None)
        self.assertEqual(res["added"], 0)
        self.assertEqual(res["skipped"], 3)
        self.assertEqual(len(self.state.papers), 3)

    def test_conflicting_doi_is_possible_not_silently_skipped(self):
        imports.import_bibtex(self.cfg, self.state, BIB, log=lambda *a: None)
        changed = BIB.replace("10.9001/bib.1", "10.9001/bib.2")
        res = imports.import_bibtex(self.cfg, self.state, changed, log=lambda *a: None)
        self.assertEqual(res["added"], 1)
        self.assertEqual(len(res["possible"]), 1)
        slug = res["possible"][0]
        self.assertIn("doi_conflict", self.state.papers[slug]["possible_reasons"])

    def test_empty_bibtex_raises_clear_error(self):
        with self.assertRaises(imports.ImportError_) as ctx:
            imports.import_bibtex(self.cfg, self.state, "hello world", log=lambda *a: None)
        self.assertIn("BibTeX", str(ctx.exception))

    def test_pdf_attaches_to_bibtex_record_by_title_author(self):
        imports.import_bibtex(self.cfg, self.state, BIB, log=lambda *a: None)
        res = imports.import_pdf_bytes(
            self.cfg, self.state, "Attention Is All You Need_Vaswani.pdf", pdf_bytes("attach"), log=lambda *a: None
        )
        self.assertTrue(res.get("attached"))
        slug = res["slug"]
        self.assertEqual(self.state.papers[slug]["title"], "Attention Is All You Need")
        self.assertTrue(self.state.papers[slug]["pdf_path"])
        self.assertEqual(self.state.papers[slug]["source"], "NeurIPS")
        self.assertEqual(len(self.state.papers), 3)


class RecordExportTests(unittest.TestCase):
    def _paper(self, **kw):
        base = {
            "slug": "wang2025",
            "title": "生成式人工智能时代的学术阅读：工具、能力与边界",
            "author": "张敏; 李思远",
            "date": "2025",
            "source": "图书情报工作",
            "category": "普通期刊",
            "doi": "10.9001/x",
            "url": "https://example.org/x",
        }
        base.update(kw)
        return base

    def test_to_ris_fields_and_type(self):
        text = imports.to_ris(self._paper())
        self.assertIn("TY  - JOUR", text)
        self.assertIn("TI  - 生成式人工智能时代的学术阅读：工具、能力与边界", text)
        self.assertIn("AU  - 张敏", text)
        self.assertIn("AU  - 李思远", text)
        self.assertIn("PY  - 2025", text)
        self.assertIn("JO  - 图书情报工作", text)
        self.assertIn("DO  - 10.9001/x", text)
        self.assertIn("ER  - ", text)

    def test_ris_type_mapping(self):
        self.assertIn("TY  - THES", imports.to_ris(self._paper(category="学位论文")))
        self.assertIn("TY  - CPAPER", imports.to_ris(self._paper(category="会议论文")))
        self.assertIn("TY  - NEWS", imports.to_ris(self._paper(category="报纸")))
        self.assertIn("TY  - BOOK", imports.to_ris(self._paper(category="图书")))

    def test_to_bibtex_fields_and_types(self):
        text = imports.to_bibtex(self._paper())
        self.assertIn("@article{wang2025,", text)
        self.assertIn("title = {生成式人工智能时代的学术阅读：工具、能力与边界}", text)
        self.assertIn("author = {张敏 and 李思远}", text)
        self.assertIn("journal = {图书情报工作}", text)
        self.assertIn("doi = {10.9001/x}", text)
        self.assertIn("@inproceedings{", imports.to_bibtex(self._paper(category="会议论文")))
        self.assertIn("booktitle = {图书情报工作}", imports.to_bibtex(self._paper(category="会议论文")))
        self.assertIn("school = {图书情报工作}", imports.to_bibtex(self._paper(category="学位论文")))
        self.assertIn("publisher = {图书情报工作}", imports.to_bibtex(self._paper(category="图书")))

    def test_bibtex_roundtrip_is_parseable(self):
        text = imports.to_bibtex(self._paper())
        recs = imports.parse_bibtex(text)
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["title"], self._paper()["title"])
        self.assertEqual(recs[0]["author"], "张敏; 李思远")
        self.assertEqual(recs[0]["date"], "2025")
        self.assertEqual(recs[0]["source"], "图书情报工作")
        self.assertEqual(recs[0]["doi"], "10.9001/x")

    def test_ris_roundtrip_is_parseable(self):
        text = imports.to_ris(self._paper())
        recs = imports.parse_ris(text)
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["title"], self._paper()["title"])
        self.assertEqual(recs[0]["author"], "张敏; 李思远")
        self.assertEqual(recs[0]["date"], "2025")
        self.assertEqual(recs[0]["source"], "图书情报工作")
        self.assertEqual(recs[0]["doi"], "10.9001/x")

    def test_export_records_multiple_and_filenames(self):
        papers = [self._paper(slug="a", title="第一篇"), self._paper(slug="b", title="第二篇")]
        ris = imports.export_records(papers, "ris")
        self.assertEqual(ris.count("TY  - "), 2)
        self.assertEqual(ris.count("ER  - "), 2)
        bib = imports.export_records(papers, "bibtex")
        self.assertEqual(len(imports.parse_bibtex(bib)), 2)
        self.assertEqual(imports.records_filename(papers[:1], "ris"), "第一篇_张敏.ris")
        self.assertTrue(imports.records_filename(papers[:1], "bibtex").endswith(".bib"))
        multi = imports.records_filename(papers, "ris", "我的主题")
        self.assertEqual(multi, "我的主题-题录.ris")
        with self.assertRaises(ValueError):
            imports.export_records(papers, "docx")


class OpenRequestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "vault").mkdir(parents=True, exist_ok=True)
        self.cfg = make_cfg(self.root)
        self.state = make_state(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_obsidian_requires_existing_note(self):
        add_paper(self.cfg, self.state, "p1")
        with self.assertRaises(ValueError) as ctx:
            server.request_open(self.cfg, self.state, "obsidian", "p1")
        self.assertIn("先归档", str(ctx.exception))

    def test_obsidian_requests_open_and_uses_requested_wording(self):
        add_paper(self.cfg, self.state, "p1")
        note = self.root / "vault" / "文献库" / "测试主题" / "普通期刊" / "跨媒介美术教学研究_朱琰.md"
        note.parent.mkdir(parents=True, exist_ok=True)
        note.write_text("# note\n", encoding="utf-8")
        self.state.upsert("p1", note_path=str(note))
        with mock.patch.object(server.subprocess, "run") as run:
            res = server.request_open(self.cfg, self.state, "obsidian", "p1")
        self.assertTrue(res["ok"])
        self.assertTrue(res["requested"])
        self.assertIn("已请求打开", res["message"])
        run.assert_called_once()
        self.assertIn(str(note), run.call_args[0][0])

    def test_obsidian_rejects_note_outside_configured_vault(self):
        add_paper(self.cfg, self.state, "p1")
        outside = self.root / "outside.md"
        outside.write_text("# x\n", encoding="utf-8")
        self.state.upsert("p1", note_path=str(outside))
        with self.assertRaises(ValueError) as ctx:
            server.request_open(self.cfg, self.state, "obsidian", "p1")
        self.assertIn("Obsidian 库", str(ctx.exception))

    def test_zotero_requires_key(self):
        add_paper(self.cfg, self.state, "p1")
        with self.assertRaises(ValueError) as ctx:
            server.request_open(self.cfg, self.state, "zotero", "p1")
        self.assertIn("Zotero 条目", str(ctx.exception))

    def test_file_target_requires_inside_library_path(self):
        add_paper(self.cfg, self.state, "p1")
        outside = self.root / "secret.txt"
        outside.write_text("x", encoding="utf-8")
        with self.assertRaises(ValueError):
            server.request_open(self.cfg, self.state, "file", "p1", str(outside))
        with mock.patch.object(server.subprocess, "run") as run:
            res = server.request_open(self.cfg, self.state, "file", "p1")
        self.assertIn("已请求", res["message"])
        run.assert_called_once()

    def test_unknown_target_rejected(self):
        add_paper(self.cfg, self.state, "p1")
        with self.assertRaises(ValueError):
            server.request_open(self.cfg, self.state, "calculator", "p1")


if __name__ == "__main__":
    unittest.main()
