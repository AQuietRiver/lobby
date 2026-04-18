"""
Entity resolution layer: matches the same person or organization across
Congress.gov, FEC, and LDA using name normalization + fuzzy matching.

Strategy:
1. Normalize all names (lowercase, strip punctuation, expand common abbreviations)
2. Build an inverted index on normalized tokens
3. Score candidate pairs by token overlap + known ID matches
4. Deduplicate below a similarity threshold and emit a canonical entity ID
"""
import re
import unicodedata
from collections import defaultdict
from difflib import SequenceMatcher
from typing import Any


# Common abbreviations that appear differently across sources
_ABBREVIATIONS = {
    "corp": "corporation",
    "inc": "incorporated",
    "llc": "limited liability company",
    "ltd": "limited",
    "assoc": "associates",
    "intl": "international",
    "natl": "national",
    "govt": "government",
    "dept": "department",
    "rep": "representative",
    "sen": "senator",
}

# FEC candidate IDs aligned with bioguide IDs (maintained separately; this is a seed set)
_KNOWN_ID_MAP: dict[str, str] = {
    # "fec_candidate_id": "bioguide_id"
    # Populated during first full ingestion run
}


def normalize_name(name: str) -> str:
    """
    Produce a canonical lowercase string for comparison.
    Strips punctuation, expands abbreviations, removes honorifics.
    """
    if not name:
        return ""

    # Unicode normalization (handles accented chars)
    name = unicodedata.normalize("NFKD", name)
    name = name.encode("ascii", "ignore").decode("ascii")

    name = name.lower().strip()

    # Remove honorifics that pollute name matching
    for prefix in ("sen.", "rep.", "mr.", "mrs.", "ms.", "dr.", "hon."):
        name = name.replace(prefix, "")

    # Remove non-alphanumeric except spaces
    name = re.sub(r"[^a-z0-9 ]", " ", name)

    # Expand abbreviations
    tokens = name.split()
    tokens = [_ABBREVIATIONS.get(t, t) for t in tokens]

    # Collapse extra whitespace
    return " ".join(t for t in tokens if t)


def similarity(a: str, b: str) -> float:
    """Token-aware similarity score between two strings (0–1)."""
    a_norm = normalize_name(a)
    b_norm = normalize_name(b)

    if a_norm == b_norm:
        return 1.0

    # Jaccard similarity on token sets
    a_tokens = set(a_norm.split())
    b_tokens = set(b_norm.split())
    if not a_tokens or not b_tokens:
        return 0.0

    intersection = a_tokens & b_tokens
    union = a_tokens | b_tokens
    jaccard = len(intersection) / len(union)

    # SequenceMatcher catches cases like abbreviation vs full name
    seq = SequenceMatcher(None, a_norm, b_norm).ratio()

    return (jaccard * 0.6 + seq * 0.4)


class EntityResolver:
    """
    Stateful resolver that accumulates records from multiple API sources
    and produces a deduplicated entity list with cross-source ID mappings.
    """

    def __init__(self, similarity_threshold: float = 0.82):
        self.threshold = similarity_threshold
        # canonical_id → merged entity dict
        self._entities: dict[str, dict] = {}
        # normalized_name → [canonical_id]  (lookup index)
        self._name_index: dict[str, list[str]] = defaultdict(list)
        # source_id → canonical_id
        self.id_map: dict[str, str] = {}

    def add(self, record: dict, source_id_field: str = "id") -> str:
        """
        Add a record from any source. Returns the canonical ID (merged or new).
        """
        source_id = record.get(source_id_field, "")
        name = record.get("name", "")
        norm = normalize_name(name)

        # Check known ID mappings first (exact resolution)
        if source_id in self.id_map:
            canonical_id = self.id_map[source_id]
            self._merge(canonical_id, record)
            return canonical_id

        # Find best fuzzy match among existing entities
        best_id: str | None = None
        best_score = 0.0
        for candidate_id in self._name_index.get(norm.split()[0] if norm else "", []):
            candidate_name = self._entities[candidate_id].get("name", "")
            score = similarity(name, candidate_name)
            if score > best_score:
                best_score = score
                best_id = candidate_id

        if best_score >= self.threshold and best_id:
            self._merge(best_id, record)
            self.id_map[source_id] = best_id
            return best_id

        # New canonical entity
        canonical_id = source_id or f"resolved_{len(self._entities)}"
        self._entities[canonical_id] = {**record, "canonical_id": canonical_id, "source_ids": [source_id]}
        if norm:
            first_token = norm.split()[0]
            self._name_index[first_token].append(canonical_id)
        self.id_map[source_id] = canonical_id
        return canonical_id

    def get_entities(self) -> list[dict]:
        return list(self._entities.values())

    def _merge(self, canonical_id: str, new_record: dict) -> None:
        """Merge a new record into an existing canonical entity, preferring non-null fields."""
        existing = self._entities[canonical_id]
        for key, value in new_record.items():
            if key == "source_ids":
                existing.setdefault("source_ids", [])
                if value not in existing["source_ids"]:
                    existing["source_ids"].append(value)
            elif key not in existing or existing[key] is None:
                existing[key] = value
        # Track all source origins
        new_source = new_record.get("source")
        sources = existing.get("sources", [])
        if new_source and new_source not in sources:
            sources.append(new_source)
        existing["sources"] = sources
