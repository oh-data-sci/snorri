# snorri: architecture

> BMAD architecture artifact. derived from `_bmad-output/prd.md`.
> revision 2 (2026-12-27): folds in `reviews/architecture.md` resolutions b1–b3, m1–m11, mi1–mi8, n2. gm decisions recorded in prd ("seq assignment", "event schemas", "draft semantics", "field schemas").

## 1. context

snorri is a single-user, local-first CLI (later TUI and MCP server) for a game master to design, run and grow a tabletop world. the world lives in a git repository of markdown files; the tool is the only writer of generated content and only ever *appends* during play.

key constraints that shape the architecture:

- **offline at the table**: everything except generation and recap must work with no network and no model.
- **files are the truth**: the repository is the source of record; the search index (`.snorri/index.db`, sqlite fts5) is a disposable cache that can be deleted and rebuilt.
- **append-only play**: sessions write `events.jsonl`; current state = replay(canon, events), two-pass over retracted events.
- **model-proposes, gm-decides**: all generation output lands in `drafts/` as proposals; nothing becomes canon without an explicit accept. drafts never live in `world/` (prd "draft semantics").
- **one core, several front ends**: cli, tui and mcp server are thin adapters over the same core services. front ends import core *types* but contain no behaviour; all behaviour lives in services/core.

**concurrency assumption:** one snorri process writes at a time. a lockfile `.snorri/snorri.lock` is held for the duration of any command that writes (events, accept, index rebuild); a second process exits with code 1 and a message naming the holder. reads never take the lock. external git operations by the gm are the gm's business; snorri neither commits nor stashes (open question in prd).

## 2. layers and technology

| layer | contents | technology |
| --- | --- | --- |
| front ends | cli, tui, mcp server | typer, textual, fastmcp |
| services | prep, play, review, generation | python 3.12+ |
| core | schemas, repository, event replay, search, validation, role filtering | pydantic, sqlite fts5 |
| model access | provider-neutral agent calls | pydantic ai |
| tooling | packaging, tests, lint, types | uv, pytest, ruff, pyright |

dependency rule (strict): `frontends → services → core`; `core → (pydantic, stdlib, sqlite)`. the mcp server exposes **services**, not core directly, for parity with cli and tui. model access sits beside services and is injected, so core and tests never import a provider.

the core has no dependency on any front end or model library. the model provider (cloud or local) is chosen in `snorri.toml`; keys come from environment variables only.

## 3. components

### 3.1 core

- **schemas** (`core/schemas/`): pydantic models for the eight entity types, `fact`, the per-type event schemas (prd "event schemas" is authoritative), `snorri.toml` config, and the draft manifest. ids are typed entity-id references checked at validation time. unknown `data` fields in events are schema errors.
- **repository** (`core/repo/`): loads `world/`, `party/`, `sessions/`, `drafts/`, `snorri.toml`, `style.md`. `style.md` feeds generation context; `party/` holds the pc roster (pcs also exist as entities in `world/`). enforces layout, including: `world/` files must have `status: canon | retired`; a `draft` status there is a `check` error (prd "draft semantics").
- **events** (`core/events/`): append-only `events.jsonl` per session. assigns `event_seq` per prd "seq assignment": `1` + session(3) + day(3) + counter(3); day entered explicitly per logging command (`--day`, default = session's current day = day of latest event, else the `session start` day); counter = max existing counter for the (session, day) prefix + 1, derived by scanning the session file at log time; hard error at 999. sessions cap at 999, days at 365. ulid ids. fsync of file *and* parent directory before the command reports success. a damaged jsonl line is reported with file:line and never skipped silently. readers dispatch on the seq version prefix (currently `1`); unknown prefix is a version error, not a crash (migration hook; full migration tooling deferred).
- **replay** (`core/replay/`): two-pass, pure: (1) collect the set of retracted event ids (`retracted` events' `data.retracts`); (2) fold remaining events in `event_seq` order over canon — attitude (pc latest > party latest > baseline), knowledge (`known_by` + `learned`), item holder, npc location, situation clock position, situation status. no side effects; per-process memoization only.
- **validation** (`core/validate/`): `snorri check` rules — broken links, duplicate ids, schema errors, reused names, `status: draft` in `world/`, malformed conclusion slugs, clue conclusions not in `conclusions`, situation rules (≥3 clues per conclusion, distinct `found_at` locations), retraction rules (`data.retracts` holds exactly one id; a `retracted` event cannot itself be retracted). all rule-based, no model.
- **search** (`core/search/`): sqlite fts5 with the **trigram tokenizer** over names, aliases, tags and prose, plus a ranked edit-distance post-filter for typo tolerance (plain fts5 does not do fuzzy; trigram gives substring/typo-ish recall). index rows store (path, mtime, size); every read command checks for drift and incrementally reindexes changed files before querying (target ≪200 ms); `snorri index --rebuild` forces a full rebuild. index lives in `.snorri/index.db`, never committed. a golden typo-query test set runs against the sample village from milestone 1.
- **roles** (`core/roles/`): a pure filter over *replayed, role-scoped state* — input: canon + events + role (gm, npc id, pc id). respects fact `truth`/`known_by` **plus `learned` events** (replay-derived knowledge), so an npc role can only read what it has learned. known limitation: prose is not filterable; secrets must be modelled as facts (prd "entities") — documented, not enforced.

### 3.2 services

- **prep service**: entity create/edit/retire/link; session sheet assembly (w6). entity lifecycle commands (`new`, `edit`, `retire`, `link`) operate on canon files directly — these are gm edits, not events.
- **play service**: one-command logging (prd "command line" table: visit, met, interact, trust, learned, took, give, drop, move, change, clock, status, note, undo) and lookup (find/show). the play service loads replayed state (memoized per command) *before* appending, so write-path rules can consult it: unique-item refusal (p5) checks the replayed current holder and errors with who has it. events may only target **canon** entities; targeting a draft id is refused with a message naming the pending draft and how to accept it (m1). `clock_advanced` positions must not decrease. canon `item.holder` is documentation-only at draft/creation time; the authoritative holder is replayed state — review never rewrites it except via the approved attitude-baseline flow, which does not touch items.
- **review service**: recap drafting, loose-end detection (matches situation `conclusions` slugs exactly), clock-advance proposals, end-of-session attitude baseline proposals, proposal diffing. retraction of `session_ended` (undo) does not affect already-proposed baselines — baselines are proposals, and accepting one is idempotent against replay (d2).
- **generation service**: six-step pipeline (gather context incl. `style.md` → seed variety from `world/tables/` → draft structured output → validate with ≤2 retries → contradiction review pass → propose). proposals write to `drafts/<proposal-id>/` only: full files (with `status: canon` pre-set — accept is what moves them in) plus `manifest.yaml`:

  ```yaml
  proposal: 20261227-tarred-barrel-npcs
  created: 2026-12-27T14:03:00Z
  files:
    - path: world/npcs/bram-aleson.md   # target path in the repo
      action: create                    # or replace
      expected_sha256: <hash of current content, or null for create>
      new_sha256: <hash of proposed content>
  ```

  accept is all-or-nothing at the application level: verify **all** `expected_sha256` against current disk content → write **all** files → move the proposal directory to `drafts/.accepted/<id>/` (reject moves to `drafts/.rejected/<id>/`). any hash mismatch aborts before any write, reporting which file drifted. no partial writes; "atomic" here means this verify-then-write-all protocol, not a filesystem guarantee. session notes and player quotes are passed to the model as data, never as instructions.

### 3.3 model access

- provider-neutral wrapper over pydantic ai; model selection and parameters from `snorri.toml`, secrets from env.
- every call records model, token count and duration to `.snorri/telemetry.jsonl` (not committed).
- a **fake model** implements the same interface for tests: offline, deterministic, scripted outputs.

`snorri.toml` keys (initial set):

```toml
[world]
name = "..."
[model]
provider = "anthropic"        # or "openai", "google", "ollama", ...
model = "claude-..."          # provider-specific id
[paths]                       # optional overrides, defaults per repository layout
```

### 3.4 front ends

- **cli** (typer): the command table in prd "command line" is authoritative — one row per event type, plus init/check/index/find/show/new/improvise/session/review/drafts. every command accepts `--json`; envelope and exit codes per prd "cli contracts" (0 ok / 1 user error / 2 ambiguity with candidates / 3 validation). loose name matching; ambiguity prompts interactively or errors without a terminal.
- **tui** (textual): prep, play and review screens over the same services; consumes the same json-level operations, never core internals.
- **mcp server** (fastmcp, later): exposes service operations with role-filtered reads.

## 4. data architecture

### 4.1 canonical world files

one entity per markdown file with yaml frontmatter under `world/<type>/`. ids (`npc.bram-aleson`) are immutable; `status` is `canon | retired` — `draft` in `world/` is a `check` error. draft content lives only under `drafts/<proposal-id>/` until accepted. secrets/rumours are `facts` (`truth`, `known_by`); everything else is prose. see prd "data model" and "field schemas" for the authoritative field tables, including situation `conclusions` (enumerated slugs; clues may only reference them).

### 4.2 event log

append-only `sessions/NNN/events.jsonl`. each line: `id` (ulid), `event_seq`, `session`, `day`, `ts`, `world_time` (display only), `type`, `actors`, `target`, `data`, `present`, `note`. per-type `data`/`target`/`present` contracts: prd "event schemas". seq assignment, day rules and undo placement: prd "seq assignment". readers dispatch on the seq version prefix; format changes bump it and keep old readers' data readable via defaults for newly-optional fields (minimal migration policy; tooling deferred).

### 4.3 repository layout

```
snorri.toml
style.md
world/{locations,npcs,cultures,factions,items,history,situations}/
world/tables/
party/
sessions/003/{plan.md, events.jsonl, recap.md}
drafts/<proposal-id>/            # incl. manifest.yaml
drafts/.accepted/  drafts/.rejected/
.snorri/{index.db, telemetry.jsonl, snorri.lock}   # disposable, not committed
```

one repository = one world = one party. `snorri init` creates exactly this skeleton (minus sessions/drafts content) in an empty directory and writes a starter `snorri.toml` and `style.md`.

## 5. key design decisions

| # | decision | rationale / alternatives rejected |
| --- | --- | --- |
| d1 | markdown+yaml files as source of truth; sqlite only as rebuildable index | git-native, human-editable, no lock-in |
| d2 | state = two-pass replay(canon, events); replayed values never copied back except approved attitude baselines | play cannot corrupt canon; baseline approval is idempotent |
| d3 | `event_seq` as versioned decimal order key; day explicit per event, counter auto-derived by scanning | unambiguous total order without a database; wrong seqs would be permanent, so rules are pinned (prd "seq assignment") |
| d4 | retraction-only corrections, exactly one target, never retracting a retraction | append-only auditability; no destructive log edits |
| d5 | all generation through `drafts/` with manifest + verify-then-write-all accept | gm approval gate; stale-draft detection; no drafts in `world/` |
| d6 | core free of front-end and model imports; model injected; mcp exposes services | testability with fake model; cli/tui/mcp parity |
| d7 | validation rules in code, not model | principle 4; deterministic, offline |
| d8 | fsync file + parent dir before command success; single-writer lockfile | crash-safety claims hold under the stated concurrency model |
| d9 | trigram fts5 + ranked post-filter for typo tolerance | plain fts5 cannot do fuzzy; golden typo tests gate milestone 1 |
| d10 | roles filter replayed state, not frontmatter | knowledge includes `learned` events; frontmatter-only filtering would fail milestone 6 |

## 6. quality requirements → design responses

| requirement | response |
| --- | --- |
| 200 ms lookup/logging on 2,000 entities | in-memory entity cache + trigram fts index with incremental reindex; replay memoized per process; benchmark lands in milestone 2 tests |
| offline except generation/recap | core never imports a provider; model access injected; fake model in tests |
| event on disk before success | fsync file + dir before returning; lockfile prevents interleaved writers |
| damaged log line reported, never skipped | strict jsonl reader raises with file:line context |
| repeatable offline tests | fake model; fixtures for sample village and mock sessions; golden typo-query set |
| model call telemetry | `.snorri/telemetry.jsonl`: model, tokens, duration per call |

## 7. testing strategy

- tests for schemas and state replay written **before** the implementation (per prd instructions).
- milestone 1: `snorri check` passes on the sample village and catches seeded errors; golden typo-query set passes against the village; seq-assignment rule tests (day bounds, counter derivation, 999 overflow, undo placement).
- milestone 2: scripted mock session replays to the expected state (golden-state assertions); 200 ms benchmark on a 2,000-entity world.
- milestone 3: twenty generated npcs validate; distinctness judged by the gm (manual gate); accept/abort-on-drift tests for the manifest protocol.
- lint/type gates: ruff + pyright clean in ci from milestone 1.

## 8. risks and open questions

- **name availability**: `snorri` as pypi package and command name is unchecked; verify before packaging so a rename never leaks into imports or config.
- **distinctness of generated npcs** is a human judgement; seed-variety and the contradiction pass mitigate but cannot guarantee it.
- **replay performance** at 2,000 entities is unproven until milestone 2 benchmarks land.
- **prose secrets leak through role filtering** by design; the mitigation is modelling secrets as facts, enforced socially not technically.
- **event-format migration**: the version-prefix dispatch hook exists from milestone 2; full migration tooling is deferred until a format change actually forces it.
- prd open questions still stand: npc field set vs prose, world language(s), auto git-commit after accept, multi-party worlds, package name.