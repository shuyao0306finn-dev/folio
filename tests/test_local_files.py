import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from folio import server, stages
from folio.state import State
from test_folio_v03 import make_cfg, add_paper


class LocalFilesTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cfg = make_cfg(Path(temp.name))
        self.state = State.load(self.cfg.state_path)
        self.paper = add_paper(self.cfg, self.state, 'a', title='A', author='', with_md=False)
        self.cfg.md_dir.mkdir(parents=True, exist_ok=True)

    def test_alias_preserved_for_all_outputs(self):
        for kind in ('md', 'zh', 'summary'):
            with self.subTest(kind=kind):
                target = self.cfg.md_path('a', self.paper, kind, fresh=True)
                target.write_text('test', encoding='utf-8')
                legacy = target.with_name(target.name.lower())
                if not legacy.exists():
                    # Reproduce a filesystem alias even on case-sensitive CI hosts.
                    legacy.hardlink_to(target)
                self.cfg.cleanup_legacy('a', kind, target)
                self.assertTrue(legacy.samefile(target))
                self.assertEqual(target.read_text(encoding='utf-8'), 'test')

    def test_missing_conversion_can_be_retried_without_force(self):
        self.state.mark('a', 'convert', ok=True)
        with patch.object(server, '_load', return_value=(self.cfg, self.state)):
            paper = server.state_payload('test')['papers'][0]
            self.assertFalse(paper['marks']['convert'])
            self.assertFalse(paper['has_md'])
        with patch.object(stages, 'pdf_to_markdown', return_value=('正文', 1, [])) as convert:
            self.assertEqual(stages.convert(self.cfg, self.state, log=lambda _: None)['ok'], 1)
            self.assertEqual(self.cfg.md_path('a', self.paper).read_text(encoding='utf-8'), '正文')
            self.assertEqual(stages.convert(self.cfg, self.state, log=lambda _: None)['skipped'], 1)
            convert.assert_called_once()
