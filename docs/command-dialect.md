# snorri command dialect

how to talk to snorri at the table. the prd (`prd/snorri_design_doc.md`, "command
line") pins the contract; this guide explains it with examples. the examples use
the sample village in `examples/village/` (the tavern *tarred barrel*, the innkeeper
*bram aleson*, the pcs *asa* and *ulf*, the *silver key*, the *smuggling* situation).

## the rules

1. **one verb for logging: `update`.** every event of a session is written with
   `snorri update <aspect> [options]`. the aspect is a single word from a fixed
   vocabulary; everything else is a named option.
2. **no free-text positionals.** summaries, reasons, notes and free-text changes
   always go in options (`--summary`, `--why`, `--note`, `--text`, …). a quoted
   phrase is never a bare argument. the one positional in the whole cli is
   `snorri undo <event-id>`, where the argument is an id.
3. **one update, one event.** every successful update appends exactly one line to
   the active session's `events.jsonl`. nothing is edited or removed afterwards —
   mistakes are corrected with `snorri undo`, which appends a retraction.
4. **names are matched loosely.** you can use an id (`npc.bram-aleson`), a name
   (`bram aleson`, `Bram`), an alias or a slug (`bram-aleson`). exact matches
   win; anything ambiguous is refused with a list of candidates and exit code
   2 — snorri never guesses. the one interactive question snorri asks is the
   promote-on-log confirmation (see the [generation guide](generation.md)).
5. **the world files are the truth.** the update log is append-only and the
   current state is replayed from it on top of canon; you never edit the log by
   hand and snorri never writes replayed values back into entity files.

## anatomy of an update command

```
snorri update <aspect> [options]
```

options every update understands:

| option | meaning |
| --- | --- |
| `--day N` | the in-world day this event belongs to. default: the session's current day (the day of its most recent event, or the day the session was started with). |
| `--world-time "..."` | free text for display, e.g. `"day 12, evening"`. never used for ordering — `event_seq` is. |
| `--present <id>` | repeatable; a pc or npc who witnessed the event. |
| `--note "..."` | free text stored in the event's `note` field (the attitude aspect uses `--why` for the same field). |
| `--json` | machine-readable output (see "json and exit codes" below). |

`--with <pc>` (repeatable) appears on the observation aspects (`visit`, `meet`,
`interact`): it records which pcs were involved. **omitted, the actors are all
canon pcs** — the party as snorri knows it. a world with no pcs simply logs no
actors; nothing in the system depends on the party.

## the aspects

### `visit` — the party goes somewhere (`visited`)

```
snorri update visit --location tarred-barrel
snorri update visit --location harbour --with asa --with ulf --world-time "day 12, dusk"
```

the first form records every canon pc as an actor; the second names exactly who
went. `--location` accepts `tarred-barrel`, `location.tarred-barrel` or "The
Tarred Barrel".

### `meet` — the party meets an npc (`met`)

```
snorri update meet --npc bram-aleson --summary "haggled over the barrel invoice"
snorri update meet --npc greta-halvard --with ulf
```

`--summary` is optional; the event also records who was present unless `--with`
says otherwise.

### `interact` — any recorded exchange or occurrence (`interaction`)

```
snorri update interact --entity harbormaster --summary "asked about the missing crates"
snorri update interact --entity tarred-barrel --summary "the party cleaned the taproom"
```

`--entity` is an npc or a location; `--summary` is required. use `interact` for
everything that is not one of the more specific aspects.

### `attitude` — how an npc feels (`attitude_changed`)

```
snorri update attitude --npc bram-aleson --toward party --to friendly --why "returned his ledger"
snorri update attitude --npc bram-aleson --toward asa --to wary --why "caught her snooping"
```

`--toward` is either `party` or one pc's id/name. a pc-specific attitude wins
over the party's for that pc; the party value wins over the npc's baseline
attitude from its world file. `--why` stores the short reason in the event's
`note` field. attitudes are `hostile`, `wary`, `neutral`, `friendly`, `devoted`.

### `knowledge` — who learned a fact (`learned`)

```
snorri update knowledge --pc asa --fact cellar-smuggling
snorri update knowledge --pc asa --pc ulf --fact cellar-smuggling
```

`--fact` accepts the fact id (`fact.cellar-smuggling`) or its local part
(`cellar-smuggling`). repeat `--pc` for every pc who learned it. a fact is known
by whoever it is listed under in `known_by` **plus** everyone logged here.

### `owner` — who holds an item (`took`, `gave`, `dropped`)

one aspect, three custody forms, decided by which of `--from` and `--to` you give:

| form | writes | example |
| --- | --- | --- |
| `--to <pc>` | took | `snorri update owner --item silver-key --to asa` |
| `--from <pc> --to <pc\|npc>` | gave | `snorri update owner --item silver-key --from asa --to ulf` |
| `--from <pc>` | dropped | `snorri update owner --item lantern --from asa --at harbour` |

`--at` (a location) is only allowed on the dropped form. neither flag, both
missing, or `--from` equal to `--to` is a user error:

```
$ snorri update owner --item silver-key
error: the owner aspect needs --to (took), --from --to (gave) or --from (dropped)

$ snorri update owner --item silver-key --from asa --to asa
error: --from and --to name the same entity; an item cannot be given to its holder
```

**unique items are guarded.** an item marked `unique: true` has at most one
holder. taking one while someone else holds it is refused, and snorri says who
has it:

```
$ snorri update owner --item silver-key --to ulf
error: item.silver-key is unique and pc.asa holds it
```

### `position` — where an npc is (`npc_moved`)

```
snorri update position --npc bram-aleson --to location.harbour
```

### `state` — the world changes (`state_changed`)

```
snorri update state --entity location.tarred-barrel --text "cellar busted"
snorri update state --entity item.lantern --text "the lantern is broken"
```

free text about any entity; `--entity` accepts any canon entity id or name.

### `clock` — a situation's clock advances (`clock_advanced`)

```
snorri update clock --situation smuggling --to 3
```

`--to` is the new 1-based clock position and must be at least the current one —
clocks move forward or not at all.

### `status` — a situation is open, resolved or abandoned (`situation_status`)

```
snorri update status --situation smuggling --set resolved --resolution "the party gave bram to the watch"
snorri update status --situation side-quest --set abandoned
```

`--resolution` is required when the status is `resolved`.

### `note` — a remark about anything (`note`)

```
snorri update note --text "the harbourmaster limps" --about npc.bram-aleson
snorri update note --text "someone saw a light on the mill at midnight"
```

`--about` is optional; the text goes in the event's `note` field either way.

## sessions

a session is a numbered directory `sessions/NNN/` holding one append-only
`events.jsonl`. the active session is the highest-numbered one without
`session_ended`.

```
snorri session start --day 14    # opens sessions/003/, writes session_started, day 14
snorri session end               # writes session_ended into the active session
```

the in-world day advances by passing `--day` to updates; a session may span up
to 365 days:

```
snorri session start --day 1
snorri update visit --location harbour          # day 1 (the start day)
snorri update meet --npc bram-aleson
snorri update attitude --npc bram-aleson --toward party --to friendly --why "returned his ledger"
snorri update visit --location tarred-barrel --day 2   # the next in-world day
```

reaching 999 events in one day is a hard error naming the day; start the next
in-world day instead.

## undo

`snorri undo <event-id>` appends a `retracted` event naming exactly one target.
retraction is permanent and corrections are new events: resetting three records
takes three retractions. the retraction is appended to the *target's* session
file, so file order and sequence order always agree; `--day` places it on a
specific in-world day (default: that session's current day).

```
$ snorri update owner --item silver-key --to asa
logged took 01jac3h8f4... (seq 1003001002)
$ snorri undo 01jac3h8f4...
retracted 01jac3h8f4... in session 3
```

a retraction cannot itself be retracted, and an already-retracted event is
refused. the log is never edited in place.

## json and exit codes

every command accepts `--json`. success:

```json
{"ok": true, "data": {"id": "01jac3h8f4...", "event_seq": 1003001002, "type": "took", ...}}
```

failure:

```json
{"ok": false, "error": {"code": "ambiguous_name", "message": "'bram' matches 2 entities", "candidates": ["npc.bram-aleson", "npc.bram-the-baker"]}}
```

exit codes: `0` ok, `1` user error (bad name, invalid input), `2` ambiguity (the
payload carries `candidates`), `3` validation or world error.

two shapes deviate from or extend that envelope:

- `snorri check --json` on an invalid world adds an `issues` array of
  formatted rule messages to the error object:

  ```json
  {"ok": false, "error": {"code": "validation", "message": "1 issue(s)", "issues": ["schema: world/npcs/x.md (npc.x): ..."]}}
  ```

- `snorri undo` and `snorri show` carry richer success payloads:

  ```json
  {"ok": true, "data": {"id": "01jac3h8f4...", "retracts": "01jac2k9e1...", "session": 3, "day": 12}}
  {"ok": true, "data": {"id": "npc.bram-aleson", "type": "npc", "name": "bram aleson", "...": "...", "state": {"attitude": {"baseline": "wary", "party": "friendly", "per_pc": {}}, "location": "location.tarred-barrel"}}}
  ```

a full catalogue of error codes and exit codes for scripting is in
[errors.md](errors.md); `find` and `show` are covered in
[editing-the-world.md](editing-the-world.md).

## a whole session, end to end

```bash
snorri session start --day 12

snorri update visit --location tarred-barrel --world-time "day 12, evening"
snorri update meet --npc bram-aleson --summary "haggled over the barrel invoice"
snorri update attitude --npc bram-aleson --toward party --to friendly --why "paid what he owed"
snorri update knowledge --pc asa --fact cellar-smuggling
snorri update owner --item silver-key --to asa
snorri update owner --item silver-key --from asa --to ulf      # asa passes it on
snorri update clock --situation smuggling --to 2
snorri update note --text "greta watches the party leave" --about npc.greta-halvard
snorri update visit --location harbour --day 13

snorri session end
```

then, later, at the review table:

```bash
snorri show bram              # everything about bram, plus replayed state
snorri show silver-key        # who holds it right now
snorri find "tarred barrel"   # search with typos tolerated
snorri undo 01jac...          # that meeting never happened; append the retraction
```

## quick reference

| command | writes |
| --- | --- |
| `snorri update visit --location X [--with pc]…` | visited |
| `snorri update meet --npc X [--summary "…"] [--with pc]…` | met |
| `snorri update interact --entity X --summary "…"` | interaction |
| `snorri update attitude --npc X --toward pc\|party --to attitude --why "…"` | attitude_changed |
| `snorri update knowledge --pc X [--pc Y]… --fact F` | learned |
| `snorri update owner --item I --to pc` | took |
| `snorri update owner --item I --from pc --to pc\|npc` | gave |
| `snorri update owner --item I --from pc [--at loc]` | dropped |
| `snorri update position --npc X --to loc` | npc_moved |
| `snorri update state --entity X --text "…"` | state_changed |
| `snorri update clock --situation S --to N` | clock_advanced |
| `snorri update status --situation S --set open\|resolved\|abandoned [--resolution "…"]` | situation_status |
| `snorri update note --text "…" [--about X]` | note |
| `snorri session start [--day N]` | session_started |
| `snorri session end` | session_ended |
| `snorri undo <event-id> [--day N]` | retracted |

every update also accepts `--day`, `--world-time`, `--present`, `--note` and
`--json`.