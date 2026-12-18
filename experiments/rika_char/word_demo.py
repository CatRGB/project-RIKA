"""Continue a text with the local word-context baseline."""
from __future__ import annotations

import argparse
import math
from pathlib import Path
from random import Random
import re
import unicodedata

from .benchmark import BOS, UNK, ContextModel, Corpus, load_corpus
from .generate import DEFAULT_CORPUS

PUNCTUATION = frozenset(".,!?;:")
TOKEN_PATTERN = re.compile(r"[^\W_]+(?:[-’'][^\W_]+)*|[.,!?;:]", re.UNICODE)


def tokenize(text: str) -> list[str]:
    return TOKEN_PATTERN.findall(unicodedata.normalize("NFC", text))


class WordModel(ContextModel):
    def fit(self, documents: Corpus) -> None:
        tokenized = [tokenize(text) for text in documents.values()]
        self.words = sorted({word for sequence in tokenized for word in sequence})
        self.ids = {word: token for token, word in enumerate(self.words)}
        self.fit_sequences(([self.ids[word] for word in row] for row in tokenized))

    def unseen_words(self, documents: Corpus) -> tuple[int, int]:
        words = [word for text in documents.values() for word in tokenize(text)
                 if word not in PUNCTUATION]
        return sum(word not in self.ids for word in words), len(words)

    def continue_tokens(self, prefix: str, *, length: int, seed: int,
                        temperature: float) -> list[str]:
        if not math.isfinite(temperature) or temperature <= 0 or length < 0:
            raise ValueError("temperature must be finite and positive; length cannot be negative")
        if not self.tables:
            raise ValueError("fit the model before sampling")

        history = (BOS,) * self.order
        if self.order:
            tail = [self.ids.get(word, UNK) for word in tokenize(prefix)[-self.order:]]
            history = (history + tuple(tail))[-self.order:]
        tokens = range(len(self.words))
        rng = Random(seed)
        result = []
        for _ in range(length):
            logits = [math.log(self.probability(token, history)) for token in tokens]
            largest = max(logits)
            weights = [math.exp((logit - largest) / temperature) for logit in logits]
            token = rng.choices(tokens, weights=weights, k=1)[0]
            result.append(self.words[token])
            if self.order:
                history = (*history[1:], token)
        return result


def append_tokens(prefix: str, continuation: list[str]) -> str:
    out = prefix
    for word in continuation:
        if word in PUNCTUATION:
            out = out.rstrip() + word
        else:
            if out and not out[-1].isspace():
                out += " "
            out += word
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prefix", help="text to continue")
    parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    parser.add_argument("--context", type=int, choices=range(4), default=2)
    parser.add_argument("--length", type=int, default=14, help="new words or punctuation marks")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--temperature", type=float, default=0.7)
    args = parser.parse_args()
    if not 1 <= args.length <= 300:
        parser.error("--length must be between 1 and 300")
    if any(not c.isprintable() and c != "\n" for c in args.prefix):
        parser.error("prefix contains non-printable characters")
    try:
        train, _ = load_corpus(args.corpus)
        model = WordModel(args.context)
        model.fit(train)
        result = model.continue_tokens(args.prefix, length=args.length, seed=args.seed,
                                       temperature=args.temperature)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    print(append_tokens(args.prefix, result))


if __name__ == "__main__":
    main()
