"""Static guard for SKILL.md frontmatter.

The host parses SKILL.md frontmatter with a strict YAML parser. An earlier
release failed that parsing because an unquoted value contained ': ' (YAML
reads it as a new mapping key). This test uses only the standard library to
catch that class of error before a package is built.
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

DESCRIPTION_FIELDS = ("description", "description_zh", "description_en")


def frontmatter_lines():
    text = SKILL_MD.read_text(encoding="utf-8")
    parts = text.split("---")
    if len(parts) < 3 or parts[0].strip():
        raise AssertionError("SKILL.md must start with '---' and close frontmatter with '---'")
    return [line for line in parts[1].splitlines() if line.strip()]


def frontmatter_fields():
    fields = {}
    for line in frontmatter_lines():
        key, _, value = line.partition(":")
        fields[key.strip()] = value.strip()
    return fields


class FrontmatterTests(unittest.TestCase):
    def test_all_required_fields_present(self):
        keys = list(frontmatter_fields())
        for field in REQUIRED_FIELDS:
            self.assertIn(field, keys, "missing required frontmatter field: " + field)

    def test_descriptions_are_double_quoted(self):
        fields = frontmatter_fields()
        for field in DESCRIPTION_FIELDS:
            value = fields[field]
            self.assertTrue(
                value.startswith('"') and value.endswith('"'),
                "frontmatter field %s must be wrapped in double quotes" % field,
            )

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

    def test_allowed_tools_cover_every_subcommand(self):
        allowed = frontmatter_fields()["allowed-tools"]
        commands = ("status", "mark", "doctor", "summary", "claim", "notify")
        for command in commands:
            self.assertIn(
                "Bash(python3 bin/run.py %s:*)" % command,
                allowed,
                "missing allowed tool for " + command,
            )
        self.assertEqual(allowed.count("Bash("), len(commands),
                         "allowed-tools must list exactly the %d subcommands" % len(commands))

    def test_name_and_version_match_manifest(self):
        fields = frontmatter_fields()
        manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(fields["name"].strip('"'), manifest["name"])
        self.assertEqual(fields["version"].strip('"'), manifest["version"])
        self.assertRegex(manifest["version"], r"^\d+\.\d+\.\d+$")

    def test_module_version_matches_manifest(self):
        manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
        for name in ("loomy_checkin_log.py", "loomy_checkin_claim.py"):
            module = (ROOT / "scripts" / name).read_text(encoding="utf-8")
            self.assertIn(
                'SKILL_VERSION = "%s"' % manifest["version"],
                module,
                "%s 的 SKILL_VERSION 与 manifest.json 不一致" % name,
            )


if __name__ == "__main__":
    unittest.main()
