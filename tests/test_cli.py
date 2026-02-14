import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path


def run_cli(worktree: Path, *args: str) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable, "-m", "agent_workspace_lock.cli", "--worktree-root", str(worktree), *args]
    return subprocess.run(cmd, check=False, text=True, capture_output=True)


class TestCliSmoke(unittest.TestCase):
    def test_init_and_status(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            worktree = Path(tmpdir)
            r = run_cli(worktree, "init")
            self.assertEqual(r.returncode, 0, r.stderr)

            config = worktree / ".agent-lock" / "config.json"
            self.assertTrue(config.exists())

            r = run_cli(worktree, "status")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("Lock store:", r.stdout)

    def test_run_non_mutating_command(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            worktree = Path(tmpdir)
            run_cli(worktree, "init")

            r = run_cli(worktree, "run", "--", sys.executable, "-c", "print('ok')")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("ok", r.stdout)

    def test_scope_conflict_checks(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            worktree = Path(tmpdir)
            run_cli(worktree, "init")

            lock_root = worktree / ".agent-lock"
            lock_dir = lock_root / "locks"
            lock_dir.mkdir(parents=True, exist_ok=True)

            now = time.time()
            payload = {
                "id": "manual-test-lock",
                "owner": "tester@host:1234",
                "worktree": str(worktree),
                "pid": 1234,
                "command": "manual",
                "created_at": now - 10,
                "expires_at": now + 600,
                "scopes": ["."],
                "hostname": "host",
            }
            lock_file = lock_dir / "manual-test-lock.json"
            lock_file.write_text(json.dumps(payload))

            source_file = worktree / "source.txt"
            target_file = worktree / "target.txt"
            source_file.write_text("payload")

            r = run_cli(worktree, "run", "--", "cp", str(source_file), str(target_file))
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("lock conflict", r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
