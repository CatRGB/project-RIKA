"""Train or use the local RIKA completion model without starting the chat."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .local_model import DEFAULT_MODEL, MAX_NEW_TOKENS, LocalLanguageModel


def training_texts(path: Path) -> dict[str, str]:
    data = json.loads(path.read_text(encoding="utf-8"))
    rows = data["train"]
    if not isinstance(rows, list) or not rows:
        raise ValueError("the corpus needs a non-empty train list")
    result = {}
    seen = set()
    for row in rows:
        identifier, text = row["id"], row["text"]
        if (not isinstance(identifier, str) or not identifier.strip() or identifier in result
                or not isinstance(text, str) or not text.strip() or text.strip() in seen):
            raise ValueError("empty or duplicate training document")
        result[identifier] = text.strip()
        seen.add(text.strip())
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    train = commands.add_parser("train")
    train.add_argument("--corpus", type=Path, required=True)
    train.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    train.add_argument("--order", type=int, choices=range(13), default=3)
    train.add_argument("--merges", type=int, default=96)
    train.add_argument("--replace", action="store_true", help="replace an existing checkpoint")
    complete = commands.add_parser("complete")
    complete.add_argument("prompt")
    complete.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    complete.add_argument("--max-tokens", type=int, default=48, metavar=f"1..{MAX_NEW_TOKENS}")
    complete.add_argument("--temperature", type=float, default=0.7)
    complete.add_argument("--seed", type=int)
    args = parser.parse_args()
    try:
        if args.command == "train":
            if args.model.exists() and not args.replace:
                raise ValueError("model already exists; use --replace or choose a new path")
            texts = training_texts(args.corpus)
            model = LocalLanguageModel.train(texts, order=args.order, merges=args.merges)
            model.save(args.model)
            print(f"{len(texts)} training documents -> {args.model}")
        else:
            model = LocalLanguageModel.load(args.model)
            continuation = model.complete(args.prompt, max_new_tokens=args.max_tokens,
                                          seed=args.seed, temperature=args.temperature)
            print(args.prompt + continuation.text)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
