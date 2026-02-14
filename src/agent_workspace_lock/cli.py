"""CLI and engine for generic multi-agent workspace locking."""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import platform
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Iterable, List, Optional, Sequence

DEFAULT_CONFIG = {
    "version": 1,
    "stale_seconds": 1800,
    "strict": True,
    "allow_stale": False,
    "default_scope_mode": "path",
    "mutating_commands": [
        "apply_patch",
        "cp",
        "mv",
        "rm",
        "mkdir",
        "rmdir",
        "ln",
        "touch",
        "chmod",
        "chown",
        "chgrp",
        "install",
        "truncate",
        "sed",
        "perl",
        "tee",
        "git",
    ],
    "git_path_commands": [
        "add",
        "rm",
        "mv",
        "commit",
        "reset",
        "restore",
        "switch",
        "checkout",
        "merge",
        "rebase",
        "revert",
        "cherry-pick",
        "tag",
        "stash",
        "fetch",
        "pull",
        "push",
        "remote",
        "branch",
        "config",
        "submodule",
        "bisect",
        "am",
        "apply",
        "clean",
    ],
}


@dataclass
class LockRecord:
    id: str
    owner: str
    worktree: str
    pid: int
    command: str
    created_at: float
    expires_at: float
    scopes: List[str]
    hostname: str

    @property
    def stale(self) -> bool:
        return time.time() > self.expires_at


def repo_root(start: Optional[Path] = None) -> Path:
    path = Path(start or Path.cwd()).resolve()
    for parent in (path, *path.parents):
        if (parent / ".git").exists():
            return parent
    return Path(start or Path.cwd()).resolve()


def lock_root(worktree: Path) -> Path:
    return worktree / ".agent-lock"


def config_path(worktree: Path) -> Path:
    return lock_root(worktree) / "config.json"


def locks_dir(worktree: Path) -> Path:
    return lock_root(worktree) / "locks"


def default_config_path() -> str:
    return str(Path(__file__).resolve().parent / ".." / ".." / "templates" / "agent-lock-config.json")


def load_config(path: Path) -> dict:
    if not path.exists():
        return DEFAULT_CONFIG.copy()
    with path.open("r", encoding="utf-8") as f:
        raw = json.load(f)
    cfg = DEFAULT_CONFIG.copy()
    cfg.update(raw)
    return cfg


def normalize_scope(scope: str, root: Path, cwd: Path) -> str:
    candidate = scope.strip()
    if not candidate:
        return "."
    if candidate in {".", "./", ".\\", "/"}:
        return "."
    if candidate == ".agent-lock":
        return ".agent-lock"
    p = Path(candidate)
    if not p.is_absolute():
        p = (cwd / p).resolve()
    try:
        rel = p.relative_to(root)
    except ValueError:
        return candidate.replace("\\", "/")
    normalized = Path(rel).as_posix()
    return normalized if normalized else "."


def path_overlap(a: str, b: str) -> bool:
    a = a.replace("\\", "/").rstrip("/")
    b = b.replace("\\", "/").rstrip("/")
    if a in {"", "."} or b in {"", "."}:
        return True
    if a == b:
        return True
    if a.startswith(b + "/"):
        return True
    if b.startswith(a + "/"):
        return True
    return False


def read_lock_file(path: Path) -> Optional[LockRecord]:
    try:
        with path.open("r", encoding="utf-8") as f:
            raw = json.load(f)
        return LockRecord(**raw)
    except (OSError, ValueError, TypeError):
        return None


def active_locks(worktree: Path) -> List[LockRecord]:
    root = locks_dir(worktree)
    if not root.exists():
        return []
    out: List[LockRecord] = []
    for f in root.glob("*.json"):
        record = read_lock_file(f)
        if record is not None and not record.stale:
            out.append(record)
    return out


def all_locks(worktree: Path) -> List[LockRecord]:
    root = locks_dir(worktree)
    if not root.exists():
        return []
    out: List[LockRecord] = []
    for f in root.glob("*.json"):
        record = read_lock_file(f)
        if record is not None:
            out.append(record)
    return out


def cleanup_stale(worktree: Path) -> int:
    removed = 0
    for f in locks_dir(worktree).glob("*.json"):
        rec = read_lock_file(f)
        if rec and rec.stale:
            try:
                f.unlink()
                removed += 1
            except OSError:
                pass
    return removed


def make_owner() -> str:
    return f"{os.environ.get('USER', os.environ.get('USERNAME', 'agent'))}@{platform.node()}:{os.getpid()}"


def parse_non_flag_args(values: Sequence[str]) -> List[str]:
    return [v for v in values if not str(v).startswith("-") and v not in {"--"}]


def parse_git_command(args: Sequence[str]) -> Optional[str]:
    if not args:
        return None
    idx = 0
    while idx < len(args) and args[idx].startswith("-"):
        token = args[idx]
        if token == "--":
            idx += 1
            break
        if token in {"-c", "--config-env", "--work-tree", "--git-dir", "--namespace", "--super-prefix", "--exec-path"} and idx + 1 < len(args):
            idx += 2
            continue
        idx += 1
    return args[idx] if idx < len(args) else None


def parse_git_scopes(args: Sequence[str], root: Path, cwd: Path) -> List[str]:
    sub = parse_git_command(args)
    if not sub:
        return ["."]

    opts = list(args)
    while opts and opts[0].startswith("-"):
        tok = opts[0]
        if tok == "--":
            opts = opts[1:]
            break
        if tok in {"-c", "--config-env", "--work-tree", "--git-dir", "--namespace", "--super-prefix", "--exec-path"}:
            opts = opts[2:] if len(opts) > 1 else []
            continue
        if "=" in tok and tok.split("=", 1)[0] in {"--config-env", "--work-tree", "--git-dir", "--namespace", "--super-prefix", "--exec-path"}:
            opts = opts[1:]
            continue
        opts = opts[1:]

    opts = opts[1:] if opts else []
    if sub in {"add", "rm", "mv", "restore", "commit", "switch", "checkout", "merge", "rebase", "revert", "cherry-pick", "tag", "stash", "remote", "submodule", "bisect", "am", "apply"}:
        paths = [normalize_scope(p, root, cwd) for p in parse_non_flag_args(opts)]
        return paths or ["."]
    if sub in {"clean"}:
        return ["."]
    return ["."]


def infer_scopes(command: str, argv: Sequence[str], root: Path, cwd: Path) -> List[str]:
    if command == "git":
        return parse_git_scopes(argv, root, cwd)
    if command in {"apply_patch", "cp", "mv", "rm", "mkdir", "rmdir", "ln", "touch", "chmod", "chown", "chgrp", "install", "truncate", "sed", "perl", "tee"}:
        paths = [normalize_scope(p, root, cwd) for p in parse_non_flag_args(argv)]
        return paths or ["."]
    return ["."]


def has_conflict(scopes: Iterable[str], locks: Iterable[LockRecord], owner: str, worktree: str) -> Optional[LockRecord]:
    scope_list = list(scopes)
    for lock in locks:
        if lock.owner == owner and lock.worktree == worktree:
            continue
        for requested in scope_list:
            for existing in lock.scopes:
                if path_overlap(requested, existing):
                    return lock
    return None


def acquire_lock(worktree: Path, owner: str, command: str, scopes: List[str], ttl: int) -> LockRecord:
    directory = locks_dir(worktree)
    directory.mkdir(parents=True, exist_ok=True)
    now = time.time()
    lock_id = uuid.uuid4().hex
    record = LockRecord(
        id=lock_id,
        owner=owner,
        worktree=str(worktree),
        pid=os.getpid(),
        command=command,
        created_at=now,
        expires_at=now + ttl,
        scopes=scopes,
        hostname=platform.node(),
    )
    path = directory / f"{lock_id}.json"
    tmp = directory / f".{lock_id}.tmp"
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(asdict(record), f, indent=2)
        f.write("\n")
    os.replace(tmp, path)
    return record


def release_lock(lock_id: str, worktree: Path) -> None:
    path = locks_dir(worktree) / f"{lock_id}.json"
    with contextlib.suppress(OSError):
        path.unlink()


def status_command(worktree: Path, allow_stale: bool) -> int:
    print(f"Lock store: {lock_root(worktree)}")
    now = time.time()
    stale = 0
    active = 0
    for lock in all_locks(worktree):
        kind = "active"
        if lock.stale:
            stale += 1
            if not allow_stale:
                kind = "stale"
            else:
                continue
        else:
            active += 1

        print(
            f"[{kind}] {lock.id} owner={lock.owner} worktree={lock.worktree} "
            f"pid={lock.pid} age={int(now - lock.created_at)}s expires_in={int(max(0, lock.expires_at-now))}s scopes={','.join(lock.scopes)} command={lock.command}"
        )
    print(f"active={active} stale={stale}")
    return 0


def init_command(worktree: Path, overwrite: bool) -> int:
    root = lock_root(worktree)
    root.mkdir(parents=True, exist_ok=True)
    cfg_path = config_path(worktree)
    if cfg_path.exists() and not overwrite:
        raise SystemExit(f"{cfg_path} already exists. Re-run with --overwrite to replace.")
    with cfg_path.open("w", encoding="utf-8") as f:
        json.dump(DEFAULT_CONFIG, f, indent=2)
        f.write("\n")
    (root / "locks").mkdir(parents=True, exist_ok=True)
    print(f"Initialized lock config: {cfg_path}")
    return 0


def run_command(argv: Sequence[str], worktree: Path, owner: Optional[str], allow_stale: bool, no_lock: bool) -> int:
    if not argv:
        raise SystemExit("agent-workspace-lock run requires a command")

    cfg = load_config(config_path(worktree))
    if owner is None:
        owner = make_owner()

    command = argv[0]
    args = list(argv[1:])
    scopes = infer_scopes(command, args, worktree, Path.cwd())

    if command not in cfg.get("mutating_commands", []):
        return subprocess.call(argv)

    if cfg.get("default_scope_mode") != "path":
        scopes = ["."]

    locks = active_locks(worktree)
    if not allow_stale:
        locks = [lock for lock in locks if not lock.stale]
    conflict = has_conflict(scopes, locks, owner, str(worktree))
    if conflict:
        raise SystemExit(
            f"lock conflict: {command} blocked for scopes={scopes}. "
            f"Active lock={conflict.id} owner={conflict.owner} "
            f"scopes={conflict.scopes} command={conflict.command}"
        )

    if no_lock:
        return subprocess.call(argv)

    lock = acquire_lock(worktree, owner, f"{command} {' '.join(args)}", scopes, int(cfg.get("stale_seconds", 1800)))
    try:
        return subprocess.call(argv)
    finally:
        release_lock(lock.id, worktree)


def acquire_command(worktree: Path, owner: Optional[str], ttl: int, scopes: List[str], argv: Sequence[str]) -> int:
    cfg = load_config(config_path(worktree))
    if owner is None:
        owner = make_owner()
    if cfg.get("default_scope_mode") != "path":
        scopes = ["."]

    locks = active_locks(worktree)
    lock = acquire_lock(worktree, owner, " ".join(argv), scopes, ttl)
    try:
        return subprocess.call(list(argv))
    finally:
        release_lock(lock.id, worktree)


def release_command(worktree: Path, lock_id: str) -> int:
    release_lock(lock_id, worktree)
    print(f"released {lock_id}")
    return 0


def cleanup_command(worktree: Path) -> int:
    removed = cleanup_stale(worktree)
    print(f"removed {removed} stale locks")
    return 0


def guard_command(worktree: Path, owner: Optional[str], allow_stale: bool, command: Sequence[str]) -> int:
    if not command:
        raise SystemExit("agent-workspace-lock guard requires a command")
    return run_command(list(command), worktree, owner, allow_stale, no_lock=False)


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="agent-workspace-lock")
    p.add_argument("--worktree-root", default=os.environ.get("AGENT_WORKTREE_ROOT"), help="Repo root with .agent-lock")
    p.add_argument("--owner", default=os.environ.get("AGENT_LOCK_OWNER"), help="Lock owner id")
    p.add_argument("--allow-stale", action="store_true", help="Allow stale locks")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init")
    p_init.add_argument("--overwrite", action="store_true")

    sub.add_parser("status")

    p_run = sub.add_parser("run")
    p_run.add_argument("command", nargs=argparse.REMAINDER)
    p_run.add_argument("--no-lock", action="store_true")

    p_acq = sub.add_parser("acquire")
    p_acq.add_argument("--scope", action="append", default=[])
    p_acq.add_argument("--ttl", type=int, default=1800)
    p_acq.add_argument("command", nargs=argparse.REMAINDER)

    p_rel = sub.add_parser("release")
    p_rel.add_argument("lock_id")

    sub.add_parser("cleanup")

    p_guard = sub.add_parser("guard")
    p_guard.add_argument("command", nargs=argparse.REMAINDER)

    return p.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    worktree = Path(args.worktree_root).resolve() if args.worktree_root else repo_root()
    cfg = load_config(config_path(worktree))

    if args.cmd == "init":
        return init_command(worktree, bool(args.overwrite))

    if not config_path(worktree).exists():
        raise SystemExit("No .agent-lock/config.json found. Run 'agent-workspace-lock init' first.")

    owner = args.owner
    allow_stale = bool(getattr(args, "allow_stale", False)) or bool(cfg.get("allow_stale", False))

    if args.cmd == "status":
        return status_command(worktree, allow_stale)
    if args.cmd == "run":
        return run_command(args.command, worktree, owner, allow_stale, no_lock=bool(getattr(args, "no_lock", False)))
    if args.cmd == "acquire":
        return acquire_command(worktree, owner, int(args.ttl), args.scope or ["."], args.command)
    if args.cmd == "release":
        return release_command(worktree, args.lock_id)
    if args.cmd == "cleanup":
        return cleanup_command(worktree)
    if args.cmd == "guard":
        return guard_command(worktree, owner, allow_stale, args.command)

    raise SystemExit(f"unknown command: {args.cmd}")


if __name__ == "__main__":
    raise SystemExit(main())
