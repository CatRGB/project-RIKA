"""Bounded Python structure review. No source evaluation or imports from pastes."""
from __future__ import annotations

import ast
import re

FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
IDENTIFIER = re.compile(r"[^\W\d]\w*", re.UNICODE)
QUESTION = re.compile(r"\b(was|wofür|wozu|warum|wieso|wie|welche[rsn]?|erklär\w*|erläuter\w*)\b")
CODE_REFERENCE = re.compile(
    r"\b(code|codeblock|funktion|darin|hier|snippet|rückgabe|aufruf|zeile)\b"
    r"|\b(was (macht|tut) (das|der block)|was passiert da|erklär(?:e)? (das|den block))\b"
)
HELPERS = {
    "jwt.encode": "Erzeugt aus den übergebenen Daten ein JWT und signiert es mit den angegebenen Parametern.",
    "jwt.decode": "Liest und prüft das JWT nach den übergebenen Einstellungen. Ob die Sitzung noch aktiv ist, lässt sich an diesem Aufruf allein nicht erkennen.",
    "password_hasher.hash": "Hasht das eingegebene Passwort für die Speicherung.",
    "password_hasher.verify": "Prüft das eingegebene Passwort gegen den gespeicherten Hash.",
    "os.environ.get": "Liest eine Umgebungsvariable. Wenn sie fehlt, kommt der angegebene Standardwert zurück, sonst None.",
    "secrets.token_bytes": "Erzeugt zufällige Bytes. Die übergebene Zahl bestimmt die Länge.",
    "datetime.now": "Liest den aktuellen Zeitpunkt. Ob der Wert eine Zeitzone hat, hängt vom übergebenen Argument ab.",
    "timedelta": "Beschreibt eine Zeitspanne, mit der man Zeitpunkte verschieben oder vergleichen kann.",
    "isinstance": "Prüft, ob ein Objekt zum angegebenen Typ gehört.",
    "len": "Ermittelt die Länge des übergebenen Objekts.",
    "print": "Gibt Werte aus. Eine Ausgabe ist keine Prüfung.",
}


def symbol(node: ast.AST | None) -> str:
    if isinstance(node, ast.Name):
        return node.id[:60]
    if isinstance(node, ast.Attribute):
        base = symbol(node.value)
        return (base + "." + node.attr[:60])[:100] if base else node.attr[:60]
    return ""


def within(statements):
    """Walk the current scope without attributing nested bodies to their parent."""
    pending = list(reversed(statements))
    while pending:
        node = pending.pop()
        yield node
        if not isinstance(node, (*FUNCTIONS, ast.ClassDef, ast.Lambda)):
            pending.extend(reversed(list(ast.iter_child_nodes(node))))


def calls(nodes) -> list[str]:
    return list(dict.fromkeys(name for n in nodes
                              if isinstance(n, ast.Call) and (name := symbol(n.func))))


def result_kind(value: ast.expr | None) -> str:
    if value is None or isinstance(value, ast.Constant) and value.value is None:
        return "None"
    if isinstance(value, ast.Constant) and type(value.value) is bool:
        return str(value.value)
    if isinstance(value, ast.Dict):
        return "ein Dictionary"
    if isinstance(value, ast.Call):
        name = symbol(value.func)
        return f"das Ergebnis von {name}()" if name else "ein Aufrufergebnis"
    if isinstance(value, ast.Name):
        return value.id[:60]
    return "ein berechneter Wert"


def summary(name: str, statements, *, detailed: bool = False) -> str:
    nodes = list(within(statements))
    used = calls(nodes)
    returns = list(dict.fromkeys(result_kind(n.value) for n in nodes if isinstance(n, ast.Return)))
    notes = []
    if used:
        notes.append("ruft " + ", ".join(f"{call}()" for call in used[:(8 if detailed else 4)]) + " auf")
    if any(isinstance(n, ast.Await) for n in nodes):
        notes.append("wartet mit await auf ein Ergebnis")
    if any(isinstance(n, ast.Assert) for n in nodes):
        notes.append("enthält Prüfungen mit assert")
    if returns:
        notes.append("gibt je nach Pfad " + " oder ".join(returns[:5]) + " zurück"
                     if len(returns) > 1 else "gibt explizit " + returns[0] + " zurück")
    if detailed:
        caught = list(dict.fromkeys(symbol(n.type) or "eine Ausnahme" for n in nodes
                                    if isinstance(n, ast.ExceptHandler)))
        if caught:
            notes.append("fängt " + ", ".join(caught[:4]) + " ab")
        meanings = [HELPERS[call] for call in used if call in HELPERS]
    else:
        meanings = []
    if not notes:
        notes.append("enthält hier keine erkannten Aufrufe, Rückgaben oder Asserts")
    return f"{name}: " + "; ".join(notes) + "." + (" " + " ".join(meanings[:3]) if meanings else "")


def definitions(tree: ast.Module):
    for node in tree.body:
        if isinstance(node, FUNCTIONS):
            yield node.name[:60], node
        elif isinstance(node, ast.ClassDef):
            for method in node.body:
                if isinstance(method, FUNCTIONS):
                    yield f"{node.name[:60]}.{method.name[:60]}", method


def describe_python(tree: ast.Module) -> str:
    entries = list(definitions(tree))
    if entries:
        descriptions = [summary(name, node.body, detailed=len(entries) == 1)
                        for name, node in entries[:5]]
        start = "Im Python-Block sehe ich diese Funktionen oder Methoden:\n"
        extra = f"\nWeitere Funktionen oder Methoden: {len(entries) - 5}." if len(entries) > 5 else ""
        return (start + "\n".join(f"• {line}" for line in descriptions) + extra
                + "\nIch habe den Code nicht ausgeführt. Frag mich nach einer Funktion oder einem Aufruf daraus.")
    return (summary("Python-Block", tree.body, detailed=True)
            + " Ich habe den Code nicht ausgeführt. Was möchtest du daran verstehen?")


def code_question(tree: ast.Module, prompt: str, focus: str | None = None
                  ) -> tuple[str | None, str | None]:
    low = prompt.casefold()
    if not (QUESTION.search(low) or "?" in low):
        return None, focus
    entries = list(definitions(tree))
    used = calls(ast.walk(tree))
    found = set(IDENTIFIER.findall(low))
    paths = re.findall(r"[^\W\d]\w*(?:\.[^\W\d]\w*)+", low)
    asked = set(paths)
    named = [(name, node) for name, node in entries
             if name.casefold() in asked or name.casefold().split(".")[-1] in found]
    if not named and focus and (
            "none" in found or re.search(r"\b(diese funktion|die funktion|sie|dabei)\b", low)):
        named = [(name, node) for name, node in entries if name == focus]
    if len(named) > 1:
        return "Welche Funktion meinst du: " + ", ".join(name for name, _ in named[:5]) + "?", focus
    if named:
        name, node = named[0]
        if "none" in found:
            count = sum(isinstance(n, ast.Return) and result_kind(n.value) == "None"
                        for n in within(node.body))
            if count:
                handlers = [
                    symbol(n.type) for n in within(node.body)
                    if isinstance(n, ast.ExceptHandler) and symbol(n.type)
                    and any(isinstance(stmt, ast.Return) and result_kind(stmt.value) == "None"
                            for stmt in n.body)
                ]
                detail = (" Bei " + " oder ".join(handlers[:4]) + " liefert der Fehlerzweig None."
                          if handlers else "")
                return (f"{name} hat {count} explizite Rückgabe(n) von None. "
                        "None ist hier kein Ergebnisobjekt." + detail), name
            return (f"In {name} sehe ich kein ausdrückliches return None. "
                    "Ein Pfad ohne return kann in Python trotzdem None liefern."), name
        return (summary(name, node.body, detailed=True)
                + " Das ist am Code abgelesen, nicht ausgeführt."), name
    matched_calls = [name for name in used if name.casefold() in asked]
    if not matched_calls:
        matched_calls = [name for name in used if name.casefold().split(".")[-1] in found]
    if len(matched_calls) == 1:
        name = matched_calls[0]
        owners = [label for label, fn in entries if name in calls(within(fn.body))]
        where = " in " + ", ".join(owners[:4]) if owners else ""
        detail = HELPERS.get(name, "Ob und was der Aufruf zur Laufzeit liefert, kann ich hier nicht feststellen.")
        return f"Im letzten Block steht {name}(){where}. {detail}", (owners[0] if len(owners) == 1 else None)
    if len(matched_calls) > 1:
        return "Welchen Aufruf meinst du: " + ", ".join(matched_calls[:5]) + "?", focus
    if CODE_REFERENCE.search(low):
        if len(entries) == 1 and not asked:
            name, node = entries[0]
            return summary(name, node.body, detailed=True) + " Welche Stelle soll ich genauer erklären?", name
        if entries:
            return ("Meinst du eine bestimmte Funktion im letzten Block? Ich sehe "
                    + ", ".join(name for name, _ in entries[:5]) + "."), focus
        return "Welche Zeile oder welchen Aufruf im letzten Block meinst du?", focus
    return None, focus
