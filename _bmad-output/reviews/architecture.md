# snorri: architecture review

> BMAD review artifact. reviewed: `_bmad-output/architecture.md`, `_bmad-output/epics-and-stories.md`, `_bmad-output/sprint-status.md` against `_bmad-output/prd.md` (draft 0.2).
> method: independent adversarial critic pass + coverage check of prd requirement ids against stories.
> date: 2026-12-27. status: **complete — decisions requested from gm before milestone 1 coding starts.**

## verdict

**not ready to start milestone 1 as written — but close.** the architecture is directionally sound and faithfully derived from the prd; the failures are underspecification of contracts the prd assumes exist, not wrong choices. three blockers (b1–b3) are product decisions the prd is silent on; per the prd's own instruction ("ask rather than guess"), they go back to the gm, not to the implementer.

coverage check passed: all 20 requirement ids (w1–w7, p1–p7, r1–r4, a1–a2) trace to at least one story.

---

## blockers (must resolve before milestone 1 coding)

### b1 — event `data` payload schemas are defined nowhere
- **where:** prd "events"; arch §3.1, §4.2
- both docs enumerate 16 event types but give payload examples for only two (`attitude_changed`, `retracted`). no per-type schema for `data`, or for `actors`/`target`/`present` constraints, of the other 14 types. milestone 1's deliverable is *schemas* — the implementer cannot write pydantic event models without inventing the payload contract.
- **resolution:** add a per-event-type table (`type` → required `data` fields, allowed `target` types, required `present`) to the prd data model. product semantics, prd territory. **gm decision.**

### b2 — `event_seq` assignment rules under-specified in ways that silently corrupt ordering
- **where:** prd "events"; arch §3.1, d3
- open questions, all about the only replay sort key:
  1. **day within a session** — counter "advances per session per day" implies multi-day sessions; how is the day changed mid-session, or are cross-day sessions rejected?
  2. **counter derivation** — scanned from the log or stored? what after a crash or a damaged line?
  3. **overflow** — three-digit fields cap session/day/events-per-day at 999; what happens at #1000?
  4. **retraction placement** — which session file and day does an `undo` get, especially outside an active session or against a closed session?
- wrong seqs are permanent (append-only log, no edits).
- **resolution:** write a short "seq assignment" spec: one day per session (or explicit day command); counter derived by scanning max seq for the (session, day) prefix; hard error at 999 with documented escape; `undo` lands in the current session/day or is disallowed outside one — pick one. tests per rule. **gm decision on 1 and 4; 2–3 are spec choices.**

### b3 — two "draft" concepts coexist with no reconciled semantics
- **where:** prd "entities" (`status: draft|canon|retired`), "repository layout" (`drafts/<proposal-id>/`); arch §4.1, §3.2, d5
- unresolved: does the loader/index include `status: draft` entities? do `find`/`show` and generation context see them? does the drafts pipeline write into `world/` with `status: draft`, or only into `drafts/` until accept flips status? can draft entities be link/`known_by`/`actors`/`found_at` targets?
- this is milestone 1 territory (loader, validator, index); getting it wrong leaks unapproved content into play lookups or breaks the approval gate (principle 3).
- **resolution:** one paragraph defining: drafts live only under `drafts/` until accept; `status` in canon files is `canon|retired` (drop `draft`) — *or* draft files in `world/` are excluded from index, replay, generation context and link targets. `check` enforces whichever is chosen. **gm decision.**

---

## major (resolve during milestone 1, before milestone 2 code lands)

| id | finding | where | resolution sketch |
| --- | --- | --- | --- |
| m1 | promote-on-log is one sentence with no contract: can events target draft entities? does logging block? what if the draft is later rejected? | arch §3.2 | events may only target canon entities; targeting a draft id errors with a promote suggestion (or auto-queues a promote that must be accepted first); document reject-with-pending-events |
| m2 | draft manifest format and "atomic accept" hand-waved | arch §3.2, d5 | define `drafts/<id>/manifest.yaml` (target path, sha256 of expected current + new content, action); accept = verify all → write all → archive proposal; mismatch aborts whole proposal, no partial writes |
| m3 | index staleness/rebuild trigger unspecified; external file edits (invited by "files are the truth") silently stale `find` | arch §3.1 | store (path, mtime/hash) per file; read commands check drift and incrementally reindex; explicit `snorri index --rebuild`; benchmark in m1 |
| m4 | fuzzy/typo search on FTS5 asserted, not designed — FTS5 has no built-in typo matching | arch §3.1; p1 | decide mechanism (suggested: trigram tokenizer + ranked post-filter); golden typo-query test set on the sample village in milestone 1 |
| m5 | role filtering must consult replay-derived knowledge (`known_by` + `learned` events), not just frontmatter; prose secrets are an unfilterable leak | arch §3.1; a1 | roles = pure filter over replayed, role-scoped state; document the prose-leak limitation in arch §8 |
| m6 | cli surface incomplete vs event/type list: no commands for `npc_moved`, `state_changed` (p2 "world changes"), `situation_status`; `trust`↔`attitude_changed` naming and per-pc/party targeting unpinned; generation commands cover only npc/quest while w4 needs six types | arch §3.4 | complete command table: one row per event type (command → type → args); generic `snorri generate <type>` |
| m7 | p5 unique-item refusal needs replay state at log time; canon `holder` maintenance unspecified (will rot) | prd p5; arch §3.2 | play service loads replayed state per command and enforces uniqueness at log time; decide if canon `holder` updates via review proposals or is documentation-only |
| m8 | `--json` contract and machine-readable ambiguity handling unspecified; mcp server and tui are future consumers | arch §3.4 | "cli contracts" section: stable json envelope per command family, exit codes (0 ok / 1 user error / 2 ambiguity / 3 validation), ambiguity payload shape |
| m9 | situation `conclusion` grouping by free-text string is fragile — typos create phantom conclusions and defeat the ≥3-clues rule; r2/r3 depend on matching it | prd field schemas; arch §3.1 | normalize (trim/casefold) at minimum, or give conclusions ids per situation; pin the rule in the prd field schema. **gm input welcome** |
| m10 | concurrency assumptions never stated (tui + cli, two shells); fsync claim (d8) meaningless if writers interleave | arch §1, §3.1 | state "one snorri process at a time", enforced via lockfile in `.snorri/`; specify behavior when held |
| m11 | no event-format/schema migration story; old files outlive the code that wrote them | arch §4.2, §8 | readers dispatch on seq prefix / a version field; missing optional fields default; `check` reports legacy constructs; dispatch hook in the milestone-2 reader |

## story-level gaps (my coverage pass)

| id | finding | resolution |
| --- | --- | --- |
| r1 | `snorri init` (create a fresh world repo: `snorri.toml`, `style.md`, `world/`, `party/`, `sessions/`) has no story home — s1.1 is package scaffold, s1.3 is loading only | add to s1.3 or a new story in e1 |
| r2 | w1 says entities are edited "by hand or through snorri", but no story covers cli edit/retire/link operations (complements m6, which covers events not entities) | extend s1.3 or add an entity-lifecycle cli story in e1/e2 |

## minor

- **mi1** `data.retracts` (plural) vs one-retraction-one-target: decide list-of-one vs validated list; validation must also enforce "a retraction cannot be retracted" (prd says so; arch doesn't restate).
- **mi2** retraction forces a two-pass fold: replay = collect retraction set, then fold skipping retracted targets. state it so nobody builds a single-pass folder.
- **mi3** `style.md` and `party/` have no consumer in either doc's component list; say what reads them (generation prompts / pc roster) or drop them.
- **mi4** telemetry log destination and commit status unspecified (suggest `.snorri/telemetry.jsonl`, not committed).
- **mi5** "atomic accept" overstates filesystem guarantees; reword to "validate all, then write all; failure leaves the proposal untouched".
- **mi6** undoing `session_ended` vs an already-proposed attitude baseline update: state that baselines are proposals, unaffected by retraction.
- **mi7** layering nits: mcp server "exposes core operations" vs d6 services-level exposure — pick one; state whether frontends may import core types; "incremental replay" contradicts pure-fold purity unless scoped to per-process memoization.
- **mi8** `snorri.toml` schema undefined; at least the model-selection keys are needed by milestone 3.

## nits

- **n1** package name `snorri` unchecked — 30-second `pip index versions snorri` check; do it before milestone 1 so any rename doesn't leak into imports/config/docs.
- **n2** fsync of a new `events.jsonl`/session dir may also need a directory fsync for the crash-safety claim.
- **n3** §2 layer table lists "python 3.12+" where a technology belongs; cosmetic.

## what is genuinely well-solved

- retraction-only corrections (d4) + append-only play (d2): clean, auditable, consistent across both docs; the baseline write-back idempotence argument checks out.
- dependency discipline (d6) and the fake model: right seam, directly serves offline-testing.
- quality-requirement mapping (§6): every prd quality line has a named response.
- test-first ordering (§7) matches prd instruction and milestone gates.
- honest risk section (§8).

---

## decisions requested from the gm

blocking milestone 1:

1. **b1** — approve drafting the per-event-type `data` schema table (agent can draft, gm reviews).
2. **b2** — one day per session, or an explicit day-change command? where does `undo` land outside an active session?
3. **b3** — drafts live only in `drafts/` until accept (drop `status: draft` from canon files), or draft files in `world/` excluded from index/replay/generation?
4. **m9** — conclusion normalization: casefold/trim, or per-situation conclusion ids?

non-blocking but wanted during milestone 1: m1–m8, m10, m11 resolutions as sketched; r1/r2 story additions.

## recommended next actions

1. gm answers the four decisions above.
2. fold answers + m-resolutions into `prd.md` and `architecture.md` (small edits, not rewrites).
3. add r1/r2 stories to `epics-and-stories.md`; run the n1 package-name check.
4. then start sprint 1 (s1.1 → s1.6) with the contracts pinned.