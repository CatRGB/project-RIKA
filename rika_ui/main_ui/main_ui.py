from asyncio import to_thread
from copy import copy
from datetime import datetime
from pathlib import Path

from pymysql import MySQLError
from rich import box
from rich.align import Align
from rich.cells import cell_len
from rich.console import Group
from rich.panel import Panel
from rich.text import Text

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.events import Resize
from textual.message import Message
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.strip import Strip
from textual.widgets import Button, Input, Label, OptionList, RichLog, Static, TextArea
from textual.widgets.option_list import Option

import rika_core.chat_manager as chat_manager
from rika_core.dialog_model import DEFAULT_DIALOG_MODEL, DialogModel, MAX_INPUT
from rika_core.dialog_paste import (
    MAX_PASTE_CHARS, MAX_PASTE_LINES, looks_like_code, reply_about_saved_code, review_reference,
)
from rika_core.dialog_session import DialogSession, load_projects
from rika_core.datenbank import load_recent_code_blocks, load_tutor_preference, save_tutor_preference
from rika_core.tutor_config import TutorPreference, load_custom_projects


CHAT_ACTIONS = (("rename", "Umbenennen"), ("delete", "Löschen"))


class ChatActionDialog(ModalScreen[str | bool | None]):
    BINDINGS = [("escape", "cancel", "Abbrechen")]

    def __init__(self, action: str, chat_name: str):
        super().__init__()
        self.chat_action = action
        self.chat_name = chat_name

    def compose(self) -> ComposeResult:
        with Vertical(id="chat_dialog"):
            if self.chat_action == "rename":
                yield Label("Chat umbenennen")
                yield Input(value=self.chat_name, id="chat_rename_input", max_length=191)
            else:
                yield Label(Text(f'„{self.chat_name}“ löschen?'), id="chat_dialog_title")
                yield Static("Alle Nachrichten in diesem Chat werden gelöscht.")
            with Horizontal(id="chat_dialog_buttons"):
                yield Button("Abbrechen", id="chat_dialog_cancel")
                yield Button(
                    "Speichern" if self.chat_action == "rename" else "Löschen",
                    id="chat_dialog_confirm",
                    variant="primary" if self.chat_action == "rename" else "error",
                )

    def on_mount(self) -> None:
        if self.chat_action == "rename":
            self.query_one("#chat_rename_input", Input).focus()
        else:
            self.query_one("#chat_dialog_cancel", Button).focus()

    def action_cancel(self) -> None:
        self.dismiss(None)

    def confirm(self) -> None:
        if self.chat_action == "delete":
            self.dismiss(True)
            return
        name = self.query_one("#chat_rename_input", Input).value.strip()
        if not name:
            self.notify("Gib einen Chatnamen ein.", severity="warning")
            return
        self.dismiss(name)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        if event.button.id == "chat_dialog_confirm":
            self.confirm()
        elif event.button.id == "chat_dialog_cancel":
            self.action_cancel()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        self.confirm()


DEMO_NOTES = Path(__file__).resolve().parents[2] / "experiments/rika_dialog/demo_projects.json"


class TutorModeDialog(ModalScreen[TutorPreference | str | None]):
    BINDINGS = [("escape", "cancel", "Abbrechen")]

    def __init__(self, can_disable: bool = False):
        super().__init__()
        self.can_disable = can_disable

    def compose(self) -> ComposeResult:
        with Vertical(id="tutor_mode_dialog"):
            yield Static("Tutor in diesem Chat einschalten?")
            yield Static("Nachrichten und Antworten werden im Chat gespeichert.")
            with Horizontal(classes="tutor_mode_row"):
                yield Button("Ohne Notizen", id="tutor_plain", variant="primary")
                yield Button("Demo-Notizen", id="tutor_demo")
            yield Static("Eigene JSON-Notiz aus ~/.config/rika/projects:")
            with Horizontal(classes="tutor_mode_row"):
                yield Input(placeholder="mein-projekt.json", id="tutor_notes_name", max_length=86)
                yield Button("Laden", id="tutor_custom")
            with Horizontal(classes="tutor_mode_row"):
                yield Button("Abbrechen", id="tutor_cancel")
                if self.can_disable:
                    yield Button("Tutor aus", id="tutor_disable")

    def on_mount(self) -> None:
        self.query_one("#tutor_cancel", Button).focus()

    def action_cancel(self) -> None:
        self.dismiss(None)

    def select_custom(self) -> None:
        value = self.query_one("#tutor_notes_name", Input).value.strip()
        try:
            choice = TutorPreference("custom", value)
        except ValueError:
            self.notify("Gib nur einen JSON-Dateinamen ein, keinen Pfad.", severity="warning")
            return
        self.dismiss(choice)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        target = event.button.id
        if target == "tutor_cancel":
            self.action_cancel()
        elif target == "tutor_disable":
            self.dismiss("off")
        elif target == "tutor_custom":
            self.select_custom()
        elif target in {"tutor_plain", "tutor_demo"}:
            self.dismiss(TutorPreference(target.removeprefix("tutor_")))

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        self.select_custom()


class CodeDialog(ModalScreen[str | None]):
    BINDINGS = [("escape", "cancel", "Abbrechen")]

    def __init__(self, draft: str):
        super().__init__()
        self.draft = draft

    def compose(self) -> ComposeResult:
        with Vertical(id="code_dialog"):
            yield Static("Python-Code einfügen. Der Tutor liest ihn, führt ihn aber nicht aus.")
            yield TextArea(self.draft, id="tutor_code_text", tab_behavior="indent")
            with Horizontal(id="code_dialog_buttons"):
                yield Button("Abbrechen", id="tutor_code_cancel")
                yield Button("Code senden", id="tutor_code_send", variant="primary")

    def on_mount(self) -> None:
        self.query_one("#tutor_code_text", TextArea).focus()

    def action_cancel(self) -> None:
        self.dismiss(None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        if event.button.id == "tutor_code_cancel":
            self.action_cancel()
        elif event.button.id == "tutor_code_send":
            text = self.query_one("#tutor_code_text", TextArea).text
            if (not text.strip() or len(text) > MAX_PASTE_CHARS
                    or len(text.splitlines()) > MAX_PASTE_LINES
                    or any(not c.isprintable() and c not in "\n\t" for c in text)):
                self.notify("Gib einen kürzeren, lesbaren Codeblock ein.", severity="warning")
                return
            self.dismiss(text)


class SafeRichLog(RichLog):
    def render_line(self, y: int) -> Strip:
        # Textual 2.1 can ask for the line above a padded log during hit testing.
        if y < 0:
            return Strip.blank(self.scrollable_content_region.width, self.rich_style)
        return super().render_line(y)


class ChatHistory(SafeRichLog):
    class WidthChanged(Message):
        pass

    def on_resize(self, event: Resize) -> None:
        super().on_resize(event)
        width = self.scrollable_content_region.width
        if width != getattr(self, "_chat_width", None):
            self._chat_width = width
            self.post_message(self.WidthChanged())


class ThinkingIndicator(Static):
    frames = ("● · ·", "· ● ·", "· · ●")

    def on_mount(self) -> None:
        self.visible = False
        self.step = 0
        self.animation = self.set_interval(0.25, self.advance, pause=True)

    def advance(self) -> None:
        self.update(f"{self.frames[self.step % len(self.frames)]}  RIKA denkt nach …")
        self.step += 1

    def set_busy(self, busy: bool) -> None:
        if self.visible == busy:
            return
        self.visible = busy
        if busy:
            self.step = 0
            self.advance()
            self.animation.resume()
        else:
            self.animation.pause()


class ChatComposer(TextArea):
    BINDINGS = [Binding("ctrl+enter", "send", "Senden", show=False),
                Binding("f2", "send", "Senden", show=False)]

    class Submitted(Message):
        pass

    def action_send(self) -> None:
        self.post_message(self.Submitted())


class ChatBubble:
    def __init__(self, message: chat_manager.Message, own: bool):
        self.sender = message.sender.username
        self.content = message.content
        self.time = message.timestamp.strftime("%H:%M")
        self.own = own

    def __rich_console__(self, console, options):
        width = options.max_width
        header = Text(self.sender, style="bold")
        header.append("  " + self.time, style="dim")
        body = Text(self.content, overflow="fold")
        if width < 9:
            yield Group(header, body, Text())
            return
        wanted = max(cell_len(header.plain), *(cell_len(line) for line in self.content.split("\n")))
        # Short bubbles stay compact; long code and prose wrap within the chat.
        bubble_width = min(max(9, width * 9 // 10), max(9, wanted + 4))
        frame = Panel(Group(header, body), width=bubble_width, box=box.ROUNDED,
                      padding=(0, 1), border_style="#74b5e5" if self.own else "#87bea2",
                      style="white on #223746" if self.own else "white on #263b32")
        yield Align(frame, align="right" if self.own else "left", width=width)
        yield Text()


class ConsolUI(App):
    CSS_PATH = "css/layouts.tcss"
    BINDINGS = [
        ("ctrl+n", "new_chat", "Neuer Chat"),
        ("escape", "close_chat_menu", "Menü schließen"),
    ]

    def compose(self) -> ComposeResult:
        # Titel
        yield Static(
            "[bold green]RIKA[/bold green]",
            id="main_title",
        )

        # Hauptbereich
        with Horizontal(id="main_content"):

            # Linke Spalte
            with Vertical(id="left_column"):

                # Chat-Liste
                with VerticalScroll(
                    id="chat_sidebar",
                    classes="box",
                ):
                    yield Label(
                        "Chats",
                        classes="box_title",
                    )

                    yield Button(
                        "+ Neuer Chat",
                        id="newchat",
                    )

                # RIKA-Konsole
                with Vertical(
                    id="console_box",
                    classes="box",
                ):
                    yield Label(
                        "RIKA-Konsole",
                        classes="box_title",
                    )

                    yield SafeRichLog(
                        id="console_output",
                        wrap=True,
                        highlight=True,
                        markup=True,
                        auto_scroll=True,
                    )

            # Rechter Chatbereich
            with Vertical(
                id="chat_area",
                classes="box",
            ):
                yield Label("Kein Chat ausgewählt", id="chat_title", classes="box_title")
                with Horizontal(id="profile_row"):
                    yield Label("Benutzer: nicht eingerichtet", id="local_username")
                    yield Button("Profil", id="edit_username", disabled=True)
                    yield Button("Tutor: aus", id="tutor_toggle", disabled=True)
                    yield Button("Code", id="tutor_code", disabled=True)

                yield ChatHistory(id="chat_history", wrap=True, markup=False, auto_scroll=True, min_width=1)
                yield ThinkingIndicator(id="thinking_indicator")

                # Eingabe für Benutzername oder Chatname
                with Horizontal(id="name_box"):
                    yield Input(
                        placeholder="Chatname eingeben ...",
                        id="name_input",
                    )

                    yield Button(
                        "Bestätigen",
                        id="confirm_button",
                        variant="primary",
                    )

                # Eingabe für Chatnachrichten
                with Horizontal(id="input_row"):
                    yield ChatComposer(id="message_input", soft_wrap=True,
                                       tooltip="Enter: Absatz · F2 oder Strg+Enter: Senden")

                    yield Button(
                        "Senden",
                        id="send_button",
                        variant="primary",
                    )

        # Untere Shortcut-Leiste
        yield Static(
            "Enter: Absatz  ·  F2 / Strg+Enter: Senden  ·  Strg+N: Neuer Chat",
            classes="bottom_bar",
        )

    async def on_mount(self) -> None:
        self.current_chat = None
        self.chats = {}
        self.drafts: dict[int, str] = {}
        self.code_drafts: dict[int, str] = {}
        self.tutor_sessions: dict[int, DialogSession] = {}
        self.tutor_errors: set[int] = set()
        self.tutor_busy: set[int] = set()
        self.tutor_model: DialogModel | None = None
        self.menu_chat_id: int | None = None
        self.local_user = None
        self.name_input_mode = None
        self.query_one("#name_box").display = False
        self.query_one("#message_input", ChatComposer).disabled = True
        self.query_one("#send_button", Button).disabled = True
        try:
            self.local_user = await to_thread(chat_manager.load_local_user)
            if self.local_user is None:
                self.ask_for_name("username")
                self.log_message("Wie möchtest du von RIKA genannt werden?")
                return
            self.show_local_user()
            for chat in await to_thread(chat_manager.load_chats):
                await self.add_chat_button(chat)
        except MySQLError:
            self.log_message("MariaDB ist momentan nicht erreichbar.", "error")
            return
        self.log_message(f"{len(self.chats)} Chats geladen.", "success")

    def show_local_user(self) -> None:
        if self.local_user is not None:
            self.query_one("#local_username", Label).update(Text(f"Benutzer: {self.local_user.username}"))
            self.query_one("#edit_username", Button).disabled = False

    def hide_name_input(self) -> None:
        self.name_input_mode = None
        self.query_one("#name_box").display = False

    def ask_for_name(self, mode: str) -> None:
        self.name_input_mode = mode
        self.query_one("#name_box").display = True
        field = self.query_one("#name_input", Input)
        field.value = self.local_user.username if mode == "rename" and self.local_user else ""
        field.placeholder = "Name des neuen Chats …" if mode == "chat" else "Dein Benutzername …"
        self.query_one("#confirm_button", Button).label = (
            "Chat erstellen" if mode == "chat" else "Name speichern"
        )
        field.focus()

    def action_new_chat(self) -> None:
        self.ask_for_name("chat" if self.local_user else "username")

    async def add_chat_button(self, chat: chat_manager.ChatRoom) -> None:
        if chat.id is None:
            raise ValueError("Chat braucht eine Datenbank-ID.")
        self.chats[chat.id] = chat
        await self.query_one("#chat_sidebar", VerticalScroll).mount(
            Vertical(
                Horizontal(
                    Button(Text(chat.name), id=f"chat_{chat.id}", classes="chat_button"),
                    Button("⋯", id=f"menu_{chat.id}", classes="chat_menu_button",
                           tooltip="Chat-Optionen"),
                    classes="chat_row",
                ),
                id=f"entry_{chat.id}", classes="chat_entry",
            )
        )

    async def close_chat_menu(self) -> None:
        if self.menu_chat_id is not None:
            self.menu_chat_id = None
            await self.query_one("#chat_actions", OptionList).remove()

    async def action_close_chat_menu(self) -> None:
        chat_id = self.menu_chat_id
        if chat_id is not None:
            await self.close_chat_menu()
            self.query_one(f"#menu_{chat_id}", Button).focus()

    async def toggle_chat_menu(self, chat_id: int) -> None:
        if self.menu_chat_id == chat_id:
            await self.action_close_chat_menu()
            return
        await self.close_chat_menu()
        menu = OptionList(
            *(Option(label, id=action) for action, label in CHAT_ACTIONS),
            id="chat_actions",
        )
        self.menu_chat_id = chat_id
        await self.query_one(f"#entry_{chat_id}", Vertical).mount(menu)
        menu.highlighted = 0
        menu.focus()
        menu.scroll_visible(animate=False)

    async def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        chat_id = self.menu_chat_id
        action = event.option_id
        if event.option_list.id != "chat_actions" or chat_id is None:
            return
        chat = self.chats[chat_id]
        await self.action_close_chat_menu()

        async def apply(result: str | bool | None) -> None:
            if action == "rename" and isinstance(result, str):
                await self.apply_chat_rename(chat_id, result)
            elif action == "delete" and result is True:
                await self.apply_chat_delete(chat_id)

        await self.push_screen(ChatActionDialog(action, chat.name), apply)

    async def apply_chat_rename(self, chat_id: int, name: str) -> None:
        chat = self.chats[chat_id]
        try:
            if not await to_thread(chat.rename, name):
                self.log_message("Der Chat konnte nicht umbenannt werden.", "warning")
                return
        except MySQLError:
            self.log_message("Der Chat konnte nicht umbenannt werden.", "error")
            return
        self.query_one(f"#chat_{chat_id}", Button).label = Text(chat.name)
        if self.current_chat is chat:
            self.query_one("#chat_title", Label).update(Text(f"Chat: {chat.name}"))

    async def apply_chat_delete(self, chat_id: int) -> None:
        chat = self.chats[chat_id]
        if chat_id in self.tutor_busy:
            self.notify("Warte, bis RIKA geantwortet hat.", severity="warning")
            return
        try:
            if not await to_thread(chat.remove):
                self.log_message("Der Chat konnte nicht gelöscht werden.", "warning")
                return
        except MySQLError:
            self.log_message("Der Chat konnte nicht gelöscht werden.", "error")
            return
        self.drafts.pop(chat_id, None)
        self.code_drafts.pop(chat_id, None)
        self.tutor_sessions.pop(chat_id, None)
        self.tutor_errors.discard(chat_id)
        del self.chats[chat_id]
        if self.current_chat is chat:
            self.current_chat = None
            self.query_one("#chat_title", Label).update("Kein Chat ausgewählt")
            self.query_one("#chat_history", RichLog).clear()
            field = self.query_one("#message_input", ChatComposer)
            field.load_text("")
            field.disabled = True
            self.query_one("#send_button", Button).disabled = True
        self.refresh_tutor_controls()
        await self.query_one(f"#entry_{chat_id}", Vertical).remove()
        self.query_one("#newchat", Button).focus()

    async def on_button_pressed(self, event: Button.Pressed) -> None:
        button = event.button.id or ""
        if button.startswith("menu_"):
            await self.toggle_chat_menu(int(button.removeprefix("menu_")))
            return
        await self.close_chat_menu()
        if button == "newchat":
            self.action_new_chat()
        elif button == "edit_username" and self.local_user is not None:
            self.ask_for_name("rename")
        elif button == "confirm_button":
            await self.confirm_name_input()
        elif button == "tutor_toggle":
            await self.toggle_tutor()
        elif button == "tutor_code":
            await self.open_code_dialog()
        elif button == "send_button":
            await self.send_message()
        elif button.startswith("chat_"):
            await self.open_chat(int(button.removeprefix("chat_")))

    async def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "name_input":
            await self.confirm_name_input()

    async def on_chat_composer_submitted(self, event: ChatComposer.Submitted) -> None:
        event.stop()
        await self.send_message()

    async def confirm_name_input(self) -> None:
        field = self.query_one("#name_input", Input)
        name = field.value.strip()
        if not name or len(name) > 191:
            self.log_message("Bitte 1 bis 191 Zeichen eingeben.", "warning")
            return
        try:
            if self.name_input_mode == "username":
                self.local_user = await to_thread(chat_manager.load_local_user)
                if self.local_user is None:
                    self.local_user = await to_thread(chat_manager.create_user, name)
                self.show_local_user()
                self.ask_for_name("chat")
                return
            if self.name_input_mode == "rename" and self.local_user is not None:
                self.local_user = await to_thread(chat_manager.rename_user, self.local_user, name)
                for room in self.chats.values():
                    room.set_local_user(self.local_user)
                self.show_local_user()
                self.hide_name_input()
                if self.current_chat is not None:
                    for message in self.current_chat.message_history:
                        if message.sender.id == self.local_user.id:
                            message.sender = self.local_user
                    self.draw_history()
                    self.query_one("#message_input", ChatComposer).focus()
                return
            if self.name_input_mode != "chat" or self.local_user is None:
                return
            chat = chat_manager.ChatRoom(name)
            chat.local_user = self.local_user
            await to_thread(chat.create)
        except MySQLError:
            self.log_message("Der Name konnte nicht gespeichert werden.", "error")
            return
        await self.add_chat_button(chat)
        await self.open_chat(chat.id)

    async def open_chat(self, chat_id: int) -> None:
        chat = self.chats.get(chat_id)
        if chat is None:
            return
        try:
            if chat_id not in self.tutor_busy:
                await to_thread(chat.load_chat_history)
        except MySQLError:
            self.log_message("Der Chatverlauf konnte nicht geladen werden.", "error")
            return
        field = self.query_one("#message_input", ChatComposer)
        if self.current_chat is not None:
            self.drafts[self.current_chat.id] = field.text
            self.query_one(f"#chat_{self.current_chat.id}", Button).variant = "default"
        self.current_chat = chat
        await self.restore_tutor(chat)
        self.refresh_tutor_controls()
        self.query_one(f"#chat_{chat_id}", Button).variant = "primary"
        self.query_one("#chat_title", Label).update(Text(f"Chat: {chat.name}"))
        self.hide_name_input()
        self.draw_history()
        field.load_text(self.drafts.get(chat_id, ""))
        field.disabled = False
        field.focus()

    def draw_history(self) -> None:
        self.query_one("#chat_history", RichLog).clear()
        if self.current_chat is not None:
            for message in self.current_chat.message_history:
                self.show_message(message)

    def on_chat_history_width_changed(self, event: ChatHistory.WidthChanged) -> None:
        if getattr(self, "current_chat", None) is not None:
            self.call_after_refresh(self.draw_history)

    def show_message(self, message: chat_manager.Message) -> None:
        history = self.query_one("#chat_history", RichLog)
        local = self.current_chat.local_user
        bubble = ChatBubble(message, own=local is not None and message.sender.id == local.id)
        history.write(bubble, width=max(1, history.scrollable_content_region.width - 1))

    def refresh_tutor_controls(self) -> None:
        chat_id = self.current_chat.id if self.current_chat is not None else None
        active = chat_id in self.tutor_sessions
        busy = chat_id in self.tutor_busy
        self.query_one("#thinking_indicator", ThinkingIndicator).set_busy(busy)
        self.query_one("#send_button", Button).disabled = chat_id is None or busy
        toggle = self.query_one("#tutor_toggle", Button)
        toggle.disabled = chat_id is None or busy
        error = chat_id in self.tutor_errors
        toggle.label = "Tutor: Fehler" if error else ("Tutor: an" if active else "Tutor: aus")
        toggle.variant = "error" if error else ("success" if active else "default")
        self.query_one("#tutor_code", Button).disabled = not active or busy

    async def make_tutor_session(self, pref: TutorPreference) -> DialogSession:
        if self.tutor_model is None:
            self.tutor_model = await to_thread(DialogModel.load, DEFAULT_DIALOG_MODEL)
        if pref.mode == "demo":
            projects = await to_thread(load_projects, DEMO_NOTES)
        elif pref.mode == "custom":
            projects = await to_thread(load_custom_projects, pref.filename)
        else:
            projects = ()
        return DialogSession(self.tutor_model, projects)

    async def restore_tutor(self, chat: chat_manager.ChatRoom) -> None:
        if chat.id in self.tutor_sessions or chat.local_user is None:
            return
        self.tutor_errors.discard(chat.id)
        try:
            stored = await to_thread(load_tutor_preference, chat.id, chat.local_user.id)
            if stored is not None:
                self.tutor_sessions[chat.id] = await self.make_tutor_session(
                    TutorPreference(stored["mode"], stored["filename"]))
        except MySQLError as exc:
            if exc.args and exc.args[0] == 1146:
                # A pre-migration database can still use the ordinary chat.
                self.log_message("Tutor-Einstellungen noch nicht eingerichtet.", "warning")
                return
            self.tutor_errors.add(chat.id)
            self.log_message("Tutor-Einstellung konnte nicht geladen werden.", "error")
        except (OSError, ValueError, KeyError, TypeError):
            self.tutor_errors.add(chat.id)
            self.log_message("Gespeicherte Notiz oder Modell fehlt. Tutor neu einstellen oder ausschalten.", "error")

    async def disable_tutor(self, chat: chat_manager.ChatRoom) -> None:
        try:
            await to_thread(save_tutor_preference, chat.id, chat.local_user.id, None)
        except (MySQLError, ValueError):
            self.log_message("Tutor-Einstellung konnte nicht gespeichert werden.", "error")
            return
        self.tutor_sessions.pop(chat.id, None)
        self.tutor_errors.discard(chat.id)
        self.refresh_tutor_controls()
        self.log_message("Tutor aus. Der laufende Kontext wurde zurückgesetzt.")

    async def toggle_tutor(self) -> None:
        chat = self.current_chat
        if chat is None or chat.local_user is None:
            return
        if chat.id in self.tutor_sessions:
            await self.disable_tutor(chat)
            return

        async def activate(choice: TutorPreference | str | None) -> None:
            if choice is None or chat.id not in self.chats:
                return
            if choice == "off":
                await self.disable_tutor(chat)
                return
            try:
                session = await self.make_tutor_session(choice)
                await to_thread(save_tutor_preference, chat.id, chat.local_user.id,
                                choice.mode, choice.filename)
            except (OSError, ValueError, KeyError, TypeError, MySQLError):
                self.log_message("Tutor konnte nicht aktiviert werden. Prüfe Modell, Notiz und Datenbank.", "error")
                return
            self.tutor_errors.discard(chat.id)
            self.tutor_sessions[chat.id] = session
            self.refresh_tutor_controls()
            self.log_message("Tutor an. Einstellung gespeichert, kein Repository-Zugriff.", "success")
            if self.current_chat is chat:
                self.query_one("#message_input", ChatComposer).focus()

        await self.push_screen(TutorModeDialog(chat.id in self.tutor_errors), activate)

    async def open_code_dialog(self) -> None:
        chat = self.current_chat
        if chat is None or chat.id not in self.tutor_sessions or chat.id in self.tutor_busy:
            return

        def apply(text: str | None) -> None:
            if text is None:
                return
            self.code_drafts[chat.id] = text
            self.start_tutor_exchange(chat, text, from_modal=True)

        await self.push_screen(CodeDialog(self.code_drafts.get(chat.id, "")), apply)

    def start_tutor_exchange(self, chat: chat_manager.ChatRoom, text: str,
                             *, from_modal: bool = False) -> None:
        if chat.id in self.tutor_busy:
            return
        self.tutor_busy.add(chat.id)
        self.refresh_tutor_controls()
        self.run_worker(self.finish_tutor_exchange(chat, text, from_modal=from_modal),
                        name=f"tutor-{chat.id}", exit_on_error=False)

    async def finish_tutor_exchange(self, chat: chat_manager.ChatRoom, text: str,
                                    *, from_modal: bool) -> None:
        try:
            if await self.send_tutor_exchange(chat, text, is_code=from_modal):
                if from_modal:
                    self.code_drafts.pop(chat.id, None)
                elif self.current_chat is chat:
                    field = self.query_one("#message_input", ChatComposer)
                    if field.text == text:
                        field.load_text("")
                elif self.drafts.get(chat.id) == text:
                    self.drafts.pop(chat.id, None)
        finally:
            self.tutor_busy.discard(chat.id)
            self.refresh_tutor_controls()

    async def send_tutor_exchange(self, chat: chat_manager.ChatRoom, text: str,
                                  *, is_code: bool = False) -> bool:
        session = self.tutor_sessions.get(chat.id)
        if session is None:
            return False
        is_code = is_code or looks_like_code(text)
        if is_code and (len(text) > MAX_PASTE_CHARS or len(text.splitlines()) > MAX_PASTE_LINES):
            self.log_message("Bitte einen kürzeren Codeausschnitt einfügen.", "warning")
            return False
        if not is_code and len(text) > MAX_INPUT:
            self.log_message(f"Bitte höchstens {MAX_INPUT} Zeichen oder „Code“ benutzen.", "warning")
            return False
        updated = copy(session)
        try:
            reference = review_reference(text) if not is_code else None
            if is_code:
                reply = await to_thread(updated.paste, text)
            elif reference is not None:
                blocks = await to_thread(load_recent_code_blocks, chat.id, chat.local_user.id, reference[1])
                reply = await to_thread(reply_about_saved_code, reference, text, blocks)
            else:
                reply = await to_thread(updated.reply, text)
            exchange = await to_thread(chat.record_tutor_exchange, text, reply)
        except (MySQLError, ValueError):
            self.log_message("Tutor-Austausch nicht gespeichert. Der Entwurf bleibt erhalten.", "error")
            return False
        self.tutor_sessions[chat.id] = updated
        if self.current_chat is chat:
            for message in exchange:
                self.show_message(message)
        return True

    async def send_message(self) -> None:
        field = self.query_one("#message_input", ChatComposer)
        text = field.text
        chat = self.current_chat
        if not text.strip() or chat is None or chat.local_user is None:
            return
        if len(text.encode("utf-8")) > 65535:
            self.log_message("Diese Nachricht ist zu lang.", "warning")
            return
        if chat.id in self.tutor_errors:
            self.log_message("Stelle den Tutor neu ein oder schalte ihn aus. Entwurf bleibt stehen.", "warning")
            return
        if chat.id in self.tutor_sessions:
            self.start_tutor_exchange(chat, text)
            field.focus()
            return
        try:
            message = await to_thread(chat.broadcast_message, chat.local_user, text)
        except MySQLError:
            self.log_message("Nicht gespeichert. Die Eingabe bleibt stehen.", "error")
            return
        if message is not None:
            self.show_message(message)
            field.load_text("")
            field.focus()

    def log_message(self, message: str, log_type: str = "info") -> None:
        level_color = {"info": "blue", "success": "green", "warning": "yellow",
                       "error": "red"}.get(log_type, "white")
        line = Text(datetime.now().strftime("%H:%M:%S "), style="dim")
        line.append(message, style=level_color)
        self.query_one("#console_output", RichLog).write(line)


if __name__ == "__main__":
    ConsolUI().run()
