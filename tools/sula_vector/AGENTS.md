<!-- sula-vector -->
# AGENTS.md — Sula Vector

This project's memory lives in `fragments/`: an append-only folder of typed
text files. Every view is computed from it. Past fragments are never edited.

## Boot

1. Note the current ISO-8601 UTC time as your `session_start`.
2. Run and read:

```bash
python3 tools/sula_vector/render.py . --for-agent
```

The output is authoritative project context. Its **Rules** section is the
project's rule sheet: follow every line. Each rule ends with the filename
prefixes of the fragments that hold its reason; read them when you need the why
(`ls fragments | grep '^<prefix>'`, then `cat`). Search other history with
`grep -ril '<term>' fragments/`.

## During the turn

Record a judgment whenever you choose a direction, revise one, correct a past
claim, or assess state — one append each, in the turn it happens, not later:

```bash
python3 tools/sula_vector/note.py . --session <session_start> --topic <topic> \
  --tags "<search words>" --kind decision --title "<one line>" "<why>"
python3 tools/sula_vector/note.py . --session <session_start> --kind correction \
  --supersedes <id> "<what was wrong>"
python3 tools/sula_vector/note.py . --session <session_start> --kind goal --title "<outcome>" \
  --done-when "<condition>" --verifier "shell: <command>" "<context>"
python3 tools/sula_vector/note.py . --session <session_start> --kind fact \
  --closes <goal-id> "<what closed it>"
```

`--session` signs the fragment, so the turn mark counts this session's records
and no one else's. `--topic` files it under a topic from the boot's **Topics**
line — topic names are English kebab-case whatever the conversation's
language; make a new one only when none fits. `--tags` takes the words a later
reader would search for: symptoms, names, paths, both languages. Both cost a
few words once and spare every later reader a search.

When a decision creates, changes or retires a standing rule, change the rule
sheet in the same turn, one line at a time:

```bash
python3 tools/sula_vector/rules.py . add --session <session_start> --section "<heading>" \
  --why "<why>" "<rule> [<source tag>]"
python3 tools/sula_vector/rules.py . edit --session <session_start> \
  --match "<text in exactly one rule>" --why "<why>" "<new rule>"
python3 tools/sula_vector/rules.py . remove --session <session_start> \
  --match "<text in exactly one rule>" --why "<why>"
```

Write each rule so that the line alone is enough to act on: what must or must
not be done, the concrete names, values, paths and who decides. Its source tag
is the time prefix of the fragment holding the reason — usually the decision
you just recorded. If no rule sheet exists yet, the boot says so; create the
first one with `rules.py . set --from <file> --why "<why>"`.

On git, the commit message carries the why of each change; there is no
separate capture step.

## Never

- Edit or delete a past fragment. Append a `correction` with `--supersedes`.
- Hand-write a fragment file; `note.py` and `rules.py` derive id and time.
- Declare a goal without a verifier.
- Append a judgment when nothing meaningful changed. (`turn.py` is not a
  judgment: it runs every turn.)
- Move a transcript anywhere git can commit or push it.
- Add a state directory, cache or index beside `fragments/`.

## End of turn

Before claiming done, run the project's own checks and:

```bash
python3 tools/sula_vector/render.py . --view doctor   # must exit 0
```

Then close the turn — every turn, whether or not you recorded anything. Pass
the user's message and your reply as they are; do not summarise or select:

```bash
python3 tools/sula_vector/turn.py . --since <session_start> <<'SULA_TURN'
## User
<the user's message this turn, verbatim>

## Reply
<your reply to the user, verbatim>
SULA_TURN
```

It redacts secrets, keeps the text as a `transcript` fragment that stays on
this machine (`.gitignore` excludes it; the turn is refused if git would still
track it), signs it with the session — which ends this turn — and prints a
receipt and this turn's mark. If the turn recorded no judgment because nothing
was decided, changed or assessed, add `--no-judgment "<why>"`; without it the
mark says `! no judgment this turn`. End your reply with the full output, from
`[sula] turn recorded` to its last line. A reply without that line tells the
user the turn was not recorded; if `turn.py` fails, say so.

## Views

```bash
python3 tools/sula_vector/skills/recall.py --project-root .                 # topic directory
python3 tools/sula_vector/skills/recall.py --project-root . --topic <topic> # records in force under it
python3 tools/sula_vector/skills/recall.py --project-root . <id-prefix>     # trace one record and its turn
python3 tools/sula_vector/skills/recall.py --project-root . <term> ...  # any term, literal, incl. dialogue
python3 tools/sula_vector/render.py . --view journal     # day by day
python3 tools/sula_vector/render.py . --view effective   # judgments in force + supersession trail
python3 tools/sula_vector/render.py . --view goals       # goals + verification status
python3 tools/sula_vector/rules.py . log                 # every rule-sheet change and its why
```

To find something, pick a topic from the boot, list it, choose by meaning and
trace what you choose. Search by terms when you know the words, and give the synonyms and
both languages yourself. grep is for exact strings.

## Adopt into a new project

```bash
mkdir -p new-project/fragments
cp -r tools/sula_vector new-project/tools/sula_vector
cp tools/sula_vector/AGENTS.md new-project/AGENTS.md
```

The full convention is `docs/sula-vector-convention.md` in the canonical
repository, https://github.com/irihiyahnj/sula-vector.

## Reliability additions (device build 1.7.0)

Use `status.py .` to distinguish structural checks, maintenance reminders and
backup evidence; Git HEAD alone does not cover untracked files. Only record a
new reusable fact, decision, correction, or material status change; use
`--no-judgment` for ordinary conversation. Do not merge or close records based
only on matching titles or timestamps. A transcript contains the user's text
and the reply body; its subsequently printed receipt is not part of that reply.

When the host permits scoped boot and the task scope is known, request all
applicable scopes with `render.py . --for-agent --scope <scope>`; core rules
always load and unknown scopes or absent catalogs fall back to all rules.
When scope is uncertain, run the normal full boot. Scope filtering never
replaces a host's explicit boot command or higher-priority instructions.

For new sessions, `session.py session` prints the timestamp and a random UUID;
use that complete value wherever the existing protocol asks for a session.
`session.py turn` prints an independent turn UUID. Retain the same turn UUID on
retries and pass `turn.py --turn-id <uuid>`. `note.py --idempotency-key <key>`
with a session prevents repeated recording of the same operation. Older
ISO-only sessions and calls without keys remain supported.

Use `note.py --body-file <path>` (or stdin), `rules.py --text-file <path>`
(or `-` for stdin), and `rules.py --why-file <path>` for literal text without
shell expansion. Rules are single lines; `set --from` accepts a multiline
sheet. Before a concurrent rule edit, record the head from `rules.py show`
and pass `--expect-head <full-id>`; inspect and resolve a conflict explicitly.
New transcripts are mode 0600 and Git isolation failures stop the write.
Redaction is heuristic and cannot identify every unlabelled secret.
