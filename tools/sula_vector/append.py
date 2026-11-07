"""Publish immutable, self-verifying fragments using O_EXCL no-replace creation."""

from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
from typing import Callable

LIST_FIELDS = {"refs", "tags", "topic", "closes", "supersedes", "broken_ref"}
RESERVED_FIELDS = {"sha256", "sha256_v2", "integrity_version"}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def scalar(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    text = str(value)
    if any(c in text for c in '\n\r,[]"') or text.lower() in {"true", "false"}:
        return json.dumps(text, ensure_ascii=False)
    return text


def frontmatter_lines(fields: dict[str, object]) -> list[str]:
    lines = []
    for key, value in fields.items():
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_-]*", key):
            raise ValueError(f"invalid field key: {key!r}")
        if value in (None, "", [], ()):
            continue
        if isinstance(value, (list, tuple)):
            lines.append(f"{key}: {json.dumps(list(value), ensure_ascii=False)}")
        else:
            lines.append(f"{key}: {scalar(value)}")
    return lines


def fragment_text(fields: dict[str, object], body: str) -> str:
    # One framing newline is added; v2 readers remove only that newline.
    text = "---\n" + "\n".join(frontmatter_lines(fields)) + "\n---\n" + body + "\n"
    try:
        text.encode("utf-8")
    except UnicodeEncodeError as exc:
        # Arguments arrive with undecodable bytes when a shell splits a
        # multibyte character, e.g. `$VAR：` in a non-UTF-8 locale.
        raise ValueError(f"text is not valid UTF-8 near {text[max(0, exc.start - 20):exc.start]!r}; "
                         "check how the shell passed it, or pass it through stdin") from None
    return text


def seal(text: str) -> str:
    """Seal both the legacy body and the complete original header plus body."""
    close = text.find("\n---\n", 4)
    if not text.startswith("---\n") or close == -1:
        raise ValueError("fragment text needs a closed `---` header")
    digest = hashlib.sha256(text[close + 5:].strip().encode("utf-8")).hexdigest()
    text = f"---\nintegrity_version: 2\n{text[4:]}"
    full_digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return f"---\nsha256: {digest}\nsha256_v2: {full_digest}\n{text[4:]}"


def publish(target: Path, text: str, *, mode: int = 0o666) -> bool:
    """False means the destination already exists, never that it was overwritten.

    O_EXCL gives no-replace creation on every filesystem, including exFAT and
    network mounts that lack hard links. Atomic visibility is not assumed: a
    crash can leave a torn file, which the loader rejects because the sealed
    sha256 no longer matches the body.
    """
    sealed = seal(text)
    try:
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    except FileExistsError:
        return False
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(sealed)
            handle.flush()
            os.fsync(handle.fileno())
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    return True


def append_fragment(
    folder: Path, slug: str, fields: dict[str, object], body: str, *, stamp: str | None = None,
    mode: int = 0o666, before_publish: Callable[[Path], None] | None = None,
) -> Path:
    if RESERVED_FIELDS.intersection(fields):
        raise ValueError("checksum fields are reserved for the writer")
    if 'id' in fields:
        raise ValueError("id is reserved for the writer")
    if not isinstance(fields.get("kind"), str) or not str(fields["kind"]).strip():
        raise ValueError("kind must be a non-empty string")
    for key in LIST_FIELDS.intersection(fields):
        value = fields[key]
        if not isinstance(value, (list, tuple)) or any(not isinstance(v, str) or not v.strip() for v in value):
            raise ValueError(f"{key} must be a list of nonempty strings")
    stamp = stamp or utc_now()
    datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    if 'time' in fields and fields['time'] != stamp:
        raise ValueError("time must match the writer's timestamp")
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", slug).strip("-")[:100] or "fragment"
    while True:
        target = folder / f"{stamp.replace(':', '-')}--{slug}-{uuid4().hex}.md"
        metadata = {"id": target.stem, "time": stamp, **fields}
        metadata["id"], metadata["time"] = target.stem, stamp
        if before_publish:
            before_publish(target)
        if publish(target, fragment_text(metadata, body), mode=mode):
            return target
