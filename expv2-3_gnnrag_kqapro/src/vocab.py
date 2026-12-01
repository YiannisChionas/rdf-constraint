"""Vocab builders shared by train.py and gnnrag.py (inference), so training
and inference always agree on entity/relation/word -> int id mappings.

Entity vocab covers ALL of kb.json's entities (not just ones seen in the
training examples) — the KB is small enough (17K entities) that this is
cheap, and it means inference-time subgraphs never hit an OOV entity.
Relation and word vocabs are learned from the training example set only, so
inference must handle OOV via a reserved index 0.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

_WORD_RE = re.compile(r"[a-z0-9]+")
VOCAB_SIZE = 8000


def tokenize(text: str) -> list[str]:
    return _WORD_RE.findall(text.lower())


def build_entity_vocab(kb) -> dict[str, int]:
    return {eid: i for i, eid in enumerate(sorted(kb.entities.keys()))}


def build_relation_vocab(examples: list[dict]) -> dict[str, int]:
    """Index 0 reserved for OOV (a relation name never seen during training)."""
    names: set[str] = set()
    for ex in examples:
        for _s, pred, _o, direction in ex["edges"]:
            names.add(f"{pred}|{direction}")
    return {"<OOV>": 0, **{r: i + 1 for i, r in enumerate(sorted(names))}}


def build_word_vocab(examples: list[dict], vocab_size: int = VOCAB_SIZE) -> dict[str, int]:
    """Index 0 reserved for OOV/padding."""
    word2idx: dict[str, int] = {}
    for ex in examples:
        for w in tokenize(ex["question"]):
            if w not in word2idx and len(word2idx) < vocab_size - 1:
                word2idx[w] = len(word2idx) + 1
    return word2idx


def save_vocabs(path: Path, entity2idx: dict, relation2idx: dict, word2idx: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "entity2idx": entity2idx,
        "relation2idx": relation2idx,
        "word2idx": word2idx,
    }), encoding="utf-8")


def load_vocabs(path: Path) -> tuple[dict, dict, dict]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return data["entity2idx"], data["relation2idx"], data["word2idx"]
