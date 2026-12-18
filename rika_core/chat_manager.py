import datetime

from rika_core.datenbank import (
    create_chat as create_chat_in_database,
    create_local_user,
    get_local_user,
    load_chats as load_chats_from_database,
    load_messages,
    remove_chat as remove_chat_from_database,
    rename_chat as rename_chat_in_database,
    rename_local_user,
    save_message,
    save_tutor_exchange,
)


class User:
    def __init__(
        self,
        username: str,
        role: str,
        user_id: int | None = None,
        created_at: datetime.datetime | None = None,
    ):
        self.id = user_id
        self.username = username
        self.role = role
        self.created_at = created_at or datetime.datetime.now()

    def __str__(self):
        return self.username

    def to_dict(self):
        return {
            "id": self.id,
            "username": self.username,
            "role": self.role,
            "created_at": self.created_at.isoformat(),
        }


class Message:
    def __init__(
        self,
        sender: User,
        content: str,
        timestamp: datetime.datetime | None = None,
    ):
        self.sender = sender
        self.content = content
        self.timestamp = timestamp or datetime.datetime.now()

    def __str__(self):
        formatted_time = self.timestamp.strftime("%Y-%m-%d %H:%M:%S")

        return (
            f"[{formatted_time}] "
            f"{self.sender.username}: "
            f"{self.content}"
        )

    def to_dict(self):
        return {
            "sender_id": self.sender.id,
            "sender": self.sender.username,
            "role": self.sender.role,
            "content": self.content,
            "timestamp": self.timestamp.isoformat(),
        }


class ChatRoom:
    def __init__(
        self,
        name: str,
        chat_id: int | None = None,
    ):
        self.id = chat_id
        self.name = name
        self.users: dict[str, User] = {}
        self.message_history: list[Message] = []
        self.local_user: User | None = None



    def get_or_create_local_user(self):
        """Lädt den lokalen Benutzer oder erstellt ihn."""

        user_data = get_local_user()

        if user_data is None:
            username = input(
                "Wie möchtest du von RIKA genannt werden? "
            ).strip()

            while not username:
                username = input(
                    "Bitte gib einen gültigen Benutzernamen ein: "
                ).strip()

            user_data = create_local_user(username)

        user = User(
            user_id=user_data["id"],
            username=user_data["username"],
            role=user_data["role"],
            created_at=user_data.get("created_at"),
        )

        self.local_user = user
        return user

    def create(self):
        """Erstellt den Chat in MariaDB."""

        if self.id is not None:
            print(f"Der Chatraum '{self.name}' existiert bereits.")
            return

        user = self.local_user or self.get_or_create_local_user()

        chat_data = create_chat_in_database(
            chat_name=self.name,
            user_id=user.id,
        )
        self.id = chat_data["id"]

        self.join_room(user)

        print(
            f"Neuer Chatraum '{self.name}' wurde erstellt. "
            f"{user.username} ist beigetreten."
        )

    def set_local_user(self, user: User) -> None:
        if self.local_user is not None:
            self.users.pop(self.local_user.username, None)
        self.local_user = user
        self.users[user.username] = user

    def join_room(self, user: User):
        """Fügt einen Benutzer zum Chatraum hinzu."""

        if user.username in self.users:
            print(f"{user.username} ist bereits im Raum.")
            return

        self.users[user.username] = user
        print(f"{user.username} hat den Raum '{self.name}' betreten.")

    def leave_room(self, user: User):
        """Entfernt einen Benutzer aus dem Chatraum."""

        if user.username not in self.users:
            print(f"{user.username} befindet sich nicht im Raum.")
            return

        del self.users[user.username]
        print(f"{user.username} hat den Raum '{self.name}' verlassen.")

    def broadcast_message(self, sender: User, content: str) -> Message | None:
        """Speichert eine neue Nachricht in MariaDB."""

        if self.id is None:
            print("Der Chat wurde noch nicht erstellt.")
            return

        if sender.id is None:
            print(f"{sender.username} besitzt keine Datenbank-ID.")
            return

        if sender.username not in self.users:
            print(
                f"{sender.username} befindet sich nicht im Raum "
                "und kann keine Nachricht senden."
            )
            return

        content = content.strip()

        if not content:
            print("Eine leere Nachricht wird nicht gespeichert.")
            return

        message = Message(
            sender=sender,
            content=content,
        )

        save_message(
            chat_id=self.id,
            sender_id=sender.id,
            content=message.content,
        )

        self.message_history.append(message)
        return message


    def record_tutor_exchange(self, content: str, response: str) -> tuple[Message, Message]:
        if self.id is None or self.local_user is None or self.local_user.id is None:
            raise ValueError("Ein lokales Profil und ein gespeicherter Chat sind nötig.")
        tutor_id = save_tutor_exchange(self.id, self.local_user.id, content, response)
        exchange = (
            Message(self.local_user, content),
            Message(User("RIKA Tutor", "assistant", tutor_id), response),
        )
        self.message_history.extend(exchange)
        return exchange

    def rename(self, name: str) -> bool:
        if self.id is None or self.local_user is None or self.local_user.id is None:
            return False
        if not rename_chat_in_database(self.id, self.local_user.id, name):
            return False
        self.name = name
        return True

    def remove(self) -> bool:
        if self.id is None or self.local_user is None or self.local_user.id is None:
            return False
        return remove_chat_from_database(self.id, self.local_user.id)

    def load_chat_history(self):
        """Lädt den Chatverlauf aus MariaDB."""

        if self.id is None:
            return

        self.message_history.clear()
        message_data_list = load_messages(self.id)

        for message_data in message_data_list:
            sender = User(
                user_id=message_data["sender_id"],
                username=message_data["sender_username"],
                role=message_data["sender_role"],
            )

            message = Message(
                sender=sender,
                content=message_data["content"],
                timestamp=message_data["created_at"],
            )

            self.message_history.append(message)

    def show_chat_history(self):
        """Zeigt alle geladenen Nachrichten an."""

        print(f"\nChatverlauf für Raum '{self.name}':")

        if not self.message_history:
            print("Es wurden noch keine Nachrichten geschrieben.")
            return

        for message in self.message_history:
            print(message)

    def load_chat(self) -> None:
        """Lädt den Verlauf dieses Chatraums aus MariaDB."""

        if self.id is None:
            print(
                "Der Chat besitzt keine ID und kann nicht geladen werden."
            )
            return

        self.load_chat_history()

        print(
            f"Für Chat '{self.name}' wurden "
            f"{len(self.message_history)} Nachrichten geladen."
        )

def _to_user(row: dict) -> User:
    return User(username=row["username"], role=row["role"], user_id=row["id"],
                created_at=row.get("created_at"))


def load_local_user() -> User | None:
    row = get_local_user()
    return _to_user(row) if row is not None else None


def create_user(username: str) -> User:
    return _to_user(create_local_user(username))


def rename_user(user: User, username: str) -> User:
    if user.id is None:
        raise ValueError("Der lokale Benutzer braucht eine Datenbank-ID.")
    rename_local_user(user.id, username)
    return User(username, user.role, user.id, user.created_at)


def load_chats() -> list[ChatRoom]:
    """Lädt alle Chats des lokalen Benutzers aus MariaDB."""

    user_data = get_local_user()

    if user_data is None:
        print("Es konnte kein lokaler Benutzer gefunden werden.")
        return []

    chat_data_list = load_chats_from_database(
        user_id=user_data["id"],
    )

    local_user = User(
        user_id=user_data["id"],
        username=user_data["username"],
        role=user_data["role"],
        created_at=user_data.get("created_at"),
    )

    chats: list[ChatRoom] = []

    for chat_data in chat_data_list:
        chat_room = ChatRoom(
            name=chat_data["name"],
            chat_id=chat_data["id"],
        )

        chat_room.set_local_user(local_user)

        chats.append(chat_room)

    print(
        f"Es wurden {len(chats)} Chats für den Benutzer "
        f"'{local_user.username}' geladen."
    )

    return chats

if __name__ == "__main__":
    lobby = ChatRoom(name="Lobby")
    lobby.create()

    user = lobby.local_user

    if user is not None:
        lobby.broadcast_message(
            sender=user,
            content="Hallo, RIKA!",
        )

    lobby.show_chat_history()