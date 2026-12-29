# the terminal interface

`snorri tui` opens the whole repository in one terminal app: three tabs —
**prep**, **play** and **review** — over the same services the cli uses. the
interface is a front end: it parses what you type and shows what the services
return; nothing is decided here that is not decided in `core` and `services`.

```bash
snorri tui                      # discover the world from the working directory
snorri tui --root /path/to/world
```

the app needs a working terminal; it does not need a model. every feature
below works offline — generation and the review recap skip with a note when
`[model]` is unset, exactly as in the cli.

## the tabs

### play

the screen to run a session from:

- **scene** — the current location with who and what is there, from replayed
  state. it follows the files: every command re-reads the world.
- **log** — every event of the active (or latest) session, as it happens.
- **command bar** — the cli's logging dialect, one line at a time:

  ```text
  update visit --location tarred-barrel
  update meet --npc bram --summary "haggled about the tide" --with asa
  update attitude --npc bram --toward party --to friendly --why "paid his debt"
  session start --day 2
  undo <event-id>
  show tarred barrel
  ```

  a bad line is refused with a message and writes nothing. `show` opens the
  entity view in a scrollable panel; escape or the close button closes it.
- **the command bar helps you type**:
  - **tab** completes the word under the cursor — commands, aspects, options,
    and values: world names for `--location`/`--npc`/…, the attitude words,
    `party` for `--toward`, recent event ids for `undo`. one completion is
    inserted; several are listed (in the hint line and a notification).
  - **up/down** recall the lines you submitted — including the refused ones —
    so a mistyped command is edited, not retyped; down walks back to the
    draft you were typing.
  - the line under the bar is a live syntax hint: what the command understood
    so far, and what tab would complete right now.
- **find bar** — search by name, alias, tag or text; enter opens the hit.

### prep

the world browser and the session sheet:

- the entity table lists every canon entity; select one to read it and edit
  its file in place (the editor is in the app — save writes the file through
  the same frontmatter round-trip as `snorri edit`, cancel changes nothing).
- **session sheet** — where the party is, who is there, the open threads with
  their clock positions and next steps, and the places the open clues point
  at. it is derived from canon plus replay, never stored twice. **save
  plan.md** writes it to `sessions/nnn/plan.md`.
- **improvise npc** — an offline sketch of an npc that fits the selected
  location; printed only, nothing is written.
- **new … (model)** — request a draft (`snorri new` in the terminal). with a
  model configured it runs on a worker and the proposal lands in `drafts/`
  for the gm to accept or reject; without `[model]` it is refused with a note.

### review

the post-session screen:

- **run review** runs the review service on a worker: recap (when a model is
  configured), loose ends, thin spots, and the attitude-baseline and clock
  proposals, staged as one proposal under `drafts/`.
- the **proposal queue** lists what review staged. select one and **diff** to
  see every file and event it would change, **accept** to apply it (atomic:
  it aborts if any target file changed since drafting), or **reject** to
  discard it.

## notes

- the tui never edits canon or existing events: play only appends, and
  corrections are `undo` (a retraction event), never an overwrite.
- reads are role-aware like every other read; the interface assumes no
  particular pc exists.
- `snorri tui` is a launcher: the cli stays fast for scripting because
  textual is imported only when the interface starts.
