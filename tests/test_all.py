import json, os, subprocess, sys, tempfile, time, unittest
from datetime import datetime, timezone
from pathlib import Path
S = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(S))
import stats, trim_output, when_to_clear as wc

def usage(read=0, write=0, fresh=0, out=0, five=False):
    return {"input_tokens": fresh, "cache_read_input_tokens": read, "cache_creation_input_tokens": write, "output_tokens": out,
            "cache_creation": {"ephemeral_5m_input_tokens" if five else "ephemeral_1h_input_tokens": write}}

class Clear(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory(); tempfile.tempdir = self.d.name
        os.environ.pop("CLAUDE_CODE_ENTRYPOINT", None)
    def tearDown(self):
        tempfile.tempdir = None; self.d.cleanup()
    def ask(self, prompt, ago=60, context=150_000, five=False, extra=()):
        p = Path(self.d.name) / "t.jsonl"
        ts = datetime.fromtimestamp(int(time.time()) - ago, timezone.utc).isoformat().replace("+00:00", "Z")
        rows = [{"type": "user", "message": {"content": "Fix the login button on the checkout screen, the payment form crashes"}},
                {"type": "assistant", "timestamp": ts, "message": {"content": "Payment form validation repaired", "usage": usage(context - 1000, 1000, five=five)}}, *extra]
        p.write_text("\n".join(map(json.dumps, rows)))
        return wc.decide({"prompt": prompt, "transcript_path": str(p), "session_id": "s1"})
    same = "now make the payment form validation show errors under the login button"
    other = "design a poster about penguins living near volcanoes in Antarctica"
    def test_same_topic_warm(self): self.assertIsNone(self.ask(self.same))
    def test_short_followup(self): self.assertIsNone(self.ask("yes do it"))
    def test_new_task_mid_session_stops_once(self):
        first = self.ask("New task: " + self.other)
        self.assertEqual(first["decision"], "block"); self.assertIn(self.other, first["reason"])
        self.assertIsNone(self.ask("New task: " + self.other))
    def test_probably_new_is_a_note(self): self.assertIn("systemMessage", self.ask(self.other))
    def test_finished_task_then_new(self): self.assertEqual(self.ask("Perfect. Now " + self.other)["decision"], "block")
    def test_commit_then_new(self):
        done = {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {"command": "git commit -m fix"}}]}}
        self.assertEqual(self.ask(self.other, extra=[done])["decision"], "block")
    def test_tool_output_does_not_hide_a_new_task(self):
        noise = {"type": "user", "message": {"content": [{"type": "tool_result", "content": self.other}]}}
        self.assertIsNotNone(self.ask(self.other, extra=[noise]))
    def test_follow_ups_quiet(self):
        for p in ("can you also handle expired cards", "undo that styling change", "still crashes when the card number has spaces"):
            self.assertIsNone(self.ask(p), p)
    def test_small_context_quiet(self): self.assertIsNone(self.ask("New task: " + self.other, context=20_000))
    def test_back_to_old_work_after_a_break_is_quiet(self): self.assertIsNone(self.ask(self.same, ago=7200))
    def test_new_task_after_a_break_stops(self):
        self.assertIn("cache has expired", self.ask(self.other, ago=7200)["reason"])
    def test_five_minute_cache(self):
        self.assertIn("systemMessage", self.ask(self.other, ago=1200)); self.assertEqual(self.ask("Now " + self.other, ago=1200, five=True)["decision"], "block")
    def test_commands_and_scripts_untouched(self):
        self.assertIsNone(self.ask("/clear", ago=7200)); os.environ["CLAUDE_CODE_ENTRYPOINT"] = "sdk-cli"
        self.assertIsNone(self.ask("New task: " + self.other))
    def test_after_compaction_quiet(self):
        self.assertIsNone(self.ask("New task: " + self.other, ago=7200, extra=[{"type": "system", "subtype": "compact_boundary"}]))

class Trim(unittest.TestCase):
    def go(self, cmd, out): return trim_output.handle({"tool_input": {"command": cmd}, "tool_response": {"stdout": out, "stderr": "", "interrupted": False, "isImage": False}})
    log = "start\n" + "ok line\n" * 3000 + "ERROR: boom in cart.ts\n" + "ok line\n" * 3000 + "2 failed, 90 passed\n"
    def test_trims_and_keeps_errors(self):
        new = self.go("cd app && npm test", self.log)["hookSpecificOutput"]["updatedToolOutput"]
        self.assertLess(len(new["stdout"]), 6500)
        for s in ("ERROR: boom in cart.ts", "2 failed, 90 passed", "start"): self.assertIn(s, new["stdout"])
        self.assertEqual(set(new), {"stdout", "stderr", "interrupted", "isImage"})
        path = new["stdout"].split("Full output: ")[1].split("]")[0]
        self.assertEqual(Path(path).read_text(), self.log); os.unlink(path)
    def test_leaves_others(self):
        for c in ("cat src/app.ts", "git diff", "grep -r npm install .", "cat make.log"): self.assertIsNone(self.go(c, self.log), c)
        self.assertIsNone(self.go("npm test", "all good"))

class Stats(unittest.TestCase):
    def test_short_session_changes_nothing(self):
        self.assertEqual(stats.replay([("claude-opus-5-6", usage(i * 1000, 1000)) for i in range(1, 150)], 200_000), (0, 0))
    def test_real_compaction_not_double_counted(self):
        t, _ = stats.replay([("m", usage(150_000, 1000)), ("m", usage(30_000, 1000)), ("m", usage(31_000, 1000))], 200_000)
        self.assertEqual(t, 0)

class Setup(unittest.TestCase):
    def test_round_trip(self):
        for start in ({}, {"autoCompactWindow": 500000, "theme": "dark"}):
            with tempfile.TemporaryDirectory() as d:
                f = Path(d) / "settings.json"; f.write_text(json.dumps(start))
                run = lambda *a: subprocess.run([sys.executable, S / "setup.py", *a], env={**os.environ, "CLAUDE_CONFIG_DIR": d}, capture_output=True, text=True, check=True)
                run("on"); run("on"); self.assertEqual(json.loads(f.read_text())["autoCompactWindow"], 200000)
                run("off"); self.assertEqual(json.loads(f.read_text()), start)
    def test_bad_json_untouched(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "settings.json"; f.write_text("{oops")
            self.assertNotEqual(subprocess.run([sys.executable, S / "setup.py", "on"], env={**os.environ, "CLAUDE_CONFIG_DIR": d}, capture_output=True).returncode, 0)
            self.assertEqual(f.read_text(), "{oops")

if __name__ == "__main__": unittest.main()
