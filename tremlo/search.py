"""Free-text search over node names and descriptions (Relate's full-text index).

Turns incident-style phrases ("checkout 502s", "the payments firewall") into node ids.
Pipeline: normalise the text -> BM25 full-text search -> re-rank by node type.
"""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field

import relate

from tremlo import graph
from tremlo.queries import NodeNotFound, QueryResult, _public, node_index

# Words that say nothing about *which* node is meant.
NOISE = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "it", "its", "this", "that", "these",
    "those", "my", "our", "we", "i", "me", "of", "to", "in", "on", "at", "for", "from", "by", "with",
    "and", "or", "not", "no", "if", "do", "does", "did", "has", "have", "had", "what", "why", "how",
    "which", "who", "when", "where", "can", "could", "will", "would", "should", "all", "any", "some",
    "throwing", "returning", "getting", "giving", "seeing", "failing", "failed", "failure", "broken",
    "down", "error", "errors", "issue", "issues", "problem", "problems", "wrong", "slow", "timeout",
    "timeouts", "changed", "change", "breaks", "break", "affected", "affect", "service", "services",
}  # fmt: skip
# Terms the node descriptions do not contain (the others, like "firewall" and "db", already appear).
SYNONYMS = {
    "k8s": ("kubernetes", "eks"),
    "kube": ("kubernetes",),
    "lb": ("load", "balancer"),
    "loadbalancer": ("load", "balancer"),
    "postgres": ("database",),
    "postgresql": ("database",),
    "sql": ("database",),
    "rds": ("database",),
    "elasticache": ("cache", "redis"),
    "bucket": ("s3",),
    "network": ("vpc", "subnet"),
}
# Tie-break when scores are close: incident phrases usually mean a running thing, not a change record.
LABEL_PREFERENCE = {
    "Service": 1.0,
    "DataStore": 0.95,
    "Resource": 0.9,
    "Pipeline": 0.8,
    "Change": 0.7,
    "Control": 0.7,
}
FETCH = 25  # candidates pulled from the index before re-ranking
ID_MATCH_BONUS = 1.5  # one-word query that names the node (also catches plurals and typos)

SEARCH_CYPHER = (
    "MATCH (n:Node)\n"
    "SEARCH n IN (FULLTEXT INDEX node_text FOR $q LIMIT $limit) SCORE AS bm25\n"
    "RETURN n.id AS id, n.description AS description, bm25\n"
    "ORDER BY bm25 DESC"
)


@dataclass
class Resolution:
    """How a user's text became a node id."""

    text: str
    id: str
    via: str  # "id" (exact) or "search"
    label: str
    score: float | None = None
    fuzzy: bool = False
    alternatives: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"text": self.text, "id": self.id, "via": self.via, "fuzzy": self.fuzzy, "alternatives": self.alternatives}


def tokens(text: str) -> list[str]:
    """Lower-cased search words with noise, HTTP status codes and 1-letter bits removed.

    Only letters and digits survive, so nothing can act as search-syntax (quotes, `:`, `*`, ...).
    """
    words = re.findall(r"[a-z0-9]+", text.lower())
    kept = [w for w in words if len(w) > 1 and w not in NOISE and not re.fullmatch(r"\d{3}s?", w)]
    return list(dict.fromkeys(kept))


def _variants(word: str) -> list[str]:
    """The word, its singular/plural twin, and any synonyms."""
    twin = word[:-1] if word.endswith("s") and len(word) > 3 else word + "s"
    return [word, twin, *SYNONYMS.get(word, ())]


def normalize(text: str) -> str:
    """The full-text query string for `text`. Raises ValueError if nothing searchable is left."""
    words = tokens(text)
    if not words:
        raise ValueError(f"nothing searchable in {text!r}: add a node name or a word like 'database'")
    return " ".join(dict.fromkeys(v for w in words for v in _variants(w)))


def _coverage(words: list[str], node_words: set[str], fuzzy: bool) -> float:
    """Fraction of the query's words that appear in the node's id or description."""
    def hit(word: str) -> bool:
        if any(v in node_words for v in _variants(word)):
            return True
        return fuzzy and bool(difflib.get_close_matches(word, node_words, n=1, cutoff=0.8))

    return sum(hit(w) for w in words) / len(words)


def _names_node(word: str, node_id: str, fuzzy: bool) -> bool:
    """Does this single word stand for the whole node id (exactly, as a plural, or as a typo)?"""
    if node_id in _variants(word):
        return True
    return fuzzy and difflib.SequenceMatcher(None, word, node_id).ratio() >= 0.85


def find_node(
    conn: relate.Connection, text: str, k: int = 5, exclude_labels: tuple[str, ...] = ()
) -> QueryResult:
    """Top-`k` nodes matching `text`, best first. Falls back to fuzzy matching for typos."""
    query = normalize(text)
    params = {"q": query, "limit": FETCH}
    rows = graph.run(conn, SEARCH_CYPHER, params)
    fuzzy = False
    if not rows:
        typo_query = " ".join(f"{w}~" for w in tokens(text) if len(w) >= 4)
        if typo_query:
            params = {"q": typo_query, "limit": FETCH}
            rows = graph.run(conn, SEARCH_CYPHER, params)
            fuzzy = bool(rows)

    index = node_index(conn)
    words = tokens(text)
    hits = []
    for row in rows:
        info = index[row["id"]]
        if info["label"] in exclude_labels:
            continue
        node_words = set(re.findall(r"[a-z0-9]+", f"{row['id']} {row['description'] or ''}".lower()))
        # BM25 x node-type preference x how many of the query's words the node covers.
        score = row["bm25"] * LABEL_PREFERENCE.get(info["label"], 0.7)
        score *= 0.5 + 0.5 * _coverage(words, node_words, fuzzy)
        if len(words) == 1 and _names_node(words[0], row["id"], fuzzy):
            score *= ID_MATCH_BONUS
        hits.append({**_public(info), "score": round(score, 4), "bm25": round(row["bm25"], 4)})
    exact = text.strip()
    hits.sort(key=lambda h: (h["id"] != exact, -h["score"], h["id"]))
    hits = hits[:k]
    for rank, hit in enumerate(hits, start=1):
        hit["rank"] = rank

    return QueryResult(
        kind="find",
        subject=text,
        answer_nodes=hits,
        paths=[],
        cypher=SEARCH_CYPHER,
        params=params,
        nodes={h["id"]: _public(index[h["id"]]) for h in hits},
        extra={"query": text, "terms": params["q"], "fuzzy": fuzzy},
    )


def resolve(
    conn: relate.Connection, text: str, exclude_labels: tuple[str, ...] = ("Change",)
) -> Resolution:
    """Turn an exact node id, or free text, into one node id. Raises NodeNotFound if nothing fits."""
    index = node_index(conn)
    wanted = text.strip()
    if wanted in index:
        return Resolution(text, wanted, "id", index[wanted]["label"])
    suggestions = difflib.get_close_matches(wanted, list(index), n=3, cutoff=0.5)
    try:
        result = find_node(conn, wanted, k=3, exclude_labels=exclude_labels)
    except ValueError:
        raise NodeNotFound(text, suggestions) from None
    if not result.answer_nodes:
        raise NodeNotFound(text, suggestions)
    top = result.answer_nodes[0]
    close = [h["id"] for h in result.answer_nodes[1:] if h["score"] >= 0.75 * top["score"]]
    return Resolution(text, top["id"], "search", top["label"], top["score"], result.extra["fuzzy"], close)
