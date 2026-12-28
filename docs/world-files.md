# world files

what a snorri repository holds and how a world file is written. the prd
(`prd/snorri_design_doc.md`, "data model" and "repository layout") pins the
schemas; this guide shows them with real files from the sample village in
`examples/village/`.

## one repository, one world

a repository is one world for one party. `snorri init` creates the skeleton:

```text
snorri.toml            config; [model] enables generation, see docs/generation.md
style.md               tone and naming rules; feeds every generation request
world/                 canon entities, one markdown file each
  locations/  npcs/  cultures/  factions/  items/  history/  situations/
  tables/              raw material for `snorri improvise`; not entities
party/                 the current party roster (recorded; nothing reads it yet)
sessions/NNN/          one append-only events.jsonl per played session
drafts/                pending proposals; .accepted/ and .rejected/ archives
.snorri/               disposable local state (index.db, telemetry.jsonl); gitignored
```

inside a world, snorri finds the repository by walking up to the nearest
`snorri.toml`; most commands also accept `--root path`.

pcs are entities of type `pc` and live in `world/npcs/` alongside npcs —
there is no separate directory for them. a world with zero pcs is valid.

## anatomy of a world file

each entity is markdown with a yaml frontmatter block and an optional prose
body:

```markdown
---
id: npc.bram-aleson
type: npc
name: bram aleson
status: canon
location: location.tarred-barrel
culture: culture.harbourfolk
attitude: wary
---
rolls barrels of ale into the tavern every morning.
bulging biceps and bad knees.
```

the frontmatter is the typed record; the body is free prose for you and the
gm. when snorri rewrites a file (`edit`, `link`, an accepted draft), it
preserves the prose body and any frontmatter fields it does not know —
your extra notes survive every round trip. damaged yaml is reported with
file and line by `snorri check` and never silently repaired.

## ids and filenames

an id is `type.slug` — lowercase, dashes, no other punctuation:
`npc.bram-aleson`, `location.tarred-barrel`, `item.silver-key`. ids never
change, and a file's name must equal its id's local part: `bram-aleson.md`
holds `npc.bram-aleson`. `snorri check` enforces both (rules `id_filename`
and `duplicate_id`); renaming a file is renaming an id, which snorri refuses.

ids on the command line can be written loosely — id, name, alias or slug —
see [editing-the-world.md](editing-the-world.md).

## common fields

every entity type shares these:

| field | meaning |
| --- | --- |
| `id` | `type.slug`; never changes |
| `type` | one of the eight entity types |
| `name` | display name; the id slug is derived from it at creation |
| `aliases` | alternative names; a loose reference may match one |
| `tags` | free labels; searchable |
| `status` | `canon` or `retired` — a draft never lives in `world/` |
| `links` | named relations: `{relation: works_at, target: location.tarred-barrel}` |
| `facts` | things that can be secret, disputed or learned (below) |

a **fact** is a claim attached to an entity:

```yaml
facts:
  - id: fact.cellar-smuggling
    text: bram hides smuggled goods under the tavern.
    truth: true          # false makes it a rumour
    known_by: [npc.bram-aleson]
```

`known_by` lists who knows it in canon; `snorri update knowledge` events add
who learned it during play. the two are unioned when state is replayed —
see [how-it-works.md](how-it-works.md).

## the eight types

**`location`** — a place. `parent` nests it under another location;
`culture` names the culture around it.

**`npc`** — a non-player character. `location` (where it is in canon),
`culture`, `attitude` (baseline: `hostile`, `wary`, `neutral`, `friendly`
or `devoted`), and the personality fields `wants`, `fears`, `voice`, `quirk`,
`will_not`. the baseline attitude is what play starts from; logged
`attitude_changed` events fold on top of it.

**`pc`** — a player character. one required field beyond the common ones:
`player` (who sits at the table). nothing else in snorri depends on any pc
existing.

**`culture`** and **`faction`** — the common fields only; a culture is a
people and their customs, a faction an organised group with goals.

**`item`** — a thing. `unique` (default `true`: at most one holder) and
`holder` (a pc's id, the canon starting holder). custody during play is
logged, never edited here — see the `owner` aspect in
[command-dialect.md](command-dialect.md).

**`history`** — a dated past event. `when` is free text ("the founding,
three generations ago").

**`situation`** — a problem in play, the richest type. from the sample
village, abridged:

```yaml
id: situation.smuggling
type: situation
name: the smuggling
scale: side              # main or side
conclusions:             # what could be true; unique slugs
  - bram-smuggles
  - watch-paid-off
actors:                  # who works on it and what they want
  - actor: npc.bram-aleson
    goal: keep the cellar stocked and the watch quiet
hooks:                   # ways the party can stumble in
  - a barrel comes ashore marked with a brand no one claims
clues:                   # evidence; >= 3 per conclusion, at different locations
  - text: scratches on the cellar door, fresh wax in the groove
    conclusion: bram-smuggles
    found_at: location.tarred-barrel
clock:                   # what happens as the situation stalls
  - more barrels come ashore, unmarked
  - the watch boat idles longer at the quay
resolutions:             # how it can end (free text)
  - bram is caught and the cellar is busted
```

the rules `snorri check` enforces on situations: `conclusions` must be
unique; every clue's `conclusion` must be listed; every conclusion needs at
least **three clues**, each `found_at` a **different location**; `clock`
needs at least one step.

## what lives where

- `world/` — canon only. an entity here has `status: canon` or `retired`;
  anything else is a `schema` issue.
- `sessions/NNN/events.jsonl` — the play record: one json line per event,
  append-only. see [how-it-works.md](how-it-works.md).
- `drafts/<proposal-id>/` — model-generated files waiting for your verdict,
  plus a `manifest.yaml` with the sha256 of every file the proposal would
  create or replace. see [generation.md](generation.md) and
  [review.md](review.md).
- `.snorri/` — the search index and model telemetry. disposable: delete it
  and `snorri find` rebuilds it; nothing you wrote lives here.

## the party and roles

`party/` records the current party and its prose; no command reads it yet,
and no core behaviour depends on it. role-aware reads — an npc seeing only
what it knows — are planned for the milestone 6 mcp server; today every read
is gm-level. until then, treat every file in the repository as gm-visible.