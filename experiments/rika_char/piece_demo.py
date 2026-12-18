"""A local word-piece experiment: train pair merges and sample a continuation."""
from __future__ import annotations

import argparse
import math
from pathlib import Path
from random import Random

from .benchmark import BOS, UNK, ContextModel, Corpus, load_corpus
from .generate import DEFAULT_CORPUS

from rika_core.piece_tokenizer import PieceTokenizer, merge


class PieceModel(ContextModel):
    def fit(self, documents: Corpus, merges: int = 96) -> None:
        self.tokenizer = PieceTokenizer(documents, merges)
        split = [self.tokenizer.encode(text) for text in documents.values()]
        self.pieces = sorted(self.tokenizer.base | {piece for row in split for piece in row})
        self.ids = {piece: idx for idx, piece in enumerate(self.pieces)}
        self.fit_sequences(([self.ids[piece] for piece in row] for row in split))
        self.vocab.update(self.ids.values())  # Leave a path via individual seen characters.

    def sample(self, prefix: str, *, length: int, seed: int, temperature: float) -> str:
        if not math.isfinite(temperature) or temperature <= 0 or length < 0:
            raise ValueError("temperature must be finite and positive; length cannot be negative")
        if not self.tables:
            raise ValueError("fit the model before sampling")
        history = (BOS,) * self.order
        if self.order:
            tail = [self.ids.get(piece, UNK) for piece in self.tokenizer.encode(prefix)]
            history = (history + tuple(tail))[-self.order:]
        ids = [idx for idx, piece in enumerate(self.pieces)
               if piece.isprintable() or piece == "\n"]
        if not ids:
            raise ValueError("no printable pieces in the training vocabulary")
        rng = Random(seed)
        out = []
        for _ in range(length):
            logits = [math.log(self.probability(idx, history)) for idx in ids]
            largest = max(logits)
            weights = [math.exp((x - largest) / temperature) for x in logits]
            chosen = rng.choices(ids, weights=weights, k=1)[0]
            out.append(self.pieces[chosen])
            if self.order:
                history = (*history[1:], chosen)
        return "".join(out)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prefix")
    parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    parser.add_argument("--context", type=int, choices=range(4), default=3)
    parser.add_argument("--merges", type=int, default=96)
    parser.add_argument("--length", type=int, default=45, help="new pieces, not characters")
    parser.add_argument("--seed", type=int, default=17)
    parser.add_argument("--temperature", type=float, default=0.7)
    args = parser.parse_args()
    if not 1 <= args.length <= 500 or not 0 <= args.merges <= 512:
        parser.error("--length must be 1–500; --merges must be 0–512")
    if any(not c.isprintable() and c != "\n" for c in args.prefix):
        parser.error("prefix contains non-printable characters")
    try:
        train, _ = load_corpus(args.corpus)
        model = PieceModel(args.context)
        model.fit(train, args.merges)
        text = model.sample(args.prefix, length=args.length, seed=args.seed,
                            temperature=args.temperature)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    print(args.prefix + text)


if __name__ == "__main__":
    main()
