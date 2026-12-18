"""Shared, dependency-free interpolated token predictor."""
from collections import Counter, defaultdict
from collections.abc import Iterable

BOS = -1
UNK = -2


class ContextModel:
    """Add-one unigram plus Witten–Bell-style interpolated suffix counts."""

    def __init__(self, order: int):
        if type(order) is not int or not 0 <= order <= 12:
            raise ValueError("order must be 0–12")
        self.order = order
        self.vocab: set[int] = {UNK}
        self.tables: dict[tuple[int, ...], tuple[int, Counter]] = {}

    def fit_sequences(self, sequences: Iterable[Iterable[int]]) -> None:
        counts = defaultdict(Counter)
        self.vocab = {UNK}
        for tokens in sequences:
            context = (BOS,) * self.order
            for token in tokens:
                self.vocab.add(token)
                counts[()][token] += 1
                for length in range(1, self.order + 1):
                    counts[context[-length:]][token] += 1
                if self.order:
                    context = (*context[1:], token)
        if not counts:
            raise ValueError("at least one training token is required")
        self.tables = {context: (sum(counter.values()), counter)
                       for context, counter in counts.items()}

    def probability(self, token: int, context: tuple[int, ...]) -> float:
        if token not in self.vocab:
            token = UNK
        total, counter = self.tables[()]
        p = (counter[token] + 1) / (total + len(self.vocab))
        for length in range(1, min(self.order, len(context)) + 1):
            entry = self.tables.get(context[-length:])
            if entry is not None:
                total, counter = entry
                distinct = len(counter)
                p = (counter[token] + distinct * p) / (total + distinct)
        return p
