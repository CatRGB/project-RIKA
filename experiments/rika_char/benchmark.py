"""CPU-only held-out comparison of character-context models."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import math
from pathlib import Path
from statistics import median
from time import perf_counter
import tracemalloc
import unicodedata

from rika_core.context_model import BOS, UNK, ContextModel

Corpus = dict[str, str]
CORPUS_PATH = Path(__file__).with_name("sample_corpus.json")


def normalize(text: str) -> str:
    return unicodedata.normalize("NFC", text.strip())


def load_corpus(path: Path) -> tuple[Corpus, Corpus]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    splits = []
    ids = set()
    seen = set()
    for label in ("train", "test"):
        split = {}
        for doc in raw[label]:
            doc_id, text = doc["id"], normalize(doc["text"])
            if not doc_id or doc_id in ids or not text or text in seen:
                raise ValueError(f"{label}: empty or duplicate document ({doc_id!r})")
            ids.add(doc_id)
            seen.add(text)
            split[doc_id] = text
        if not split:
            raise ValueError(f"{label}: no documents")
        splits.append(split)
    return splits[0], splits[1]


class CharacterModel(ContextModel):
    def fit(self, documents: Corpus) -> None:
        self.fit_sequences(map(ord, text) for text in documents.values())

    def score(self, documents: Corpus) -> tuple[dict[str, float], int, int]:
        bits_by_doc = {}
        characters = unknown = 0
        for doc_id, text in documents.items():
            context = (BOS,) * self.order
            bits = 0.0
            for char in text:
                token = ord(char)
                if token not in self.vocab:
                    token = UNK
                    unknown += 1
                bits -= math.log2(self.probability(token, context))
                if self.order:
                    context = (*context[1:], token)
            bits_by_doc[doc_id] = bits
            characters += len(text)
        return bits_by_doc, characters, unknown


@dataclass(frozen=True)
class Result:
    context: int
    bpc: float
    train_ms: float
    score_ms: float
    peak_kib: float
    unknown: int
    test_chars: int
    bits_by_doc: dict[str, float]


def run_one(order: int, train: Corpus, test: Corpus, repeats: int) -> Result:
    train_times, score_times = [], []
    for _ in range(repeats):
        model = CharacterModel(order)
        t0 = perf_counter()
        model.fit(train)
        t1 = perf_counter()
        model.score(test)
        t2 = perf_counter()
        train_times.append((t1 - t0) * 1000)
        score_times.append((t2 - t1) * 1000)
    # Measure memory separately so tracing does not distort the timing.
    tracemalloc.start()
    try:
        model = CharacterModel(order)
        model.fit(train)
        bits, characters, unknown = model.score(test)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return Result(order, sum(bits.values()) / characters, median(train_times),
                  median(score_times), peak / 1024, unknown, characters, bits)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, default=CORPUS_PATH)
    parser.add_argument("--repeats", type=int, default=7)
    parser.add_argument("--train-docs", type=int,
                        help="train on the first N training documents; leave the test split unchanged")
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be at least 1")
    train, test = load_corpus(args.corpus)
    if args.train_docs is not None:
        if not 1 <= args.train_docs <= len(train):
            parser.error("--train-docs must be between 1 and the number of training documents")
        train = dict(list(train.items())[:args.train_docs])
    results = [run_one(order, train, test, args.repeats) for order in range(4)]
    print(f"Train: {len(train)} docs / {sum(map(len, train.values()))} characters; "
          f"test: {len(test)} docs / {results[0].test_chars} characters")
    print(f"Unknown test characters: {results[0].unknown}")
    print("context     bpc   train ms   score ms    peak KiB")
    for r in results:
        print(f"{r.context:>7} {r.bpc:>7.3f} {r.train_ms:>10.2f}"
              f" {r.score_ms:>10.2f} {r.peak_kib:>11.1f}")
    print("\nBits/character by held-out document (context 0/1/2/3):")
    for doc_id, text in test.items():
        scores = " / ".join(f"{r.bits_by_doc[doc_id] / len(text):.3f}" for r in results)
        print(f"{doc_id}: {scores}")


if __name__ == "__main__":
    main()
