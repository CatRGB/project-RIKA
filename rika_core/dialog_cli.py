"""Train, evaluate, and run RIKA's limited dialog mode entirely locally."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .dialog_model import DEFAULT_DIALOG_MODEL, DialogModel, words
from .dialog_session import DialogSession, load_projects
from .dialog_paste import CODE_START, MAX_PASTE_CHARS, MAX_PASTE_LINES


def corpus(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    seen = set()
    intents = {row["intent"] for row in data["train"]}
    for split in ("train", "dev", "test"):
        rows = data[split]
        if not isinstance(rows, list) or not rows:
            raise ValueError(f"{split} must contain examples")
        for row in rows:
            prompt, intent = row["prompt"], row["intent"]
            key = tuple(words(prompt)) or (prompt.strip(),)
            if key in seen:
                raise ValueError("duplicate prompt after normalization")
            if intent not in intents | {"unknown"}:
                raise ValueError("unexpected intent")
            seen.add(key)
    return data


def chat_loop(session: DialogSession) -> None:
    print("RIKA Dialog-Demo. /paste fügt einen Block ein, /reset vergisst den Kontext, /quit beendet.")
    paste: list[str] | None = None
    size = 0
    overflow = False
    while True:
        try:
            raw = input("Du: " if paste is None else "")
        except (EOFError, KeyboardInterrupt):
            print()
            return
        line = raw.strip()
        cmd = line.casefold()
        if paste is not None:
            if cmd == "/cancel":
                paste = None
                print("RIKA: Block verworfen.")
            elif cmd in {"/end", "```"}:
                result = ("Der Block ist zu lang. Füge nur den relevanten Ausschnitt ein."
                          if overflow else session.paste("\n".join(paste)))
                paste = None
                print(f"RIKA: {result}")
            elif not overflow:
                size += len(raw) + 1
                if size > MAX_PASTE_CHARS or len(paste) >= MAX_PASTE_LINES:
                    overflow = True
                    paste.clear()
                else:
                    paste.append(raw)
            continue
        if cmd == "/quit":
            return
        if cmd == "/reset":
            session.reset()
            print("RIKA: Gesprächskontext zurückgesetzt.")
        elif cmd == "/paste" or line.startswith("```") or CODE_START.match(line):
            paste = [raw] if CODE_START.match(line) else []
            size = len(raw)
            overflow = size > MAX_PASTE_CHARS
            if overflow:
                paste.clear()
            print("RIKA: Codeblock. Schließe ihn mit /end oder ``` ab. /cancel verwirft ihn.")
        elif line:
            try:
                print(f"RIKA: {session.reply(line)}")
            except ValueError:
                print("RIKA: Die Eingabe ist zu lang oder enthält unzulässige Zeichen.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    train = commands.add_parser("train")
    train.add_argument("--corpus", type=Path, required=True)
    train.add_argument("--model", type=Path, default=DEFAULT_DIALOG_MODEL)
    train.add_argument("--replace", action="store_true")
    reply = commands.add_parser("reply")
    reply.add_argument("prompt")
    reply.add_argument("--model", type=Path, default=DEFAULT_DIALOG_MODEL)
    reply.add_argument("--projects", type=Path, help="optional local project notes JSON")
    chat = commands.add_parser("chat")
    chat.add_argument("--model", type=Path, default=DEFAULT_DIALOG_MODEL)
    chat.add_argument("--projects", type=Path, help="optional local project notes JSON")
    evaluate = commands.add_parser("evaluate")
    evaluate.add_argument("--corpus", type=Path, required=True)
    evaluate.add_argument("--model", type=Path, default=DEFAULT_DIALOG_MODEL)
    evaluate.add_argument("--split", choices=("dev", "test"), default="test")
    args = parser.parse_args()
    try:
        if args.command == "train":
            if args.model.exists() and not args.replace:
                raise ValueError("model already exists: use --replace or choose a new path")
            examples = corpus(args.corpus)["train"]
            DialogModel(examples).save(args.model)
            print(f"{len(examples)} training dialogs -> {args.model}")
        elif args.command == "reply":
            model = DialogModel.load(args.model)
            if args.projects:
                print(DialogSession(model, load_projects(args.projects)).reply(args.prompt))
            else:
                print(model.reply(args.prompt).text)
        elif args.command == "chat":
            projects = load_projects(args.projects) if args.projects else ()
            chat_loop(DialogSession(DialogModel.load(args.model), projects))
        else:
            model = DialogModel.load(args.model)
            examples = corpus(args.corpus)[args.split]
            checks = [(row, model.reply(row["prompt"])) for row in examples]
            errors = [(r, got) for r, got in checks if r["intent"] != got.intent]
            unexpected = sum(r["intent"] == "unknown" and got.intent != "unknown"
                             for r, got in checks)
            unknown_total = sum(r["intent"] == "unknown" for r in examples)
            correct = len(examples) - len(errors)
            print(f"{args.split}: {correct}/{len(examples)} correct routes; "
                  f"{unknown_total - unexpected}/{unknown_total} unknown requests correctly deferred")
            for r, got in errors:
                print(f"{r['prompt']!r}: expected {r['intent']}, got {got.intent}")
            if args.split == "test" and (correct / len(examples) < .9 or unexpected):
                raise SystemExit(1)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
