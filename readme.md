# snorri — the lore keeper

snorri is a local, terminal-based lore keeper for tabletop role-playing game
masters. it stores a campaign world as markdown files in a version-controlled
repository, validates links and schemas, helps you look things up, and records
session events in an append-only log.

## what it does today

- **prepare:** create and maintain locations, npcs, player characters, cultures,
  factions, items, history, and situations as markdown files with yaml
  frontmatter.
- **play:** search and show world entities, open and close sessions, and append
  typed updates for visits, meetings, attitudes, learned facts, item custody,
  npc movement, world changes, situation clocks and status, and notes.
- **generate:** draft npcs, places, cultures, factions, items, histories and
  situations with a language model, staged as proposals under `drafts/` until
  you accept them; or improvise a named npc offline from `world/tables/`.
- **review the record:** view the state derived from canon plus session events.
  events are never edited in place; `undo` appends a retraction.
- **review a session:** `snorri review` recaps the latest session, reports
  loose ends and thin spots, and proposes attitude-baseline updates and clock
  advances as one proposal you accept or reject. see the
  [review guide](docs/review.md).
- **run a session at the table:** `snorri tui` opens the prep, play and
  review screens in your terminal, with the same logging dialect as the cli.
  see the [tui guide](docs/tui.md).
- **let an agent read the world:** `snorri mcp` serves read-only `find` and
  `show` tools over mcp, filtered by role — one server embodies one role
  (the gm, an npc or a pc), and an npc role cannot read facts it does not
  know. see the [mcp guide](docs/mcp.md).

snorri has shipped world files and validation, play logging and replay,
generation, review, the terminal interface and the read-only mcp server.
everything except `snorri new` and the recap works without a language
model or network access.

new here? the [walkthrough](docs/walkthrough.md) runs a first session end to
end against the sample village, and [docs/README.md](docs/README.md) maps
all the guides.

## requirements

- python 3.12 or newer
- [uv](https://docs.astral.sh/uv/)

## install for development

```bash
git clone https://github.com/oh-data-sci/snorri.git
cd snorri
uv sync
uv tool install --editable .
```

the editable tool install makes `snorri` available in your shell. if you prefer
not to install it as a tool, run it from the checkout with `uv run snorri`.

## create or open a world

initialise a new, empty directory:

```bash
snorri init ~/campaigns/my-world
cd ~/campaigns/my-world
```

or use the included sample village:

```bash
cd examples/village
snorri check
```

when run inside a world, snorri finds the repository by walking up to the
nearest `snorri.toml`. most commands also accept `--root path` to select a
repository explicitly.

`snorri init` creates `snorri.toml`, `style.md`, the world type directories,
`party/`, `sessions/`, `drafts/`, and the disposable `.snorri/` directory. the
world starts empty; add entities as markdown files or use the entity commands
below. initialise a non-empty directory only when you intend to keep its
existing contents, with `snorri init path --force`.

## everyday commands

validate the world and inspect the available commands:

```bash
snorri check
snorri --help
snorri update --help
```

create and edit canon entities by hand. `--set` accepts yaml scalar or
collection values, so quote values containing spaces or punctuation for your
shell:

```bash
snorri create location --name "tarred barrel"
snorri create npc --name "bram aleson" --set location=location.tarred-barrel --set attitude=wary
snorri edit npc.bram-aleson --set quirk="ends each sentence with eh"
snorri link npc.bram-aleson --relation works_at --target location.tarred-barrel
snorri retire npc.bram-aleson
```

entity ids are derived from type and name, such as `npc.bram-aleson`; ids do
not change. entity values in lookup and logging commands can generally be
specified by id, name, alias, or slug. the [editing guide](docs/editing-the-world.md)
covers these commands, `check`, `index`, `find` and `show` in depth; see also
`snorri create --help` and `snorri edit --help` for the exact options.

search and inspect the world:

```bash
snorri find "tarred barrel"
snorri show bram
snorri find "old harbour" --retired
```

start a session, log updates, and close it:

```bash
snorri session start --day 12
snorri update visit --location tarred-barrel --world-time "day 12, evening"
snorri update meet --npc bram-aleson --summary "haggled over the invoice"
snorri update attitude --npc bram-aleson --toward party --to friendly --why "returned his ledger"
snorri update owner --item silver-key --to asa
snorri update knowledge --pc asa --fact cellar-smuggling
snorri session end
```

every successful `update` appends one event to the active session's
`events.jsonl`. `--day` selects the in-world day (the session's current day is
the default); `--world-time` is display text, not an ordering key. options
`--present` and, on `visit`, `meet`, and `interact`, `--with` can be repeated.
without `--with`, those observation commands record all canon pcs as actors.
see the [command dialect guide](docs/command-dialect.md) for every aspect,
option, and example.

to correct a logged event, pass its event id to `undo`. this appends a
retraction to the target session log and leaves the original line intact:

```bash
snorri undo 01jexampleeventid --day 12
```

## generate and review drafts

generation needs a `[model]` section in `snorri.toml` and the provider's api
key in the environment. drafts never touch `world/` until you accept them:

```bash
snorri new npc --at tarred-barrel --count 5   # five npc drafts, one proposal
snorri new quest --near tarred-barrel --side  # a side situation
snorri drafts list
snorri drafts diff 20261228-tarred-barrel-npcs
snorri drafts accept 20261228-tarred-barrel-npcs
```

logging against an entity that only exists as a pending draft asks whether
to promote the proposal to canon, because the players have now seen it.
`snorri improvise --at harbour` needs no model at all: it draws a name and a
few traits from `world/tables/` and prints them. see the
[generation guide](docs/generation.md) for the pipeline, the drafts workflow
and the model configuration.

## review a session

```bash
snorri review                    # recap, loose ends, and proposals
snorri drafts diff <proposal>    # every file and event it would change
snorri drafts accept <proposal>
```

review recaps the latest session (the only model-backed part; it is skipped
with a note when no `[model]` is configured), reports open situations and
thinly described places near where the party is, and proposes attitude-
baseline updates and clock advances for situations the session neglected.
everything stages into one proposal — see the [review guide](docs/review.md).

## world files and state

each entity is a markdown file in `world/<type>/`, with typed yaml frontmatter
and an optional prose body. for example:

```markdown
---
id: npc.bram-aleson
type: npc
name: bram aleson
status: canon
location: location.tarred-barrel
attitude: wary
facts:
  - id: fact.cellar-smuggling
    text: bram hides smuggled goods under the tavern.
    truth: true
    known_by: [npc.bram-aleson]
---
bram rolls barrels into the tavern every morning.
```

session events live in `sessions/nnn/events.jsonl`. current state is computed
from canon and replayed events; replay does not write values back into entity
files. `.snorri/index.db` is a disposable search index and can be rebuilt:

```bash
snorri index --rebuild
```

the full repository structure and data rules are in the
[design document](prd/snorri_design_doc.md); the file format field by field
is in the [world files guide](docs/world-files.md), and the mechanics of
events and replay in [how it works](docs/how-it-works.md). the
[sample village](examples/village/) shows a small complete world.

## version control

the world files and session logs are ordinary text and belong in git. commit
them with the campaign so you can review and revert changes with your normal
git workflow. the `.snorri/` directory contains local derived state and is
ignored by git; deleting it does not delete world or session data.

## development

```bash
uv run pytest
uv run ruff check .
uv run ruff format .
uv run pyright
uv run lint-imports
uv run snorri check --root examples/village
```

the project uses typer for the cli, pydantic for schemas, and sqlite fts5 for
search. tests use temporary worlds and run offline.
