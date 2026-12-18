from pathlib import Path
import tempfile
import unittest

from rika_core.dialog_cli import corpus
from rika_core.dialog_model import DialogModel
from rika_core.dialog_paste import inspect_paste
from rika_core.dialog_session import DialogSession, load_projects

DEMO = Path(__file__).resolve().parents[1] / "experiments/rika_dialog"
AUTH = """import jwt

def create_access_token(payload, key):
    return jwt.encode(payload, key)

def verify_access_token(token, key):
    try:
        return jwt.decode(token, key, algorithms=["HS256"])
    except jwt.InvalidTokenError:
        return None

async def load_account(db, query):
    result = await db.execute(query)
    return result
"""


class CodeReviewTests(unittest.TestCase):
    def setUp(self):
        self.model = DialogModel(corpus(DEMO / "corpus.json")["train"])
        self.session = DialogSession(self.model, load_projects(DEMO / "demo_projects.json"))

    def test_unfamiliar_code_gets_a_structural_summary_and_targeted_followups(self):
        recap = self.session.paste(AUTH)
        self.assertIn("create_access_token: ruft jwt.encode()", recap)
        self.assertIn("verify_access_token: ruft jwt.decode()", recap)
        self.assertIn("wartet mit await", recap)
        self.assertIn("nicht ausgeführt", recap)
        self.assertIn("Sitzung noch aktiv", self.session.reply("Was macht jwt.decode?"))
        answer = self.session.reply("Warum gibt verify_access_token None zurück?")
        self.assertIn("None ist hier kein Ergebnisobjekt", answer)
        self.assertIn("Bei jwt.InvalidTokenError", answer)
        self.assertIn("Bei jwt.InvalidTokenError", self.session.reply("Und warum gibt sie None zurück?"))
        self.session.paste(AUTH)
        answer = self.session.reply("Was macht die Funktion?")
        self.assertIn("bestimmte Funktion", answer)

    def test_review_is_static_and_does_not_repeat_literals(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "not-created"
            answer = self.session.paste(f'open({str(target)!r}, "w").write("sensitive-example")')
            self.assertFalse(target.exists())
            self.assertNotIn("sensitive-example", answer)
            self.assertNotIn(str(target), answer)
            self.assertIn("nicht ausgeführt", answer)

    def test_new_chat_reset_topic_change_and_invalid_pastes_do_not_reuse_code(self):
        self.session.paste(AUTH)
        self.assertNotIn("jwt.decode()", DialogSession(self.model).reply("Was macht jwt.decode?"))
        self.session.reply("Thema wechseln")
        self.assertNotIn("jwt.decode()", self.session.reply("Was macht jwt.decode?"))
        self.session.paste(AUTH)
        self.session.reply("Upload")
        self.assertNotIn("jwt.decode()", self.session.reply("Was macht jwt.decode?"))
        self.session.paste(AUTH)
        self.assertIn("Funktionskopf", self.session.paste("def other():"))
        self.assertNotIn("jwt.decode()", self.session.reply("Was macht jwt.decode?"))
        self.session.paste(AUTH)
        self.session.reply("Code vergessen")
        self.assertNotIn("jwt.decode()", self.session.reply("Was macht jwt.decode?"))

    def test_python_fences_and_other_languages(self):
        fence = chr(96) * 3
        self.assertIn("wartet mit await", inspect_paste(f"{fence}python\n{AUTH}{fence}"))
        self.assertIn("nur Python", inspect_paste(f"{fence}js\nconst a = 1;\n{fence}"))
        self.assertIn("Ausschnitt", self.session.reply("Ich schicke dir gleich den Code."))
