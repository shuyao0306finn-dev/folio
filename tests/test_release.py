import unittest, tomllib
from unittest.mock import Mock,patch
from pathlib import PureWindowsPath
from folio import paths
from folio.zotero import Zotero

class ReleaseTests(unittest.TestCase):
    def test_match_only_within_target_collection(self):
        z=Zotero('dummy','0')
        response=Mock()
        response.json.return_value=[{'key':'long','data':{'extra':'Folio slug: a2'}},{'key':'correct','data':{'extra':'Folio slug: a'}}]
        with patch.object(z,'_request',return_value=response) as req:
            self.assertEqual(z.find_by_slug('a','COL'),'correct')
            self.assertTrue(req.call_args.args[1].startswith('collections/COL/items/top?'))
            z.find_by_tag('a','COL')
            self.assertTrue(req.call_args.args[1].startswith('collections/COL/items/top?'))

    def test_local_path_escaping(self):
        root=PureWindowsPath(r'C:\Users\demo\Documents')
        with patch.object(paths,'default_library_root',return_value=root),patch.object(paths,'detect_vault',return_value=root):
            rendered=paths._render_example('library_root = "LIBRARY_ROOT_PLACEHOLDER"\n[obsidian]\nvault = "VAULT_PLACEHOLDER"')
            self.assertEqual(tomllib.loads(rendered)['library_root'],str(root))
