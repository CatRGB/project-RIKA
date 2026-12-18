"""Local, supervised dialog model for a deliberately small set of requests."""
from __future__ import annotations

from collections import Counter
import json
import math
import os
from pathlib import Path
import re
import tempfile
import unicodedata
from dataclasses import dataclass

FORMAT = "rika-dialog-v2"
DEFAULT_DIALOG_MODEL = Path.home() / ".local/share/rika/models/dialog-v3.json"
FALLBACK = "Das kann ich noch nicht sicher beantworten. Kannst du kurz sagen, wobei du Hilfe brauchst?"
MAX_INPUT = 512
MAX_FILE = 2 * 1024 * 1024
TOKEN = re.compile(r"[^\W_]+")
STOP = frozenset("ich du mir mich dir der die das ein eine in und bitte kannst kann koenntest".split())


@dataclass(frozen=True)
class DialogReply:
    text: str
    intent: str


def words(text: str) -> list[str]:
    return TOKEN.findall(unicodedata.normalize("NFC", text).casefold())


def features(text: str) -> dict[str, float]:
    tokens = words(text)
    # A name in front of a request is an address, not the request itself.
    if len(tokens) > 1 and tokens[0] == "rika":
        tokens = tokens[1:]
    result = {"w:" + t: 1.0 for t in tokens if t not in STOP}
    for t in tokens:
        if t not in STOP and len(t) >= 4:
            framed = "^" + t + "$"
            result.update({"c:" + framed[i:i+3]: 0.26 for i in range(len(framed)-2)})
    result.update({"b:" + a + "_" + b: 0.33 for a, b in zip(tokens, tokens[1:])
                   if a not in STOP or b not in STOP})
    return result


def vector(raw: dict[str, float], idf: dict[str, float], default: float) -> dict[str, float]:
    weighted = {k: v * idf.get(k, default) for k, v in raw.items()}
    norm = math.sqrt(sum(x * x for x in weighted.values()))
    return {k: v / norm for k, v in weighted.items()} if norm else {}


class DialogModel:
    """Learn which requests resemble each dialog category; answers come from examples."""

    capability = "limited-dialog"

    def __init__(self, examples: list[dict], min_score: float = 0.39, margin: float = 0.11):
        if not isinstance(examples, list) or not 1 <= len(examples) <= 1000:
            raise ValueError("invalid number of training examples")
        if not 0 <= min_score <= 1 or not 0 <= margin <= 1:
            raise ValueError("invalid confidence thresholds")
        self.min_score, self.margin = min_score, margin
        valid = []
        seen = set()
        for row in examples:
            prompt, intent, reply = row["prompt"], row["intent"], row["reply"]
            if (not all(isinstance(s, str) and s.strip() and len(s) <= MAX_INPUT
                        for s in (prompt, intent, reply))
                    or not re.fullmatch(r"[a-z_]+", intent) or intent == "unknown"
                    or any(not c.isprintable() for c in prompt + reply)):
                raise ValueError("invalid dialog example")
            key = tuple(words(prompt))
            if not key or key in seen:
                raise ValueError("duplicate or empty training prompt")
            seen.add(key)
            valid.append({"prompt": prompt, "intent": intent, "reply": reply})

        counts = Counter()
        observed = [features(r["prompt"]) for r in valid]
        for example in observed:
            counts.update(example.keys())
        self.unknown_weight = 1.0 + math.log(len(valid) + 1)
        self.idf = {k: 1.0 + math.log((len(valid) + 1) / (n + 1)) for k, n in counts.items()}
        self._trained = tuple((row["intent"], row["reply"], vector(x, self.idf, self.unknown_weight))
                              for row, x in zip(valid, observed))

    def reply(self, text: str) -> DialogReply:
        if not isinstance(text, str) or len(text) > MAX_INPUT:
            raise ValueError(f"prompt must be text of at most {MAX_INPUT} characters")
        if any(not c.isprintable() and c != "\n" for c in text):
            raise ValueError("non-printable characters in prompt")
        query = vector(features(text), self.idf, self.unknown_weight)
        ranked = {}
        for intent, response, trained in self._trained:
            similarity = sum(w * trained.get(k, 0.0) for k, w in query.items())
            if intent not in ranked or similarity > ranked[intent][0]:
                ranked[intent] = (similarity, response)
        (score, response), intent = max((value, key) for key, value in ranked.items())
        runner_up = max((x[0] for k, x in ranked.items() if k != intent), default=0.0)
        if not query or score < self.min_score or score - runner_up < self.margin:
            return DialogReply(FALLBACK, "unknown")
        return DialogReply(response, intent)

    def save(self, path: Path) -> None:
        payload = {"format": FORMAT, "min_score": self.min_score, "margin": self.margin,
                   "idf": self.idf, "unknown_weight": self.unknown_weight,
                   "trained": self._trained}
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = None
        try:
            with tempfile.NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False) as f:
                tmp = Path(f.name)
                json.dump(payload, f, ensure_ascii=False)
                f.write("\n")
                f.flush()
                os.fsync(f.fileno())
            if tmp.stat().st_size > MAX_FILE:
                raise ValueError("dialog checkpoint too large")
            os.replace(tmp, path)
        finally:
            if tmp is not None:
                tmp.unlink(missing_ok=True)

    @classmethod
    def load(cls, path: Path) -> DialogModel:
        with Path(path).open("rb") as f:
            data = f.read(MAX_FILE + 1)
        if len(data) > MAX_FILE:
            raise ValueError("dialog checkpoint too large")
        try:
            raw = json.loads(data)
            if raw["format"] != FORMAT:
                raise ValueError("unsupported dialog format")
            model = cls.__new__(cls)
            model.min_score, model.margin = raw["min_score"], raw["margin"]
            model.idf, model.unknown_weight = raw["idf"], raw["unknown_weight"]
            trained = raw["trained"]
            if (not 0 <= model.min_score <= 1 or not 0 <= model.margin <= 1
                    or not 1 <= model.unknown_weight <= 32
                    or not isinstance(model.idf, dict)
                    or not all(isinstance(k, str) and 1 <= v <= 32 for k, v in model.idf.items())
                    or not isinstance(trained, list) or not 1 <= len(trained) <= 1000):
                raise ValueError("invalid dialog parameters")
            checked = []
            for intent, response, weights in trained:
                if (not isinstance(intent, str) or not re.fullmatch(r"[a-z_]+", intent)
                        or intent == "unknown" or not isinstance(response, str)
                        or not response.strip() or len(response) > MAX_INPUT
                        or not all(c.isprintable() for c in response)
                        or not isinstance(weights, dict) or not weights
                        or not all(k in model.idf and 0 < w <= 1 for k, w in weights.items())
                        or not math.isclose(sum(w*w for w in weights.values()), 1.0, abs_tol=1e-8)):
                    raise ValueError("invalid trained dialog entry")
                checked.append((intent, response, weights))
            model._trained = tuple(checked)
            return model
        except (ValueError, KeyError, TypeError, RecursionError, OverflowError) as exc:
            raise ValueError(f"invalid dialog checkpoint: {exc}") from exc
