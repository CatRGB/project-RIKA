"""Learn word pieces without depending on the experiments package."""
from collections import Counter
from collections.abc import Mapping
import re
import unicodedata

SPANS = re.compile(r"\w+|\s+|[^\w\s]")


def merge(parts: tuple[str, ...], pair: tuple[str, str]) -> tuple[str, ...]:
    result = []
    i = 0
    while i < len(parts):
        if parts[i:i+2] == pair:
            result.append("".join(pair))
            i += 2
        else:
            result.append(parts[i])
            i += 1
    return tuple(result)


class PieceTokenizer:
    def __init__(self, texts: Mapping[str, str], limit: int):
        if limit < 0:
            raise ValueError("merge count must not be negative")
        self.base = {c for text in texts.values() for c in unicodedata.normalize("NFC", text)}
        words = Counter(tuple(span) for text in texts.values()
                        for span in SPANS.findall(unicodedata.normalize("NFC", text))
                        if re.fullmatch(r"\w+", span))
        self.merges = []
        for _ in range(limit):
            counts = Counter()
            for parts, n in words.items():
                for pair in zip(parts, parts[1:]):
                    counts[pair] += n
            if not counts:
                break
            best, count = min(counts.items(), key=lambda entry: (-entry[1], entry[0]))
            if count < 2:
                break
            self.merges.append(best)
            updated = Counter()
            for parts, n in words.items():
                updated[merge(parts, best)] += n
            words = updated

    def encode(self, text: str) -> list[str]:
        pieces = []
        for span in SPANS.findall(unicodedata.normalize("NFC", text)):
            parts = tuple(span)
            if re.fullmatch(r"\w+", span):
                for pair in self.merges:
                    parts = merge(parts, pair)
            pieces.extend(parts)
        return pieces
