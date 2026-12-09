import "dotenv/config";
import { createReadStream } from "node:fs";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { dirname, relative, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";
import { db } from "../src/db/connectToDB.js";

const here = dirname(fileURLToPath(import.meta.url));
const projectRoot = resolve(here, "../..");
const manifestPath = resolve(projectRoot, "backend/catalogue/deepfashion-demo-manifest.json");
const trainingManifest = resolve(projectRoot, "ml/data/processed/deepfashion/train.json");
const datasetRoot = resolve(process.env.DEEPFASHION_DATASET_ROOT || `${projectRoot}/ml/data/raw/deepfashion`);

// DeepFashion has no footwear label. The mapping intentionally excludes it.
const mappings = new Map([
  ["T-shirts", { labels: [[17, "Tee"]] }],
  ["Shirts", { labels: [[4, "Button-Down"], [2, "Blouse"]] }],
  ["Tops", { labels: [[18, "Top"]] }],
  ["Dresses", { labels: [[40, "Dress"]] }],
  ["Jeans", { labels: [[25, "Jeans"]] }],
  ["Trousers", { labels: [[21, "Chinos"]] }],
  ["Jackets", { labels: [[10, "Jacket"]] }],
]);
const curatedImageOverrides = new Map([
  [1, { relativePath: "img/Colorblock-Striped_Muscle_Tee/img_00000002.jpg", deepFashionCategory: "Tee", selectionReason: "Visually reviewed training-split male-model Tee image for the Men edit; DeepFashion annotations do not include gender." }],
  [35, { relativePath: "img/Crisp_Woven_Suit_Jacket/img_00000002.jpg", deepFashionCategory: "Jacket", selectionReason: "Visually reviewed training-split male-model Jacket image for the Men showcase; DeepFashion annotations do not include gender." }],
]);

async function candidatesByCategory() {
  const candidates = new Map([...mappings.keys()].map((name) => [name, []]));
  const seenDirectories = new Map([...mappings.keys()].map((name) => [name, new Set()]));
  const byId = new Map([...mappings].flatMap(([name, value]) => value.labels.map(([id, label]) => [id, { name, label }])));
  let tail = "";
  for await (const chunk of createReadStream(trainingManifest, { encoding: "utf8" })) {
    const input = tail + chunk;
    const matcher = /"image_path":"([^"]+)","category":(\d+)/g;
    let match;
    while ((match = matcher.exec(input))) {
      const category = byId.get(Number(match[2]));
      if (!category) continue;
      const imagePath = match[1].replace(/\\\\/g, "/");
      const productDirectory = imagePath.slice(0, imagePath.lastIndexOf("/"));
      if (!seenDirectories.get(category.name).has(productDirectory)) {
        seenDirectories.get(category.name).add(productDirectory);
        candidates.get(category.name).push({ imagePath, deepFashionCategory: category.label });
      }
    }
    tail = input.slice(-200);
  }
  return candidates;
}

async function main() {
  const candidates = await candidatesByCategory();
  const [products] = await db.execute(`SELECT p.id, p.name, c.name AS category_name FROM products p JOIN categories c ON c.id = p.category_id ORDER BY p.id`);
  const selected = [];
  for (const [category, mapping] of mappings) {
    const categoryProducts = products.filter((product) => product.category_name === category);
    const picks = candidates.get(category).slice(0, categoryProducts.length);
    if (picks.length !== categoryProducts.length) throw new Error(`Not enough train candidates for ${category}`);
    categoryProducts.forEach((product, index) => {
      const pick = picks[index];
      const relativePath = relative(datasetRoot, pick.imagePath.replaceAll("/", sep)).replaceAll(sep, "/");
      selected.push({
        product_id: product.id,
        product_name: product.name,
        trendvastra_category: category,
        deepfashion_image_id: `train:${relativePath}`,
        deepfashion_relative_path: relativePath,
        deepfashion_category: pick.deepFashionCategory,
        source_split: "train",
        selection_reason: "Official training-split label matches the documented category mapping; unique garment directory selected.",
        image_url: `/catalogue/deepfashion/${product.id}`,
      });
    });
  }
  const unsupported = products.filter((product) => product.category_name === "Footwear").map((product) => ({ product_id: product.id, product_name: product.name, trendvastra_category: "Footwear", reason: "DeepFashion Category and Attribute Prediction Benchmark contains no footwear category; no unrelated image is assigned." }));
  for (const item of selected) {
    const override = curatedImageOverrides.get(item.product_id);
    if (!override) continue;
    item.deepfashion_relative_path = override.relativePath;
    item.deepfashion_image_id = `train:${override.relativePath}`;
    item.deepfashion_category = override.deepFashionCategory;
    item.selection_reason = override.selectionReason;
  }
  const manifest = { version: 1, dataset: "DeepFashion Category and Attribute Prediction Benchmark", licence_notice: "Internal, non-commercial research use only. Dataset images and derived catalogue mapping must not be redistributed.", category_mapping: Object.fromEntries([...mappings].map(([name, value]) => [name, value.labels.map(([, label]) => label)])), unsupported_categories: ["Footwear"], selections: selected, unsupported_products: unsupported };
  await mkdir(dirname(manifestPath), { recursive: true });
  await writeFile(manifestPath, `${JSON.stringify(manifest, null, 2)}\n`);
  const connection = await db.getConnection();
  try {
    await connection.beginTransaction();
    for (const item of selected) {
      await connection.execute("UPDATE product_images SET image_url = ?, public_id = NULL, is_primary = TRUE WHERE product_id = ?", [item.image_url, item.product_id]);
    }
    await connection.commit();
  } catch (error) { await connection.rollback(); throw error; }
  finally { connection.release(); await db.end(); }
  console.log(`Selected ${selected.length} unique training images. ${unsupported.length} Footwear products intentionally remain without DeepFashion images.`);
}
main().catch((error) => { console.error("DeepFashion catalogue selection failed:", error.message); process.exitCode = 1; });
