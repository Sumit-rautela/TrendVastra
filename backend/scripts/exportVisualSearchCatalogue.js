import "dotenv/config";
import { mkdir, writeFile } from "node:fs/promises";
import { resolve, dirname } from "node:path";
import { db } from "../src/db/connectToDB.js";

const output = resolve(process.cwd(), "../ml/artifacts/visual-search/catalogue.json");

try {
  const [rows] = await db.execute(`
    SELECT p.id AS product_id, pi.image_url
    FROM products p
    LEFT JOIN product_images pi ON pi.id = (
      SELECT i.id FROM product_images i WHERE i.product_id = p.id
      ORDER BY i.is_primary DESC, i.id ASC LIMIT 1
    )
    ORDER BY p.id
  `);
  await mkdir(dirname(output), { recursive: true });
  await writeFile(output, JSON.stringify({ products: rows }, null, 2), "utf8");
  console.log(`Exported ${rows.length} products to ${output}`);
} catch (error) {
  console.error("Could not export catalogue:", error.message);
  process.exitCode = 1;
} finally {
  await db.end();
}
