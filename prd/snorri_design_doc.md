# snorri: product requirements and design
draft 0.2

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

common fields: `id`, `type`, `name`, `aliases`, `tags`, `status` (`draft`, `canon` or `retired`), `links` (each a relation and a target id) and `facts`. ids look like `npc.bram-aleson` and never change, even when the name does.

| type | extra fields |
| --- | --- |
| location | `parent`, `culture` |
| npc | `location`, `culture`, `attitude`, `wants`, `fears`, `voice`, `quirk`, `will_not` |
| pc | `player` |
| item | `unique` (default true), `holder` |
| history | `when` |
| situation | `scale` (`main` or `side`), `actors` with goals, `hooks`, `clues`, `clock`, `resolutions` |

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
| situation | `actors` | list of `{actor: npc or faction id, goal: string}` | at least one actor |
| situation | `hooks` | list of strings | how the situation reaches the party |
| situation | `clues` | list of `{text: string, conclusion: string, found_at: location id}` | `conclusion` names the conclusion the clue supports |
| situation | `clock` | non-empty list of strings | ordered steps that happen if nobody intervenes; position is event-derived |
| situation | `resolutions` | list of strings | known possible outcomes; optional, none preferred or required |

`snorri check` enforces the situation rules from code: every situation has at least three clues per `conclusion`, and clues supporting the same conclusion are found at different locations.

### situations

a situation describes a problem and the people in it, not a script. a mystery needs at least three clues per conclusion, found in different places; `snorri check` enforces this. the `clock` is an ordered list of what happens if nobody intervenes. no resolution is required or preferred.

### events

each session has an append-only `events.jsonl`. every event has `event_seq`, `id` (a ulid), `ts`, `session`, `world_time`, `type`, `actors`, `target`, `data`, `present` (who witnessed it) and `note`.

`event_seq` gives the log an unambiguous total order and is the only sort key replay uses. it is a ten digit integer: a leading `1` (the format version), then three three digit fields — session number, in-world day, and the number of the event logged that day — so `1003012007` is session 3, day 12, the 7th event logged that day. snorri assigns it when the event is logged: the day comes from `snorri session start --day N`, and the counter advances per session per day. `world_time` remains free text for display only.

a `retracted` event cancels another event, naming it in `data.retracts`. retraction is permanent: a retraction cannot itself be retracted, and a correction is always a new event. resetting several log records therefore takes as many retraction events as records.

event types: `session_started`, `session_ended`, `visited`, `met`, `interaction`, `attitude_changed`, `learned`, `took`, `gave`, `dropped`, `npc_moved`, `state_changed`, `clock_advanced`, `situation_status`, `note`, `retracted`.

```json
{"id":"01j...","event_seq":1003012007,"session":3,"world_time":"day 12, evening","type":"attitude_changed","actors":["pc.asa"],"target":"npc.bram-aleson","data":{"to":"friendly"},"present":["pc.asa","pc.ulf"],"note":"returned his ledger"}
```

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
style.md                 # tone, naming rules, things to avoid
world/{locations,npcs,cultures,factions,items,history,situations}/
world/tables/            # names and traits for offline improvising
party/
sessions/003/{plan.md, events.jsonl, recap.md}
drafts/<proposal-id>/
.snorri/index.db         # disposable, not committed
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

accepting a proposal applies all its files together, and fails if a target changed since drafting. if the gm logs an event against a draft entity, snorri asks to promote it, because the players have now seen it. session notes and player quotes are passed to the model as data, never as instructions.

## interfaces

### command line

```
snorri init
snorri check
snorri find "tarred barrel"
snorri show bram
snorri new npc --at tarred-barrel
snorri new quest --near harbour --side
snorri improvise --at harbour
snorri session start --day 14 | end
snorri visit tarred-barrel
snorri met bram --summary "haggled over a room"
snorri trust bram asa friendly --why "returned the ledger"
snorri trust bram party friendly --why "saved the cellar"
snorri learned asa fact.cellar-smuggling
snorri took asa silver-key
snorri undo 01j...
snorri review
snorri drafts list | diff | accept | reject
```

`undo` takes the id of the event to retract and appends a `retracted` event; it never removes or edits log lines. names are matched loosely. an ambiguous name prompts a choice, or exits with an error when there is no terminal. every read command accepts `--json`.

### terminal interface

- **prep:** browse the world, request generation, edit in `$editor`, build the session sheet.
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
- how should in-world time work beyond what `event_seq` needs: free text for display, as assumed here, or a calendar?
- will one world ever host more than one party?
- is the name `snorri` free as a package and command name? this has not been checked.
