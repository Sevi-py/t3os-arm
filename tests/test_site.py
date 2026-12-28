"""The setup prompt is in the README and on the page of the original project. They must stay the same."""
import html
import re
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parent.parent
README = (ROOT / "README.md").read_text()
PAGE = (ROOT / "site/public/index.html").read_text()


class SiteTests(unittest.TestCase):
    def test_prompts_are_the_one_in_the_readme(self):
        prompt = re.search(r"```text\n(.*?)\n```", README, re.S).group(1)
        shown = re.search(r'<pre id="prompt">(.*?)</pre>', PAGE, re.S).group(1)
        self.assertEqual(html.unescape(shown), prompt)
        # Without a repo in the link, T3 Code opens a draft with no project.
        link = html.unescape(re.search(r'<a class="open" href="([^"]+)"', PAGE).group(1))
        self.assertEqual(link.split("?")[0], "https://app.t3.codes/new")
        self.assertEqual(parse_qs(urlsplit(link).query), {"prompt": [prompt]})

    def test_the_guide_gets_the_files_like_the_prompt(self):
        command = re.search(r"^git clone .*$", README, re.M).group()
        self.assertIn(f"\n{command}\n", (ROOT / "docs/setup-by-hand.md").read_text())

    def test_files_on_the_page_exist(self):
        for path in re.findall(r'(?:href="|url\(|t3os\.dev)(/[\w./-]+\.\w+)', PAGE):
            self.assertTrue((ROOT / "site/public" / path[1:]).is_file(), path)


if __name__ == "__main__":
    unittest.main()
