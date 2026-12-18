from datetime import datetime
import unittest
from unittest.mock import patch

from pymysql import OperationalError
from textual.widgets import Input, Label, RichLog

from rika_core.chat_manager import Message, User
from rika_ui.main_ui.main_ui import ChatComposer, ConsolUI, chat_manager


class FakeChat:
    records = {}

    def __init__(self, name):
        self.name = name
        self.id = None
        self.local_user = None
        self.message_history = []

    def set_local_user(self, user):
        self.local_user = user

    def create(self):
        self.id = len(self.records) + 1
        self.records[self.id] = (self.name, [])

    def rename(self, name):
        self.name = name
        self.records[self.id] = (name, self.records[self.id][1])
        return True

    def remove(self):
        return self.records.pop(self.id, None) is not None

    def record_tutor_exchange(self, content, response):
        now = datetime(2026, 12, 10, 12)
        items = (Message(self.local_user, content, now),
                 Message(User("RIKA Tutor", "assistant", 99), response, now))
        self.records[self.id][1].extend(items)
        self.message_history.extend(items)
        return items

    def load_chat_history(self):
        self.message_history = self.records[self.id][1].copy()

    def broadcast_message(self, user, content):
        message = Message(user, content, datetime(2026, 12, 10, 12))
        self.records[self.id][1].append(message)
        self.message_history.append(message)
        return message


class TerminalChatTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        FakeChat.records = {}
        self.user = None
        import rika_ui.main_ui.main_ui as ui
        self.tutor_preferences = {}

        def store_preference(chat_id, user_id, mode, filename=None):
            if mode is None:
                self.tutor_preferences.pop((chat_id, user_id), None)
            else:
                self.tutor_preferences[(chat_id, user_id)] = {"mode": mode, "filename": filename}

        for name, fn in {
            "load_tutor_preference": lambda chat_id, user_id: self.tutor_preferences.get((chat_id, user_id)),
            "save_tutor_preference": store_preference,
        }.items():
            patcher = patch.object(ui, name, fn)
            patcher.start()
            self.addCleanup(patcher.stop)
        for name, value in {
            "load_local_user": lambda: self.user,
            "create_user": self.create_user,
            "rename_user": self.rename_user,
            "load_chats": self.reload_chats,
            "ChatRoom": FakeChat,
        }.items():
            patcher = patch.object(chat_manager, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def create_user(self, name):
        self.user = User(name, "user", 1)
        return self.user

    def rename_user(self, user, name):
        self.user = User(name, user.role, user.id)
        return self.user

    def reload_chats(self):
        result = []
        for id_, (name, _) in FakeChat.records.items():
            chat = FakeChat(name)
            chat.id, chat.local_user = id_, self.user
            result.append(chat)
        return result

    async def fill(self, app, pilot, id_, value):
        widget = app.query_one(id_)
        if isinstance(widget, ChatComposer):
            widget.load_text(value)
            widget.focus()
            await pilot.press("ctrl+enter")
        else:
            widget.value = value
            widget.focus()
            await pilot.press("enter")
        await pilot.pause()

    async def test_click_top_padding_of_empty_chat_history(self):
        self.create_user("Demo")
        FakeChat.records = {1: ("Leer", [])}
        app = ConsolUI()
        async with app.run_test(size=(169, 47)) as pilot:
            self.assertTrue(await pilot.click("#chat_1"))
            await pilot.pause()
            history = app.query_one("#chat_history", RichLog)
            self.assertFalse(history.lines)
            self.assertEqual(history.render_line(-1).text.strip(), "")
            self.assertTrue(await pilot.click("#chat_history", offset=(12, 0)))
            await pilot.pause()
            await self.fill(app, pilot, "#message_input", "Bleibt benutzbar")
            self.assertEqual(FakeChat.records[1][1][-1].content, "Bleibt benutzbar")
            self.assertEqual(history.render_line(-1).text.strip(), "")

    async def test_first_start_send_and_reopen(self):
        initial = ConsolUI()
        async with initial.run_test(size=(120, 40)) as pilot:
            self.assertTrue(initial.query_one("#message_input").disabled)
            self.assertTrue(initial.query_one("#name_box").display)
            self.assertEqual(initial.query_one("#name_input", Input).placeholder, "Dein Benutzername …")
            await self.fill(initial, pilot, "#name_input", "Josi")
            await self.fill(initial, pilot, "#name_input", "Testchat")
            await self.fill(initial, pilot, "#message_input", "[literal] Grüße")
            await self.fill(initial, pilot, "#message_input", "Zweite Nachricht")
            self.assertEqual(len(initial.current_chat.message_history), 2)
        restarted = ConsolUI()
        async with restarted.run_test(size=(120, 40)) as pilot:
            await pilot.click("#chat_1")
            await pilot.pause()
            self.assertEqual(restarted.query_one("#chat_title", Label).render().plain, "Chat: Testchat")
            self.assertEqual([m.content for m in restarted.current_chat.message_history],
                             ["[literal] Grüße", "Zweite Nachricht"])

    async def test_duplicate_names_open_by_id_and_failed_send_keeps_draft(self):
        self.create_user("Josi")
        FakeChat.records = {1: ("Gleicher Name", []), 2: ("Gleicher Name", [])}
        app = ConsolUI()
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.click("#chat_2")
            await pilot.pause()
            self.assertEqual(app.current_chat.id, 2)
            with patch.object(app.current_chat, "broadcast_message",
                              side_effect=OperationalError(2006, "offline")):
                await self.fill(app, pilot, "#message_input", "Entwurf")
            self.assertEqual(app.query_one("#message_input", ChatComposer).text, "Entwurf")
            self.assertEqual(FakeChat.records[2][1], [])


    async def test_existing_profile_can_be_renamed_and_chats_stay_separate(self):
        self.create_user("test")
        app = ConsolUI()
        async with app.run_test(size=(80, 24)) as pilot:
            self.assertFalse(app.query_one("#name_box").display)
            self.assertEqual(app.query_one("#local_username", Label).render().plain, "Benutzer: test")
            await pilot.click("#newchat")
            await self.fill(app, pilot, "#name_input", "test")
            await self.fill(app, pilot, "#message_input", "Nur im ersten Chat")
            app.query_one("#message_input", ChatComposer).load_text("Entwurf A")
            await pilot.click("#newchat")
            await self.fill(app, pilot, "#name_input", "Josi")
            self.assertEqual(app.query_one("#chat_title", Label).render().plain, "Chat: Josi")
            self.assertEqual(app.query_one("#message_input", ChatComposer).text, "")
            await self.fill(app, pilot, "#message_input", "Nur im zweiten Chat")

            await pilot.click("#edit_username")
            self.assertEqual(app.query_one("#name_input", Input).value, "test")
            await self.fill(app, pilot, "#name_input", "Josi")
            self.assertEqual(app.query_one("#local_username", Label).render().plain, "Benutzer: Josi")
            self.assertEqual(app.current_chat.message_history[0].sender.username, "Josi")

            buttons = [app.query_one(selector) for selector in ("#newchat", "#chat_1", "#chat_2")]
            self.assertEqual([button.region.height for button in buttons], [3, 3, 3])
            for previous, following in zip(buttons, buttons[1:]):
                self.assertEqual(following.region.y - previous.region.bottom, 1)
            app.query_one("#chat_sidebar").scroll_end(animate=False, immediate=True)
            await pilot.pause()
            self.assertTrue(await pilot.click("#chat_1"))
            await pilot.pause()
            self.assertEqual(app.query_one("#chat_title", Label).render().plain, "Chat: test")
            self.assertEqual(app.query_one("#chat_1").variant, "primary")
            self.assertEqual(app.query_one("#chat_2").variant, "default")
            self.assertEqual(app.query_one("#message_input", ChatComposer).text, "Entwurf A")
            self.assertEqual([m.content for m in app.current_chat.message_history], ["Nur im ersten Chat"])
            await self.fill(app, pilot, "#message_input", "Nach Umbenennung")
            self.assertEqual(FakeChat.records[1][1][-1].sender.username, "Josi")
            self.assertEqual([m.content for m in FakeChat.records[2][1]], ["Nur im zweiten Chat"])

    async def test_chat_menu_targets_its_row_and_requires_delete_confirmation(self):
        self.create_user("Josi")
        existing = Message(self.user, "Bleibt erhalten", datetime(2026, 12, 10, 12))
        FakeChat.records = {1: ("Gleich", [existing]), 2: ("Gleich", [])}
        app = ConsolUI()
        async with app.run_test(size=(120, 40)) as pilot:
            self.assertTrue(await pilot.click("#chat_2"))
            await pilot.pause()
            self.assertTrue(await pilot.click("#menu_1"))
            await pilot.pause()
            await pilot.press("enter")
            await pilot.pause()
            await self.fill(app, pilot, "#chat_rename_input", "Umbenannt")
            self.assertEqual(FakeChat.records[1][0], "Umbenannt")
            self.assertEqual(FakeChat.records[1][1], [existing])
            self.assertEqual(app.current_chat.id, 2)
            self.assertEqual(app.query_one("#chat_title", Label).render().plain, "Chat: Gleich")

            self.assertTrue(await pilot.click("#menu_1"))
            await pilot.pause()
            await pilot.press("down", "enter")
            await pilot.pause()
            await pilot.press("enter")  # Default focus is Abbrechen.
            await pilot.pause()
            self.assertIn(1, FakeChat.records)

            self.assertTrue(await pilot.click("#menu_2"))
            await pilot.pause()
            await pilot.press("down", "enter")
            await pilot.pause()
            self.assertTrue(await pilot.click("#chat_dialog_confirm"))
            await pilot.pause()
            self.assertNotIn(2, FakeChat.records)
            self.assertNotIn(2, app.chats)
            self.assertIsNone(app.current_chat)
            self.assertTrue(app.query_one("#message_input").disabled)
            self.assertEqual(FakeChat.records[1][1], [existing])

    async def test_composer_sends_paragraphs_and_history_draws_spaced_bubbles(self):
        self.create_user("Demo")
        bot = User("RIKA Tutor", "assistant", 99)
        reply = Message(bot, "Antwort [bleibt Text]", datetime(2026, 12, 10, 12))
        FakeChat.records = {1: ("Eins", [reply]), 2: ("Zwei", [])}
        app = ConsolUI()
        async with app.run_test(size=(100, 30)) as pilot:
            self.assertTrue(await pilot.click("#chat_1"))
            await pilot.pause()
            field = app.query_one("#message_input", ChatComposer)
            self.assertGreaterEqual(field.region.height, 5)
            field.focus()
            await pilot.press("a", "enter", "enter", "b")
            self.assertEqual(field.text, "a\n\nb")
            self.assertEqual(FakeChat.records[1][1], [reply])
            await pilot.press("f2")
            await pilot.pause()
            self.assertEqual(FakeChat.records[1][1][-1].content, "a\n\nb")
            self.assertEqual(field.text, "")
            history = app.query_one("#chat_history", RichLog)
            lines = [line.text for line in history.lines]
            self.assertTrue(any("Antwort [bleibt Text]" in line for line in lines), lines)
            starts = [index for index, line in enumerate(lines) if "╭" in line]
            self.assertEqual(len(starts), 2, lines)
            self.assertLess(lines[starts[0]].index("╭"), lines[starts[1]].index("╭"))
            self.assertEqual(lines[starts[1] - 1].strip(), "")
            await pilot.resize_terminal(80, 24)
            await pilot.pause()
            self.assertEqual(sum("╭" in line.text for line in history.lines), 2)
            self.assertLessEqual(max(line.cell_length for line in history.lines),
                                 history.scrollable_content_region.width)

            field.load_text("noch nicht\n\nfertig")
            app.query_one("#chat_sidebar").scroll_end(animate=False, immediate=True)
            await pilot.pause()
            self.assertTrue(await pilot.click("#chat_2"))
            await pilot.pause()
            self.assertEqual(field.text, "")
            app.query_one("#chat_sidebar").scroll_home(animate=False, immediate=True)
            await pilot.pause()
            self.assertTrue(await pilot.click("#chat_1"))
            await pilot.pause()
            self.assertEqual(field.text, "noch nicht\n\nfertig")
