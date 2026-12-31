# snorri: sprint status

> BMAD sprint-status artifact. Tracks epic/story progress. update as work lands.
> rule from prd: build one milestone at a time and stop for review after each.

## current focus

- **milestone:** 6 — agent interface (epic e6): 🔵 **in progress, started 2026-12-30** (maintainer approved starting it; done condition: an npc role cannot read facts it does not know).
- **sprint goal:** an mcp server with role-filtered reads.
- **milestone 1:** ✅ complete and approved 2026-12-27.
- **milestone 2:** ✅ complete 2026-12-27, approved.
- **milestone 3:** ✅ complete 2026-12-28, approved ("build next milestone").
- **milestone 4:** ✅ complete 2026-12-28, approved 2026-12-29 ("implement the next milestone").
- **milestone 5:** ✅ complete 2026-12-29, approved 2026-12-30 ("review passed"); real-session evidence committed as `examples/village/sessions/001`.
- **milestone 6:** 🔵 in progress — do not stop early; the done condition is the role-filter gate.
- **✅ logging dialect pinned (2026-12-27, gm):** the ad-hoc command list is replaced by the `update <aspect>` dialect — one `update` verb, fixed aspect vocabulary, every value a named option, no free-text positionals (only `undo <event-id>`). prd bumped to draft 0.4; guide in `docs/command-dialect.md`. see decisions log.

## milestone dashboard

| milestone | epic | status | done when |
| --- | --- | --- | --- |
| 1 core | e1 | ✅ done | `snorri check` passes on village, catches seeded errors ✅ |
| 2 play | e2 | ✅ done | mock session replays to expected state ✅ |
| 3 generation | e3 | ✅ done, approved 2026-12-28 | twenty npcs validate, gm judges distinct ✅ |
| 4 review | e4 | ✅ done, approved 2026-12-29 | mock session produces acceptable proposals ✅ |
| 5 tui | e5 | ✅ done, approved 2026-12-30 | one real session run with it ✅ (session 001) |
| 6 agent interface | e6 | 🔵 in progress | npc role cannot read unknown facts |

## sprint 1 — stories (epic e1)

| story | title | priority | status | notes |
| --- | --- | --- | --- | --- |
| s1.1 | project scaffold and working agreements | m | ✅ done | uv project, ruff/pyright-strict/pytest wired; `claude.md` written |
| s1.2 | entity and event schemas (tests first) | m | ✅ done | 8 entity types + 16 event types, seq assignment, ulid, frontmatter round-trip; tests first (commit `1613f4c`) |
| s1.3 | repository loader and entity lifecycle | m | ✅ done | `load_world` collects issues; create/edit/retire/link cli; ids immutable (commit `ab83412`) |
| s1.4 | validator `snorri check` | m | ✅ done | all w2 rules in code; exit 0/1/3; json envelope (commit `a3572c8`) |
| s1.5 | search index (trigram fts5) | m | ✅ done | fts5 trigram + edit-distance post-filter; incremental sync; `snorri index --rebuild`; 26 golden typo queries (commit `981bd7a`) |
| s1.6 | sample village fixture + acceptance | m | ✅ done | `examples/village/` (13 entities); acceptance tests in `tests/test_village.py` |
| s1.7 | `snorri init` | m | ✅ done | creates full skeleton per arch §4.3; acceptance "`init && check` passes" verified in `tests/test_village.py::test_init_then_check_passes` |

status legend: ⚪ ready · 🔵 in progress · 🟣 review · ✅ done · ⛔ blocked

## sprint 2 — stories (epic e2)

| story | title | priority | status | notes |
| --- | --- | --- | --- | --- |
| s2.1 | event model and writer | m | ✅ done | `core/events.py`: session start/end, append with scan-based seq + fsync, damaged-line errors (file:line); `snorri session start/end`; `check` reports event-log damage (commit pending) |
| s2.2 | logging commands (`update <aspect>` dialect) | m | ✅ done | `core/resolve.py` (loose names, ambiguity, draft hints) + `services/play.py` (custody forms, party-actor default, unique/clock guards) + 11 `snorri update` subcommands; exit 2 + candidates on ambiguity |
| s2.3 | state replay (tests first) | m | ✅ done | `core/replay.py`: pure two-pass replay; attitude (pc > party > baseline), knowledge, holder, npc location, clock, situation status, party location; 15 golden-state tests |
| s2.4 | retraction and undo | m | ✅ done | `retract_event` + `snorri undo <event-id>`; permanent, target's session file, `--day` placement; refuses retracting retractions and double retractions |
| s2.5 | lookup commands | m | ✅ done | `snorri find` over the fts index (retired excluded by default, `--retired` to include) + `snorri show <reference>` with replayed state slice (attitude, location, holder, clock, status, fact knowers); ambiguity exits 2 with candidates |
| s2.6 | mock session acceptance test | m | ✅ done | `tests/test_acceptance.py`: scripted two-session mock session (visit, met, attitude, learned, took, gave, undo) replays to the expected state; 2,000-entity benchmark — steady state ≤57 ms, cold load ~260 ms (see decisions log) |

## sprint 3 — stories (epic e3)

| story | title | priority | status | notes |
| --- | --- | --- | --- | --- |
| s3.1 | model access layer | m | ✅ done | `model_access/`: provider-neutral `ModelClient` protocol, pydantic-ai client (telemetry per call, `ModelCallError` wrapping), `FakeClient` offline double; `[model]` config incl. optional `base_url` (commit `9e22c0e`) |
| s3.2 | generation pipeline | m | ✅ done | `core/drafts.py` (proposal storage, manifest with sha256 of replaced files, atomic accept, drift abort) + `core/tables.py` + `services/generation.py` six-step pipeline with ≤2 validation retries and a review pass; promote-on-log in `snorri update` (commits `1be51d0`, `607d899`) |
| s3.3 | npc generation | m | ✅ done | `snorri new npc --at LOC --count N`; twenty fake-model npcs validate and accept in `tests/test_generation.py`. **manual gate passed 2026-12-28:** twenty real-model npcs (local qwen4) validated, accepted atomically, `snorri check` valid, gm judged them distinct (commit `ffbff6f` added batch-awareness after run 1 showed intra-batch name collisions) |
| s3.4 | place/culture/item/history generation | m | ✅ done | kind registry grows location (anchor defaults parent + culture), culture, faction, item (never a holder, invariant 6) and history (free-text `when`); `snorri new location --near`, `new culture|faction|item|history --at`, each `--count` (commit `e1f60ba`) |
| s3.5 | situation generation | m | ✅ done | `snorri new quest --near LOC [--side]`; situation schema (conclusions, actors, clues, clock, optional resolutions); scale required; entity rules run in the validation step (commit `96d4c50`) |
| s3.6 | drafts workflow commands | m | ✅ done | `snorri drafts list \| diff \| accept \| reject` over the s3.2 core; diff marks stale targets; accept verify-then-write-all, drift aborts naming the file; archives under `drafts/.accepted/` / `.rejected/` (commit `4bb355b`) |
| s3.7 | offline improvisation | s | ✅ done | `snorri improvise [--at LOC] [--seed N]`: name from name sections, ≤3 traits from the rest, prints only; tables: a bullet line is one item whole (comma fix); village gains `world/tables/traits.md` (commit `4954016`) |

## sprint 4 — stories (epic e4)

| story | title | priority | status | notes |
| --- | --- | --- | --- | --- |
| s4.1 | recap drafting | m | ✅ done | `snorri review` drafts a recap from the session log into `sessions/NNN/recap.md` (r1); model-backed, staged as a proposal file; skipped with a note when `[model]` is unset (commit `55e64b4`) |
| s4.2 | loose ends and thin spots | s | ✅ done | open situations with clock standing + thinly described entities near the party's latest visit (r2); computed in code, report output (threads in `--json`) |
| s4.3 | clock proposals | s | ✅ done | neglected open situations get a proposed `clock_advanced` (position+1) via the manifest `events:` block; a clock at its final step is flagged instead; accept verifies event targets and clock-forward before appending; a clock at its last step is called out whether the session moved it there or not |
| s4.4 | proposal diffs and attitude baselines | m | ✅ done | party-level attitude changes propose a baseline update (read_document → set attitude → dumps_document, body and unknown fields preserved); per-pc and retracted changes propose nothing; accept leaves replay unchanged and is idempotent. diffs cover files and events (r4). **milestone gate: a scripted mock session reviews, accepts, and the world stays valid** |
| s4.5 | session sheet and contradiction check | s | ⏸ deferred | w6/w7 stretch; not in the milestone-4 deliverable line ("recap, loose ends, clocks, diffs") — deferred per prd "s should follow"; noted for the tui milestone. **session sheet half shipped in s5.1 (prep screen); the w7 contradiction pass stays deferred.** |

## sprint 5 — stories (epic e5)

| story | title | priority | status | notes |
| --- | --- | --- | --- | --- |
| s5.1 | prep screen | m | ✅ done | world browsing, in-app editor modal (not `$editor` — gm decision: a textual app cannot hand the terminal to an external process), improvise, generation requests, session sheet (commit `8aa19bf`) |
| s5.2 | play screen | m | ✅ done | find bar + search modal, command bar speaking the cli dialect, running log, entity modal. **polish after the first live session (commit `065347b`):** tab completes commands/aspects/options/values, ↑/↓ recall submitted lines including refused ones, live syntax-hint line; `RowKey.value` fix in all three screens; generation rules demand committed surface detail (npc looks and voice, location sights/sounds/smells, culture looks) |
| s5.3 | review screen | m | ✅ done | review run, proposal queue, accept/reject workflow (commit `8aa19bf`). **milestone gate passed 2026-12-30:** the maintainer ran one real session with the tui (`examples/village` session 001 — visits, meetings, a clock advance across two days) and passed review |
| s5.x | test fixtures decoupled from the working world | m | ✅ done | every fixture copies the sample world without `sessions/`, `drafts/` or `.snorri/` (commit `065347b`); the village is a working world now and the suite must not depend on its state |

## blockers

- (none — milestone 5 review passed 2026-12-30)

## decisions log

- 2026-12-27: adopted BMAD plugin artifact contract; seeded `_bmad-output/` from `prd/snorri_design_doc.md` (draft 0.2). prd copied with stable requirement ids (w*/p*/r*/a*); architecture, epics and stories derived from it. no scope changes made.
- 2026-12-27: architecture review (`reviews/architecture.md`) — 3 blockers, 11 majors, 8 minors. gm decisions:
  - **b1:** agent drafts per-event-type `data` schemas; written into prd "event schemas" (authoritative table, all 16 types).
  - **b2:** sessions span multiple in-world days (max 365); day entered explicitly per event (`--day`); event number autogenerated from logging sequence (max counter for session+day prefix + 1, derived by scanning). pinned in prd "seq assignment"; undo appends to the target's session at its current day.
  - **b3:** drafts live only under `drafts/` until accept; `world/` holds `canon|retired` only; `draft` status there is a check error; lookup/replay/generation never surface drafts. pinned in prd "draft semantics".
  - **m9 (designed):** situation `conclusions` become an enumerated slug list; clues may only reference those slugs; slug regex pinned; check enforces. prd "field schemas".
  - m1–m11, mi1–mi8, n2 resolutions folded into architecture revision 2; r1 became story s1.7, r2 folded into s1.3.
- 2026-12-27 (milestone 1 build): sensible defaults taken where the prd is silent —
  - **pcs live in `world/npcs/` as `type: pc`.** the repository layout has no `pcs/` directory, and the prd says pcs "also live in world/ as entities". loader dispatches on frontmatter `type`, so any location under `world/` works.
  - **`party/` roster format deferred to milestone 2.** the prd does not specify it; the loader only ensures the directory exists. play commands (m2) will pin it.
  - **`snorri check` reports `reused_name` among canon entities only.** a retired entity frees its name for reuse (a rename should not collide with its own history).
  - **search recall:** fts5 trigram accelerates substring queries; tokens under three characters or with no substring match fall back to a full scan, so transpositions and missing letters are found. known limitation: when *every* token has an fts substring match, the scan is skipped and a pure edit-distance match elsewhere is missed — acceptable at milestone-1 scale, revisit with the m2 benchmark.
  - **`AGENTS.md` references `docs/design.md` as source of truth; this repo's source of truth is `_bmad-output/prd.md`** (the BMAD contract). flagged for the maintainer; no code impact.
    - **resolved 2026-12-27 (maintainer):** `AGENTS.md` now points at `prd/snorri_design_doc.md` (tracked, the original source design doc). working artifacts stay in `_bmad-output/`.
  - dependencies added: `pydantic`, `pyyaml` (both in the approved stack; ulid implemented in-repo to avoid a fourth dependency).
- 2026-12-27 (tooling): maintainer tightened `pyproject.toml` (ruff: +W N A C4 PTH DTZ BLE S T20 PT PL RUF D; pytest `--strict-markers --strict-config` + `filterwarnings=error`; import-linter contracts). code refined to pass: class docstrings added (D101), fixture leaks closed (`filterwarnings` exposed an unclosed sqlite connection in test_search), broad `pytest.raises` gained `match=`, imports hoisted, `Path(".")` → `Path.cwd()`. config accommodations: **D403 ignored** (house style: lowercase docstrings; capitalizing would mangle ids like `--set` and `snorri`); `import-linter` added to the dev group so the configured contracts can run (`uv run lint-imports`, both kept). `PLR0912` noqa'd on the per-type id dispatcher in `core/validate.py`.
- 2026-12-27 (gm decisions, reconciled into docs):
  - **source of truth reconciled:** `prd/snorri_design_doc.md` is now draft 0.3 — canonical, folding in every review decision (seq assignment, event schemas, draft semantics, conclusion slugs, cli contracts). `_bmad-output/prd.md` is a byte-identical mirror with a pointer header; requirement changes land in the design doc first, then sync.
  - **design principle 7 — "any party can play"** (gm): world building and adventure scenarios never depend on player-character characteristics; a world must be playable by any party. pcs are ordinary entities; no code, scenario or generated draft may assume a particular pc exists (milestone-1 core verified: no pc-id dependency in `src/`).
  - **party roster pinned:** `party/roster.md` — the party's pc ids plus free prose. `party/` records what snorri knows about the party; **nothing else may depend on its contents**.
  - **pypi prepared:** name `snorri`/`Snorri` free (http 404, checked 2026-12-27). license mit (gm decision); metadata added (authors, urls → github.com/oh-data-sci/snorri, keywords, classifiers), `py.typed` marker, `uv build` verified; wheel installs clean and `snorri check` passes from an isolated venv. not uploaded (maintainer pushes).
  - everything stays on `main` for now; pushed to `origin/main` (github.com/oh-data-sci/snorri) on the maintainer's instruction.
- 2026-12-27 (milestone 2 start, gm decisions):
  - **milestone 1 approved;** milestone 2 (play) started. `AGENTS.md` current-milestone line updated.
  - **logging dialect pinned: the `update <aspect>` family (gm).** every event is logged with `snorri update <aspect> [options]`; the aspect is one word from a fixed vocabulary (`visit`, `meet`, `interact`, `attitude`, `knowledge`, `owner`, `position`, `state`, `clock`, `status`, `note`); every value is a named option — no free-text positionals and no bare grammar words anywhere; the only positional in the cli is `undo <event-id>`. the `owner` aspect covers took/gave/dropped via `--from`/`--to` custody forms. prd bumped to **draft 0.4**; human-readable guide with examples: `docs/command-dialect.md`.
  - **actor default (gm):** update aspects with party actors (`visit`, `meet`, `interact`) record **all canon pcs** when no `--with` flag is given; a pc-free world logs no actors (invariant 11 stays airtight — nothing reads `party/`).
  - **`party/roster.md` is not created by `snorri init` (gm):** `party/` stays an empty directory; the roster is the gm's own file. milestone-2 code never parses it.
  - **s2.1 default:** `snorri session start` without `--day` opens on in-world day 1 (a new session has no prior day to derive); every later day is explicit via `--day` on updates, per the prd.
- 2026-12-27 (milestone 2 build, s2.2–s2.6):
  - **update dialect shipped (s2.2):** `core/resolve.py` (loose references: id, name, alias, slug, prefix; ambiguity → exit 2 with candidates; unknown names hint at pending drafts) + `services/play.py` (custody forms, party-actor default, unique-item and clock-direction guards) + 11 `snorri update` subcommands. ruff per-file ignores for `cli.py` (PLR0913/PLR0917/B008 — typer signatures are the dialect).
  - **lookup shipped (s2.5):** `snorri find` over the fts index (retired excluded by default, `--retired` to include, per prd "draft semantics"); `snorri show` pairs the entity with its replayed state slice. `resolve_reference` grew `include_retired`.
  - **acceptance benchmark and the load cache (s2.6):** on a 2,000-entity world, `load_world` cost ~230–260 ms per call (pyyaml parsing dominates; pydantic is ~7 ms for 2,000 entities), so every command blew the prd's 200 ms budget on a cold process. implemented the architecture's prescribed mitigation — an **in-process entity cache** in `core/load.py` behind a stat fingerprint (path, mtime_ns, size; the same staleness key the search index uses). files remain the truth: any change re-reads from disk. measured honestly: **cold load ~260 ms (a fresh `snorri` invocation still pays it), steady-state operations ≤57 ms** (find 57, show 16, update 12–17, undo 0.4). the benchmark test asserts steady state < 200 ms and prints the cold number. **flagged for the maintainer:** a one-shot cli invocation on a 2,000-entity world exceeds 200 ms end-to-end; closing that gap needs a faster frontmatter parser (dependency decision) or accepting the miss.
  - the milestone-1 search-recall limitation ("revisit with the m2 benchmark") is now measured: the bottleneck is file parsing, not search (search ≤57 ms including a full-world sync).
- 2026-12-28 (milestone 3 start, gm decisions):
  - **model provider pinned (gm):** local qwen4 via an openai-compatible endpoint (`mlx-community/Qwen4-35B-A3B-oQ6e-mtp` at `http://127.0.0.1:8000/v1`). `[model]` in `snorri.toml` gains an optional `base_url`; **flagged as a config-format change**. pydantic-ai added to deps per the milestone plan.
  - **batch generation (gm):** `snorri new npc` grows `--count N` (1..MAX_COUNT) producing one proposal with N drafts.
  - **s3.7 pulled into this milestone (gm):** `snorri improvise` ships with milestone 3 (offline, no model call).
  - **promote-on-log semantics (gm):** logging against a pending draft asks "promote and log?"; yes accepts the whole proposal then logs; no keeps it pending. never promotes in `--json` mode (refuses with a hint naming the proposal).
- 2026-12-28 (milestone 3 build, s3.1–s3.3):
  - **layering fix:** `services` must not import `pydantic_ai`; the provider wraps `AgentRunError` as the neutral `ModelCallError` (exported from `model_access`) and `generation.py` catches only that.
  - **fake client semantics (s3.2/s3.3):** `FakeClient` answers strictly in call order — a pipeline retry pops the next scripted output, like a fresh model call — and `rewind` puts answers back at the front of the script. the earlier "repeat the round's output on retry" design made retry-then-fix untestable.
  - **draft entity facts:** milestone-3 draft schemas exclude `facts`; the gm adds them later via `snorri edit`. documented decision, not a gap.
  - **validate:** `_id_references` renamed public `id_references` for the pipeline's reference check; `test_drafts.py` helper retyped for pyright (commit `fc161f7`).
  - **gates:** pytest 314 passed; ruff check/format clean; pyright 0 errors; lint-imports 2 contracts kept; `snorri check --root examples/village` valid.
- 2026-12-28 (milestone 3 build, s3.4–s3.7):
  - **kind registry (s3.4):** location drafts default `parent` and `culture` from the anchor (`new location --near X` nests under X); item drafts never carry a holder (invariant 6 — the gm hands items out with `update owner`); history keeps free-text `when`.
  - **situations (s3.5):** `snorri new quest` requires a scale (`--side` for side); the entity schema's situation rules (unique conclusions, three clues per conclusion at different locations) run inside the pipeline's validation step, so bad drafts retry and exhaust like any other kind. resolutions stay optional; hooks never name a pc.
  - **drafts workflow (s3.6):** cli-only over the s3.2 core; tests stage proposals with `write_proposal` directly, so the decision workflow is covered without a model.
  - **improvise (s3.7):** offline by design — name from the table sections matching name/given/first/surname/family, ≤3 traits drawn from the remaining sections, `--seed` for reproducibility, prints only. **table parsing fix:** a bullet line is now one item whole, so prose traits with commas survive ("whispers, then suddenly does not"); inline lists still split on commas. `examples/village` gains `world/tables/traits.md` per the prd layout ("names and traits for offline improvising") — a fixture addition, not a format change.
  - **gates:** pytest 342 passed; ruff check/format clean; pyright 0 errors; lint-imports 2 contracts kept; `snorri check --root examples/village` valid.
- 2026-12-28 (s3.3 manual gate — passed):
  - **run setup (gm):** key supplied via a gitignored `.env` (`OPENAI_API_KEY`, sourced for the run only — no key in `snorri.toml` or the repo). the endpoint serves the model as `Qwen4-35B-A3B-oQ6e-mtp` (no `mlx-community/` prefix); acceptance ran on a scratch copy of `examples/village` in the session temp folder, leaving the fixture's empty `[model]` untouched.
  - **run 1 (pre-fix):** all twenty drafts validated, accepted, `snorri check` valid — but the drafts never saw each other, so the model leaned on the small village name table: four stens, three runas, four barmen. the review pass caught it (17 warnings: duplicate aliases, conflicting trade claims, a pc-assuming draft, canon want restatements).
  - **fix (commit `ffbff6f`):** batch-awareness — each staged draft appends a fingerprint line (name + opening sentence) to the batch context, and the prompt rules forbid repeating a name, trade or signature detail from the batch list, and forbid copying a seed or batchmate's wording verbatim. the code-side backstop (id collision fails validation and retries) already existed. test added; gates 343 passed.
  - **run 2 (post-fix):** twenty drafts, zero failures; all twenty given names distinct, no overlapping trades. accepted atomically, `snorri check` valid. 16 review warnings, all prose-overlap or minor-canon callouts (reused fear/want/quirk across a few files, one stray non-northern character in `npc.jorn-keel`, location-tag mismatches) — surfaced as warnings for the gm, not blocks. **gm judgement: distinct, roles make sense in the setting; gate passed.** small niggles noted (e.g. a possible `ingar-wharf` → `ingvar` rename via `snorri edit`) — post-accept polish, deliberately left as is.
  - acceptance artifacts live only in the scratch copy; `examples/village` and the fixture `[model]` are unchanged.
- 2026-12-28 (milestone 3 review decisions, gm):
  - **1. model config:** `base_url` + env-only `OPENAI_API_KEY` — leave as is. no `api_key_env` key.
  - **2. facts excluded from draft schemas:** confirmed (gm adds them via `snorri edit` after accept).
  - **3. traits tables:** the listing is a good addition; **future work — enrich `world/tables/traits.md`** so repetition stops being obvious. design note (gm): the overarching harbour culture gives the atmosphere; in play, emphasise what makes each fisherman distinct while keeping their shared sameness of life intact.
  - **4. twenty npcs moved into `examples/village` as-is** (all 20, including the review-flagged prose niggles — they will be reviewed in the context of the example world, not polished blind). `snorri check` valid. fixture search tests re-aimed: the golden typo set is a recall gate (expected entity found), not a top-rank gate — with 24 entities, "the barman" ties bram aleson and hal stoup legitimately; top-rank stays gated by `test_find_ranks_the_best_hit_first`. gates: pytest 343, ruff, pyright, check all green.
- 2026-12-28 (cultures and factions generated and reviewed, gm decisions):
  - **generated:** 2 cultures + 3 factions via `snorri new culture|faction --at tarred-barrel --count N` (scratch world; fixture `[model]` untouched). zero pipeline failures, zero review-pass warnings — but the manual gm-consistency read found what the review pass missed: `the-long-pour` names a phantom npc ("vet barman") and reuses the overused "greets every soul as friend" quirk; `the-ebb` collides with maren-ebbard's alias root ("ebb-wife") and near-verbatim signature line; `holm-folk` has an "andgutted" typo; question-motif and carving-motif repeat across the batch. **review-pass improvement noted for a later milestone: verify named persons in draft prose against the cast list.**
  - **gm decision: accept the four good ones, delete the rest.** cultures proposal accepted atomically (holm-folk, klepp-folk). the factions proposal is all-or-nothing in the cli, so the two good drafts (the-ebb, the-salt-court) were installed as direct gm canon writes (targets were new files; no drift possible) and the whole factions bundle — including the-long-pour — was rejected and archived under `drafts/.rejected/`. `snorri check` valid; fixture now 3 cultures, 3 factions.
  - **cli note:** partial acceptance of a multi-file proposal is not supported; this gm decision needed a manual install. per-file accept/reject (or `--only`) is a candidate improvement, not started.
- 2026-12-28 (milestone 4 start, gm decisions):
  - **milestone 3 approved;** milestone 4 (review mode) started. `AGENTS.md` current-milestone line updated.
  - **manifest format extension approved (gm):** `manifest.yaml` gains an optional `events:` block (session number + proposed `clock_advanced`/`situation_status` events) so clock proposals are first-class accept/reject decisions. accepting appends the events to the session log with recomputed `event_seq`, after verifying every file hash and every event target. additive: old manifests stay valid.
  - **review design (defaults taken where the prd is silent):** `snorri review [--session N]` (default: the highest-numbered session) produces one proposal bundle — recap file (`sessions/NNN/recap.md`, model-drafted), attitude-baseline file updates (code-derived from replay, party-level changes only, idempotent by construction) and clock-event proposals — plus an informational report of loose ends and thin spots. recap is the only part needing a model (quality requirements); with no `[model]` configured it is skipped with a note and everything else still works offline.
  - **milestone 4 complete 2026-12-28:** done condition met (gate test: a scripted mock session reviews, accepts, replay stays consistent, world valid). docs: `docs/review.md`, README and AGENTS.md updated. stopped for maintainer review.
- 2026-12-29 (milestone 4 review passed, milestone 5 start, gm decisions):
  - **milestone 4 approved;** milestone 5 (tui) started. `AGENTS.md` current-milestone line updated.
  - **tui decisions (gm):** (1) editing happens in an in-app editor modal, not `$editor` — a textual app cannot hand the terminal to an external process; the core's frontmatter round-trip keeps prose and unknown fields intact and the id never changes. (2) the play screen's command bar accepts the cli's logging dialect (`update <aspect> ...`, `session start|end`, `undo <id>`, `show <query>`) parsed into the existing service calls. (3) the entry point is `snorri tui`; the import-linter layer contract makes `snorri.cli` the launcher layer above `snorri.tui` and `snorri.mcp`. textual added to deps per the milestone plan. guide: `docs/tui.md`.
  - **milestone 5 build (commit `8aa19bf`):** prep, play and review screens over the same services (`services/prep.py` added); 8 headless pilot tests; docs updated. stopped for maintainer review — the done condition ("one real session is run with it") is the maintainer's to perform.
- 2026-12-29 (milestone 5 polish after the first live session, gm feedback):
  - the maintainer ran a real session in `examples/village` (session 001) and reported five items, all addressed in commit `065347b`: (1) the command bar's tab completes the word under the cursor — commands, aspects, options and values (world names per option, the attitude words, `party`, recent event ids for `undo`) — pure text work in `tui/dialect.py` over a `Vocabulary` the screen builds from the world. (2) up/down recall submitted lines including refused ones; the in-progress draft is stashed and restored. (3) a live syntax-hint line under the bar shows what the command understood and what tab would complete. (4) the "no entity matches '<RowKey object …>'" leak: textual's `RowSelected` carries a `RowKey` wrapper with no `__str__`; all three row-selection handlers read `row_key.value`. (5) generation rules demand committed surface detail — npc looks and voice, location sights/sounds/smells, culture looks; `docs/generation.md` follows.
  - **test fixtures decoupled from the working world:** session 001 being open broke every fixture that copied `examples/village` verbatim (`ActiveSessionError`). all fixtures now copy without `sessions/`, `drafts/` or `.snorri/`; the disposable-state test checks the gitignore guarantee instead of the working tree.
  - gates at polish commit: pytest 435 passed; ruff check/format clean; pyright 0 errors; lint-imports 2 contracts kept; `snorri check --root examples/village` valid.
- 2026-12-30 (milestone 5 review — passed, maintainer):
  - **milestone 5 approved** ("review passed"). done condition met: one real session run with the tui (`examples/village` session 001, spanning 2026-12-29 → 30, including a `clock_advanced`).
  - **wrap-up answers (maintainer):** session 001 — end and commit as evidence; it was already closed (`session_ended` is its sixth event) and is committed as-is (commit `6e52004`). the maintainer's find-fix work (clean error when `snorri find` runs outside a world, its two cli tests, the holm-folk typo) — committed as-is (commit `918f73c`). the appearance follow-ups (npc edit pass, tables appearance section) — **deferred**: canon and tables untouched; new generation drafts carry descriptors from now on. milestone 6 — **approved, started**.
- 2026-12-30 (milestone 6 start, gm decisions):
  - **milestone 6 (mcp server with role filtering) started.** `AGENTS.md` current-milestone line updated.
  - **design defaults taken where the prd is silent (flagged for maintainer review):** the role is given when the server starts (`snorri mcp --as gm|npc.id|pc.id`, default gm) — one server process embodies one role. a single role-aware read gate lives in `core/roles.py` (invariant 9): non-gm roles read a fact only through resolved knowledge (`known_by` plus `learned` events), and the gm-ledger metadata (`truth`, `known_by`, attitudes, holder, clock, situation status) is redacted for them. `find` stays unfiltered by design: the index covers names, aliases, tags and prose bodies only — facts are never indexed, so hits leak nothing. the mcp tools are read-only (find, show): writes have no role semantics yet. fastmcp joins the dependencies per the stack ("FastMCP in 6").
- 2026-12-30 (milestone 6 build):
  - **shipped:** `core/roles.py` — the role gate, making invariant 9 real: `Role`/`parse_role` (strict `gm` | `npc.id` | `pc.id`) and the single `read()` function every role-aware read goes through. `services/lookup.py`: `show_entity` grows a `role` parameter (default gm — cli and tui output unchanged) and `resolve_role` validates a role against the world at start-up (typo or type mismatch fails fast, exit 1). `snorri/mcp/server.py` — a fastmcp (4.2.12) server with read-only `find` and `show` tools over stdio; `snorri mcp [--root] [--as ROLE]` launches it (fastmcp imported lazily, like textual).
  - **done condition met (awaiting maintainer review):** an npc role cannot read facts it does not know — verified through the tool surface with fastmcp's in-memory client: gorm-codline sees `facts: []` for bram; bram-aleson sees the cellar-smuggling fact with the ledger redacted (no `truth`, no `known_by`); asa sees it once a `learned` event says so; the gm sees the whole ledger. non-gm state slices keep location keys only.
  - **docs:** new `docs/mcp.md` (starting servers, roles, tool reference, the filter table, client config, worked example); the docs map, AGENTS.md, the readme and a dated prd note follow; the `_bmad-output/prd.md` mirror is re-synced (it had drifted four lines behind).
  - **gates:** pytest 464 passed (+29: 13 role-gate, 10 mcp, 6 lookup-role); ruff check/format clean; pyright 0 errors; lint-imports 2 contracts kept; `snorri check --root examples/village` valid; `snorri mcp --help` ok.
- 2026-12-31 (docs, maintainer request):
  - **`docs/mcp-clients.md`:** how to start an mcp client and connect it to `snorri mcp` for testing — the inspector, claude code, claude desktop and the generic `mcpServers` shape; the absolute-path and restart rules gui clients impose; a role-filter test plan over the village's one secret (gm / bram / gorm / asa, the negative checks, mid-test `learned` without a restart); and a pointer to the offline in-repo tests. the docs map and `docs/mcp.md` cross-link it.
