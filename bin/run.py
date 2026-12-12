#!/usr/bin/env python3
"""Portable launcher: call the ledger from any working directory.

Usage:
    python3 run.py                 # same as: loomy_checkin_log.py status
    python3 run.py mark --json
    python3 run.py status
    python3 run.py doctor

Kept dependency-free and side-effect-free apart from importing the sibling module.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_SCRIPTS = os.path.join(HERE, "..", "scripts")
sys.path.insert(0, os.path.abspath(SKILL_SCRIPTS))

from loomy_checkin_log import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
