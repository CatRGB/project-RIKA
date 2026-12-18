import os
from pathlib import Path

import pymysql
from dotenv import load_dotenv


PROJECT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_DIR / ".env")


def create_connection():
    password = os.getenv("DB_PASSWORD")

    if not password:
        raise RuntimeError(
            "Die Umgebungsvariable DB_PASSWORD wurde nicht gesetzt."
        )

    return pymysql.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=int(os.getenv("DB_PORT", "3306")),
        database=os.getenv("DB_NAME", "rika"),
        user=os.getenv("DB_USER", "rika_user"),
        password=password,
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=False,
    )


def get_local_user():
    connection = create_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, username, role
                FROM users
                WHERE is_local_user = TRUE
                LIMIT 1
                """
            )

            return cursor.fetchone()
    finally:
        connection.close()


def create_local_user(username: str):
    connection = create_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO users (username, role, is_local_user)
                VALUES (%s, 'user', TRUE)
                """,
                (username,)
            )

            user_id = cursor.lastrowid
            connection.commit()

            return {
                "id": user_id,
                "username": username,
                "role": "user"
            }
    finally:
        connection.close()

def rename_local_user(user_id: int, username: str) -> None:
    connection = create_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE users SET username = %s WHERE id = %s AND is_local_user = TRUE",
                (username, user_id),
            )
        connection.commit()
    finally:
        connection.close()


def create_chat(chat_name: str, user_id: int) -> dict:
    connection = create_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO chats (name, user_id)
                VALUES (%s, %s)
                """,
                (chat_name, user_id),
            )

            chat_id = cursor.lastrowid
            connection.commit()

            return {
                "id": chat_id,
                "name": chat_name,
                "user_id": user_id,
            }
    finally:
        connection.close()

def rename_chat(chat_id: int, user_id: int, name: str) -> bool:
    connection = create_connection()
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE chats SET name = %s WHERE id = %s AND user_id = %s",
                (name, chat_id, user_id),
            )
            if cursor.rowcount == 0:
                cursor.execute(
                    "SELECT id FROM chats WHERE id = %s AND user_id = %s AND BINARY name = BINARY %s",
                    (chat_id, user_id, name),
                )
                if cursor.fetchone() is None:
                    return False
        connection.commit()
        return True
    finally:
        connection.close()


def remove_chat(chat_id: int, user_id: int) -> bool:
    connection = create_connection()
    try:
        with connection.cursor() as cursor:
            # Lock the owned parent before touching any messages.
            cursor.execute(
                "SELECT id FROM chats WHERE id = %s AND user_id = %s FOR UPDATE",
                (chat_id, user_id),
            )
            if cursor.fetchone() is None:
                return False
            cursor.execute("DELETE FROM messages WHERE chat_id = %s", (chat_id,))
            cursor.execute("DELETE FROM chats WHERE id = %s AND user_id = %s", (chat_id, user_id))
            if cursor.rowcount != 1:
                return False
        connection.commit()
        return True
    finally:
        connection.close()


def load_messages(chat_id: int) -> list[dict]:
    """Lädt alle Nachrichten eines Chats."""

    connection = create_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    m.id,
                    m.content,
                    m.created_at,
                    u.id AS sender_id,
                    u.username AS sender_username,
                    u.role AS sender_role
                FROM messages AS m
                JOIN users AS u
                    ON m.sender_id = u.id
                WHERE m.chat_id = %s
                ORDER BY m.created_at ASC, m.id ASC
                """,
                (chat_id,),
            )

            return cursor.fetchall()
    finally:
        connection.close()

def load_chats(user_id: int) -> list[dict]:
    """Lädt alle Chats eines Benutzers."""

    connection = create_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, name, user_id, created_at, updated_at
                FROM chats
                WHERE user_id = %s
                ORDER BY updated_at DESC
                """,
                (user_id,),
            )

            return cursor.fetchall()
    finally:
        connection.close()

def save_message(chat_id: int, sender_id: int, content: str):
    connection = create_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO messages (chat_id, sender_id, content)
                VALUES (%s, %s, %s)
                """,
                (chat_id, sender_id, content)
            )

            message_id = cursor.lastrowid
            connection.commit()

            return {
                "id": message_id,
                "chat_id": chat_id,
                "sender_id": sender_id,
                "content": content
            }
    finally:
        connection.close()

def save_tutor_exchange(chat_id: int, owner_id: int, content: str, response: str) -> int:
    """Persist the user's message and the tutor reply together in an owned chat."""
    connection = create_connection()
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT GET_LOCK(CONCAT(DATABASE(), ':rika-tutor'), 5) AS acquired")
            if cursor.fetchone()["acquired"] != 1:
                raise pymysql.OperationalError(1205, "Tutor-Speicher ist gerade belegt.")
            cursor.execute("SELECT id FROM chats WHERE id = %s AND user_id = %s FOR UPDATE",
                           (chat_id, owner_id))
            if cursor.fetchone() is None:
                raise ValueError("Chat gehört nicht zum lokalen Profil.")
            cursor.execute(
                "SELECT id FROM users WHERE username = %s AND role = 'assistant' "
                "AND is_local_user = FALSE ORDER BY id LIMIT 1", ("RIKA Tutor",),
            )
            row = cursor.fetchone()
            if row is None:
                cursor.execute(
                    "INSERT INTO users (username, role, is_local_user) VALUES (%s, 'assistant', FALSE)",
                    ("RIKA Tutor",),
                )
                tutor_id = cursor.lastrowid
            else:
                tutor_id = row["id"]
            statement = "INSERT INTO messages (chat_id, sender_id, content) VALUES (%s, %s, %s)"
            cursor.execute(statement, (chat_id, owner_id, content))
            cursor.execute(statement, (chat_id, tutor_id, response))
        connection.commit()
        return tutor_id
    finally:
        # Closing rolls back incomplete work and releases the connection-level lock.
        connection.close()


def load_tutor_preference(chat_id: int, owner_id: int) -> dict | None:
    connection = create_connection()
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT p.mode, p.filename FROM tutor_preferences p "
                "JOIN chats c ON c.id = p.chat_id WHERE c.id = %s AND c.user_id = %s",
                (chat_id, owner_id),
            )
            return cursor.fetchone()
    finally:
        connection.close()


def save_tutor_preference(chat_id: int, owner_id: int, mode: str | None,
                          filename: str | None = None) -> None:
    connection = create_connection()
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT id FROM chats WHERE id = %s AND user_id = %s FOR UPDATE",
                           (chat_id, owner_id))
            if cursor.fetchone() is None:
                raise ValueError("Chat gehört nicht zum lokalen Profil.")
            cursor.execute("DELETE FROM tutor_preferences WHERE chat_id = %s", (chat_id,))
            if mode is not None:
                cursor.execute("INSERT INTO tutor_preferences (chat_id, mode, filename) "
                               "VALUES (%s, %s, %s)", (chat_id, mode, filename))
        connection.commit()
    finally:
        connection.close()


def load_recent_code_blocks(chat_id: int, owner_id: int, name: str | None = None) -> list[str]:
    """Only on a code-followup: read recent multiline input in this chat."""
    connection = create_connection()
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT m.content FROM messages m JOIN chats c ON c.id = m.chat_id "
                "WHERE c.id = %s AND c.user_id = %s AND m.sender_id = %s "
                "AND LOCATE(CHAR(10), m.content) > 0 AND CHAR_LENGTH(m.content) <= 12000 "
                "AND (%s IS NULL OR LOCATE(%s, LOWER(m.content)) > 0) "
                "ORDER BY m.id DESC LIMIT 12",
                (chat_id, owner_id, owner_id, name, name),
            )
            return [row["content"] for row in cursor.fetchall()]
    finally:
        connection.close()
