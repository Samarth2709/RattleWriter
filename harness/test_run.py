"""Offline tests. Never call Codex or write to the benchmark run directory."""
import contextlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from harness import run


class EngineTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for name in ["pilot.py", "build_original.py"]:
            shutil.copy(run.ROOT / name, self.root)
        (self.root / "dataset").mkdir()
        shutil.copy(run.ROOT / "dataset/manifest.jsonl", self.root / "dataset")
        case = Path("dataset/development/001_stable_sort")
        shutil.copytree(run.ROOT / case, self.root / case)
        (self.root / case / "hidden.json").write_text("PRIVATE_TEST_SENTINEL")
        self.output = self.root / "runs/001/001_stable_sort"

    def invoke(self, response, code=0):
        real_run = subprocess.run
        calls = []

        def fake(cmd, **kwargs):
            if cmd[:2] == ["codex", "--version"]:
                return subprocess.CompletedProcess(cmd, 0, "test-cli")
            if cmd[:2] != ["codex", "exec"]:
                return real_run(cmd, **kwargs)
            calls.append(cmd)
            prompt = kwargs["stdin"].read()
            self.assertNotIn("PRIVATE_TEST_SENTINEL", prompt)
            self.assertIn("sorter_merge_sort", prompt)
            self.assertIn("public.json", prompt)
            self.assertFalse((kwargs["cwd"] / "evaluation").exists())
            for event in [
                {"type": "item.completed", "item": {"type": "agent_message", "text": response}},
                {"type": "turn.completed", "usage": {"input_tokens": 5}},
            ]:
                print(json.dumps(event), file=kwargs["stdout"])
            return subprocess.CompletedProcess(cmd, code)

        with patch.object(run, "ROOT", self.root), patch.object(run, "references", return_value={}), \
                patch.object(sys, "argv", ["run.py", "--engine", "001", "--case", "001"]), \
                patch.object(subprocess, "run", fake), contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            result = run.main()
        self.assertEqual(len(calls), 1)
        return result

    def test_submission_and_freeze(self):
        response = json.dumps({"files": [{"path": "src/main.rt", "content": "fn main() {}"}],
                               "assumptions": "Open proof"})
        self.assertEqual(self.invoke(response), 0)
        self.assertEqual((self.output / "translation/src/main.rt").read_text(), "fn main() {}")
        meta = json.loads((self.output / "metadata.json").read_text())
        self.assertEqual(meta["usage"]["input_tokens"], 5)
        self.assertEqual(meta["proofs"], "not_run")
        with self.assertRaises(SystemExit):
            self.invoke("replacement")
        for line in (self.output / "SHA256SUMS").read_text().splitlines():
            checksum, name = line.split("  ", 1)
            self.assertEqual(run.digest((self.output / name).read_bytes()), checksum)

    def test_failed_cli(self):
        self.assertEqual(self.invoke("partial", 1), 1)
        self.assertEqual((self.output / "response.txt").read_text(), "partial")
        self.assertEqual(json.loads((self.output / "metadata.json").read_text())["status"], "failed")

    def test_invalid_output(self):
        self.assertEqual(self.invoke("invalid json"), 1)
        self.assertFalse((self.output / "translation").exists())

    def test_bad_paths(self):
        for name in ["../outside.rt", "/tmp/x.rt", "src/../x.rt", "src/Main.rt", "BUILD.bazel"]:
            files = [{"path": path, "content": "x"} for path in ("src/main.rt", name)]
            with self.subTest(name=name), self.assertRaises(ValueError):
                run.unpack(json.dumps({"files": files, "assumptions": "x"}), self.root)
        self.assertFalse((self.root / "translation").exists())


if __name__ == "__main__":
    unittest.main()
