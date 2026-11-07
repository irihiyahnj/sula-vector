#!/usr/bin/env python3
"""Close a turn: keep its dialogue verbatim, redacted, on this machine only.

Recording a judgment needs the agent to decide what is worth keeping, and a
missed decision is silent. Closing a turn needs no decision: the agent passes
the user's message and its reply as they are, every turn, and the receipt this
prints is the user's evidence that it happened. Any format is accepted; the
reader of a transcript is a model, so nothing here parses a host's log.

    python3 tools/sula_vector/turn.py . --since <session_start> <<'SULA_TURN'
    ## User
    <the user's message, verbatim>

    ## Reply
    <the reply, verbatim>
    SULA_TURN

Transcripts are local: the project's .gitignore excludes them, and the turn is
refused if git would still pick one up.

`--since` also signs the transcript with the session, which ends the turn: the
next mark of the same session starts after it. A turn that recorded no judgment
signed by its session says so in the mark, with the reason given to
`--no-judgment` or a warning.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path
from uuid import UUID, uuid4

sys.path.insert(0, str(Path(__file__).resolve().parent))
from append import append_fragment
from coordination import project_lock
from render import (TRANSCRIPT_KIND, lane_of, load_fragments, render_changes_summary_block,
                    session_of, turn_fragments)

IGNORE_LINE = "fragments/*--transcript-*"
REDACTED = "[REDACTED]"

# Format-agnostic: each pattern matches a secret by its own shape, wherever it
# appears. Names, client data and prose are not secrets in this sense and stay;
# that is why transcripts never leave the machine.
SECRET_PATTERNS = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{30,}"),
    re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}"),
    re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{35}"),
    re.compile(r"\bnpm_[A-Za-z0-9]{36}\b"),
    re.compile(r"\bhf_[A-Za-z0-9]{30,}"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
]
# Only the value is replaced, so the text still says which credential it was.
VALUE_PATTERNS = [
    re.compile(r"(?i)(\b[a-z][a-z0-9+.-]*://[^/\s:@]+:)([^@\s/]+)(@)"),
    re.compile(r"(?i)(\bauthorization\s*[:=]\s*[\"']?(?:bearer|basic|token)\s+)([^\s\"']+)()"),
    re.compile(r"(?i)(\bbearer\s+)([A-Za-z0-9._~+/-]{16,}=*)()"),
    re.compile(
        r"(?i)(\b[a-z0-9_.-]*(?:password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key|"
        r"private[_-]?key|auth[_-]?key)[a-z0-9_.-]*[\"']?\s*[:=]\s*[\"']?)"
        r"(?![<$*\[{])(?!\d+\b)([^\s\"'`,;)]{6,})()"
    ),
    # Exact credential field names also protect short and all-numeric values;
    # do not mistake max_tokens=1024 for a credential.
    re.compile(r"(?i)(\b(?:[a-z0-9]+_)*(?:password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key|private[_-]?key)[\"']?\s*[:=]\s*[\"']?)(?![<$*\[{])([^\s\"'`,;)]+)()"),
    re.compile(r"((?:密码|口令|密钥|令牌|凭据)\s*(?:是|为|[:=：])\s*[\"']?)(?![<$*\[{])([^\s\"'`，。,；;]+)()"),
]


def redact(text: str) -> tuple[str, int]:
    count = 0
    for pattern in SECRET_PATTERNS:
        text, n = pattern.subn(REDACTED, text)
        count += n

    def keep_name(m: re.Match) -> str:
        nonlocal count
        if m.group(2).startswith(REDACTED):
            return m.group(0)
        count += 1
        return f"{m.group(1)}{REDACTED}{m.group(3)}"

    for pattern in VALUE_PATTERNS:
        text = pattern.sub(keep_name, text)
    return text, count


def git_root(root: Path) -> Path | None:
    for folder in (root, *root.parents):
        if (folder / ".git").exists():
            return folder
    return None


def ensure_local_only(root: Path, target: Path | None = None) -> str:
    """Make sure git will never pick up a transcript; return how that holds.

    The ignore line is written even without git, so a later `git init` cannot
    sweep the transcripts into the first commit.
    """
    probe_only = target is None
    target = target or root / "fragments" / "2000-01-01T00-00-00Z--transcript-probe.md"
    ignore = root / ".gitignore"
    text = ignore.read_text(encoding="utf-8") if ignore.is_file() else ""
    if IGNORE_LINE not in text.splitlines():
        prefix = "" if not text or text.endswith("\n") else "\n"
        with ignore.open("a", encoding="utf-8") as handle:
            handle.write(f"{prefix}# Sula transcripts stay on this machine\n{IGNORE_LINE}\n")
    if shutil.which("git") is None:
        raise RuntimeError("cannot confirm transcript isolation: git is unavailable")
    folder = target.parent.resolve()

    def git(*args: str):
        try:
            return subprocess.run(["git", "-C", str(folder), *args],
                                  capture_output=True, timeout=30, text=True)
        except (OSError, subprocess.SubprocessError) as exc:
            raise RuntimeError(f"cannot confirm transcript isolation: git failed: {exc}") from exc

    repo = git("rev-parse", "--show-toplevel")
    if repo.returncode:
        if repo.returncode == 128 and git_root(folder) is None and "not a git repository" in repo.stderr.lower():
            return "no git repository; future git isolation unverified"
        raise RuntimeError("cannot confirm transcript isolation: git repository check failed")
    tracked = git("ls-files", "-z", "--", ".")
    if tracked.returncode:
        raise RuntimeError("cannot confirm transcript isolation: git ls-files failed")
    for name in filter(None, tracked.stdout.split("\0")):
        path = folder / name
        if "--transcript-" in path.name:
            raise RuntimeError("cannot confirm transcript isolation: a transcript is already tracked")
        if path.is_file():
            try:
                head = path.read_text(encoding="utf-8").partition("\n---\n")[0]
            except (OSError, UnicodeError) as exc:
                raise RuntimeError(f"cannot inspect a tracked fragment: {exc}") from exc
            if re.search(r"(?m)^kind:\s*['\"]?transcript['\"]?\s*$", head):
                raise RuntimeError("cannot confirm transcript isolation: a transcript is already tracked")
    # Ask about the exact path that will be opened, ignoring tracked state;
    # reverse rules and repository-wide/global rules are respected.
    result = git("check-ignore", "--no-index", "-q", "--", target.name)
    if result.returncode == 1:
        raise RuntimeError(f"git would track the transcript despite `{IGNORE_LINE}` in {ignore}")
    if result.returncode != 0:
        raise RuntimeError("cannot confirm transcript isolation: git check-ignore failed")
    return "git-ignored (preflight path only)" if probe_only else "git-ignored"


def summary_line(text: str) -> str:
    for line in text.splitlines():
        line = line.strip().lstrip("#").strip()
        if line and line.lower() not in {"user", "reply", "assistant"}:
            return line[:80]
    return "turn"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Close a turn: keep its dialogue, redacted and local.")
    p.add_argument("project_root")
    p.add_argument("--since", help="session start; signs the transcript and prints this turn's mark")
    p.add_argument("--no-judgment", default="", metavar="WHY",
                   help="why this turn recorded no judgment (needs --since)")
    p.add_argument("--author", default="")
    p.add_argument("--turn-id", default="", help="UUID shared by retries of this turn")
    args = p.parse_args(argv)
    args.since = (args.since or "").strip()
    reason = " ".join(args.no_judgment.split())
    if reason and not args.since:
        p.error("--no-judgment needs --since: without the session the turn cannot be told apart")
    if args.turn_id and not args.since:
        p.error("--turn-id needs --since")
    try:
        turn_id = str(UUID(args.turn_id)) if args.turn_id else str(uuid4())
    except ValueError:
        p.error("--turn-id must be a UUID")

    root = Path(args.project_root).resolve()
    fragments_dir = root / "fragments"
    if not fragments_dir.is_dir():
        print(f"no fragments/ in {root}", file=sys.stderr)
        return 2
    text = "" if sys.stdin.isatty() else sys.stdin.read()
    if not text.strip():
        print("nothing to record: pass the user's message and your reply on stdin", file=sys.stderr)
        return 2
    try:
        with project_lock(root, "turn"):
            frags = load_fragments(fragments_dir)
            turn = turn_fragments(frags, args.since) if args.since else []
            judged = any(lane_of(f) == "judgment" and session_of(f) == args.since for f in turn)
            body, hidden = redact(text)
            existing = [f for f in frags if f.kind == TRANSCRIPT_KIND and f.get("turn_id") == turn_id]
            if existing:
                if session_of(existing[0]) != args.since or existing[0].body != body:
                    raise RuntimeError("turn ID already exists with different dialogue")
                print(f"[sula] turn already recorded (idempotent retry, turn {turn_id})")
                return 0
            fields = {"kind": TRANSCRIPT_KIND, "summary": summary_line(body), "author": args.author,
                      "session": args.since, "redacted": hidden, "turn_id": turn_id,
                      "no_judgment": "" if judged else reason}
            checked = []
            def check(target):
                checked.append(ensure_local_only(root, target))
            append_fragment(fragments_dir, "transcript", fields, body, mode=0o600, before_publish=check)
            where = checked[-1]
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"[sula] turn NOT recorded: {exc}", file=sys.stderr)
        return 2

    tail = f", {hidden} secret(s) redacted" if hidden else ""
    print(f"[sula] turn recorded ({len(body)} chars, {where}, stays on this machine{tail})")
    print("[sula] judgment record: " + ("present" if judged else "not present") if args.since
          else "[sula] judgment record: not determined (no session)")
    print("[sula] structural check: not run by turn.py")
    if args.since:
        if turn:
            print(render_changes_summary_block(turn, args.since))
        if not judged:
            print(f"[sula] no judgment this turn: {reason}" if reason
                  else "[sula] ! no judgment this turn, and no --no-judgment reason given")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
