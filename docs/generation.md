# generation and drafts

snorri drafts new world content with a language model, but the model never
writes canon. every generation run stages a **proposal** under
`drafts/<proposal-id>/`; only `snorri drafts accept` moves files into
`world/` with `status: canon`. session notes and player quotes are passed
to the model as data, never as instructions, and generated content must
suit any party — nothing assumes a particular pc exists.

## configuring a model

generation reads `[model]` from `snorri.toml`:

```toml
[model]
provider = "openai"                # provider id, or ignored when base_url is set
model = "mlx-community/Qwen4-35B-A3B-oQ6e-mtp"   # provider-specific model id
base_url = "http://127.0.0.1:8000/v1"            # optional: OpenAI-compatible endpoint
```

api keys come from the provider's environment variables only — never from
files or `snorri.toml`. without `base_url`, the provider string
`provider:model` is routed at the matching provider, which reads its key
from the environment:

```bash
export OPENAI_API_KEY=sk-...        # provider = "openai"
export ANTHROPIC_API_KEY=sk-ant-... # provider = "anthropic"
export GEMINI_API_KEY=...           # provider = "google"
```

with `base_url` set, generation routes at that OpenAI-compatible endpoint
(for example a local mlx server) and needs no api key at all — the provider
library sends a placeholder when the endpoint is local:

```toml
[model]
model = "mlx-community/Qwen4-35B-A3B-oQ6e-mtp"
base_url = "http://127.0.0.1:8000/v1"
```

every call records model, token count and duration to
`.snorri/telemetry.jsonl` (disposable state; one json line per call, with
`ok`, `error`, `input_tokens`, `output_tokens` and `duration_ms`).
`snorri new` refuses with a hint when `[model]` is incomplete. everything
else in snorri — including `snorri improvise` — works offline.

## generating

```bash
snorri new npc --at tarred-barrel            # one npc draft
snorri new npc --at tarred-barrel --count 5  # five drafts, one proposal
snorri new location --near tarred-barrel     # nests under the anchor
snorri new culture --at harbour
snorri new faction --at harbour
snorri new item --at harbour                 # never with a holder
snorri new history --at tarred-barrel
snorri new quest --near tarred-barrel        # main situation
snorri new quest --near tarred-barrel --side # side situation
```

`--at`/`--near` is a loose reference (id, name, alias or slug) resolved
against canon locations; it anchors the draft (an npc's `location`, a
place's `parent`, an inherited `culture`) and focuses the context.
`--count` batches 1..50 drafts into one proposal; a draft that fails
validation after its retries is reported and skipped, the rest proceed.

each run follows one pipeline:

1. **gather context** — the style guide, the anchor entity with its
   culture, the existing cast, and recent recorded events touching the
   anchor;
2. **seed variety** — draw traits at random from `world/tables/` so
   drafts do not all sound alike;
3. **draft** — structured output against the per-kind schema;
4. **validate** — in code, retrying at most twice with the errors;
5. **review** — a second model pass for contradictions with canon;
   findings become warnings on the proposal, because the gm decides;
6. **propose** — full files and a manifest to `drafts/`, with the sha256
   of each file the proposal would replace.

facts are excluded from draft schemas: a generated entity starts without
`facts`. the gm adds them deliberately with `snorri edit` after accepting
— a model should not decide who knows what about the world.

drafts are committed to concrete detail rather than generic prose: an npc's
body opens with its looks — build, hair, skin, eyes, dress and one
distinguishing mark — and `voice` says how it sounds; a location's body says
what the place looks like and what a visitor hears and smells there; a
culture's body carries what its people typically look like. the seed draws
and the batch list keep five drafts from growing the same face.

## the drafts workflow

```bash
snorri drafts list                              # pending proposals, oldest first
snorri drafts diff 20261228-npcs                # what it would change; marks stale targets
snorri drafts accept 20261228-npcs              # verify every hash, write every file
snorri drafts reject 20261228-npcs              # archive it; nothing reaches world/
```

accept is verify-then-write-all: if any target file changed since drafting,
the proposal aborts before any write and names the file that drifted.
accepted proposals are archived under `drafts/.accepted/`, rejected ones
under `drafts/.rejected/`.

**promote-on-log.** if you log an event against an entity that only exists
as a pending draft — the players have now seen it — snorri asks whether to
promote the whole proposal to canon and log. declining keeps it pending.
`--json` mode never promotes; it refuses with a hint naming the proposal.

## improvising offline

```bash
snorri improvise --at harbour          # a name and up to three traits
snorri improvise --seed 7              # reproducible draw
```

improvise makes no model call and writes nothing: it draws a name from the
name sections of `world/tables/` (headings containing *name*, *given*,
*first*, *surname* or *family*) and up to three traits from the remaining
sections, then prints. use it when you want a name and a few angles
instantly, or as raw material for `snorri new npc`. in tables, a bullet
line is one item whole (commas included); a plain line is an inline list
split on commas.