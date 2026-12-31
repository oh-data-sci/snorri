# snorri documentation

snorri is a local, terminal-based lore keeper for tabletop rpg game masters:
a campaign world as markdown files in git, an append-only session log, and
derived state. the [readme](../readme.md) is the overview; this is the map.

## guides

| guide | what it covers |
| --- | --- |
| [walkthrough.md](walkthrough.md) | your first session, end to end, against the sample village — start here |
| [how-it-works.md](how-it-works.md) | the mental model: files are the truth, play only appends, state is derived |
| [world-files.md](world-files.md) | the repository layout and the world-file format: every field of every entity type |
| [editing-the-world.md](editing-the-world.md) | `create`, `edit`, `retire`, `link`, `check`, `index`, `find`, `show` |
| [command-dialect.md](command-dialect.md) | logging at the table: `session`, every `update` aspect, `undo`, json and exit codes |
| [generation.md](generation.md) | model configuration, `snorri new`, the drafts workflow, offline `improvise` |
| [review.md](review.md) | post-session review: recap, loose ends, thin spots, proposed baselines and clocks |
| [tui.md](tui.md) | `snorri tui`: the prep, play and review tabs and the command bar |
| [mcp.md](mcp.md) | `snorri mcp`: the role-filtered read server for ai agents |
| [mcp-clients.md](mcp-clients.md) | connecting an mcp client to snorri: testing the server and the role filter by hand |
| [errors.md](errors.md) | exit codes and error messages, for scripting |

the prd (`prd/snorri_design_doc.md`) is the source of truth for behavior and
schemas; the guides explain, it pins. `examples/village/` is a small,
complete world used by every example in these guides.

## glossary

**canon** — the authoritative world: the entity files under `world/`. the
only place entities live with `status: canon`.

**retired** — an entity that stays in `world/` with `status: retired`:
invisible to loose references, `find` and `show` by default, its name free
for reuse. snorri never deletes entity files.

**proposal** — a staged set of proposed changes under `drafts/<id>/`: full
files plus a `manifest.yaml` (and optionally proposed events). created by
`snorri new` and `snorri review`; applied only by `snorri drafts accept`.

**draft** — one proposed file inside a proposal. drafts never touch `world/`
until the whole proposal is accepted.

**stale** — a proposal whose target file changed since drafting. `accept`
verifies every hash first and aborts, naming the drifted file.

**promote-on-log** — logging against an entity that exists only as a pending
draft: snorri asks whether to accept the proposal, because the players have
now seen it.

**aspect** — the fixed one-word vocabulary of `snorri update` (`visit`,
`meet`, `attitude`, `owner`, …); each aspect writes exactly one event type.

**event** — one json line in a session's `events.jsonl`: what happened, by
whom, to what, on which day. append-only; corrected only by `retracted`
events.

**retraction** — the event `snorri undo` appends, naming one target. the
original line stays; replay ignores retracted events.

**session** — a numbered stretch of play, `sessions/NNN/`, opened by
`snorri session start` and closed by `snorri session end`.

**day** — an in-world day, entered explicitly with `--day` (1..365 per
session). `--world-time` is display text; `event_seq` is the ordering.

**replay** — computing current state from canon baselines plus every
unretracted event in `event_seq` order. replayed values are never written
back into files.

**baseline** — an npc's canon starting values: attitude, location, an
item's holder, a fact's `known_by`. events fold on top of baselines.

**fact** — a claim attached to an entity (`truth: true`, or `false` for a
rumour), with `known_by`; play adds knowers via `update knowledge`.

**situation** — a problem in play: conclusions, actors, hooks, clues, a
clock and possible resolutions. its **clock** advances with `update clock`;
its **conclusions** are the answers clues point at.

**loose end** — a review report line: an open situation whose clock is
standing.

**thin spot** — a review report line: a canon entity near the party with
under 140 characters of prose — a candidate for more detail.

**anchor** — the `--at`/`--near` location a generation run builds around.

**improvise** — the offline, no-model draw of a name and traits from
`world/tables/`; prints, writes nothing.

**recap** — review's model-written session summary, staged as
`sessions/NNN/recap.md`; the only part of review that needs a model.