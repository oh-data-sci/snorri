# editing the world

the commands a gm uses between sessions: create, edit, retire and link canon
entities; validate with `check`; keep the search index current; and look
things up with `find` and `show`. the file format itself is in
[world-files.md](world-files.md); play-time logging is in
[command-dialect.md](command-dialect.md).

these are gm edits to canon files, not events: they write `world/` directly
and leave the session logs alone. ids never change.

## create

```bash
snorri create location --name "tarred barrel"
snorri create npc --name "bram aleson" --set location=location.tarred-barrel --set attitude=wary
snorri create pc --name "asa" --set player=anna
snorri create item --name "brass spyglass" --set unique=false
```

the id is derived from the name (`bram aleson` → `npc.bram-aleson`) and the
file is written to the type's directory. creating an entity whose id already
exists is refused. `--set key=value` writes frontmatter fields; the value is
parsed as yaml, so quote anything with spaces or punctuation for your shell,
and use yaml flow style for collections:

```bash
snorri create npc --name "greta halvard" --set "aliases=[the ledger, greta]" --set "tags=[watch]"
```

an invalid value is refused with the schema's words:

```
$ snorri create npc --name "test guy" --set attitude=grumpy
error: invalid npc: attitude: Input should be 'hostile', 'wary', 'neutral', 'friendly' or 'devoted'
```

types are `location`, `npc`, `pc`, `culture`, `faction`, `item`, `history`
and `situation`.

## edit

change frontmatter fields in place; the prose body and unknown fields are
preserved:

```bash
snorri edit npc.bram-aleson --set quirk="ends each sentence with eh"
snorri edit item.silver-key --set "facts=[{id: fact.cellar-smuggling, text: ..., truth: true, known_by: [npc.bram-aleson]}]"
```

`--set` parses the value as yaml, so whole collections can be replaced in
one go. `id` cannot change; every other field is validated against the type
schema before the file is written, and a bad value aborts without touching
the file.

## retire

```bash
snorri retire npc.bram-aleson
```

retiring sets `status: retired`; the file stays, and the entity stays
resolvable with `--retired` flags (below). retired entities are excluded
from loose references, `find` and `show` by default, and their names become
free for reuse. snorri never deletes entity files — that is a git operation
like any other.

## link

```bash
snorri link npc.bram-aleson --relation works_at --target location.tarred-barrel
```

appends `{relation, target}` to the entity's `links`; the target must exist
(`snorri check` catches broken links). relations are free names —
`works_at`, `owes`, `sister_of` — typed references like `location` or
`culture` belong in their own fields instead.

## check

```bash
snorri check                # inside a world
snorri check --root path    # or point at one
```

validates every file and every session log, reporting issues with rule, file
and entity; exit code is 3 when anything is wrong. the rules:

| rule | means |
| --- | --- |
| `config` | `snorri.toml` missing or malformed |
| `unreadable` | the file has no or damaged frontmatter (reported with file and line, never skipped) |
| `unknown_type` | the file declares a type snorri does not know |
| `schema` | frontmatter violates the type's schema (bad enum, missing field, bad clue rules) |
| `duplicate_id` | two files declare the same id |
| `event_log` | a session log line failed validation (file and line named) |
| `reused_name` | two *canon* entities share a name (retired names are free) |
| `id_filename` | the file name does not match the id's local part |
| `broken_reference` | a typed field (`location`, `parent`, `holder`, `found_at`, …) points at an entity that does not exist |
| `broken_link` | a `links` target does not exist |

a clean run says `world is valid`. logging and indexing refuse a world with
issues ("run `snorri check` first"), but `find` and `show` keep working —
reads stay available while you fix the damage.

## index and find

`find` searches names, aliases, tags and prose bodies through a sqlite
fts5 index in `.snorri/index.db`:

```bash
snorri find "tarred barrel"          # names, aliases, tags, prose
snorri find "cellar" --limit 3       # fewer hits
snorri find "old harbour" --retired  # include retired entities
```

the index syncs itself as files change (by path, mtime and size), so
`snorri index` is only needed to force a full rebuild — after restoring an
old checkout, for instance:

```bash
snorri index              # incremental sync
snorri index --rebuild    # drop and reindex everything
```

search tolerates typos: a ranked edit-distance filter catches missing and
transposed letters, and matches weigh names above aliases, aliases above
tags and prose. results are capped by `--limit` (default 10) and retired
entities are excluded unless `--retired` is given. the index is disposable
state — deleting `.snorri/` loses nothing.

## show

one entity, with its replayed state:

```
$ snorri show bram
npc.bram-aleson — bram aleson (canon)
aliases: the barman
tags: cellar
fact: fact.cellar-smuggling (true) — known by npc.bram-aleson, pc.asa

rolls barrels of ale into the tavern every morning.
bulging biceps and bad knees.

state (replayed):
  attitude: {'baseline': 'wary', 'party': 'friendly', 'per_pc': {}}
  location: location.tarred-barrel
```

the argument is a loose reference (see below). the `state (replayed)`
section is computed from canon plus every session event, never stored:
npcs show attitude and location, items show holder and where they were
dropped, situations show clock position and status, locations show whether
the party is here. `show --retired` resolves retired entities; `--json`
carries the full record.

## how references are matched

every entity argument on the command line — and every `--npc`, `--item`,
`--location`, `--fact` and friends — resolves through the same tiers, most
precise first:

1. exact id (`npc.bram-aleson`)
2. exact name, case- and whitespace-insensitive, "the " tolerated
3. an alias
4. the id's local part (`bram-aleson`)
5. a prefix of any name, alias or local part

the first tier that yields anything decides. more than one entity in a tier
is an **ambiguity**, never a guess: snorri exits 2 and lists the candidates:

```
$ snorri show b
error: 'b' matches 5 entities: history.barrel-founded, npc.bo-grav, npc.bram-aleson, npc.britta-fisk, npc.hal-stoup
candidates: history.barrel-founded, npc.bo-grav, npc.bram-aleson, npc.britta-fisk, npc.hal-stoup
```

nothing matching at all is exit 1 — and if the name exists as a pending
draft, the error says so and names the proposal, because the players may
have met an entity you have not accepted yet.