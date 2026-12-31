# connecting an mcp client (testing)

how to start a real mcp client against `snorri mcp` and test the server
and the role filter by hand. the server itself — roles, tools, what the
filter redacts — is [mcp.md](mcp.md); this guide is the other side of
the wire.

## how the connection works

`snorri mcp` speaks stdio and blocks: **the client starts it as a
subprocess** — you never run it in a terminal first. the client's config
entry *is* the launch command, and the role is fixed per entry (`--as`),
so one entry is one role; add several entries to sit at several seats at
once.

the `snorri` executable must be reachable by the client. after
`uv tool install --editable .` (readme) it is on your `PATH` — but gui
apps like claude desktop do not see your shell's `PATH`. use an absolute
path in that case: `which snorri`, or the checkout's virtualenv binary
(`/path/to/snorri/.venv/bin/snorri`). likewise, give `--root` an
absolute path so the world cannot depend on the client's working
directory.

## 1. fastest: the mcp inspector

no client setup at all — the inspector starts the server for you and
opens a browser ui:

```bash
npx @modelcontextprotocol/inspector snorri mcp \
  --root /absolute/path/to/snorri/examples/village --as npc.gorm-codline
```

under **tools** you should see exactly two: `find` and `show`. call
`show` with `reference: bram` and check the result against the test plan
below. change `--as` and re-run to watch the same call answer a different
role.

## 2. claude code

```bash
claude mcp add snorri-gm -- snorri mcp --root /absolute/path/to/examples/village
claude mcp add snorri-bram -- snorri mcp --root /absolute/path/to/examples/village --as npc.bram-aleson
claude mcp list          # tries every server, prints a health status
```

everything after the `--` is passed to snorri untouched. inside a
session, `/mcp` shows connection state; the tools appear as
`mcp__snorri-gm__find`, `mcp__snorri-gm__show`, and so on.

scopes: the default (`local`) saves to `~/.claude.json` for you in this
project; `--scope project` writes a shareable `.mcp.json`; `--scope user`
applies to every project you open. remove with `claude mcp remove <name>`.

## 3. claude desktop

open the config from **Settings → Developer → Edit Config** (the file is
`~/Library/Application Support/Claude/claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "snorri-gm": {
      "command": "snorri",
      "args": ["mcp", "--root", "/absolute/path/to/examples/village"]
    },
    "snorri-bram": {
      "command": "snorri",
      "args": ["mcp", "--root", "/absolute/path/to/examples/village", "--as", "npc.bram-aleson"]
    }
  }
}
```

save, then **quit claude desktop completely** and reopen it — closing the
window is not enough, the config is read only at startup. if the server
shows no tools, check `~/Library/Logs/Claude/mcp.log`; the usual causes
are invalid json, a `command` not on the app's `PATH` (use the absolute
path), or a missed restart.

## 4. other clients

most local-first clients read the same `mcpServers` shape — cursor
(`~/.cursor/mcp.json` or the project's `.cursor/mcp.json`) and the vs
code `mcp.json` among them. one entry per role, `command` + `args`, and
the rules above (absolute paths, restart) apply the same way.

## the test plan

the sample village ships one secret: `fact.cellar-smuggling` ("bram
hides smuggled goods under the tavern"), known only to bram. connect the
roles above and call `show bram`:

| server role | `show bram` → facts | `show bram` → state |
| --- | --- | --- |
| `gm` | the fact, with `truth: true` and `known_by: [npc.bram-aleson]` | `attitude` and `location` |
| `npc.bram-aleson` | the fact's `id` and `text` only — no ledger | `location` only |
| `npc.gorm-codline` | **none** — gorm does not know the secret | `location` only |
| `pc.asa` | none — until the party learns it (below) | `location` only |

and the negative checks:

- `find` with `query: barman` hits `npc.bram-aleson` **under every
  role** — the index covers names, aliases, tags and prose only, never
  facts.
- `show` with an unknown reference is a tool error
  (`no canon entity matches ...`); an ambiguous one lists candidates.
- the tools are read-only: after a session of calls, `git status` in the
  world is still clean.
- a bad role fails fast at startup, not silently:
  `snorri mcp --root examples/village --as npc.nobody` exits 1 with
  `names no npc`.

learning the secret mid-test works without restarting anything — the
server re-reads the world and the session logs on every call:

```bash
snorri session start --root /absolute/path/to/examples/village --day 1
snorri update knowledge --root /absolute/path/to/examples/village \
  --pc asa --fact cellar-smuggling
```

now `show bram` as `pc.asa` returns the fact (redacted), and `session
end` closes the session again.

## automated tests

the same surface is gated in the repo, offline, with fastmcp's
in-memory client — no transport, no npx:

```bash
uv run pytest tests/test_mcp.py tests/test_roles.py
```

`tests/test_mcp.py` drives the done condition through `Client`: gorm
sees no facts, bram sees his redacted, asa sees what a `learned` event
taught her, the gm sees the ledger. when you change the filter, those
tests must stay green.