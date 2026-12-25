import unittest
from folio.summarize import _single_page_scope

class SinglePageTest(unittest.TestCase):
    title = "某学者获国际学术奖项"
    header = "<!-- 第 1 页 -->\n\n"
    mixed = header + "另一篇的结尾。" * 100 + "\n" + title + "\n" + "获奖消息。" * 20

    def test_mixed(self):
        self.assertEqual(_single_page_scope(self.mixed, self.title), self.header + self.title + "\n" + "获奖消息。" * 20)

    def test_insufficient(self):
        with self.assertRaises(ValueError):
            _single_page_scope(self.mixed.split("获奖消息。")[0], self.title)

    def test_preserve(self):
        for text in (self.mixed + "\n<!-- 第 2 页 -->", self.mixed + "\n" + self.title, "正文" + self.title, self.mixed.replace(self.title, "无关题名")):
            self.assertEqual(_single_page_scope(text, self.title), text)
