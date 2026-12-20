import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from handoff_watchdog import __version__
from handoff_watchdog.cli import main

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def run(*argv, stdin=None):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        if stdin is not None:
            with mock.patch("sys.stdin", io.StringIO(stdin)):
                code = main(list(argv))
        else:
            code = main(list(argv))
    return code, out.getvalue(), err.getvalue()


class CommandLine(unittest.TestCase):
    def test_clean_trace_exits_0(self):
        code, out, _ = run(str(EXAMPLES / "clean.jsonl"))
        self.assertEqual(code, 0)
        self.assertIn("no loops or deadlocks found", out)

    def test_ping_pong_exits_1_with_a_loop_and_a_repeat(self):
        code, out, _ = run(str(EXAMPLES / "ping_pong.jsonl"))
        self.assertEqual(code, 1)
        self.assertIn("LOOP", out)
        self.assertIn("REPEAT", out)
        self.assertIn("[t-200]", out)

    def test_deadlock_trace_exits_1(self):
        code, out, _ = run(str(EXAMPLES / "deadlock.jsonl"))
        self.assertEqual(code, 1)
        self.assertIn("DEADLOCK", out)
        self.assertEqual(out.count("DEADLOCK"), 1)

    def test_json_output(self):
        code, out, _ = run(str(EXAMPLES / "deadlock.jsonl"), "--json")
        data = json.loads(out)
        self.assertEqual(code, 1)
        self.assertEqual(data["events"], 5)
        self.assertEqual(data["findings"][0]["kind"], "deadlock")
        self.assertEqual(data["findings"][0]["event"], 4)

    def test_reads_stdin(self):
        code, out, _ = run("-", stdin='{"from": "a", "to": "b"}\n')
        self.assertEqual(code, 0)
        self.assertIn("events: 1", out)

    def test_options_change_the_result(self):
        trace = str(EXAMPLES / "ping_pong.jsonl")
        code, _, _ = run(trace, "--repeats", "5", "--same-message", "9")
        self.assertEqual(code, 0)

    def test_missing_file_exits_2(self):
        code, _, err = run(str(EXAMPLES / "nope.jsonl"))
        self.assertEqual(code, 2)
        self.assertIn("cannot read", err)

    def test_bad_json_exits_2_and_names_the_line(self):
        code, _, err = run("-", stdin='{"from": "a", "to": "b"}\n{bad\n')
        self.assertEqual(code, 2)
        self.assertIn("line 2", err)

    def test_empty_input_exits_2(self):
        code, _, err = run("-", stdin="")
        self.assertEqual(code, 2)
        self.assertIn("no events", err)

    def test_bad_setting_exits_2(self):
        code, _, err = run(str(EXAMPLES / "clean.jsonl"), "--repeats", "1")
        self.assertEqual(code, 2)
        self.assertIn("min_repeats", err)

    def test_not_text_exits_2(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "bin.jsonl")
            with open(path, "wb") as handle:
                handle.write(b"\xff\xfe\x00bad")
            code, _, _ = run(path)
        self.assertEqual(code, 2)

    def test_version(self):
        out = io.StringIO()
        with redirect_stdout(out), self.assertRaises(SystemExit) as ctx:
            main(["--version"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertIn(__version__, out.getvalue())


if __name__ == "__main__":
    unittest.main()
