# Sula Vector tooling

Project memory is an append-only `fragments/` folder. Render reads it; tools
publish complete new fragments. Python standard library only.

## A session

```bash
python3 tools/sula_vector/render.py . --for-agent        # boot: rules, open goals, recent judgments
python3 tools/sula_vector/skills/recall.py --project-root . [<id-prefix> | <term> ...]   # look up
python3 tools/sula_vector/note.py . --session <session_start> --tags "<search words>" \
  --kind decision --title "<one line>" "<why>"
python3 tools/sula_vector/rules.py . edit --session <session_start> --match "<unique text>" \
  --why "<why>" "<new rule>"
python3 tools/sula_vector/render.py . --view doctor      # structural integrity, exit 1 on problems
python3 tools/sula_vector/turn.py . --since <session_start> < dialogue.txt   # close the turn, every turn
```

## Closing a turn

A judgment is recorded only if the agent decides it is worth recording, and a
missed one is silent. `turn.py` removes that decision: at the end of every
turn the agent passes the user's message and its reply verbatim on stdin. The
text is redacted, appended as a `kind: transcript` fragment and a receipt is
printed — `[sula] turn recorded (…)` — which the agent shows the user. No
receipt means the turn was not recorded, in any host.

- **Any host, any format.** Nothing parses a host's log; whatever arrives on
  stdin is kept. A host hook may feed the same command; none is required.
- **Local only.** `turn.py` adds `fragments/*--transcript-*` to the project's
  `.gitignore` (also without git, so a later `git init` cannot commit them) and
  refuses the turn if `git check-ignore` says git would still track one.
  Judgments and rules keep travelling with the code; transcripts never leave
  the machine, so a lost disk loses them.
- **Redaction** replaces secrets by shape — private keys, provider tokens
  (`sk-`, `ghp_`, `AKIA`, `xox*-`, `AIza`, JWTs …), URL passwords, bearer
  headers and values of `password`/`secret`/`token`/`api_key`-like names. Names
  and business content are not secrets in this sense and stay.
- **Not in the boot.** Transcripts are excluded from `--for-agent`, the journal
  and the turn mark; `recall.py` searches them with the rest and traces a
  judgment to the transcript of its turn.
- **One turn, one session.** `--since` signs the transcript with the session
  start, and `note.py --session` / `rules.py --session` sign judgments the same
  way. The mark lists only this session's records since its previous
  transcript; unsigned ones in that window show as `?`. A turn without any
  judgment prints `[sula] ! no judgment this turn` unless `--no-judgment "<why>"`
  gives the reason, which the transcript keeps.
- Measured cost of writing the reply twice: 3–10% of a session's tokens.

## The rule sheet

The boot carries one maintained sheet of rules instead of the title of every
judgment ever made. A title names an event; an agent that reads only titles
knows something happened but not what it must now do.

```bash
python3 tools/sula_vector/rules.py . show
python3 tools/sula_vector/rules.py . add --section "部署" --why "<why>" "<rule> [<source tag>]"
python3 tools/sula_vector/rules.py . edit --match "<text in exactly one rule>" --why "<why>" "<new rule>"
python3 tools/sula_vector/rules.py . remove --match "<text in exactly one rule>" --why "<why>"
python3 tools/sula_vector/rules.py . set --from sheet.md --why "<why>"   # first version, or merging a fork
python3 tools/sula_vector/rules.py . log
```

Format: `## ` topic headings; every rule is one line starting with `- `, stated
so that the line alone is enough to act on, ending with the filename prefixes
of the fragments that hold its reason, e.g. `[2026-09-18T02-46-23Z]`.

Every change appends a complete new `kind: rules` fragment that supersedes the
previous version and records `--why`. The tool prints the lines it added and
removed. Two versions superseding the same parent are a fork: boot shows both,
doctor reports `rules-fork`, and line edits are refused until `set` merges them.

Writing the first sheet for a project with history is the one risky step.
Build it from the judgments in force, then have a reader that did not write it
check every line against its sources, fix what it finds, and re-check the
changed lines, until the check finds nothing.

## Goals

```bash
python3 tools/sula_vector/note.py . --kind goal --title "Delivery checks pass" \
  --done-when "checks.py exits 0" --verifier "shell: python3 checks.py" "<context>"
python3 tools/sula_vector/skills/verifier-shell.py --project-root .
python3 tools/sula_vector/render.py . --view goals
```

A goal is met when it is closed (`note.py --closes <id>`) or its latest
verification passed.

## Views

`--for-agent`, `--view list | journal | effective | goals | doctor | changes-summary`,
filtered by `--kind --lane --tag --ref --since --until`, with `--json`.

## Recall

The reader of a vector is a model, so lookup navigates by topic and picks by
meaning instead of guessing a word. The writer files each record under a
`--topic` (reusing the boot's Topics line) and adds search words as `--tags`;
the directory is computed from the fragments, never stored:

```bash
python3 tools/sula_vector/skills/recall.py --project-root .                 # topic directory
python3 tools/sula_vector/skills/recall.py --project-root . --topic 4g      # records in force under it
python3 tools/sula_vector/skills/recall.py --project-root . 2026-10-22T14-44 # trace a record (a rule's tag works)
python3 tools/sula_vector/skills/recall.py --project-root . 断网 killswitch  # any term, literal, case-blind
```

A trace shows what the record replaced, what replaced it and what is in force
now, the current rules citing it, references both ways, the other records of
its turn and that turn's transcript — exact for signed fragments, labelled
inferred for unsigned ones. A prefix shared by records of different times lists
them instead. Term hits rank by terms matched, then in force before superseded,
then newest; a superseded hit points at what replaced it. An annotation's
`topic` and `tags` count for every fragment in its `refs`, so old records can be
filed and given search words without touching them. Everything is computed at read time.

## Evidence

On git, history records what changed and the commit message records why that
change was made. For a folder without version control, `skills/witness.py`
records path and SHA-256 per changed file as a `witness` fragment. It is
optional and nothing gates on it.

## Storage and sync

`append.py` creates each fragment with `O_EXCL` (never replaces a file) and
writes the body's sha256 as the first header line; names carry microsecond time
and a random suffix. No hard links or atomic rename are needed, so exFAT drives
and SMB/NFS/WebDAV mounts work. A crash can leave a torn file; the loader
excludes it and `doctor` reports `incomplete-fragment`. Fragments written
before the checksum existed still load.

Verified: local disks, exFAT (disk image) and SMB shares (concurrent writers,
`doctor` clean). Not verified: NFS, WebDAV, sshfs, AFP and cloud-sync folders;
they should work if `O_EXCL` and `fsync` are honoured, but that is untested.
macOS writes a `._<name>` companion beside every file on filesystems without
native extended attributes (exFAT, SMB). Sula ignores dot files; remove them
with `dot_clean <folder>` if they bother you.

`update-from-canonical.sh` / `migrate.py` refresh this folder, remove tooling
earlier releases shipped, remove capture triggers they installed, and rewrite
the protocol region of `AGENTS.md`. Existing fragments are never rewritten.

## Reliability and bounded recall (device build 1.7.0)

`render.py . --for-agent` remains conservative and prints all rules. Where a
complete rule catalog exists, `--scope <name>` prints core rules plus all
requested scopes and a scope directory; add each applicable scope before
acting. Missing metadata or unknown scope falls back to the full sheet. Scope
selection is explicit and must never override a host's boot instructions.

`skills/recall.py --project-root . --topic sula --kind decision --since
2026-01-01 --limit 20 --offset 0 --json sula` searches within a topic. The
result reports total, displayed count, next offset, current/historical/dialogue
status and replacement IDs. A full ID trace deliberately expands the record.
If a query matches a current rule but not the text of its cited reason, recall
can include that source and labels the indirect match `matched_via_rule` (JSON)
or `matched via current rule citation` (text). This does not verify that the
source proves every claim in the rule; missing citation targets remain missing.

`session.py session` generates an ISO start plus independent UUID; pass that
whole value to `note.py --session`, `rules.py --session`, and `turn.py --since`.
Timestamp-only sessions continue to work. `session.py turn` generates a turn
UUID. Reuse `turn.py --turn-id <uuid>` only when retrying that same turn;
`note.py --turn-id <uuid> --idempotency-key <operation>` protects explicit
same-session operation retries. Different content with the same key is an error.

Read note text with `--body-file <path>` or stdin, and rule text with
`--text-file <path>` or `--text-file -`; `--why-file` accepts a path or `-`.
Rules remain one line each; a full multiline sheet uses `set --from`. Rule
writers lock per project and can require `--expect-head <full-id>`. A stale
same-rule change fails instead of silently overwriting; independent edits are
rebased when safe. Locking coordinates writers using this release, not old
programs that ignore the lock.

`status.py . [--json] [--probe-remotes]` separates structural integrity,
maintenance suggestions, and persistence facts. Git HEAD is not a backup of
untracked files; absence of a recorded restore test is shown as unknown.
Transcript Git checks fail closed when Git cannot be inspected, test the exact
new path and tracked files, and new files are 0600. Redaction is heuristic and
cannot detect every unlabelled secret. Existing transcript permissions should
be audited separately; transcript contents stay local.

`update-from-canonical.sh --project-root <root> --canonical <repo> --ref <tag-or-commit> [--check]`
exports exactly the named commit, validates its release manifest including
tests, stages the update, then retains a rollback copy. Multiple
`--project-root` arguments are preflighted as a group; known dirty or unknown
local tool changes block the group. `--rollback <backup-path>` restores one
project and retains the replaced version. This operates on tooling only and
does not delete fragments. A forced process kill between the two directory
renames may require restoring the named backup manually.
