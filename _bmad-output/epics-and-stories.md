# snorri: epics and stories

> BMAD epics-and-stories artifact. Derived from the prd build plan (milestones 1–6) and `_bmad-output/prd.md`.
> Story ids are stable. each story traces to prd requirement ids and architecture decisions (d*).
> Build order: one milestone at a time, stop for review after each (prd "instructions for the coding agent").

## epic map

| epic | milestone | delivers | done when (prd) |
| --- | --- | --- | --- |
| e1 core foundations | 1 | schemas, loader, validator, index, sample village | `snorri check` passes on the village and catches seeded errors |
| e2 play | 2 | events, state replay, lookup and logging commands | a scripted mock session replays to the expected state |
| e3 generation | 3 | npcs, places, situations, drafts | twenty npcs validate and the gm judges them distinct |
| e4 review | 4 | recap, loose ends, clocks, diffs | a mock session produces acceptable proposals |
| e5 tui | 5 | prep, play and review screens | one real session is run with it |
| e6 agent interface | 6 | mcp server with role filtering | an npc role cannot read facts it does not know |

cross-cutting: after e2, run snorri at a real table with a hand-written world; feed findings into e3+.

---

## epic e1: core foundations (milestone 1)

### s1.1 — project scaffold and working agreements

- uv project, python 3.12+, ruff, pyright, pytest wired in ci.
- write `claude.md` capturing design principles, repository layout and commands.
- package lays out `core/`, `services/`, front ends as empty adapters; core imports nothing from front ends or model libs (d6).
- **traces:** prd instructions; arch §2.

### s1.2 — entity and event schemas (tests first)

- pydantic models for all eight entity types, `fact`, field-schema table from prd (typed ids, attitude enum, situation `conclusions` slugs, actors/hooks/clues/clock/resolutions).
- per-type event models per prd "event schemas": `data`, `target`, `present` contracts for all 16 types; unknown `data` fields are errors.
- `event_seq` model + assignment per prd "seq assignment" (day explicit ≤365, counter auto-derived, 999 overflow error, undo placement).
- yaml frontmatter + prose body round-trips to and from the model without loss.
- tests written before implementation (prd instruction).
- **traces:** w1; prd "data model", "field schemas", "event schemas", "seq assignment".

### s1.3 — repository loader and entity lifecycle

- load `world/`, `party/`, `sessions/`, `drafts/`, `snorri.toml`, `style.md` per layout (arch §4.3).
- immutable ids enforced; `status` is `canon | retired`; a `draft` status in `world/` is a `check` error (b3 / prd "draft semantics").
- entity lifecycle operations in core + cli: create, edit, retire, link (w1 "by hand or through snorri"; review finding r2).
- **traces:** w1; arch d1.

### s1.4 — validator (`snorri check`)

- rules: broken links, duplicate ids, schema errors, reused names, `status: draft` in `world/`, malformed conclusion slugs, clue conclusions not in `conclusions`, situation rules (≥3 clues per conclusion, distinct `found_at` locations), retraction rules — all in code, no model (d7).
- error output names file, entity and rule.
- **traces:** w2; prd "field schemas", "situations"; arch §3.1.

### s1.5 — search index

- sqlite fts5 **trigram tokenizer** index over names, aliases, tags, prose + ranked post-filter for typo tolerance (d9); disposable `.snorri/index.db`; incremental reindex on drift (path/mtime/size) + `snorri index --rebuild`.
- golden typo-query test set against the sample village.
- **traces:** p1 (foundation); arch d1, d9.

### s1.6 — sample village fixture

- hand-written sample world (village) with all entity types, valid and seeded-error variants.
- **acceptance:** `snorri check` passes on the valid village and catches every seeded error; the golden typo-query set passes.
- **traces:** prd milestone 1 done-when.

### s1.7 — `snorri init` (review finding r1)

- `snorri init` creates the full repository skeleton in an empty directory: `snorri.toml` (starter keys per arch §3.3), `style.md`, all `world/` type dirs + `world/tables/`, `party/`, `sessions/`, `drafts/` (+ `.accepted`/`.rejected`), `.snorri/`, `.gitignore` covering `.snorri/`.
- refuses to run in a non-empty directory without `--force`; idempotent error if a world already exists.
- **acceptance:** `snorri init && snorri check` passes on the fresh skeleton.
- **traces:** prd "command line"; arch §4.3.

---

## epic e2: play (milestone 2)

### s2.1 — event model and writer

- `events.jsonl` schema (ulid, `event_seq`, ts, session, world_time, type, actors, target, data, present, note); all sixteen event types.
- `event_seq` assignment: `1` + session(3) + day(3) + counter(3); day from `snorri session start --day N`; counter per session per day (d3).
- fsync before success; damaged line reported with file:line, never skipped (d8).
- `snorri session start --day N` / `snorri session end`.
- **traces:** p2; prd "events"; arch §4.2.

### s2.2 — logging commands (`update <aspect>` dialect)

- one aspect per kind of record, every value a named option (prd draft 0.4 "command line", `docs/command-dialect.md`): `visit`, `meet`, `interact`, `attitude`, `knowledge`, `owner` (took/gave/dropped custody forms), `position`, `state`, `clock`, `status`, `note` (p2, p3, p4).
- loose name matching (id/name/alias/slug); ambiguity prompts or exits 2 with candidates; targets must be canon entities (draft targets are named with how to accept).
- unique-item guard: refuse second collection, report current holder (p5).
- **traces:** p2, p3, p4, p5; prd "command line" (draft 0.4).

### s2.3 — state replay (tests first)

- pure replay over canon skipping retracted events; attitude resolution (pc latest > party latest > baseline), knowledge (`known_by` + `learned`), item holder, npc location, clock position.
- golden-state tests before implementation (prd instruction).
- **traces:** prd "current state"; arch d2.

### s2.4 — retraction and undo

- `snorri undo <event-id>` appends `retracted` naming target in `data.retracts`; permanent; corrections are new events; multiple records need multiple retractions (p6).
- **traces:** p6; prd "events"; arch d4.

### s2.5 — lookup commands

- `snorri find "tarred barrel"` and `snorri show bram` over the fts index; name/alias/tag/free text; typo tolerance; loose matching; ambiguity prompts or errors without a terminal; `--json` on every read (p1).
- **traces:** p1; prd "command line".

### s2.6 — mock session acceptance test

- scripted mock session (visit, met, trust, learned, took, undo) replays to the expected state.
- **acceptance (milestone 2 done-when):** the mock session replays to the expected state; 200 ms lookup/logging on a 2,000-entity benchmark world.
- **traces:** prd milestone 2 done-when; quality requirements.

---

## epic e3: generation (milestone 3)

### s3.1 — model access layer

- pydantic-ai wrapper; provider from `snorri.toml`, keys from env; telemetry (model, tokens, duration) per call; fake model implementing the same interface for tests.
- **traces:** prd "model access", quality requirements; arch §3.3.

### s3.2 — generation pipeline

- six steps: gather context → seed variety from `world/tables/` → draft against schema → validate with ≤2 retries → contradiction review pass → propose.
- `drafts/<proposal-id>/` with full files + manifest incl. hash of each replaced file; atomic accept; fail on hash mismatch; promote-on-log for draft entities; player quotes passed as data, never instructions (d5).
- **traces:** prd "generation"; arch §3.2.

### s3.3 — npc generation

- generate npcs fitting a location and culture, differing from the existing cast (distinctness seeded + checked).
- `snorri new npc --at tarred-barrel`.
- **acceptance:** twenty npcs validate and the gm judges them distinct (manual gate).
- **traces:** w3; prd milestone 3 done-when.

### s3.4 — place/culture/item/history generation

- `snorri new` variants for locations, cultures, items and history, linked to what exists.
- **traces:** w4.

### s3.5 — situation generation

- main and side situations for a chosen area: actors with goals, hooks, clues (≥3 per conclusion at distinct locations — validated), clock, optional resolutions; no forced resolution.
- `snorri new quest --near harbour --side`.
- **traces:** w5; prd "situations".

### s3.6 — drafts workflow commands

- `snorri drafts list | diff | accept | reject`; diff shows proposed canon changes for accept/edit/reject (r4 groundwork).
- **traces:** r4; prd "command line".

### s3.7 — offline improvisation (stretch, s-priority)

- `snorri improvise --at harbour`: named npc with three traits from `world/tables/`, instant and offline (p7).
- **traces:** p7.

---

## epic e4: review (milestone 4)

### s4.1 — recap drafting

- `snorri review` drafts a recap from the session log into `sessions/NNN/recap.md` (r1).
- **traces:** r1.

### s4.2 — loose ends and thin spots

- list loose ends (open situations, unfinished threads) and thinly described entities near where the party is heading (r2).
- **traces:** r2.

### s4.3 — clock proposals

- propose clock advances for neglected situations via `clock_advanced`/`situation_status` proposals (r3).
- **traces:** r3.

### s4.4 — proposal diffs and attitude baselines

- present all proposed changes as diffs to accept, edit or reject (r4).
- end-of-session: propose updating each affected npc's `attitude` baseline to its final replayed value; idempotent by construction (d2).
- **acceptance (milestone 4 done-when):** a mock session produces acceptable proposals.
- **traces:** r4; prd "current state".

### s4.5 — session sheet and contradiction check (s-priority)

- session sheet: likely places, people, open threads and clocks (w6).
- `snorri check`-adjacent contradiction pass for new drafts against canon (w7, builds on generation step 5).
- **traces:** w6, w7.

---

## epic e5: tui (milestone 5)

### s5.1 — prep screen

- browse the world, request generation, edit in `$editor`, build the session sheet.
- **traces:** prd "terminal interface".

### s5.2 — play screen

- one search and command bar; current location with who and what is there; running log.
- **traces:** prd "terminal interface"; p1, p2.

### s5.3 — review screen

- recap, loose ends, clocks and the proposal queue.
- **acceptance (milestone 5 done-when):** one real session is run with it.
- **traces:** prd "terminal interface"; milestone 5 done-when.

---

## epic e6: agent interface (milestone 6)

### s6.1 — role-filtered reads

- filter every read by role: gm, a given npc, or a given pc; npc role cannot read facts it does not know (`truth`/`known_by` respected).
- **traces:** a1; prd "current state".

### s6.2 — mcp server

- `fastmcp` server exposing core operations with role filtering.
- **acceptance (milestone 6 done-when):** an npc role cannot read facts it does not know.
- **traces:** a2.