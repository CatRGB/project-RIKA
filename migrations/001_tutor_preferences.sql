CREATE TABLE IF NOT EXISTS tutor_preferences (
    chat_id BIGINT UNSIGNED NOT NULL PRIMARY KEY,
    mode VARCHAR(16) NOT NULL,
    filename VARCHAR(96) NULL,
    CONSTRAINT fk_tutor_preferences_chat FOREIGN KEY (chat_id)
        REFERENCES chats(id) ON DELETE CASCADE
) ENGINE=InnoDB;
