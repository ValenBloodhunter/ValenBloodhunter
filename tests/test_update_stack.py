import sys
import unittest
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import update_stack  # noqa: E402


class TestUpdateStack(unittest.TestCase):
    def test_make_badge_uses_midnight_blue_palette(self) -> None:
        badge = update_stack.make_badge("C#", "csharp")
        self.assertIn("https://img.shields.io/badge/C%23-161B22?", badge)
        self.assertIn("style=for-the-badge", badge)
        self.assertIn("labelColor=161B22", badge)
        self.assertIn("color=161B22", badge)
        self.assertIn("logoColor=38BDF8", badge)
        self.assertIn("logo=csharp", badge)

    def test_aggregate_stack_sums_languages_and_normalizes_topics(self) -> None:
        repos = [
            {
                "languages_url": "https://api.github.com/repos/u/r1/languages",
                "topics": ["ReactJS", "tailwindcss", "unknown-tag"],
            },
            {
                "languages_url": "https://api.github.com/repos/u/r2/languages",
                "topics": ["react", "docker", "k8s"],
            },
        ]
        fake_langs = {
            "https://api.github.com/repos/u/r1/languages": {"Python": 500, "TypeScript": 300},
            "https://api.github.com/repos/u/r2/languages": {"Python": 700, "Go": 200},
        }

        lang_bytes, topic_counts = update_stack.aggregate_stack(
            repos, fetcher=lambda url, token=None: fake_langs[url]
        )

        self.assertEqual(lang_bytes["Python"], 1200)
        self.assertEqual(lang_bytes["TypeScript"], 300)
        self.assertEqual(lang_bytes["Go"], 200)
        self.assertEqual(topic_counts["React"], 2)
        self.assertEqual(topic_counts["Tailwind CSS"], 1)
        self.assertEqual(topic_counts["Docker"], 1)
        self.assertEqual(topic_counts["Kubernetes"], 1)
        self.assertNotIn("unknown-tag", topic_counts)

    def test_render_stack_section_groups_languages_and_tools(self) -> None:
        rendered = update_stack.render_stack_section(
            Counter({"Python": 1000, "Rust": 500, "HTML": 100}),
            Counter({"Docker": 2, "FastAPI": 1}),
            custom_groups={"AI / ML & Quant": ["PyTorch", "QuantLib"]},
            exclude=["HTML"],
        )
        self.assertIn("**Languages (From Repositories)**", rendered)
        self.assertIn("**Tools & Frameworks (From Repositories)**", rendered)
        self.assertIn("**AI / ML & Quant**", rendered)
        self.assertNotIn("HTML5", rendered)
        self.assertIn("logo=pytorch", rendered)
        self.assertIn("![QuantLib](https://img.shields.io/badge/QuantLib-161B22?", rendered)
        self.assertNotIn("QuantLib-161B22?style=for-the-badge&labelColor=161B22&color=161B22&logoColor=38BDF8&logo=", rendered)
        self.assertLess(rendered.index("Python"), rendered.index("Rust"))
        self.assertLess(rendered.index("Docker"), rendered.index("FastAPI"))

    def test_apply_cli_edits_adds_removes_and_excludes(self) -> None:
        config = {"exclude": [], "custom": {"Quant": ["NumPy"]}}
        args = update_stack.parse_args(["--add", "Quant", "Polars", "--exclude", "CSS"])
        self.assertTrue(update_stack.apply_cli_edits(config, args))
        self.assertEqual(config["custom"]["Quant"], ["NumPy", "Polars"])
        self.assertEqual(config["exclude"], ["CSS"])

        args_rm = update_stack.parse_args(["--remove", "numpy", "--unexclude", "css"])
        self.assertTrue(update_stack.apply_cli_edits(config, args_rm))
        self.assertEqual(config["custom"]["Quant"], ["Polars"])
        self.assertEqual(config["exclude"], [])

    def test_update_readme_replaces_only_marker_content(self) -> None:
        with TemporaryDirectory() as tmpdir:
            readme = Path(tmpdir) / "README.md"
            readme.write_text(
                "Header\n<!-- TECH_STACK:START -->\nold\n<!-- TECH_STACK:END -->\nFooter\n",
                encoding="utf-8",
            )
            changed = update_stack.update_readme(readme, "new-badges")
            self.assertTrue(changed)
            self.assertEqual(
                readme.read_text(encoding="utf-8"),
                "Header\n<!-- TECH_STACK:START -->\nnew-badges\n<!-- TECH_STACK:END -->\nFooter\n",
            )
            self.assertFalse(update_stack.update_readme(readme, "new-badges"))


if __name__ == "__main__":
    unittest.main()
