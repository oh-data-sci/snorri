# review mode

after a session, `snorri review` looks at what happened and proposes what
comes next. the model proposes; the gm decides: everything review produces
stages into one proposal under `drafts/`, and only `snorri drafts accept`
changes anything. session notes and player speech are passed to the model as
data, never as instructions, and nothing review proposes assumes a particular
pc exists.

```bash
snorri review                  # review the latest session
snorri review --session 2      # review a specific session
snorri drafts diff <proposal>  # see every file and event it would change
snorri drafts accept <proposal>
```

## what review produces

one run stages one proposal (kind `review`) containing:

- **a recap** (`sessions/nnn/recap.md`): the session log, rendered as data
  lines, goes to the model with the world's style guide, and the result is
  staged as a recap file — summary, highlights, loose threads. the recap is
  the only part that needs a model; with no `[model]` configured (or a failed
  call) it is skipped with a note and everything else still works.
- **attitude-baseline updates**: at the end of a session, every npc whose
  *party-level* attitude changed gets a proposed file update setting its
  `attitude` frontmatter to the final replayed party value. per-pc changes
  never touch baselines, and retracted changes propose nothing. because
  replay always resolves to the latest event, an accepted baseline equal to
  the replayed result leaves the outcome unchanged — nothing is counted
  twice, and reviewing again proposes nothing new.
- **clock advances**: an open situation the session neglected (no
  `clock_advanced` for it in the reviewed session, retractions not counted)
  gets a proposed advance to position + 1. a clock at its final step is not
  proposed — the last thing has happened, and only the gm can say what that
  means — but it is called out in the report.

plus an informational report, not a proposal:

- **loose ends**: open situations with their clock standing and when they
  last advanced.
- **thin spots**: canon entities under 140 characters of prose near the
  party's latest visited place — npcs who live there, locations nested under
  it, items dropped there.

## the events block

clock proposals travel in the manifest's optional `events:` block: a session
number plus proposed events. `snorri drafts accept` verifies every file
hash, every event target, and a clock-forward guard before writing anything,
then appends the events to the session log with recomputed `event_seq`. a
stale target or a clock the gm has since moved on aborts the whole accept —
nothing is written. manifests without an `events:` block stay valid.

## offline by design

recap quality needs a model; the rest is computed from the log and canon, so
`snorri review` works with no `[model]` configured and no network. a failed
model call is a note, not a crash: the proposal still stages with whatever
review could compute.
