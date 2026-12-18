"""Read a small pasted Python block as text; never run it."""
import ast
import re
import textwrap

from .code_review import describe_python

MAX_PASTE_CHARS = 12000
MAX_PASTE_LINES = 200
CODE_START = re.compile(r"(?:async\s+def|def|class)\s+\w+\s*(?:\(|:)")


FRAGMENT = re.compile(r"(?:async\s+def\s|def\s|class\s|assert\s|print\s*\(|"
                      r"[A-Za-z_]\w*\s*=\s*[^=])")


def looks_like_code(text: str) -> bool:
    value = text.lstrip()
    return (value.startswith(chr(96) * 3) or bool(FRAGMENT.match(value))
            or bool(re.match(r"(?:import\s+\w|from\s+[.\w]+\s+import\s+)", value)))


PYTHON_TERMS = {
    "print": ("print() zeigt dir einen Wert an, zum Beispiel zur Fehlersuche. "
              "In deinem Test ist die Ausgabe optional: Sie prüft nichts. "
              "Ein assert entscheidet, ob die erwartete Bedingung erfüllt ist."),
    "assert": ("assert prüft eine Bedingung. Ist sie falsch, schlägt der Test fehl. "
               "Mit print() siehst du einen Wert nur; der Test schlägt dadurch nicht fehl."),
    "len": ("len() zählt bei bytes die Anzahl der Bytes. Für die Längenprüfung: "
            "Überleg dir, welches Ergebnis len() liefern soll, und vergleiche es im Assert."),
    "isinstance": ("isinstance() prüft, ob ein Wert zu einem Typ gehört. "
                   "In deinem Test geht es darum, ob die Challenge ein bytes-Objekt ist."),
}


def explain_test_term(tokens: tuple[str, ...], *, question: bool = False) -> str | None:
    terms = [term for term in PYTHON_TERMS if term in tokens]
    if not terms:
        return None
    cues = {"was", "warum", "wofür", "wozu", "wie", "unterschied",
            "erklär", "erkläre", "brauch", "brauche", "braucht"}
    if not question and len(tokens) > 1 and cues.isdisjoint(tokens):
        return None
    if {"print", "assert"}.issubset(terms):
        return PYTHON_TERMS["assert"]
    if len(terms) == 1:
        return PYTHON_TERMS[terms[0]]
    return None


def call_named(tree: ast.AST, name: str) -> bool:
    return any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
               and n.func.attr == name for n in ast.walk(tree))


def signature_rejection(tree: ast.AST) -> bool:
    for node in ast.walk(tree):
        if not isinstance(node, ast.With):
            continue
        for item in node.items:
            context = item.context_expr
            if (isinstance(context, ast.Call) and isinstance(context.func, ast.Attribute)
                    and isinstance(context.func.value, ast.Name)
                    and (context.func.value.id, context.func.attr) == ("pytest", "raises")
                    and context.args and isinstance(context.args[0], ast.Name)
                    and context.args[0].id == "InvalidSignature"
                    and any(call_named(stmt, "verify") for stmt in node.body)):
                return True
    return False


def is_call(node: ast.AST, name: str, module: str | None = None) -> bool:
    if not isinstance(node, ast.Call):
        return False
    if module is None:
        return isinstance(node.func, ast.Name) and node.func.id == name
    return (isinstance(node.func, ast.Attribute) and node.func.attr == name
            and isinstance(node.func.value, ast.Name) and node.func.value.id == module)


def integer(node: ast.AST) -> int | None:
    return node.value if isinstance(node, ast.Constant) and type(node.value) is int else None


def names(node: ast.AST, variable: str) -> bool:
    return isinstance(node, ast.Name) and node.id == variable


def test_checks(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> list[ast.expr]:
    checks = []
    for stmt in fn.body:
        if isinstance(stmt, ast.Assert):
            checks.append(stmt.test)
        elif isinstance(stmt, ast.If):
            gates = stmt.test.values if isinstance(stmt.test, ast.BoolOp) and isinstance(stmt.test.op, ast.And) else [stmt.test]
            # Only a failure that runs unconditionally in the rejecting branch counts.
            fallback = stmt.orelse[0] if stmt.orelse else None
            if isinstance(fallback, ast.Expr) and is_call(fallback.value, "fail", "pytest"):
                checks.extend(gates)
    return checks


def uniqueness_feedback(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> str | None:
    generated = {
        stmt.targets[0].id for stmt in fn.body
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1
        and isinstance(stmt.targets[0], ast.Name)
        and is_call(stmt.value, "token_bytes", "secrets")
    }
    if len(generated) < 2:
        return None
    for check in test_checks(fn):
        if (isinstance(check, ast.Compare) and len(check.ops) == 1
                and isinstance(check.ops[0], ast.NotEq)
                and isinstance(check.left, ast.Name) and isinstance(check.comparators[0], ast.Name)
                and {check.left.id, check.comparators[0].id} <= generated
                and check.left.id != check.comparators[0].id):
            return ("Der Test erzeugt zwei Zufallswerte und prüft, dass sie verschieden sind. "
                    "Das ist eine Stichprobe, kein Beweis, dass niemals zwei Werte gleich sind. "
                    "Ich habe den Code nicht ausgeführt.")
    return ("Der Test erzeugt zwei Zufallswerte. Eine Längen- oder Typprüfung allein zeigt nicht, "
            "ob die Werte verschieden sind. Ich sehe noch keinen direkten Vergleich auf Ungleichheit. "
            "Ich habe den Code nicht ausgeführt.")


def challenge_test_feedback(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> str | None:
    """Identify a small defensive exercise without claiming that the test passes."""
    for stmt in fn.body:
        if not isinstance(stmt, ast.Assign) or len(stmt.targets) != 1:
            continue
        target, call = stmt.targets[0], stmt.value
        if not isinstance(target, ast.Name) or not is_call(call, "token_bytes", "secrets"):
            continue
        variable = target.id
        generated = integer(call.args[0]) if len(call.args) == 1 and not call.keywords else None
        length: int | None = None
        checks_type = False
        for expr in test_checks(fn):
            if (is_call(expr, "isinstance") and len(expr.args) == 2 and not expr.keywords
                    and names(expr.args[0], variable) and names(expr.args[1], "bytes")):
                checks_type = True
            if (isinstance(expr, ast.Compare) and len(expr.ops) == 1
                    and isinstance(expr.ops[0], ast.Eq)):
                for value, expected in ((expr.left, expr.comparators[0]),
                                        (expr.comparators[0], expr.left)):
                    if (is_call(value, "len") and len(value.args) == 1 and not value.keywords
                            and names(value.args[0], variable) and integer(expected) is not None):
                        length = integer(expected)
        notes = ["Ich sehe, dass der Test mit secrets.token_bytes eine Challenge erzeugt."]
        if length is None:
            notes.append("Mir fehlt ein Assert, der die Länge der Challenge prüft.")
        elif generated is not None and length != generated:
            notes.append(f"Die Erzeugung fordert {generated} Bytes an, der Assert erwartet aber {length}.")
        else:
            notes.append(f"Der Test prüft auf {length} Bytes.")
        if checks_type:
            notes.append("Der Test prüft auch den Typ bytes." if length is not None
                         else "Der Test prüft bereits den Typ bytes.")
        else:
            notes.append("Ich sehe noch keinen Assert für den Typ bytes.")
        notes.append("Nur am Code geprüft, nicht ausgeführt.")
        return " ".join(notes)
    return None


def prepare_paste(text: str) -> tuple[ast.Module | None, str | None]:
    fence = chr(96) * 3
    if text.lstrip().startswith(fence):
        lines = text.strip().splitlines()
        if len(lines) < 3 or lines[-1].strip() != fence:
            return None, "Schließe den Codeblock zuerst mit drei Backticks."
        if lines[0].strip().casefold() not in {fence, fence + "py", fence + "python", fence + "python3"}:
            return None, "Ich kann hier nur Python-Code statisch lesen."
        text = "\n".join(lines[1:-1])
    if not text.strip():
        return None, "Der Block ist leer."
    if len(text) > MAX_PASTE_CHARS or len(text.splitlines()) > MAX_PASTE_LINES:
        return None, "Der Block ist zu lang. Füge nur den relevanten Ausschnitt ein."
    if any(not c.isprintable() and c not in "\n\t" for c in text):
        return None, "Der Block enthält Zeichen, die ich nicht verarbeiten kann."
    try:
        tree = ast.parse(textwrap.dedent(text))
    except (SyntaxError, ValueError, RecursionError):
        if len(text.strip().splitlines()) == 1 and CODE_START.match(text.strip()):
            return None, "Das ist nur der Funktionskopf. Füge den eingerückten Testkörper über Code mit ein."
        return None, "Ich kann den Block nicht als vollständigen Python-Code lesen. Es wurde nichts ausgeführt."
    if not tree.body:
        return None, "Ich sehe hier noch keine Python-Anweisung zum Prüfen."
    return tree, None


def inspect_paste(text: str) -> str:
    tree, problem = prepare_paste(text)
    return review_tree(tree) if tree is not None else (problem or "Kein Python-Code gefunden.")


def review_tree(tree: ast.Module) -> str:
    if len(tree.body) == 1 and isinstance(tree.body[0], ast.Expr) and is_call(tree.body[0].value, "print"):
        return ("Das ist eine Ausgabe zum Nachschauen, keine Prüfung. Zeig mir den ganzen Test "
                "über Code, dann kann ich nach Längen- und Typprüfungen suchen.")
    for fn in tree.body:
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) or not fn.name.startswith("test_"):
            continue
        feedback = uniqueness_feedback(fn) or challenge_test_feedback(fn)
        if feedback is not None:
            return feedback
        positive = any(isinstance(stmt, ast.Assert) and call_named(stmt, "verify")
                       for stmt in fn.body)
        if positive and signature_rejection(fn):
            return ("Der Test enthält einen verify-Aufruf im Assert und einen zweiten unter "
                    "pytest.raises(InvalidSignature). Der erste soll gelingen, der zweite "
                    "eine ungültige Signatur zurückweisen. Diese beiden Stellen prüfen nicht, ob eine gültige "
                    "Nachricht frisch ist. Dafür ist die Challenge da. Ich habe nur den "
                    "Code gelesen, nicht den Test ausgeführt.")
    return describe_python(tree)


TEST_NAME = re.compile(r"test_[A-Za-z0-9_]+")


def review_reference(text: str) -> tuple[str, str | None] | None:
    low = text.casefold()
    if looks_like_code(text):
        return None
    match = TEST_NAME.search(low)
    name = match.group() if match else None
    recent_code = any(w in low for w in ("noch den test", "letzten test", "letzten code"))
    asks_recall = any(w in low for w in ("erinner", "eriner"))
    if recent_code or (asks_recall and (name or any(w in low for w in ("test", "code", "block")))):
        return ("recall", name)
    change = any(w in low for w in ("hinzugefügt", "ergänzt", "eingebaut", "geändert"))
    if change and any(w in low for w in ("assert", "len(", "länge", "prüfung",
                                         "typ", "sie hinzugefügt", "ihn hinzugefügt", "test_")):
        return ("followup", name)
    return None


def saved_test_name(text: str, expected: str | None = None) -> str | None:
    if len(text) > MAX_PASTE_CHARS or len(text.splitlines()) > MAX_PASTE_LINES:
        return None
    try:
        tree = ast.parse(textwrap.dedent(text))
    except (SyntaxError, ValueError, RecursionError):
        return None
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
            if expected is None or expected == node.name.casefold():
                return node.name
    return None


def reply_about_saved_code(reference: tuple[str, str | None], text: str,
                           blocks: list[str]) -> str:
    mode, expected = reference
    for block in blocks:
        name = saved_test_name(block, expected)
        if name is None:
            continue
        if mode == "recall":
            return f"Im Verlauf dieses Chats finde ich {name}. {inspect_paste(block)}"
        if "len(" in text.casefold() or "längen" in text.casefold():
            feedback = inspect_paste(block)
            if "zwei Zufallswerte" in feedback:
                difference = ("Die gespeicherte Fassung vergleicht die Werte schon auf Ungleichheit. "
                              if "prüft, dass sie verschieden sind" in feedback else
                              "Ob die Werte verschieden sind, prüft ein separater Vergleich. ")
                return (f"Bei {name} kontrollieren die beiden Längenprüfungen die Größe. "
                        f"{difference}Zeig mir die neue Fassung über Code, dann kann ich nachsehen.")
        return (f"Ich finde die bisherige Fassung von {name} in diesem Chat. "
                "Deine Änderung kann ich erst prüfen, wenn du den aktualisierten Block über Code einfügst.")
    return ("Ich finde in diesem Chat keinen passenden vollständigen Testblock. "
            "Füge die aktuelle Fassung über Code ein.")
