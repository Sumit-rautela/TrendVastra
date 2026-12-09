import "dotenv/config";
import { readFile } from "node:fs/promises";
import { db } from "../src/db/connectToDB.js";

const migration = new URL("../src/db/migrations/20261209_catalogue_categories.sql", import.meta.url);
try {
  const sql = await readFile(migration, "utf8");
  const connection = await db.getConnection();
  try { await connection.query(sql); console.log("Catalogue migration applied."); }
  finally { connection.release(); await db.end(); }
} catch (error) {
  // MySQL reports duplicate index/name if it has already been applied.
  if (error.code === "ER_DUP_KEYNAME") console.log("Catalogue migration already applied.");
  else { console.error("Catalogue migration failed:", error.code || error.name, error.message || "(no driver message)"); process.exitCode = 1; }
}
