import "dotenv/config";
import { readFile } from "node:fs/promises";
import { db } from "../src/db/connectToDB.js";

try {
  const [columns] = await db.execute(
    "SELECT COLUMN_NAME FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'chat_history'"
  );
  const names = new Set(columns.map((column) => column.COLUMN_NAME));
  if (!names.size) throw new Error("chat_history table does not exist");
  if (names.has("conversation_id") && names.has("product_ids")) {
    const [indexes] = await db.execute(
      "SELECT INDEX_NAME FROM information_schema.STATISTICS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'chat_history' AND INDEX_NAME = 'idx_chat_user_conversation'"
    );
    if (!indexes.length) throw new Error("Stylist columns exist without the required index; inspect the schema");
    console.log("Stylist migration already applied.");
  } else {
    if (names.has("conversation_id") || names.has("product_ids")) throw new Error("Stylist schema is partially migrated; inspect the schema");
    const sql = await readFile(new URL("../src/db/migrations/20261209_stylist_conversations.sql", import.meta.url), "utf8");
    await db.query(sql);
    console.log("Stylist migration applied; existing rows preserved.");
  }
} catch (error) {
  console.error("Stylist migration failed:", error.code || error.message);
  process.exitCode = 1;
} finally {
  await db.end();
}
