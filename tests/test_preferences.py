import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import tomllib

from folio import archive, folders, imports, obsidian, rules, settings
from folio.state import State
from test_folio_v03 import add_paper, make_cfg, FakeZotero


class PreferencesTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.cfg = make_cfg(self.base, zotero={'enabled': True})
        self.cfg.path.write_text('topic="测试主题"\n', encoding='utf-8')
        self.vault = self.cfg.path_value('obsidian.vault')
        self.vault.mkdir()
        self.state = State.load(self.cfg.state_path)

    def test_defaults_and_rules(self):
        self.assertEqual(rules.stem(self.cfg, '题/名', '甲;乙'), '题-名_甲')
        self.assertEqual(rules.parts(self.cfg, 'obsidian', '期刊'), ['测试主题', '期刊'])
        self.assertEqual(rules.tags(self.cfg, '期刊'), ['测试主题', '期刊'])
        values = dict(filename='author_title', separator=' - ', obsidian='category', zotero='topic', tags='none')
        with patch.object(self.cfg, 'env_path', return_value=self.base/'.env'):
            settings.apply(self.cfg, {'rules': values})
            saved = self.cfg.path.read_text(encoding='utf-8')
            self.assertEqual(tomllib.loads(saved)['rules'], values)
            with self.assertRaises(ValueError):
                settings.apply(self.cfg, {'rules': {'separator': '../'}})
            with self.assertRaises(ValueError):
                settings.apply(self.cfg, {'obsidian_root': '../../outside'})
            self.assertEqual(self.cfg.path.read_text(encoding='utf-8'), saved)
        self.cfg.data['rules'] = values
        pdf = imports._save_pdf_file(self.cfg, '其他', '标题', '甲;乙', b'pdf')
        self.assertEqual(pdf.name, '甲 - 标题.pdf')
        self.assertEqual(rules.stem(self.cfg, '标题', ''), '标题')
        self.assertEqual(rules.parts(self.cfg, 'zotero', '任意'), ['测试主题'])
        self.assertEqual(rules.tags(self.cfg, '期刊'), [])

    def test_custom_archive_and_existing_note(self):
        paper = add_paper(self.cfg, self.state, 'alpha', with_summary=True, title='资料', author='林;王')
        before = self.cfg.md_path('alpha', paper)
        self.cfg.data['rules'] = dict(filename='author_title', obsidian='flat', tags='category', zotero='category')
        fake = FakeZotero()
        with patch.object(archive.Zotero, 'from_config', return_value=fake):
            result = archive.archive(self.cfg, self.state, log=lambda _: None)
        self.assertEqual(result['ok'], 1)
        self.assertEqual(fake.created[0]['tags'], [{'tag': '普通期刊'}])
        self.assertEqual(fake.created[0]['collections'], ['COL-普通期刊'])
        location = obsidian.note_path(self.cfg, 'alpha', paper)
        self.assertEqual(location.name, '林_资料.md')
        self.assertEqual(location.parent, self.vault/self.cfg.get('obsidian.root', '文献库'))
        self.assertTrue(location.is_file())
        self.assertNotEqual(obsidian.note_path(self.cfg, 'beta', dict(title='资料',author='林')), location)
        self.cfg.data['rules'] = {}
        self.assertEqual(obsidian.note_path(self.cfg, 'alpha', paper), location)
        self.assertEqual(before, self.cfg.md_path('alpha', paper))

    def test_native_path_relative_cancel_and_containment(self):
        sub = self.vault/'资料 2026'/'目录'
        sub.mkdir(parents=True)
        request = dict(field='setObsRoot',vault=str(self.vault))
        with patch.object(folders, '_native', return_value=str(sub)):
            self.assertEqual(folders.choose(request)['path'], str(sub.relative_to(self.vault)))
            self.assertEqual(folders.choose(dict(field='setRoot'))['path'], str(sub))
            self.assertEqual(folders.choose(dict(field='setVault'))['path'], str(sub))
        with patch.object(folders, '_native', return_value=''):
            self.assertEqual(folders.choose(request), {'cancelled': True})
        with patch.object(folders, '_native', return_value=str(self.base)):
            with self.assertRaises(ValueError):
                folders.choose(request)

    def test_picker_does_not_pass_user_input_as_source(self):
        path = self.base/'带 " 引号的目录'
        path.mkdir()
        with patch('folio.folders.sys.platform','darwin'), patch('folio.folders.subprocess.run') as run:
            run.return_value.stdout = str(path)+'/\n'
            self.assertEqual(folders.choose(dict(field='setRoot', current=str(path)))['path'],str(path))
            cmd = run.call_args.args[0]
            self.assertNotIn(str(path), cmd[2])
            self.assertEqual(cmd[3], str(path))
