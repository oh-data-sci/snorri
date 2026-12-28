"""repository layout and initialisation (story s1.7; arch §4.3).

one repository holds one world and one party. `init_repository` creates the
full skeleton: config, style guide, world type directories, party, sessions,
drafts (with accepted/rejected archives) and the disposable `.snorri/` state
directory. world files carry `status: canon | retired` only; drafts live under
`drafts/` until accepted (prd "draft semantics").
"""

from __future__ import annotations

from pathlib import Path

#: entity-type directories under world/, plus tables for offline improvising.
WORLD_DIRS: tuple[str, ...] = (
    "locations",
    "npcs",
    "cultures",
    "factions",
    "items",
    "history",
    "situations",
    "tables",
)

#: top-level directories created by init (relative to the repository root).
TOP_DIRS: tuple[str, ...] = ("party", "sessions", "drafts", "drafts/.accepted", "drafts/.rejected", ".snorri")

STARTER_TOML = """\
[world]
name = ""            # name of this world

[model]
provider = ""        # e.g. anthropic, openai, google, ollama
model = ""           # provider-specific model id; keys come from the environment
base_url = ""        # optional: OpenAI-compatible endpoint, e.g. http://127.0.0.1:8000/v1

[paths]
# optional overrides; defaults follow the snorri repository layout
"""

STARTER_STYLE = """\
# style guide

tone, naming rules and things to avoid for this world. this file feeds every
generation request (arch §3.2 step 1), so write it for a model: short rules,
concrete examples.

## tone

## naming

## avoid
"""

GITIGNORE_LINES = (".snorri/",)


class AlreadyAWorldError(Exception):
    """the directory already contains a snorri world."""


class NotEmptyError(Exception):
    """the directory is non-empty and --force was not given."""


def _ensure_dir(root: Path, relative: str) -> Path:
    directory = root / relative
    directory.mkdir(parents=True, exist_ok=True)
    keep = directory / ".gitkeep"
    if not keep.exists():
        keep.touch()
    return directory


def _write_if_absent(root: Path, relative: str, content: str) -> None:
    target = root / relative
    if not target.exists():
        target.write_text(content, encoding="utf-8")


def init_repository(path: Path, *, force: bool = False) -> Path:
    """create a snorri world repository at *path*; return the resolved root.

    raises AlreadyAWorldError if a world exists there, NotEmptyError if the
    directory has unrelated content and *force* is not set. existing files are
    never overwritten.
    """
    root = path.resolve()
    if root.exists() and not root.is_dir():
        raise NotADirectoryError(root)
    root.mkdir(parents=True, exist_ok=True)

    if (root / "snorri.toml").exists():
        raise AlreadyAWorldError(f"{root} already holds a snorri world (snorri.toml exists)")

    unrelated = [entry for entry in root.iterdir() if entry.name not in {".git", ".gitignore"}]
    if unrelated and not force:
        names = ", ".join(sorted(entry.name for entry in unrelated))
        raise NotEmptyError(f"{root} is not empty ({names}); pass --force to initialise anyway")

    _write_if_absent(root, "snorri.toml", STARTER_TOML)
    _write_if_absent(root, "style.md", STARTER_STYLE)
    for relative in WORLD_DIRS:
        _ensure_dir(root, f"world/{relative}")
    for relative in TOP_DIRS:
        _ensure_dir(root, relative)

    gitignore = root / ".gitignore"
    if gitignore.exists():
        existing = gitignore.read_text(encoding="utf-8").splitlines()
        missing = [line for line in GITIGNORE_LINES if line not in existing]
    else:
        missing = list(GITIGNORE_LINES)
    if missing:
        with gitignore.open("a", encoding="utf-8") as handle:
            if gitignore.stat().st_size and not gitignore.read_text(encoding="utf-8").endswith("\n"):
                handle.write("\n")
            handle.write("\n".join(missing) + "\n")

    return root
