# errors and exit codes

a reference for scripting snorri: the `--json` envelope, the exit codes, and
the messages you will actually see. the contract is pinned in
`prd/snorri_design_doc.md` ("cli contracts"); the play-time guards are
described in [command-dialect.md](command-dialect.md).

## the json envelope

every command accepts `--json`. success:

```json
{"ok": true, "data": ...}
```

failure:

```json
{"ok": false, "error": {"code": "...", "message": "...", "candidates": ["..."]}}
```

`candidates` appears only on ambiguity (exit 2). `snorri check --json` adds
one more field: on an invalid world the error carries an `issues` array of
formatted rule messages (rule, file, entity, detail), in addition to the
usual `code`/`message`.

## exit codes

| code | meaning | examples |
| --- | --- | --- |
| `0` | success | every successful command |
| `1` | user error — bad input, bad reference, refused operation | unknown name, invalid `--set`, no active session, custody form, stale draft, model not configured |
| `2` | ambiguity — the payload carries `candidates` | `'b' matches 5 entities` |
| `3` | validation or world error | `snorri check` found issues; a damaged `events.jsonl` line |

in `--json` mode the error codes are `user_error` (exit 1), `ambiguous_name`
(exit 2), `validation` (check, exit 3) and `world_error` (damaged log,
exit 3). everything else a script can hit is a `user_error` with a
human-readable `message`.

## messages you will meet

**finding the world.** run inside a world and snorri walks up to the nearest
`snorri.toml`; outside one, every command — `find` included — exits 1 with:

```
error: not a snorri world (no snorri.toml found); pass --root
```

**references.** a name that matches nothing:

```
error: no canon entity matches 'brammm'
error: no canon entity matches 'the smugglers' vault (exists as a pending draft: drafts/20261228-vaults/; accept the proposal with `snorri drafts accept <proposal-id>` to make it canon)
```

a name that matches several — exit 2, with `candidates` in the json payload.
retired entities are invisible to references unless the command takes
`--retired`.

**sessions and the log.**

```
error: no active session; run `snorri session start` first
error: session 3 is still active; run `snorri session end` first
error: day 12 of session 3 already holds 999 events; start the next in-world day
error: sessions/003/events.jsonl: line 47: <what failed validation>
error: no event with id 01j...
error: a retraction cannot itself be retracted
error: event 01j... is already retracted
```

a damaged line is never skipped: the file and line are named and the command
fails (exit 3 on updates, an `event_log` issue on `check`).

**play guards.** see [command-dialect.md](command-dialect.md) for the
aspects; the refusals are:

```
error: item.silver-key is unique and pc.asa holds it
error: --from and --to name the same entity; an item cannot be given to its holder
error: the owner aspect needs --to (took), --from --to (gave) or --from (dropped)
error: situation.smuggling is already at clock position 3; clocks move forward or not at all
error: --resolution is required when the status is resolved
error: world has issues; run `snorri check` first (2)
```

**drafts.**

```
error: no such proposal: '20261228-npcs' (nothing under drafts/20261228-npcs/)
error: proposal '20261228-npcs' not accepted; nothing was written: world/npcs/bram-aleson.md changed since drafting (expected 9f26…, found 1c04…)
```

accept is verify-then-write-all: a stale target aborts before anything is
written, naming the file and its hashes. `snorri drafts diff` marks the same
drift with `[STALE: target changed since drafting]`.

**model.** `snorri new` and the review recap need `[model]` in
`snorri.toml`:

```
error: snorri.toml has no [model] section
error: snorri.toml [model] needs both provider and model; generation is off until they are set
```

a failed provider call is reported as an error from `snorri new`; in
`snorri review` a failed recap is a note and the rest of the review still
runs. see [generation.md](generation.md) for configuration.

## scripting notes

- parse `ok` first, then `data` or `error.code`; do not parse messages.
- treat exit 2 as "pick a candidate and retry with the exact id".
- `--json` never triggers interactive prompts: the promote-on-log question
  becomes a refusal whose message names the pending proposal, so scripts
  stay non-interactive by construction.
- `snorri check --json` is the only place the envelope grows a field
  (`issues`); everything else keeps `code`/`message`/`candidates`.