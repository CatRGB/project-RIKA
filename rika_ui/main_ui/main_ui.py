from datetime import datetime

from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Button, Input, Label, RichLog, Static

import rika_core.chat_manager as chat_manager


class ConsolUI(App):
    CSS_PATH = "css/layouts.tcss"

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

                    yield RichLog(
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
                yield Label(
                    "ChatBox",
                    classes="box_title",
                )

                yield Static(
                    "Chatverlauf.",
                    id="chat_history",
                )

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
                    yield Input(
                        placeholder="Nachricht eingeben ...",
                        id="message_input",
                    )

                    yield Button(
                        "Senden",
                        id="send_button",
                        variant="primary",
                    )

        # Untere Shortcut-Leiste
        yield Static(
            "[bold blue]New Chat = Ctrl + N[/bold blue] | "
            "[bold blue]Settings = Ctrl + S[/bold blue] | "
            "[bold red]Delete Chat = Ctrl + X[/bold red] | "
            "[bold blue]Exit = Ctrl + Q[/bold blue]",
            classes="bottom_bar",
        )

    async def on_mount(self) -> None:
        """Wird ausgeführt, wenn die Oberfläche geladen wurde."""

        self.current_chat = None
        self.chats = chat_manager.load_chats()

        name_box = self.query_one("#name_box")
        name_box.display = False

        chat_sidebar = self.query_one(
            "#chat_sidebar",
            VerticalScroll,
        )

        for chat in self.chats:
            await chat_sidebar.mount(
                Button(
                    chat.name,
                    id=f"chat_{chat.id}",
                    classes="chat_button",
                )
            )

        self.log_message(
            f"{len(self.chats)} Chats wurden geladen.",
            log_type="success",
        )

        self.log_message(
            "RIKA-Konsole wurde gestartet.",
            log_type="system",
        )
    async def on_button_pressed(self, event: Button.Pressed) -> None:
        """Verarbeitet Klicks auf Buttons."""

        if event.button.id == "newchat":
            self.name_input_mode = "chat"

            name_box = self.query_one("#name_box")
            name_input = self.query_one("#name_input", Input)

            name_box.display = True
            name_input.value = ""
            name_input.placeholder = (
                "Name des neuen Chats eingeben ..."
            )
            name_input.focus()

            self.log_message(
                "Bitte gib einen Namen für den neuen Chat ein.",
                log_type="info",
            )

        elif event.button.id == "confirm_button":
            await self.confirm_name_input()

        elif event.button.id == "send_button":
            self.send_message()

        elif (
            event.button.id is not None
            and event.button.id.startswith("chat_")
        ):
            self.open_chat(event.button.label.plain)

    async def confirm_name_input(self) -> None:
        """Verarbeitet den eingegebenen Namen."""

        name_input = self.query_one("#name_input", Input)
        entered_name = name_input.value.strip()

        if not entered_name:
            self.log_message(
                "Bitte gib einen Namen ein.",
                log_type="warning",
            )
            name_input.focus()
            return

        if self.name_input_mode == "chat":
            chat_created = await self.create_new_chat(
                entered_name
            )

            if not chat_created:
                return

        elif self.name_input_mode == "username":
            self.log_message(
                "Die Verarbeitung des Benutzernamens fehlt noch.",
                log_type="warning",
            )
            return

        else:
            self.log_message(
                "Klicke zuerst auf '+ Neuer Chat'.",
                log_type="warning",
            )
            return

        name_input.value = ""
        self.name_input_mode = None

        name_box = self.query_one("#name_box")
        name_box.display = False

    async def create_new_chat(self, chat_name: str) -> bool:
        """Erstellt einen Chat und fügt ihn der Seitenleiste hinzu."""

        try:
            new_chat = chat_manager.ChatRoom(name=chat_name)
            new_chat.create()

            if new_chat.id is None:
                self.log_message(
                    "Der Chat konnte nicht erstellt werden.",
                    log_type="error",
                )
                return False

            self.current_chat = new_chat

            # Neuen Chatbutton in die linke Leiste einfügen
            chat_sidebar = self.query_one(
                "#chat_sidebar",
                VerticalScroll,
            )

            await chat_sidebar.mount(
                Button(
                    new_chat.name,
                    id=f"chat_{new_chat.id}",
                    classes="chat_button",
                )
            )

            username = (
                new_chat.local_user.username
                if new_chat.local_user is not None
                else "Unbekannt"
            )

            self.log_message(
                f"Chat '{new_chat.name}' wurde für "
                f"'{username}' erstellt.",
                log_type="success",
            )

            return True

        except Exception as error:
            self.log_message(
                f"Fehler beim Erstellen des Chats: {error}",
                log_type="error",
            )
            return False

    def open_chat(self, chat_name: str) -> None:
        """Öffnet einen ausgewählten Chat."""

        self.log_message(
            f"{chat_name} wurde geöffnet.",
            log_type="info",
        )

    def send_message(self) -> None:
        """Liest das Nachrichtenfeld aus."""

        message_input = self.query_one(
            "#message_input",
            Input,
        )
        message = message_input.value.strip()

        if not message:
            self.log_message(
                "Es wurde keine Nachricht eingegeben.",
                log_type="warning",
            )
            return

        chat_history = self.query_one(
            "#chat_history",
            Static,
        )

        chat_history.update(
            f"[bold cyan]Du:[/bold cyan] {message}"
        )

        self.log_message(
            "Nachricht wurde an RIKA übergeben.",
            log_type="info",
        )

        self.log_message(
            "RIKA verarbeitet die Nachricht ...",
            log_type="system",
        )

        message_input.value = ""
        message_input.focus()

    def log_message(
        self,
        message: str,
        log_type: str = "info",
    ) -> None:
        """Schreibt eine Meldung in die RIKA-Konsole."""

        console = self.query_one(
            "#console_output",
            RichLog,
        )
        timestamp = datetime.now().strftime("%H:%M:%S")

        colors = {
            "info": "blue",
            "success": "green",
            "warning": "yellow",
            "error": "red",
            "system": "magenta",
        }

        color = colors.get(log_type, "white")

        console.write(
            f"[dim]{timestamp}[/dim] "
            f"[{color}]{message}[/{color}]"
        )


if __name__ == "__main__":
    ConsolUI().run()