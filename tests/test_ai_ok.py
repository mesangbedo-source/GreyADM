"""Tests for the AI OK iterative loop: anti-repeat, round cap, verdict."""
from __future__ import annotations

import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from greyadm.core import ai  # noqa: E402

PROV = {"name": "t", "protocol": "openai-compatible",
        "base_url": "http://x:1/v1", "api_key": "", "model": "m"}


def _fake_prepare(op, args):
    return {"ok": True, "prepared": {"op": op, "description": op,
                                     "irreversible": False, "warnings": [],
                                     "preview": op}}


def _fake_helper(args, stdin=None):
    return {"ok": True, "results": [{"op": "x", "ok": True}]}


class _Stdscr:
    """Dummy stdscr; message_box/confirm are monkeypatched anyway."""
    def getmaxyx(self):
        return (30, 100)


class _Ctx:
    _colors = True

    def invalidate(self):
        pass


def _run(scripted_replies, max_rounds=5):
    """Run run_ai_ok with scripted LLM replies; returns (solved, report, calls)."""
    calls = {"chat": 0, "exec": 0}
    replies = list(scripted_replies)

    def chat_fn(prov, messages, timeout=120, **kw):
        calls["chat"] += 1
        return replies.pop(0) if replies else "objective achieved, nothing else to do"

    with mock.patch.object(ai, "active_provider", return_value=PROV), \
         mock.patch.object(ai, "AUDIT_PATH",
                           os.path.join(os.path.expanduser("~"),
                                        ".local", "state", "greyadm",
                                        "test-audit-unused.log")), \
         mock.patch("greyadm.core.execute.prepare_local", _fake_prepare), \
         mock.patch("greyadm.core.execute.run_helper", _fake_helper), \
         mock.patch("greyadm.modules.base.message_box"), \
         mock.patch("greyadm.modules.base.confirm", return_value=True), \
         mock.patch("greyadm.modules.base._double_confirm", return_value=True):
        # count executions via run_helper calls
        solved, report = ai.run_ai_ok(
            _Stdscr(), _Ctx(), "objective", lambda: "state",
            ["apt_update", "apt_install"], max_rounds=max_rounds,
            chat_fn=chat_fn)
    return solved, report, calls


class AiOkLoopTest(unittest.TestCase):
    def test_duplicate_attempt_not_repeated(self):
        same = json.dumps({"ops": [{"op": "apt_update", "args": {}}]})
        solved, report, calls = _run([same, same, "blocked: cannot proceed"])
        # round1 executes apt_update; round2 proposes the same -> skipped as
        # duplicate -> verdict round; executed exactly once
        exec_lines = [ln for ln in report if "apt_update ->" in ln]
        self.assertEqual(len(exec_lines), 1)
        self.assertTrue(any("duplicate" in ln for ln in report))

    def test_round_cap_stops_loop(self):
        replies = [json.dumps({"ops": [{"op": "apt_install",
                                        "args": {"packages": f"pkg{i}"}}]})
                   for i in range(6)]
        solved, report, calls = _run(replies, max_rounds=2)
        self.assertFalse(solved)
        self.assertTrue(any("round limit" in ln for ln in report))
        # max 2 execution rounds + verdict attempt
        self.assertLessEqual(len([ln for ln in report if " -> " in ln]), 2)

    def test_plain_text_verdict_solved(self):
        solved, report, calls = _run(["all packages are up to date; "
                                      "objective achieved"])
        self.assertTrue(solved)
        self.assertTrue(any("verdict" in ln for ln in report))

    def test_no_provider_configured(self):
        with mock.patch.object(ai, "active_provider", return_value=None), \
             mock.patch("greyadm.modules.base.message_box"):
            solved, report = ai.run_ai_ok(_Stdscr(), _Ctx(), "obj",
                                          lambda: "state", ["apt_update"])
        self.assertFalse(solved)


if __name__ == "__main__":
    unittest.main()