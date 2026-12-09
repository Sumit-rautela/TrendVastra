ALTER TABLE chat_history
  ADD COLUMN conversation_id CHAR(36) NULL,
  ADD COLUMN product_ids JSON NULL,
  ADD INDEX idx_chat_user_conversation (user_id, conversation_id, id);
