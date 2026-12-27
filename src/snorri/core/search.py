"""search index (story s1.5; arch d9).

sqlite fts5 with the trigram tokenizer over names, aliases, tags and prose,
plus a ranked edit-distance post-filter for typo tolerance: plain fts5 does
not do fuzzy, trigram gives substring recall, and the post-filter catches
transpositions and missing letters. the index is a disposable cache
(invariant 1): rows store (path, mtime, size), every read checks for drift
and incrementally reindexes changed files before querying;
`snorri index --rebuild` forces a full rebuild.
"""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from snorri.core.load import LoadedWorld

_WORD_RE = re.compile(r"[a-z0-9]+")
_INDEX_SCHEMA = """
CREATE TABLE IF NOT EXISTS files (
    path TEXT PRIMARY KEY,
    mtime REAL NOT NULL,
    size INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS entities (
    id TEXT PRIMARY KEY,
    path TEXT NOT NULL,
    name TEXT NOT NULL,
    words TEXT NOT NULL
);
CREATE VIRTUAL TABLE IF NOT EXISTS entities_fts USING fts5 (
    id UNINDEXED,
    text,
    tokenize = 'trigram'
);
"""


@dataclass(frozen=True)
class SearchHit:
    """one ranked search result."""

    score: float
    id: str
    name: str
    path: str


def _words(text: str) -> list[str]:
    return _WORD_RE.findall(text.lower())


def _edit_distance(left: str, right: str, limit: int) -> int:
    """levenshtein distance, capped at *limit* + 1 (early exit)."""
    if left == right:
        return 0
    if abs(len(left) - len(right)) > limit:
        return limit + 1
    previous = list(range(len(right) + 1))
    for i, lc in enumerate(left, start=1):
        current = [i]
        for j, rc in enumerate(right, start=1):
            value = min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (lc != rc))
            current.append(value)
        if min(current) > limit:
            return limit + 1
        previous = current
    return previous[-1]


def _token_threshold(token: str) -> int:
    if len(token) <= 4:
        return 1
    return 2


def _word_match(token: str, word: str) -> int:
    """0 = no match, else a 0..100 quality score for this word."""
    if word == token:
        return 100
    if word.startswith(token) or token.startswith(word):
        return 85
    if token in word or word in token:
        return 75
    threshold = _token_threshold(token)
    if len(word) <= len(token) + threshold and _edit_distance(token, word, threshold) <= threshold:
        return 60
    return 0


_FIELD_WEIGHTS = (("name", 2.0), ("aliases", 1.6), ("tags", 1.4), ("text", 1.0))


def _best_token_score(token: str, entity_words: dict[str, list[str]]) -> float:
    best = 0.0
    for field, weight in _FIELD_WEIGHTS:
        for word in entity_words.get(field, []):
            score = _word_match(token, word)
            if score:
                best = max(best, score * weight)
    return best


class SearchIndex:
    """the disposable search cache for one world repository."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._connection = sqlite3.connect(db_path)
        self._connection.executescript(_INDEX_SCHEMA)

    @classmethod
    def open(cls, root: Path) -> SearchIndex:
        """open (creating if needed) the index for the world at *root*."""
        state_dir = root / ".snorri"
        state_dir.mkdir(parents=True, exist_ok=True)
        return cls(state_dir / "index.db")

    def close(self) -> None:
        self._connection.close()

    def __enter__(self) -> SearchIndex:
        return self

    def __exit__(self, *_exc_info: object) -> None:
        self.close()

    # -- indexing ---------------------------------------------------------

    def rebuild(self, world: LoadedWorld) -> None:
        """drop everything and reindex every entity file."""
        self._connection.execute("DELETE FROM files")
        self._connection.execute("DELETE FROM entities")
        self._connection.execute("DELETE FROM entities_fts")
        for entity_id in world.entities:
            self._index_entity(world, entity_id)
        self._connection.commit()

    def sync(self, world: LoadedWorld) -> None:
        """incrementally reindex files whose (path, mtime, size) drifted."""
        known = {
            row[0]: (row[1], row[2])
            for row in self._connection.execute("SELECT path, mtime, size FROM files")
        }
        current: set[str] = set()
        for entity_id, path in world.sources.items():
            relative = str(path.relative_to(world.root))
            current.add(relative)
            stat = path.stat()
            if known.get(relative) != (stat.st_mtime, stat.st_size):
                self._index_entity(world, entity_id, relative=relative)
        for stale in set(known) - current:
            self._remove_path(stale)
        self._connection.commit()

    def _remove_path(self, relative: str) -> None:
        row = self._connection.execute("SELECT id FROM entities WHERE path = ?", (relative,)).fetchone()
        if row is not None:
            self._connection.execute("DELETE FROM entities WHERE id = ?", (row[0],))
            self._connection.execute("DELETE FROM entities_fts WHERE id = ?", (row[0],))
        self._connection.execute("DELETE FROM files WHERE path = ?", (relative,))

    def _index_entity(self, world: LoadedWorld, entity_id: str, relative: str | None = None) -> None:
        entity = world.entities[entity_id]
        path = world.sources[entity_id]
        if relative is None:
            relative = str(path.relative_to(world.root))
        stat = path.stat()
        self._remove_path(relative)
        aliases = getattr(entity, "aliases", [])
        tags = getattr(entity, "tags", [])
        fields = {
            "name": _words(entity.name),
            "aliases": _words(" ".join(aliases)),
            "tags": _words(" ".join(tags)),
            "text": _words(world.bodies[entity_id]),
        }
        self._connection.execute(
            "INSERT INTO entities (id, path, name, words) VALUES (?, ?, ?, ?)",
            (entity_id, relative, entity.name, json.dumps(fields)),
        )
        flat = " ".join(word for words in fields.values() for word in words)
        self._connection.execute(
            "INSERT INTO entities_fts (id, text) VALUES (?, ?)",
            (entity_id, flat),
        )
        self._connection.execute(
            "INSERT INTO files (path, mtime, size) VALUES (?, ?, ?)",
            (relative, stat.st_mtime, stat.st_size),
        )

    # -- querying ----------------------------------------------------------

    def search(self, query: str, limit: int = 10) -> list[SearchHit]:
        """ranked search; tolerates typos via the edit-distance post-filter.

        recall: fts5 trigram candidates when every token of at least three
        characters matches as a substring; otherwise (short or typo'd tokens)
        a full scan, so transpositions and missing letters are still found.
        ranking: the edit-distance post-filter below.
        """
        tokens = _words(query)
        if not tokens:
            return []
        rows = self._connection.execute("SELECT id, path, name, words FROM entities").fetchall()
        by_id = {row[0]: row for row in rows}
        candidate_sets: list[set[str]] = [
            ids for ids in (self.fts_candidates(token) for token in tokens) if ids
        ]
        if len(candidate_sets) == len(tokens) and candidate_sets:
            ids = candidate_sets[0]
            for other in candidate_sets[1:]:
                ids = ids & other
        else:
            ids = set(by_id)
        hits: list[SearchHit] = []
        for entity_id in ids:
            _, path, name, words_json = by_id[entity_id]
            entity_words: dict[str, list[str]] = json.loads(words_json)
            total = 0.0
            for token in tokens:
                score = _best_token_score(token, entity_words)
                if not score:
                    total = 0.0
                    break
                total += score
            if total:
                hits.append(SearchHit(score=round(total, 2), id=entity_id, name=name, path=path))
        hits.sort(key=lambda hit: (-hit.score, hit.name))
        return hits[:limit]

    def fts_candidates(self, token: str) -> set[str]:
        """ids whose indexed text contains *token* as a substring (fts5 trigram).

        returns the empty set for tokens under three characters (trigram has
        nothing to match); callers fall back to a scan in that case.
        """
        if len(token) < 3:
            return set()
        rows = self._connection.execute(
            "SELECT id FROM entities_fts WHERE entities_fts MATCH ?", (json.dumps(token),)
        ).fetchall()
        return {row[0] for row in rows}
