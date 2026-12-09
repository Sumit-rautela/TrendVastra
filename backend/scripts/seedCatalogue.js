import "dotenv/config";
import { db } from "../src/db/connectToDB.js";

const categories = ["T-shirts", "Shirts", "Tops", "Dresses", "Jeans", "Trousers", "Jackets", "Footwear"];
const names = {
  "T-shirts": ["Everyday Crew Tee", "Soft Rib T-Shirt", "Boxy Cotton Tee", "Essential Pocket Tee", "Relaxed Graphic Tee"],
  Shirts: ["Oxford Day Shirt", "Linen Camp Shirt", "Tailored Poplin Shirt", "Brushed Twill Overshirt", "Easy Stripe Shirt"],
  Tops: ["Contour Rib Top", "Draped Jersey Top", "Square-Neck Knit Top", "Studio Halter Top", "Soft Layering Top"],
  Dresses: ["Bias Midi Dress", "Cotton Shirt Dress", "Evening Column Dress", "Linen Wrap Dress", "Ribbed Day Dress"],
  Jeans: ["Classic Straight Jeans", "Relaxed Wide Jeans", "High-Rise Mom Jeans", "Tapered Selvedge Jeans", "Washed Barrel Jeans"],
  Trousers: ["Pleated Wide Trousers", "Everyday Chino Trousers", "Tailored Wool Trousers", "Utility Cargo Trousers", "Fluid Drawstring Trousers"],
  Jackets: ["Cropped Utility Jacket", "Lightweight Bomber Jacket", "Textured Blazer", "Quilted Liner Jacket", "Canvas Work Jacket"],
  Footwear: ["Minimal Court Sneakers", "Leather Chelsea Boots", "Suede Loafers", "Canvas Low Sneakers", "Everyday Slide Sandals"],
};
const genders = ["men", "women", "unisex", "women", "men"];
const colors = ["Charcoal", "Cream", "Indigo", "Olive", "Stone"];
const styles = ["Casual", "Formal", "Street", "Evening", "Casual"];

async function seed() {
  const connection = await db.getConnection();
  try {
    await connection.beginTransaction();
    const categoryIds = new Map();
    for (const name of categories) {
      await connection.execute("INSERT INTO categories (name, parent_id) VALUES (?, NULL) ON DUPLICATE KEY UPDATE id = LAST_INSERT_ID(id)", [name]);
      const [rows] = await connection.execute("SELECT id FROM categories WHERE name = ?", [name]);
      categoryIds.set(name, rows[0].id);
    }
    let seeded = 0;
    for (const category of categories) {
      for (let index = 0; index < names[category].length; index += 1) {
        const name = names[category][index];
        const [existing] = await connection.execute("SELECT id FROM products WHERE name = ?", [name]);
        let productId = existing[0]?.id;
        if (!productId) {
          const [result] = await connection.execute(
            "INSERT INTO products (category_id, name, description, price, stock_quantity, gender, color, style) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [categoryIds.get(category), name, `${name} is a considered wardrobe essential designed for comfortable everyday wear.`, 1299 + (seeded * 175), 12 + index * 4, genders[index], colors[index], styles[index]],
          );
          productId = result.insertId;
          seeded += 1;
        }
      }
    }
    await connection.commit();
    console.log(`Catalogue seed complete. Inserted ${seeded} new products; ${categories.length} categories ensured.`);
  } catch (error) {
    await connection.rollback();
    throw error;
  } finally { connection.release(); await db.end(); }
}
seed().catch((error) => { console.error("Catalogue seed failed:", error.code || error.name, error.message || "(no driver message)"); process.exitCode = 1; });
