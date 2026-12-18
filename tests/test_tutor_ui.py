import unittest

from test_terminal_chat import FakeChat
import test_terminal_chat as fixtures
from rika_ui.main_ui.main_ui import ConsolUI

from unittest.mock import patch

from textual.widgets import TextArea
from rika_core.dialog_cli import corpus
from rika_core.dialog_model import DialogModel
from rika_ui.main_ui.main_ui import DEMO_NOTES


class TutorUiTests(unittest.IsolatedAsyncioTestCase):
    setUp = fixtures.TerminalChatTests.setUp
    create_user = fixtures.TerminalChatTests.create_user
    rename_user = fixtures.TerminalChatTests.rename_user
    reload_chats = fixtures.TerminalChatTests.reload_chats
    fill = fixtures.TerminalChatTests.fill

    async def test_tutor_is_opt_in_and_code_stays_in_the_selected_chat(self):
        self.create_user("Demo")
        model = DialogModel(corpus(DEMO_NOTES.with_name("corpus.json"))["train"])
        FakeChat.records = {1: ("Eins", []), 2: ("Zwei", [])}
        app = ConsolUI()
        async def open_chat(pilot, id_):
            app.query_one("#chat_sidebar").scroll_end(animate=False, immediate=True)
            await pilot.pause()
            self.assertTrue(await pilot.click(f"#chat_{id_}"))
            await pilot.pause()

        async with app.run_test(size=(80, 24)) as pilot:
            await open_chat(pilot, 1)
            self.assertTrue(app.query_one("#tutor_code").disabled)
            await self.fill(app, pilot, "#message_input", "Hey")
            self.assertEqual(len(FakeChat.records[1][1]), 1)
            with patch.object(DialogModel, "load", return_value=model):
                await pilot.click("#tutor_toggle")
                await pilot.pause()
                await pilot.click("#tutor_demo")
                await pilot.pause()
            self.assertFalse(app.query_one("#tutor_code").disabled)
            self.assertIn(1, app.tutor_sessions)
            self.assertEqual(self.tutor_preferences[(1, self.user.id)]["mode"], "demo")
            await self.fill(app, pilot, "#message_input", "PoP")
            self.assertIn("Proof of Possession", FakeChat.records[1][1][-1].content)

            await open_chat(pilot, 2)
            self.assertTrue(app.query_one("#tutor_code").disabled)
            await self.fill(app, pilot, "#message_input", "Ja")
            self.assertEqual(len(FakeChat.records[2][1]), 1)
            self.assertEqual(FakeChat.records[2][1][0].sender.role, "user")

            await open_chat(pilot, 1)
            await pilot.click("#tutor_code")
            await pilot.pause()
            block = ("def test_rule():\n"
                     "    assert selected.verify(sig, message) is None\n"
                     "    with pytest.raises(InvalidSignature):\n"
                     "        alternative.verify(sig, message)")
            app.query_one("#tutor_code_text", TextArea).load_text(block)
            await pilot.click("#tutor_code_send")
            await pilot.pause()
            rows = FakeChat.records[1][1]
            self.assertEqual(rows[-2].content, block)
            self.assertEqual(rows[-1].sender.role, "assistant")
            self.assertIn("nicht den Test ausgeführt", rows[-1].content)
            with patch("rika_ui.main_ui.main_ui.load_recent_code_blocks", return_value=[block]) as lookup:
                await self.fill(app, pilot, "#message_input", "Erinnerst du dich an test_rule?")
                lookup.assert_called_once_with(1, self.user.id, "test_rule")
            self.assertIn("Im Verlauf dieses Chats finde ich test_rule", rows[-1].content)
            await self.fill(app, pilot, "#message_input", "Was macht Challenge?")
            self.assertIn("einmalige Aufgabe", FakeChat.records[1][1][-1].content)
            await self.fill(app, pilot, "#message_input", "Quiz")
            self.assertIn("A, B oder C", FakeChat.records[1][1][-1].content)
            self.assertTrue(await pilot.click("#tutor_code"))
            await pilot.pause()
            self.assertTrue(await pilot.click("#tutor_code_cancel"))
            await pilot.pause()
            await self.fill(app, pilot, "#message_input", "B")
            self.assertIn("Genau.", FakeChat.records[1][1][-1].content)
            await pilot.click("#tutor_toggle")
            await pilot.pause()
            self.assertNotIn(1, app.tutor_sessions)
            self.assertNotIn((1, self.user.id), self.tutor_preferences)
            self.assertTrue(app.query_one("#tutor_code").disabled)

    async def test_unfamiliar_code_modal_and_followup_in_rika_dev(self):
        self.create_user("Demo")
        model = DialogModel(corpus(DEMO_NOTES.with_name("corpus.json"))["train"])
        FakeChat.records = {1: ("Eins", []), 2: ("Zwei", [])}
        app = ConsolUI()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.click("#chat_1")
            with patch.object(DialogModel, "load", return_value=model):
                await pilot.click("#tutor_toggle")
                await pilot.pause()
                await pilot.click("#tutor_demo")
                await pilot.pause()
            await self.fill(app, pilot, "#message_input", "Ich schicke dir gleich den Code.")
            self.assertIn("Ausschnitt", FakeChat.records[1][1][-1].content)
            await pilot.click("#tutor_code")
            await pilot.pause()
            block = "def read_token(token, key):\n    return jwt.decode(token, key)\n"
            app.query_one("#tutor_code_text", TextArea).load_text(block)
            await pilot.click("#tutor_code_send")
            await pilot.pause()
            self.assertIn("read_token: ruft jwt.decode()", FakeChat.records[1][1][-1].content)
            await self.fill(app, pilot, "#message_input", "Was macht jwt.decode?")
            self.assertIn("übergebenen Einstellungen", FakeChat.records[1][1][-1].content)
            self.assertEqual(FakeChat.records[2][1], [])

    async def test_thinking_animates_only_in_pending_chat_and_clears(self):
        import asyncio
        import threading
        from rika_core.dialog_session import DialogSession
        from rika_ui.main_ui.main_ui import ChatComposer, ThinkingIndicator

        self.create_user("Demo")
        model = DialogModel(corpus(DEMO_NOTES.with_name("corpus.json"))["train"])
        FakeChat.records = {1: ("Eins", []), 2: ("Zwei", [])}
        self.tutor_preferences[(1, self.user.id)] = {"mode": "demo", "filename": None}
        app = ConsolUI()
        started = threading.Event()
        release = threading.Event()
        reply = DialogSession.reply

        def slow_reply(session, text):
            started.set()
            if not release.wait(5):
                raise ValueError("fixture timed out")
            return reply(session, text)

        with patch.object(DialogModel, "load", return_value=model):
            async with app.run_test(size=(100, 30)) as pilot:
                self.assertTrue(await pilot.click("#chat_1"))
                await pilot.pause()
                indicator = app.query_one("#thinking_indicator", ThinkingIndicator)
                field = app.query_one("#message_input", ChatComposer)
                self.assertFalse(indicator.visible)
                try:
                    with patch.object(DialogSession, "reply", slow_reply):
                        field.load_text("Hey")
                        field.focus()
                        await pilot.press("ctrl+enter")
                        self.assertTrue(await asyncio.to_thread(started.wait, 1))
                        self.assertTrue(indicator.visible)
                        self.assertTrue(app.query_one("#send_button").disabled)
                        tick = indicator.step
                        await pilot.pause(0.35)
                        self.assertGreater(indicator.step, tick)
                        self.assertEqual(FakeChat.records[1][1], [])
                        field.load_text("Nächster Entwurf")
                        self.assertTrue(await pilot.click("#chat_2"))
                        await pilot.pause()
                        self.assertFalse(indicator.visible)
                        release.set()
                        await app.workers.wait_for_complete()
                finally:
                    release.set()
                self.assertFalse(indicator.visible)
                self.assertEqual(FakeChat.records[2][1], [])
                self.assertEqual(len(FakeChat.records[1][1]), 2)
                self.assertTrue(await pilot.click("#chat_1"))
                await pilot.pause()
                self.assertEqual(field.text, "Nächster Entwurf")
                self.assertFalse(indicator.visible)
                self.assertFalse(app.query_one("#send_button").disabled)
