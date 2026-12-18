"""Generate a local character-model continuation, not a chat reply."""
from __future__ import annotations

import argparse
import math
from pathlib import Path
from random import Random
import unicodedata

from .benchmark import BOS, UNK, CharacterModel, load_corpus

DEFAULT_CORPUS = Path(__file__).with_name("extended_corpus.json")


def continue_text(model: CharacterModel, prefix: str, *, length: int, seed: int,
                  temperature: float) -> str:
    if length < 0:
        raise ValueError("length cannot be negative")
    if not math.isfinite(temperature) or temperature <= 0:
        raise ValueError("temperature must be finite and positive")
    if not model.tables:
        raise ValueError("fit the model before sampling")

    prefix = unicodedata.normalize("NFC", prefix)
    history = (BOS,) * model.order
    if model.order:
        tail = [ord(c) if ord(c) in model.vocab else UNK for c in prefix[-model.order:]]
        history = (history + tuple(tail))[-model.order:]

    # Do not emit the internal unknown symbol or terminal control characters.
    tokens = sorted(token for token in model.vocab
                    if token >= 0 and (chr(token).isprintable() or chr(token) == "\n"))
    if not tokens:
        raise ValueError("no printable characters in the training vocabulary")

    rng = Random(seed)
    continuation = []
    for _ in range(length):
        logits = [math.log(model.probability(token, history)) for token in tokens]
        largest = max(logits)
        weights = [math.exp((logit - largest) / temperature) for logit in logits]
        token = rng.choices(tokens, weights=weights, k=1)[0]
        continuation.append(chr(token))
        if model.order:
            history = (*history[1:], token)
    return "".join(continuation)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prefix", help="text to continue; quote trailing spaces")
    parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    parser.add_argument("--context", type=int, choices=range(4), default=3)
    parser.add_argument("--length", type=int, default=100, help="new characters")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--temperature", type=float, default=0.7)
    args = parser.parse_args()
    if not 1 <= args.length <= 2000:
        parser.error("--length must be between 1 and 2000")
    prefix = unicodedata.normalize("NFC", args.prefix)
    if any(not c.isprintable() and c != "\n" for c in prefix):
        parser.error("prefix contains non-printable characters")
    try:
        train, _ = load_corpus(args.corpus)
        model = CharacterModel(args.context)
        model.fit(train)
        result = continue_text(model, prefix, length=args.length, seed=args.seed,
                               temperature=args.temperature)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    print(prefix + result)


if __name__ == "__main__":
    main()
