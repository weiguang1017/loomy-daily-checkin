#!/usr/bin/env python3
"""Portable launcher so any Agent host can call the skill without knowing
where Python lives or what the working directory is.

Usage:
    python3 run.py            # same as: loomy_checkin.py status
    python3 run.py checkin --json

Kept deliberately dependency-free and side-effect-free apart from importing
the sibling module.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_SCRIPTS = os.path.join(HERE, "..", "scripts")
sys.path.insert(0, os.path.abspath(SKILL_SCRIPTS))

from loomy_checkin import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
