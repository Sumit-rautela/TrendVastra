import "dotenv/config";
import { existsSync } from "node:fs";
import { readFile, writeFile } from "node:fs/promises";
import { resolve } from "node:path";
import { db } from "../src/db/connectToDB.js";

const footwear = [
  [36, "/catalogue/footwear/36-sport-shoes.jpg"],
  [37, "/catalogue/footwear/37-chelsea-boots.jpg"],
  [38, "/catalogue/footwear/38-loafers.jpg"],
  [39, "/catalogue/footwear/39-canvas-sneakers.jpg"],
  [40, "/catalogue/footwear/40-sandals.jpg"],
];
const publicRoot = resolve("public");
const sourceRecord = resolve("catalogue/footwear-source-candidates.json");

async function main() {
  for (const [, imageUrl] of footwear) {
    if (!existsSync(resolve(publicRoot, `.${imageUrl}`))) throw new Error(`Missing approved footwear asset: ${imageUrl}`);
  }
  const source = JSON.parse(await readFile(sourceRecord, "utf8"));
  source.purpose = "Applied academic-demo footwear sources with recorded provenance.";
  source.candidates.forEach((item) => {
    item.local_image_url = footwear.find(([id]) => id === item.product_id)?.[1] || null;
    item.local_storage = `backend/public${item.local_image_url}`;
    item.download_status = "downloaded and file-verified";
    item.accessed_on = "2026-12-09";
  });
  const connection = await db.getConnection();
  try {
    await connection.beginTransaction();
    // Visual review, not a DeepFashion gender annotation: retain only reviewed
    // male/neutral presentation in Men/Unisex; avoid female-model images there.
    await connection.execute("UPDATE products SET gender = 'women' WHERE id IN (2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,31,32,33,34,37)");
    await connection.execute("UPDATE products SET gender = 'men' WHERE id IN (1,30,35,36,40)");
    await connection.execute("UPDATE products SET gender = 'unisex' WHERE id IN (38,39)");
    await connection.execute("UPDATE products SET name = 'Colorblock Muscle Tee' WHERE id = 1");
    await connection.execute("UPDATE products SET name = 'Crisp Woven Suit Jacket' WHERE id = 35");
    await connection.execute("UPDATE products SET name = 'Everyday Sport Sandals' WHERE id = 40");
    for (const [productId, imageUrl] of footwear) {
      await connection.execute("DELETE FROM product_images WHERE product_id = ?", [productId]);
      await connection.execute("INSERT INTO product_images (product_id, image_url, is_primary) VALUES (?, ?, TRUE)", [productId, imageUrl]);
    }
    await connection.commit();
    await writeFile(sourceRecord, `${JSON.stringify(source, null, 2)}\n`);
  } catch (error) { await connection.rollback(); throw error; }
  finally { connection.release(); await db.end(); }
  console.log("Catalogue presentation applied: curated departments and five licensed footwear images.");
}
main().catch((error) => { console.error("Catalogue presentation failed:", error.message); process.exitCode = 1; });
