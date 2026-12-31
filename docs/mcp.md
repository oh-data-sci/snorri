# the mcp server

`snorri mcp` serves the world to mcp (model context protocol) clients:
read-only tools over stdio, with every answer filtered by **role**. one
server run embodies exactly one role — the gm by default, or one npc or
pc given with `--as`. an npc role cannot read facts it does not know:
the server is the enforcement point for invariant 9 (reads are
role-aware) and prd a1 (filter every read by role).

the tools are read-only by design. writes have no role semantics yet —
a future ai gm will log through a reviewed surface, not a raw one — so
`snorri` remains the tool the human gm plays with.

to connect a client and test the filter by hand — inspector, claude
code, claude desktop — see [mcp-clients.md](mcp-clients.md).

## starting a server

```bash
snorri mcp                                  # the gm role, this world
snorri mcp --root ~/campaigns/my-world      # an explicit world
snorri mcp --as npc.bram-aleson             # read as bram the barman
snorri mcp --as pc.asa                      # read as the pc asa
```

the role is validated against the world at start-up: `--as npc.nobody`
fails fast with exit 1 instead of silently reading a hollow world, and
`--as pc.bram-aleson` fails when bram is an npc. the server then speaks
stdio and blocks, as mcp clients expect; stop it with the client or
`ctrl-c`.

a client config entry looks like this:

```json
{
  "mcpServers": {
    "snorri": {
      "command": "snorri",
      "args": ["mcp", "--root", "/path/to/world", "--as", "npc.bram-aleson"]
    }
  }
}
```

to serve several roles, run one server per role — a role is a property
of the server, not of a call, so no client can talk its way into another
seat.

## the tools

**`find(query, limit=10)`** — ranked search by name, alias, tag or
prose; hits are `id`, `name` and `score`. the search index covers
public text only — names, aliases, tags and prose bodies — never facts,
so find results are safe under any role.

**`show(reference)`** — one entity by id, name, alias or slug: its
frontmatter fields, its prose body and its replayed state slice. what
survives the role filter is described below. an unknown reference is a
tool error (`no canon entity matches ...`); an ambiguous one lists its
candidates.

## what the role filter does

knowledge is a fact's `known_by` plus every `learned` event, exactly as
replay resolves it. given that:

| read | gm | npc / pc role |
| --- | --- | --- |
| entity fields, links, prose body | all | all |
| a fact the character knows | text, `truth`, `known_by` | `id` and `text` only — the truth ledger is redacted |
| a fact the character does not know | as above | **dropped entirely** |
| state: location (`location`, `dropped_at`, `party_here`) | shown | shown |
| state: gm ledger (`attitude`, `holder`, `clock_position`, situation `status`) | shown | redacted |

the redactions follow prd principle 6 — truth and knowledge are
recorded apart. a character reads what is known, not what is so: whether
a rumour is a rumour, who else knows a secret, how an npc feels, who
holds an item and where a situation's clock stands are the gm's ledger,
kept on the gm's side of the table.

the gate itself is one function — `read()` in `src/snorri/core/roles.py`
— and every role-aware read goes through it, even the gm default, which
is why the cli's `show` and the mcp `show` can never drift apart in what
they filter.

## worked example

in the sample village, `fact.cellar-smuggling` ("bram hides smuggled
goods under the tavern") is known only to bram:

```bash
snorri mcp --root examples/village --as npc.gorm-codline   # show bram -> facts: []
snorri mcp --root examples/village --as npc.bram-aleson    # show bram -> the fact, no ledger
snorri mcp --root examples/village                         # show bram -> fact + truth + known_by
```

and if the party learns the secret in play —
`snorri update knowledge --pc asa --fact cellar-smuggling` — then a
server started `--as pc.asa` reads the fact too, because `learned`
events feed the same knowledge map.