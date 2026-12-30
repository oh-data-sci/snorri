# snorri: product requirements and design

draft 0.4

> note (2026-12-30): milestone-6 (mcp server) design defaults, taken where the prd is silent and flagged for maintainer review: (1) the role is given when the server starts — `snorri mcp --as gm|npc.id|pc.id`, default gm — one server run embodies one role, validated against the world at start-up, so no client can talk its way into another seat. (2) a single role-aware read gate lives in `core/roles.py` (invariant 9): a non-gm role reads a fact only through resolved knowledge (`known_by` plus `learned` events), and the gm-ledger metadata (`truth`, `known_by`, attitudes, holder, clock position, situation status) is redacted — prd principle 6 keeps truth and knowledge apart at the table. (3) `find` is unfiltered by design: the index covers names, aliases, tags and prose bodies only, never facts. (4) the mcp tools are read-only (`find`, `show`): writes have no role semantics yet. guide: `docs/mcp.md`.
>
> note (2026-12-29, polish after the first live tui session): maintainer feedback from playing the sample village, all addressed: (1) the command bar's tab completes the word being typed — commands, aspects, options, and values (world names, the attitude words, `party`, recent event ids for `undo`) — up/down recall submitted lines, including refused ones, so a mistyped command is edited not retyped, and a live hint line under the bar shows the syntax and the completions. (2) npc, location and culture generation rules now demand committed surface detail: an npc's looks and voice, what a place looks like and what is heard and smelled there, what a culture's people typically look like.
>
> note (2026-12-29): milestone-5 (tui) decisions, approved by the maintainer: (1) editing happens in an in-app editor modal, not `$editor` — a textual app cannot hand the terminal to an external process; the core's frontmatter round-trip keeps prose and unknown fields intact and the id never changes. (2) the play screen's command bar accepts the cli's logging dialect (`update <aspect> ...`, `session start|end`, `undo <id>`, `show <query>`) parsed into the existing service calls. (3) the entry point is `snorri tui`; the import-linter layer contract makes `snorri.cli` the launcher layer above `snorri.tui` and `snorri.mcp`. guide: `docs/tui.md`.
>
> draft 0.4 (2026-12-27): replaces the ad-hoc logging commands with the `update <aspect>` dialect (gm decision): one `update` verb, a fixed aspect vocabulary, every value a named option, no free-text positionals anywhere except `undo <event-id>`. a human-readable guide with examples lives in `docs/command-dialect.md`.
>
> draft 0.3 (2026-12-27): folds in the review decisions of the same day (seq assignment, per-type event schemas, draft semantics, conclusion slugs, cli contracts) and the party decisions (roster format; the world never depends on player characters). this file is the source of truth (AGENTS.md); `_bmad-output/prd.md` mirrors it.

## purpose

snorri is a lore keeper for tabletop role-playing games. it helps a game master (gm) build a world before a session, look things up and record events during it, and grow the world afterwards in the direction the players are heading.

current design requires human game master to run the game sessions, but a future goal for this work is for an a.i. agent to take over as gm, but only after some iterations of this product have demonstrated what the tool can and cannot do.

## scope

**goals**

- keep a consistent, searchable world of places, history, cultures, factions, items and people that can be updated by an a.i. agent.
- help produce memorable non-player characters (npcs) with attitudes, habits and flair.
- offer one-shot quests, mysteries and side quests as open situations, without forcing a pre-destined path.
- help record each session so that what the party did is never lost or contradicted.
- work at the table during a session without a network or a language model.

**not in scope**

- images, sounds, videos, maps, dungeon layouts and interactive graphics. anticipate a later, separate tool to add these.
- rules, stats and dice. descriptions are verbal only.
- player-facing screens, narration and running the game.
- multi-user editing and cloud hosting.

## design principles

1. **files are the truth.** the world is readable text under version control. any index can be deleted and rebuilt.
2. **play never edits canon.** game sessions only append events to log. current state is canon plus events.
3. **the model proposes, the gm decides.** no generated text becomes canon without approval.
4. **code checks what code can.** links, ids and item ownership are validated without a model.
5. **one core, several front ends.** cli, tui and later an agent interface call the same operations.
6. **truth and knowledge are separate.** what is so, what is rumoured and who knows it are recorded apart.
7. **any party can play.** world building and adventure scenarios never depend on the characteristics of player characters; a world must be playable by any party. the `party/` folder records what snorri knows about the current party, and nothing else depends on its contents. pcs are entities like any other (`type: pc` in `world/npcs/`), and no code, scenario or generated draft may assume a particular pc exists.

## product requirements

priority: **m** is needed for first real use, **s** should follow, **l** is later.

### world and preparation

| id | requirement | priority |
| --- | --- | --- |
| w1 | create, edit, retire and link world entities, by hand or through snorri | m |
| w2 | validate the world and report broken links, duplicate ids, schema errors and reused names | m |
| w3 | generate npcs that fit a given location and culture and differ from the existing cast | m |
| w4 | generate locations, cultures, items and history linked to what exists | m |
| w5 | generate main and side situations for a chosen area | m |
| w6 | produce a session sheet: likely places, people, open threads and clocks | s |
| w7 | check new drafts for contradictions with canon | s |

### at the table

| id | requirement | priority |
| --- | --- | --- |
| p1 | find anything by name, alias, tag or free text, tolerating typos | m |
| p2 | log visits, meetings, interaction summaries, items and world changes in one command each | m |
| p3 | track an npc's attitude toward the party or one pc, with a short reason | m |
| p4 | track who has learned each fact | m |
| p5 | refuse to collect a unique item twice, and say who has it | m |
| p6 | correct a mistake by retracting a named event | m |
| p7 | improvise a named npc with three traits instantly and offline | s |

### after the session

| id | requirement | priority |
| --- | --- | --- |
| r1 | draft a recap from the session log | m |
| r2 | list loose ends and thinly described things near where the party is heading | s |
| r3 | propose clock advances for neglected situations | s |
| r4 | present all proposed changes as diffs to accept, edit or reject | m |

### for the ai gm

| id | requirement | priority |
| --- | --- | --- |
| a1 | filter every read by role: gm, a given npc, or a given player | s |
| a2 | expose the core operations as an mcp (model context protocol) server | l |

## data model

### entities

types are `location`, `npc`, `pc` (player character), `culture`, `faction`, `item`, `history`, and `situation`. each is one markdown file with yaml frontmatter.

common fields: `id`, `type`, `name`, `aliases`, `tags`, `status` (`canon` or `retired`), `links` (each a relation and a target id) and `facts`. ids look like `npc.bram-aleson` and never change, even when the name does. draft content never lives in `world/`; see "draft semantics".

pcs live in `world/npcs/` as `type: pc`. per design principle 7 nothing depends on any particular pc existing: the roster in `party/` says who is in the current party, and a world with no pcs at all is valid.

| type | extra fields |
| --- | --- |
| location | `parent`, `culture` |
| npc | `location`, `culture`, `attitude`, `wants`, `fears`, `voice`, `quirk`, `will_not` |
| pc | `player` |
| item | `unique` (default true), `holder` |
| history | `when` |
| situation | `scale` (`main` or `side`), `conclusions`, `actors` with goals, `hooks`, `clues`, `clock`, `resolutions` |

the field schemas section below gives the full type of every field.

```markdown
---
id: npc.bram-aleson
type: npc
name: bram aleson
status: canon
location: location.tarred-barrel
attitude: wary
wants: to keep the watch out of his cellar
voice: slow and loud, ends sentences with "eh"
facts:
  - id: fact.cellar-smuggling
    text: bram hides smuggled goods under the tavern.
    truth: true
    known_by: [npc.bram-aleson]
---
rolls barrels of ale into the tavern every morning.
bulging biceps and bad knees.
```

only things that can be secret, disputed or learned become facts. a rumour is a fact with `truth: false`. everything else stays prose.

### field schemas

every field below is typed. any field holding an id must name an existing entity and is checked by `snorri check`. optional fields may be omitted.

| type | field | schema | notes |
| --- | --- | --- | --- |
| fact (any entity) | `id`, `text`, `truth`, `known_by` | string, string, boolean, list of ids | `known_by` holds npc and pc ids |
| location | `parent` | optional location id | |
| location | `culture` | optional culture id | |
| npc | `location` | optional location id | home at canon time; `npc_moved` events override during replay |
| npc | `culture` | optional culture id | |
| npc | `attitude` | one of `hostile`, `wary`, `neutral`, `friendly`, `devoted` | baseline toward the party; refreshed at session end (see current state) |
| npc | `wants`, `fears`, `voice`, `quirk`, `will_not` | string | one sentence of prose each |
| pc | `player` | string | name or handle of the person playing this pc |
| item | `unique` | boolean, default `true` | |
| item | `holder` | optional pc id | holder at canon time; the current holder is event-derived |
| history | `when` | string | free-text in-world time |
| situation | `scale` | `main` or `side` | |
| situation | `conclusions` | non-empty list of slugs | the conclusions the situation supports; a clue may only name one of these |
| situation | `actors` | list of `{actor: npc or faction id, goal: string}` | at least one actor |
| situation | `hooks` | list of strings | how the situation reaches the party |
| situation | `clues` | list of `{text: string, conclusion: slug, found_at: location id}` | `conclusion` must name an entry of `conclusions` |
| situation | `clock` | non-empty list of strings | ordered steps that happen if nobody intervenes; position is event-derived |
| situation | `resolutions` | list of strings | known possible outcomes; optional, none preferred or required |

a conclusion slug is `[a-z0-9]+(-[a-z0-9]+)*`. slugs are stored exactly as written and compared exactly; `snorri check` rejects malformed slugs and clues whose `conclusion` is not in `conclusions`, so grouping can never be defeated by typos or case.

`snorri check` enforces the situation rules from code: every situation has at least three clues per `conclusion`, and clues supporting the same conclusion are found at different locations.

### situations

a situation describes a problem and the people in it, not a script. each situation enumerates its `conclusions` as slugs; clues point at one of them. a mystery needs at least three clues per conclusion, found in different places; `snorri check` enforces this. the `clock` is an ordered list of what happens if nobody intervenes. no resolution is required or preferred. situations never name or require a particular pc (design principle 7): hooks reach "the party", whoever it is.

### events

each session has an append-only `events.jsonl`. every event has `event_seq`, `id` (a ulid), `ts`, `session`, `day`, `world_time`, `type`, `actors`, `target`, `data`, `present` (who witnessed it) and `note`.

`event_seq` gives the log an unambiguous total order and is the only sort key replay uses. it is a ten digit integer: a leading `1` (the format version), then three three digit fields — session number, in-world day, and the number of the event logged that day — so `1003012007` is session 3, day 12, the 7th event logged that day. `world_time` remains free text for display only.

**seq assignment (decided 2026-12-27).** a session may span multiple in-world days, at most 365. the gm enters the day explicitly on every logging command (`--day N`); the default is the session's current day, which is the day of its most recent event, or the day given to `snorri session start --day N` if nothing has been logged yet. the event number is never typed: it is autogenerated from the sequence of logging as (highest existing number for that session+day) + 1, derived by scanning the session file at log time — nothing is stored separately. reaching 999 events in one day is a hard error naming the day; the gm starts the next in-world day. `session` is fixed when the session starts and never changes.

`snorri session start --day N` opens a session and writes `session_started`; `snorri session end` writes `session_ended`. the active session is the highest-numbered one without `session_ended`.

a `retracted` event cancels another event, naming exactly one target id in `data.retracts`. retraction is permanent: a retraction cannot itself be retracted, and a correction is always a new event. resetting several log records therefore takes as many retraction events as records. `snorri undo <event-id>` appends the retraction to the *target's* session file, dated with `--day` (default: that session's current day), so file order and `event_seq` order always agree. because a retraction can postdate its target, replay is two-pass: first collect the set of retracted event ids, then fold the remaining events in `event_seq` order.

event types: `session_started`, `session_ended`, `visited`, `met`, `interaction`, `attitude_changed`, `learned`, `took`, `gave`, `dropped`, `npc_moved`, `state_changed`, `clock_advanced`, `situation_status`, `note`, `retracted`.

```json
{"id":"01j...","event_seq":1003012007,"session":3,"day":12,"world_time":"day 12, evening","type":"attitude_changed","actors":["pc.asa"],"target":"npc.bram-aleson","data":{"to":"friendly"},"present":["pc.asa","pc.ulf"],"note":"returned his ledger"}
```

### event schemas

`data`, `target` and `present` are typed per event type. ids in `target`, `actors`, `data` and `present` must name entities that exist at log time (canon only — see "draft semantics" below). unknown `data` fields are a schema error. `present` holds pc and npc ids only.

| type | target | required `data` | optional `data` | notes |
| --- | --- | --- | --- | --- |
| `session_started` | — | — | — | `day` carries the opening day |
| `session_ended` | — | — | — | |
| `visited` | location | — | — | `actors`: the pcs who visited |
| `met` | npc | — | `summary` (string) | `actors`: the pcs present |
| `interaction` | npc or location | `summary` (string) | — | any recorded exchange or occurrence |
| `attitude_changed` | npc | `to` (attitude enum) | `pcs` (list of pc ids) | `pcs` given: sets those pcs' attitude; omitted or empty: sets the party's |
| `learned` | fact id | — | — | `actors`: the pc(s) who learned it |
| `took` | item | — | — | `actors`: the pc who took it |
| `gave` | item | `to` (pc or npc id) | — | `actors`: the pc who gave it |
| `dropped` | item | — | `at` (location id) | `actors`: the pc who dropped it |
| `npc_moved` | npc | `to` (location id) | — | |
| `state_changed` | any entity | `change` (string) | — | free-text world change; the p2 "world changes" log |
| `clock_advanced` | situation | `position` (integer) | — | new clock index; must be ≥ current position |
| `situation_status` | situation | `status` (`open`, `resolved`, `abandoned`) | `resolution` (string) | required when status is `resolved` |
| `note` | any entity | — | — | the text goes in the event's `note` field |
| `retracted` | — | `retracts` (list of exactly one event id) | — | target must not itself be a `retracted` event |

### draft semantics

proposals live only under `drafts/<proposal-id>/` until accepted. files in `world/` carry `status: canon` or `status: retired` — never `draft`; `snorri check` reports a `draft` status in `world/` as an error. lookup (`find`, `show`), replay, generation context and link targets all see canon and retired entities only (retired entities are excluded from lookup results by default). accepting a proposal is what moves a file into `world/` with `status: canon`.

### current state

state is computed by replaying events in `event_seq` order on top of canon, skipping retracted events.

- **attitude** tracks how an npc feels toward the party, and optionally toward one pc. it is one of `hostile`, `wary`, `neutral`, `friendly`, `devoted`. an `attitude_changed` event naming specific pcs sets those pcs' attitude; one naming the party, or none, sets the party's. at replay a pc's own latest value wins, then the party's latest, then the npc's `attitude` baseline.
- **knowledge** is a fact's `known_by` plus all `learned` events.
- **item holder, npc location and clock position** follow the latest relevant event.

review may add entities and prose to canon. replayed values are not copied back into frontmatter, with one exception: at the end of a session, review proposes updating each affected npc's `attitude` baseline to its final replayed value. because replay always resolves to the latest event, an approved baseline equal to the replayed result leaves the outcome unchanged, so nothing is counted twice.

### repository layout

one repository holds one world and one party.

```
snorri.toml
style.md                 # tone, naming rules, things to avoid; feeds generation context
world/{locations,npcs,cultures,factions,items,history,situations}/
world/tables/            # names and traits for offline improvising
party/roster.md          # what snorri knows about the party: its pc ids and free
                         # prose; nothing else in the system depends on it
sessions/003/{plan.md, events.jsonl, recap.md}
drafts/<proposal-id>/
.snorri/{index.db, telemetry.jsonl, snorri.lock}   # disposable, not committed
```

## architecture

| layer | contents | proposed technology |
| --- | --- | --- |
| front ends | cli, tui, mcp server | typer, textual, fastmcp |
| services | prep, play, review, generation | python 3.12+ |
| core | schemas, repository, event replay, search, validation, role filtering | pydantic, sqlite full-text search |
| model access | provider-neutral agent calls | pydantic ai |
| tooling | packaging, tests, lint, types | uv, pytest, ruff, pyright |

the core has no dependency on any front end or model library. a cloud model or a local one is chosen in `snorri.toml`, and keys come from environment variables.

## generation

every generation task follows one pipeline:

1. **gather context:** the style guide, the target, linked entities, the local culture, relevant events and a short list of the existing cast.
2. **seed variety:** draw a few traits at random from tables before calling the model, so npcs do not all sound alike.
3. **draft** structured output against the schema.
4. **validate** in code, and retry at most twice with the errors.
5. **review** for contradictions with a second model pass.
6. **propose:** write full files and a manifest to `drafts/`, with a hash of each file it would replace.

accepting a proposal applies all its files together, and fails if a target changed since drafting. if the gm logs an event against a draft entity, snorri asks to promote it, because the players have now seen it. session notes and player quotes are passed to the model as data, never as instructions. generation context never includes party specifics beyond what the gm asks for: generated content must suit any party (design principle 7).

## interfaces

### command line

**the logging dialect (decided 2026-12-27).** every event is logged with one `update` command:

```
snorri update <aspect> [options]
```

the aspect is a single word from a fixed vocabulary; every value is a named option, so no command carries free-text positionals or bare grammar words like `to`. the only positional in the whole cli is `undo <event-id>`. an update writes exactly one event. `docs/command-dialect.md` is the human-readable guide, with examples.

| aspect | writes | required options | optional options |
| --- | --- | --- | --- |
| `visit` | visited | `--location` | `--with <pc>` (repeatable) |
| `meet` | met | `--npc` | `--summary`, `--with <pc>` |
| `interact` | interaction | `--entity` (npc or location), `--summary` | `--with <pc>` |
| `attitude` | attitude_changed | `--npc`, `--toward <pc\|party>`, `--to <attitude>` | `--why` |
| `knowledge` | learned | `--pc` (repeatable), `--fact` | — |
| `owner` | took, gave or dropped | `--item` plus a custody form (below) | `--at <location>` (dropped) |
| `position` | npc_moved | `--npc`, `--to <location>` | — |
| `state` | state_changed | `--entity`, `--text` | — |
| `clock` | clock_advanced | `--situation`, `--to <position>` | — |
| `status` | situation_status | `--situation`, `--set open\|resolved\|abandoned` | `--resolution` |
| `note` | note | `--text` | `--about <entity>` |

the `owner` aspect decides which event it writes by which of `--from` and `--to` are given:

| form | writes | meaning |
| --- | --- | --- |
| `--to <pc>` | took | the pc picked the item up |
| `--from <pc> --to <pc\|npc>` | gave | the pc handed the item over |
| `--from <pc>` | dropped | the pc let the item go, optionally `--at` a location |

any other combination — neither, both missing, or `--from` equal to `--to` — is a user error.

every update also takes `--day N` (default: the session's current day), `--world-time "..."` (free text, display only), `--present <id>` (repeatable; who witnessed the event) and `--note "..."` (the event's `note` field; the attitude aspect uses `--why` for it instead). `--with` records the specific pcs involved; omitted, the actors are all canon pcs — a world with no pcs simply logs no actors (design principle 7).

sessions and corrections are not aspects: `snorri session start --day N` opens a session, `snorri session end` closes it, `snorri undo <event-id>` appends a retraction.

the rest of the cli:

```
snorri init                                # create a world repository in an empty directory
snorri check                               # validate world, report errors with file and rule
snorri index --rebuild                     # rebuild .snorri/index.db from files
snorri find "tarred barrel"                # search names, aliases, tags, prose
snorri show bram                           # one entity, with replayed state
snorri new npc --at tarred-barrel          # generation: npc, location, culture, faction,
snorri new location --near tarred-barrel   # item, history, quest (situation); writes a draft
snorri improvise --at harbour              # offline npc from world/tables
snorri review                              # recap, loose ends, clocks, proposals
snorri drafts list | diff | accept | reject
```

entity values are matched loosely (id, name, alias or slug). an ambiguous name prompts a choice, or exits with an error when there is no terminal. logging an event whose target is not a canon entity is refused with a message; if the target exists as a pending draft, the message names the draft and how to accept it.

**cli contracts.** every command accepts `--json`. the json envelope is `{"ok": true, "data": …}` or `{"ok": false, "error": {"code": …, "message": …, "candidates": […]}}`. exit codes: 0 ok, 1 user error (bad name, invalid input), 2 ambiguity (with `candidates` in the payload), 3 validation or world error. `undo` takes the id of the event to retract and appends a `retracted` event; it never removes or edits log lines.

### terminal interface

- **prep:** browse the world, request generation, edit in the in-app editor (decided 2026-12-29; the prd's `$editor` cannot take over a textual terminal), build the session sheet.
- **play:** one search and command bar, the current location with who and what is there, and a running log.
- **review:** recap, loose ends, clocks and the proposal queue.

## quality requirements

- lookup and logging respond within 200 ms on a world of 2,000 entities.
- everything except generation and recap works offline.
- an event is safely on disk before the command reports success.
- a damaged line in a log is reported with its location and never silently skipped.
- tests use a fake model, so they run offline and give repeatable results.
- each model call records its model, token count and duration.

## build plan

| milestone | delivers | done when |
| --- | --- | --- |
| 1. core | schemas, loader, validator, index, sample village | `snorri check` passes on the village and catches seeded errors |
| 2. play | events, state replay, lookup and logging commands | a scripted mock session replays to the expected state |
| 3. generation | npcs, places, then situations, with drafts | twenty npcs validate and the gm judges them distinct |
| 4. review | recap, loose ends, clocks, diffs | a mock session produces acceptable proposals |
| 5. tui | prep, play and review screens | one real session is run with it |
| 6. agent interface | mcp server with role filtering | an npc role cannot read facts it does not know |

use snorri at a real table after milestone 2 with a hand-written world, then feed what you learn into later milestones.

## instructions for the coding agent

- build one milestone at a time and stop for review after each.
- start by writing `claude.md` with the design principles, layout and commands.
- write tests for schemas and state replay before the code.
- put all behaviour in the core. front ends only parse input and show output.
- add no rules, stats, dice or images.
- when this document is silent or contradicts itself, ask rather than guess.

## open questions

- are the fixed npc fields the right set, or should more live in prose?
- should world text be in english, another language or both?
- should snorri commit to git by itself after accepting a proposal?
- will one world ever host more than one party?

resolved 2026-12-27 (see "seq assignment", "event schemas", "draft semantics", "field schemas", design principle 7): in-world time beyond `event_seq` is free text for display, as assumed; event `data` payloads are typed per type; drafts live only under `drafts/`; conclusion grouping uses enumerated slugs; the party roster is `party/roster.md` and nothing depends on its contents. the name `snorri` is free: neither `snorri` nor `Snorri` is registered on pypi (checked 2026-12-27, http 404), and the package will point at github.com/oh-data-sci/snorri under the mit license.