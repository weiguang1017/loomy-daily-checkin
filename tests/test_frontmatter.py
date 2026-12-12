"""Static guard for SKILL.md frontmatter.

The WorkBuddy platform parses SKILL.md frontmatter with a strict YAML parser.
Two earlier releases failed platform parsing: one missed required fields, one
had an unquoted value containing ': ' (YAML reads it as a new mapping key).
This test uses only the standard library to catch both classes of error before
a package is built.
"""
from __future__ import annotations

import json
import pathlib
import unittest

ROOT = pathlib.Path(__file__).parents[1]
SKILL_MD = ROOT / "SKILL.md"

REQUIRED_FIELDS = (
    "name",
    "version",
    "display_name",
    "display_name_en",
    "description",
    "description_zh",
    "description_en",
    "agent_created",
    "license",
)


def frontmatter_lines():
    text = SKILL_MD.read_text(encoding="utf-8")
    parts = text.split("---")
    if len(parts) < 3 or parts[0].strip():
        raise AssertionError("SKILL.md must start with '---' and close frontmatter with '---'")
    return [line for line in parts[1].splitlines() if line.strip()]


class FrontmatterTests(unittest.TestCase):
    def test_all_required_fields_present(self):
        keys = [line.partition(":")[0].strip() for line in frontmatter_lines()]
        for field in REQUIRED_FIELDS:
            self.assertIn(field, keys, "missing required frontmatter field: " + field)

    def test_no_unquoted_value_contains_colon_space(self):
        for line in frontmatter_lines():
            key, sep, value = line.partition(":")
            self.assertTrue(sep, "frontmatter line has no colon: " + line[:60])
            value = value.strip()
            if not value or value[0] in "\"'":
                continue
            self.assertNotIn(
                ": ",
                value,
                "unquoted value of %s contains ': ' - YAML will reject it" % key.strip(),
            )

    def test_quotes_are_balanced(self):
        for line in frontmatter_lines():
            value = line.partition(":")[2]
            self.assertEqual(value.count('"') % 2, 0, "unbalanced double quote: " + line[:60])
            self.assertEqual(value.count("'") % 2, 0, "unbalanced single quote: " + line[:60])

    def test_version_matches_manifest(self):
        fields = {}
        for line in frontmatter_lines():
            key, _, value = line.partition(":")
            fields[key.strip()] = value.strip().strip('"')
        manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(fields["version"], manifest["version"])


if __name__ == "__main__":
    unittest.main()
