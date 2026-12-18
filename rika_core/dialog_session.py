"""Small, local conversation state. No database or tool access."""
from __future__ import annotations

from dataclasses import dataclass
import ast
import json
from pathlib import Path

from .dialog_model import DialogModel, FALLBACK, MAX_INPUT, words
from .code_review import code_question
from .dialog_paste import explain_test_term, looks_like_code, prepare_paste, review_tree

MAX_BRIEF_BYTES = 65536
SOCIAL = frozenset({"greeting", "thanks", "farewell", "identity", "address", "smalltalk"})
NO_DATE = {("weiss", "ich", "noch", "nicht"), ("noch", "offen"), ("kein", "termin")}
YES = {("ja",), ("ja", "bitte"), ("ja", "gerne"), ("ja", "gern"), ("gerne",), ("gern",)}
NO = {("nein",), ("nein", "danke"), ("passt", "so")}
OVERVIEW = {("worum", "gehts"), ("worum", "geht", "s"), ("worum", "geht", "es"),
            ("worum", "geht", "es", "hier"), ("was", "ist", "das")}
DETAIL = {("was", "meinst", "du", "damit"), ("was", "genau", "meinst", "du", "damit"),
          ("wie", "genau"), ("und", "jetzt"), ("mehr", "dazu"), ("erklär", "das", "genauer")}
ACTION = frozenset({
    "lösch", "lösche", "löschen", "starte", "starten", "deploy", "deploye",
    "pushe", "push", "öffne", "installiere", "verschiebe", "führe", "ausführen",
})


def contains(tokens: tuple[str, ...], aliases: tuple[tuple[str, ...], ...]) -> bool:
    return any(tokens[i:i+len(alias)] == alias
               for alias in aliases for i in range(len(tokens) - len(alias) + 1))


def checked_text(value: object, limit: int) -> str:
    if (not isinstance(value, str) or not value.strip() or len(value) > limit
            or not all(c.isprintable() for c in value)):
        raise ValueError("invalid project brief text")
    return value.strip()


def name_aliases(row: dict) -> tuple[str, tuple[tuple[str, ...], ...]]:
    name = checked_text(row["name"], 80)
    aliases = row.get("aliases", [])
    if not isinstance(aliases, list) or len(aliases) > 12:
        raise ValueError("invalid project aliases")
    results = tuple(tuple(words(s)) for s in [name, *(checked_text(a, 80) for a in aliases)])
    if any(not a for a in results):
        raise ValueError("invalid project alias")
    return name, results


@dataclass(frozen=True)
class Followup:
    aliases: tuple[tuple[str, ...], ...]
    answer: str


@dataclass(frozen=True)
class Quiz:
    question: str
    options: tuple[str, str, str]
    correct: int
    explanation: str

    def prompt(self) -> str:
        choices = "  ".join(f"{letter}) {option}" for letter, option in zip("ABC", self.options))
        return f"{self.question}  {choices}  Antworte mit A, B oder C."


def read_quiz(data: dict | None) -> Quiz | None:
    if data is None:
        return None
    options = data["options"]
    correct = data["correct"]
    if (not isinstance(options, list) or len(options) != 3
            or type(correct) is not int or not 0 <= correct < 3):
        raise ValueError("invalid quiz")
    return Quiz(checked_text(data["question"], 240),
                tuple(checked_text(opt, 160) for opt in options), correct,
                checked_text(data["explanation"], 400))


@dataclass(frozen=True)
class Topic:
    name: str
    aliases: tuple[tuple[str, ...], ...]
    overview: str
    detail: str
    followups: tuple[Followup, ...] = ()
    quiz: Quiz | None = None

    def matches(self, tokens: tuple[str, ...]) -> bool:
        return contains(tokens, self.aliases) or any(
            contains(tokens, f.aliases) for f in self.followups)


@dataclass(frozen=True)
class Project:
    name: str
    aliases: tuple[tuple[str, ...], ...]
    topics: tuple[Topic, ...]


def load_projects(path: Path) -> tuple[Project, ...]:
    with path.open("rb") as f:
        return parse_projects(f.read(MAX_BRIEF_BYTES + 1))


def parse_projects(raw: bytes) -> tuple[Project, ...]:
    if len(raw) > MAX_BRIEF_BYTES:
        raise ValueError("project brief file too large")
    data = json.loads(raw)["projects"]
    if not isinstance(data, list) or len(data) > 20:
        raise ValueError("invalid project list")
    result = []
    for row in data:
        name, aliases = name_aliases(row)
        topics = row["topics"]
        if not isinstance(topics, list) or not 1 <= len(topics) <= 12:
            raise ValueError("invalid topic list")
        parsed = []
        for t in topics:
            topic, words_ = name_aliases(t)
            followups = t.get("followups", [])
            if not isinstance(followups, list) or len(followups) > 12:
                raise ValueError("invalid followup list")
            parsed.append(Topic(topic, words_, checked_text(t["overview"], 320),
                                checked_text(t["detail"], 480),
                                tuple(Followup(name_aliases(f)[1], checked_text(f["answer"], 800))
                                      for f in followups), read_quiz(t.get("quiz"))))
        result.append(Project(name, aliases, tuple(parsed)))
    return tuple(result)


class DialogSession:
    """One conversation. This state must not be shared across chat IDs."""

    def __init__(self, model: DialogModel, projects: tuple[Project, ...] = ()):
        self.model = model
        self.projects = projects
        self.reset()

    def reset(self) -> None:
        self.project: Project | None = None
        self.topic: Topic | None = None
        self.stage: str | None = None
        self.goal: str | None = None
        self.awaiting_detail = False
        self.quiz: Quiz | None = None
        self.last_code: ast.Module | None = None
        self.code_focus: str | None = None

    def paste(self, text: str) -> str:
        tree, problem = prepare_paste(text)
        self.last_code = tree
        self.code_focus = None
        return review_tree(tree) if tree is not None else (problem or "Kein Python-Code gefunden.")

    def _project_prompt(self) -> str:
        assert self.project is not None
        options = ", ".join(t.name for t in self.project.topics)
        return f"Zu {self.project.name} habe ich Notizen zu: {options}. Worum geht’s?"

    def start_quiz(self) -> str:
        if self.topic is None or self.topic.quiz is None:
            return "Zu diesem Thema ist noch keine Verständnisfrage hinterlegt."
        self.quiz = self.topic.quiz
        self.awaiting_detail = False
        return self.quiz.prompt()

    def reply(self, text: str) -> str:
        if not isinstance(text, str) or len(text) > MAX_INPUT:
            raise ValueError(f"prompt must be text of at most {MAX_INPUT} characters")
        if any(not c.isprintable() and c not in "\n\t" for c in text):
            raise ValueError("non-printable characters in prompt")
        if looks_like_code(text):
            return self.paste(text)
        text = text.strip()
        tokens = tuple(words(text))
        if not tokens:
            return FALLBACK
        if tokens == ("thema", "wechseln"):
            self.reset()
            return "Okay. Worum soll es stattdessen gehen?"
        if tokens in {("code", "verwerfen"), ("code", "vergessen")}:
            self.last_code = None
            self.code_focus = None
            return "Okay, ich beziehe mich nicht mehr auf den letzten Codeblock."
        if "code" in tokens and any(w in tokens for w in {"gleich", "schicke", "kommt", "füge"}) and "?" not in text:
            return "Gern. Füge den Ausschnitt über Code ein, dann schaue ich ihn mir an."
        choice = tokens[-1] if len(tokens) == 1 or (len(tokens) == 2 and tokens[0] == "antwort") else ""
        if self.quiz is not None and choice in {"a", "b", "c"}:
            quiz, self.quiz = self.quiz, None
            if "abc".index(choice) == quiz.correct:
                return f"Genau. {quiz.explanation}"
            return f"Noch nicht ganz. Richtig ist {'ABC'[quiz.correct]}. {quiz.explanation}"
        if self.quiz is not None and tokens in {("quiz", "abbrechen"), ("überspringen",)}:
            self.quiz = None
            return "Okay, ich überspringe die Frage."
        wants_quiz = any(word in {"quiz", "verständnisfrage", "verständnistest"} for word in tokens)
        awaiting_detail, self.awaiting_detail = self.awaiting_detail, False
        if awaiting_detail and self.topic is not None:
            if tokens in YES or (tokens[0] == "ja"
                                 and contains(tokens, (("erzähl", "weiter"), ("mehr", "dazu")))):
                return self.topic.detail
            if tokens in NO:
                return "Alles klar. Gibt es ein anderes Thema, bei dem ich helfen kann?"
        if not ACTION.isdisjoint(tokens):
            return "Ich kann hier erklären und nachfragen, aber keine Aktionen ausführen. Was möchtest du dazu wissen?"

        explanation = explain_test_term(tokens, question=text.endswith("?"))
        if explanation is not None:
            return explanation

        if self.last_code is not None:
            answer, self.code_focus = code_question(self.last_code, text, self.code_focus)
            if answer is not None:
                return answer

        projects = [p for p in self.projects if contains(tokens, p.aliases)]
        if len(projects) > 1:
            return "Welches Projekt meinst du genau?"
        if projects and (projects[0] is not self.project or self.stage in {"goal", "date"}):
            self.project, self.topic, self.stage, self.goal = projects[0], None, None, None
            self.last_code = None
            self.code_focus = None
            self.quiz = None

        topic_tokens = tokens
        if "sondern" in tokens:
            topic_tokens = tokens[tokens.index("sondern") + 1:]
        else:
            for i, pair in enumerate(zip(tokens, tokens[1:])):
                if pair in {("ich", "meinte"), ("ich", "meine")}:
                    topic_tokens = tokens[i + 2:]
                    break
        if self.project is None and not any(w in topic_tokens for w in ("nicht", "kein", "keinen")):
            candidates = [(p, t) for p in self.projects for t in p.topics
                          if t.matches(topic_tokens)]
            if len(candidates) == 1:
                self.project = candidates[0][0]
            elif candidates:
                names = ", ".join(dict.fromkeys(p.name for p, _ in candidates))
                return f"Ich habe dazu mehrere Notizen. Welches Projekt meinst du: {names}?"

        if self.project is not None:
            if tokens in OVERVIEW:
                return self.topic.overview if self.topic is not None else self._project_prompt()
            matches = [t for t in self.project.topics if t.matches(topic_tokens)]
            if len(matches) > 1:
                return self._project_prompt()
            if matches and not any(w in topic_tokens for w in ("nicht", "kein", "keinen")):
                if self.topic is not matches[0]:
                    self.quiz = None
                    self.last_code = None
                    self.code_focus = None
                self.topic = matches[0]
                self.stage, self.goal = None, None
                if wants_quiz:
                    return self.start_quiz()
                for followup in self.topic.followups:
                    if contains(topic_tokens, followup.aliases):
                        return followup.answer
                if tokens in DETAIL or contains(tokens, (("was", "genau"), ("genauer",))):
                    return self.topic.detail
                self.awaiting_detail = True
                return f"{self.topic.overview} Möchtest du mehr dazu wissen?"
            if wants_quiz and self.topic is not None:
                return self.start_quiz()
            if tokens in DETAIL and self.topic is not None:
                return self.topic.detail
            if projects:
                return self._project_prompt()

        result = self.model.reply(text)
        if result.intent in SOCIAL:
            return result.text
        if self.stage == "goal":
            if text.endswith("?") or result.intent == "planning":
                return "Ich brauche zuerst dein Ziel. Was soll am Ende fertig sein?"
            self.goal, self.stage = text, "date"
            return "Bis wann möchtest du das erreichen? „Noch offen“ geht auch."
        if self.stage == "date":
            if text.endswith("?"):
                return "Nenn mir kurz einen Termin oder sag „noch offen“."
            goal = self.goal
            date = "noch offen" if tokens in NO_DATE else text
            self.stage, self.goal = None, None
            return f"Festgehalten: Ziel „{goal}“, Termin „{date}“. Was wäre der kleinste erste Schritt?"
        if result.intent == "planning":
            self.stage = "goal"
            return "Was soll am Ende fertig sein? Sag mir zuerst dein Ziel."
        if result.intent == "unknown" and self.topic is not None:
            return (f"Dazu finde ich in meinen Notizen zu „{self.topic.name}“ keine Antwort. "
                    "Meinst du die Erklärung zum Thema oder hast du eine andere Frage?")
        return result.text
