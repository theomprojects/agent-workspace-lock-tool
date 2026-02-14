# agent-workspace-lock

A repository-agnostic workspace lock tool for multi-agent workflows using multiple git worktrees.

The tool serializes risky mutation operations (e.g., `git`, `apply_patch`, `rm`, `cp`, etc.) with explicit, shareable locks so agents can coordinate safely.

## Features

- Generic repo-level lock protocol stored in `.agent-lock/`.
- Path-aware conflict detection (global or scoped by file/dir path).
- Stale lock handling with explicit cleanup/release flow.
- Shell hooks for common mutating commands.
- Single-command execute path: `agent-workspace-lock run -- <command>`.

## Quickstart

```bash
cd <repo-root>
mkdir -p agent-workspace-lock-tool
# create new project files from this repo

# in a target repo
cd <repo>
python3 -m venv .venv && . .venv/bin/activate
python3 -m pip install -e /path/to/agent-workspace-lock-tool
agent-workspace-lock init

# optional: enable shell hooks in current shell
export AGENT_WORKSPACE_LOCK_ENABLED=1
source /path/to/agent-workspace-lock-tool/shell/agent-workspace-lock-hook.sh
```

## Core commands

- `agent-workspace-lock init`
  - create `.agent-lock/config.json` in current repo root (or overwrite if missing).
- `agent-workspace-lock status`
  - show active and stale locks.
- `agent-workspace-lock run -- <command> [args...]`
  - run a command through lock enforcement.
- `agent-workspace-lock acquire --scope <path> [--scope <path> ...] -- <command>`
  - acquire a lock and run a command (explicit scope usage).
- `agent-workspace-lock release --lock-id <id>`
  - release a lock manually.
- `agent-workspace-lock cleanup`
  - remove stale lock files.

## Configuration

Create `.agent-lock/config.json` by running `agent-workspace-lock init`, then tune values.

Example:

```json
{
  "version": 1,
  "stale_seconds": 1800,
  "strict": true,
  "default_scope_mode": "path",
  "allow_stale": false,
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
    "git"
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
    "clean"
  ]
}
```

## Development

- `agent-workspace-lock` is implemented in `src/agent_workspace_lock/cli.py`.
- The shell wrapper/guard lives in `shell/agent-workspace-lock-hook.sh`.
- Run via the package entrypoint `agent-workspace-lock` (provided in `scripts/`).
