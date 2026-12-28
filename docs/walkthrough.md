# walkthrough: your first session

a guided tour of snorri against the sample village in `examples/village/` —
the tavern *the tarred barrel*, the innkeeper *bram aleson*, the pcs *asa*
and *ulf*, the *silver key* and the *smuggling* situation. every command
below was run against that village; your ids, sequence numbers and timestamps
will differ, the shapes will not.

nothing here needs a language model or a network; the model-backed steps at
the end are marked.

## 0. prepare a scratch copy

the village ships with no sessions, so play one yourself — in a copy, to
keep the checkout clean:

```bash
cp -R examples/village ~/campaigns/village-demo
cd ~/campaigns/village-demo
snorri check
```

```
world is valid
```

`snorri check` validates every world file and session log; it is the first
command to run after cloning, pulling, or editing files by hand. (from
outside the directory, pass `--root ~/campaigns/village-demo` to any
command.)

## 1. look around

```bash
snorri find "tarred barrel"
```

```
location.tarred-barrel  the tarred barrel  (world/locations/tarred-barrel.md)
npc.bo-grav  Bo Grav  (world/npcs/bo-grav.md)
...
```

search covers names, aliases, tags and prose, and tolerates typos. then
inspect one entity — note the `state (replayed)` section, computed from
canon plus every event ever logged (there are none yet):

```bash
snorri show bram
```

```
npc.bram-aleson — bram aleson (canon)
aliases: the barman
tags: cellar
fact: fact.cellar-smuggling (true) — known by npc.bram-aleson

rolls barrels of ale into the tavern every morning.
bulging biceps and bad knees.

state (replayed):
  attitude: {'baseline': 'wary', 'party': None, 'per_pc': {}}
  location: location.tarred-barrel
```

bram is wary, works at the tavern, and hides something: the fact
`cellar-smuggling` is currently known only to him.

## 2. open a session

```bash
snorri session start --day 12
```

```
session 1 opened on day 12
```

this creates `sessions/001/events.jsonl` and writes the first event. every
update now appends to it; `--day 12` says the session opens on in-world day
12 (later days use `--day` per command).

## 3. log the evening

```bash
snorri update visit --location tarred-barrel --world-time "day 12, evening"
snorri update meet --npc bram-aleson --summary "haggled over the barrel invoice"
snorri update attitude --npc bram-aleson --toward party --to friendly --why "paid what he owed"
snorri update knowledge --pc asa --fact cellar-smuggling
```

```
logged visited 01MAYWHMDKF9V7JKKG5QZQMGTH (seq 1001012002)
logged met 01MAYWHN33ZYS0QV5E7HZ19SB9 (seq 1001012003)
logged attitude_changed 01MAYWHNRHDJHXZYK86JZBZT2Z (seq 1001012004)
logged learned 01MAYWHPDXGXYW1KC58XWQ11EQ (seq 1001012005)
```

four events, one per update. the visit records both pcs as actors (the
default: every canon pc; name individuals with `--with`). the attitude is
party-level — asa could get her own with `--toward asa`. and asa has now
learned about the smuggling; nobody has edited bram's file.

## 4. items change hands

```bash
snorri update owner --item silver-key --to asa          # asa takes it
snorri update owner --item silver-key --to ulf          # refused!
snorri update owner --item silver-key --from asa --to ulf   # asa passes it on
```

```
logged took 01MAYWHQ3A84EY9276XQ4YXF8W (seq 1001012006)
error: item.silver-key is unique and pc.asa holds it
logged gave 01MAYWHRE4KGCZJ4GAZPY72F5G (seq 1001012007)
```

the refusal in the middle is the ownership invariant at work: a unique item
has one holder, and snorri says who holds it. passing it on is a *gave*, a
different event from a *took*.

## 5. advance the situation and close

```bash
snorri update clock --situation smuggling --to 2
snorri update status --situation smuggling --set resolved --resolution "the party gave bram to the watch"
snorri session end
```

```
logged clock_advanced 01MAYWHS3PD33T5QF2T9DVS3V7 (seq 1001012008)
logged situation_status 01MAYWHSS3GW0EAZMCQKEFC57T (seq 1001012009)
session 1 ended
```

the smuggling situation has a three-step clock in its file; the party has
pushed it to step 2 and then wrapped it up (a `resolved` status requires a
`--resolution`).

## 6. fix a mistake

say the meeting never really happened:

```bash
snorri undo 01MAYWHN33ZYS0QV5E7HZ19SB9
```

```
retracted 01MAYWHN33ZYS0QV5E7HZ19SB9 in session 1
```

the original line stays on disk; a `retracted` event was appended, and
replay now ignores the meeting. retraction is permanent — undoing it takes
another event, and a retraction cannot be retracted.

## 7. see the record

```bash
snorri show silver-key
```

```
item.silver-key — the silver key (canon)
tags: key

a silver key to a cellar door that no one at the tavern admits exists.

state (replayed):
  holder: pc.ulf
  dropped_at: None
```

ulf holds the key because the last custody event says so — the canon file
still has no holder, and never will. same story for bram's attitude
(`party: friendly` now folds over his wary baseline) and the situation
(clock 2, resolved). this is the whole design: canon plus log, replayed.

## 8. improvise someone (offline)

```bash
snorri improvise --at harbour --seed 7
```

```
store barman — fits the harbour
  voice: slow and loud, ends sentences with "eh"
  quirks: keeps one boot on the porch step, year round
  wants: to keep the watch out of his cellar
```

no model, no files written: a name and traits drawn from `world/tables/`,
reproducible with `--seed`.

## 9. with a model: generate and review

configure `[model]` in `snorri.toml` (see [generation.md](generation.md)),
then:

```bash
snorri new npc --at tarred-barrel --count 3   # three drafts, one proposal
snorri drafts list
snorri drafts diff <proposal>
snorri drafts accept <proposal>               # verify-then-write-all
```

and after a session, review what happened:

```bash
snorri review
```

even with no model configured, review reports loose ends and thin spots and
proposes attitude baselines and clock advances — the recap is the only part
that needs a model, and it is skipped with a note. (our situation is
resolved, so there are no loose ends; an open, neglected one would be listed
here with its clock standing):

```
session 001 — 11 event(s), day 12
thin spots:
  - npc.bram-aleson — 81 characters of prose, at location.tarred-barrel
attitude baselines:
  - world/npcs/bram-aleson.md
note: recap skipped: no [model] configured; the rest of review works offline
proposal 20261228-session-001-reviews staged — review with `snorri drafts diff`, then `snorri drafts accept`
```

(inspect the staged proposal with `snorri drafts diff` before accepting;
`docs/review.md` explains what review proposes and why.)

## where to go next

- [how-it-works.md](how-it-works.md) — files, events, replay: the model
  behind everything above.
- [world-files.md](world-files.md) — the file format and every field.
- [editing-the-world.md](editing-the-world.md) — create, edit, retire,
  link, check, find, show.
- [command-dialect.md](command-dialect.md) — every `update` aspect.
- [generation.md](generation.md) / [review.md](review.md) — models,
  drafts, proposals.
- [errors.md](errors.md) — exit codes and messages, for scripting.