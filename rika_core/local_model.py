"""Versioned CPU language model for local text completion, not a chat engine."""
from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
from random import Random
import tempfile

from .context_model import BOS, UNK, ContextModel
from .piece_tokenizer import PieceTokenizer

FORMAT = "rika-piece-lm-v1"
DEFAULT_MODEL = Path.home() / ".local/share/rika/models/local-piece-v1.json"
MAX_FILE_BYTES = 16 * 1024 * 1024
MAX_PROMPT_CHARS = 2048
MAX_NEW_TOKENS = 128


class ModelFormatError(ValueError):
    """The local model file is invalid or incompatible."""


@dataclass(frozen=True)
class Completion:
    text: str  # New text only; never repeats the prefix.
    stop_reason: str  # "end" or "length".
    tokens_generated: int


class LocalLanguageModel:
    """Load once, then call complete() without training or touching the database."""

    capability = "text-completion"

    def __init__(self, tokenizer: PieceTokenizer, pieces: list[str], model: ContextModel):
        self._tokenizer = tokenizer
        self._pieces = tuple(pieces)
        self._ids = {p: i for i, p in enumerate(pieces)}
        self._model = model
        self._eos = len(pieces)

    @property
    def order(self) -> int:
        return self._model.order

    @classmethod
    def train(cls, texts: Mapping[str, str], *, order: int = 3, merges: int = 96) -> LocalLanguageModel:
        if not texts or not any(text.strip() for text in texts.values()):
            raise ValueError("training requires non-empty text")
        if type(merges) is not int or not 0 <= merges <= 512:
            raise ValueError("merges must be 0–512")
        model = ContextModel(order)
        tokenizer = PieceTokenizer(texts, merges)
        rows = [tokenizer.encode(text) for text in texts.values()]
        pieces = sorted(tokenizer.base | {p for row in rows for p in row})
        ids = {p: i for i, p in enumerate(pieces)}
        eos = len(pieces)
        model.fit_sequences(([*(ids[p] for p in row), eos] for row in rows))
        model.vocab.update(ids.values())
        return cls(tokenizer, pieces, model)

    def _encode(self, text: str) -> list[int]:
        return [self._ids.get(piece, UNK) for piece in self._tokenizer.encode(text)]

    def complete(self, prompt: str, *, max_new_tokens: int = 48, seed: int | None = None,
                 temperature: float = 0.7) -> Completion:
        if not isinstance(prompt, str) or len(prompt) > MAX_PROMPT_CHARS:
            raise ValueError(f"prompt must be text of at most {MAX_PROMPT_CHARS} characters")
        if any(not c.isprintable() and c != "\n" for c in prompt):
            raise ValueError("prompt has non-printable characters")
        if type(max_new_tokens) is not int or not 1 <= max_new_tokens <= MAX_NEW_TOKENS:
            raise ValueError(f"max_new_tokens must be 1–{MAX_NEW_TOKENS}")
        if not math.isfinite(temperature) or not 0.05 <= temperature <= 2:
            raise ValueError("temperature must be between 0.05 and 2")

        history = (BOS,) * self.order
        if self.order:
            history = (history + tuple(self._encode(prompt)))[-self.order:]
        candidates = [i for i, piece in enumerate(self._pieces)
                      if piece.isprintable() or piece == "\n"] + [self._eos]
        rng = Random(seed)
        out = []
        for _ in range(max_new_tokens):
            logits = [math.log(self._model.probability(i, history)) for i in candidates]
            largest = max(logits)
            weights = [math.exp((x - largest) / temperature) for x in logits]
            token = rng.choices(candidates, weights=weights, k=1)[0]
            if token == self._eos:
                return Completion("".join(out), "end", len(out))
            out.append(self._pieces[token])
            if self.order:
                history = (*history[1:], token)
        return Completion("".join(out), "length", len(out))

    def measure(self, documents: Mapping[str, str]) -> tuple[float, int, int]:
        """Loss in bits, number of pieces incl. EOS, count of unknown pieces."""
        loss = 0.0
        count = unknown = 0
        for text in documents.values():
            history = (BOS,) * self.order
            for token in [*self._encode(text), self._eos]:
                loss -= math.log2(self._model.probability(token, history))
                count += 1
                unknown += token == UNK
                if self.order:
                    history = (*history[1:], token)
        return loss, count, unknown

    def save(self, path: Path) -> None:
        payload = {
            "format": FORMAT,
            "order": self.order,
            "pieces": list(self._pieces),
            "alphabet": sorted(self._tokenizer.base),
            "merges": self._tokenizer.merges,
            "counts": [[list(ctx), sorted(counter.items())]
                       for ctx, (_, counter) in sorted(self._model.tables.items())],
        }
        encoded = (json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
        if len(encoded) > MAX_FILE_BYTES:
            raise ValueError("model exceeds the file size limit")
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
                tmp = Path(handle.name)
                handle.write(encoded)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, path)
        finally:
            if tmp is not None:
                tmp.unlink(missing_ok=True)

    @classmethod
    def load(cls, path: Path) -> LocalLanguageModel:
        with Path(path).open("rb") as handle:
            raw = handle.read(MAX_FILE_BYTES + 1)
        if len(raw) > MAX_FILE_BYTES:
            raise ModelFormatError("model exceeds the file size limit")
        try:
            return cls._from_payload(json.loads(raw))
        except (ValueError, KeyError, TypeError, RecursionError, OverflowError) as exc:
            raise ModelFormatError(f"incompatible or damaged RIKA model: {exc}") from exc

    @classmethod
    def _from_payload(cls, data: dict) -> LocalLanguageModel:
        if not isinstance(data, dict) or data.get("format") != FORMAT:
            raise ValueError("unsupported format")
        model = ContextModel(data["order"])
        alphabet = data["alphabet"]
        if not isinstance(alphabet, list) or not alphabet or any(
                not isinstance(c, str) or len(c) != 1 for c in alphabet):
            raise ValueError("invalid alphabet")
        tokenizer = PieceTokenizer({}, 0)
        tokenizer.base = set(alphabet)
        eligible = set(alphabet)
        merges = data["merges"]
        if not isinstance(merges, list) or len(merges) > 512:
            raise ValueError("invalid merges")
        for pair in merges:
            if not isinstance(pair, list) or len(pair) != 2 or any(
                    not isinstance(p, str) or p not in eligible for p in pair):
                raise ValueError("invalid merge pair")
            tokenizer.merges.append(tuple(pair))
            eligible.add("".join(pair))
        pieces = data["pieces"]
        if not isinstance(pieces, list) or not pieces or any(
                not isinstance(p, str) or p not in eligible for p in pieces):
            raise ValueError("invalid pieces")
        if pieces != sorted(set(pieces)) or not tokenizer.base.issubset(pieces):
            raise ValueError("pieces must be unique, sorted and contain the alphabet")

        eos = len(pieces)
        model.vocab.update(range(eos + 1))
        rows = data["counts"]
        if not isinstance(rows, list) or not rows:
            raise ValueError("missing counts")
        for context, counts in rows:
            if not isinstance(context, list) or len(context) > model.order or any(
                    type(t) is not int or (t != BOS and not 0 <= t < eos) for t in context):
                raise ValueError("invalid context")
            key = tuple(context)
            if key in model.tables or not isinstance(counts, list) or not counts:
                raise ValueError("duplicate or empty context")
            c = Counter()
            for token, count in counts:
                if (type(token) is not int or not 0 <= token <= eos or token in c
                        or type(count) is not int or not 1 <= count <= 2**53):
                    raise ValueError("invalid token count")
                c[token] = count
            model.tables[key] = (sum(c.values()), c)
        if () not in model.tables or eos not in model.tables[()][1]:
            raise ValueError("missing base counts or document endings")
        return cls(tokenizer, pieces, model)
