import { db } from "../db/connectToDB.js";

//Get All Categories
export async function getCategories(req, res) {
  try {
    const [categories] = await db.execute(
      `SELECT 
        c.id,
        c.name,
        c.parent_id,
        p.name AS parent_name
       FROM categories c
       LEFT JOIN categories p ON c.parent_id = p.id
       ORDER BY c.parent_id ASC, c.name ASC`
    );

    return res.status(200).json({
      success: true,
      categories,
    });
  } catch (error) {
    console.error("Get Categories Error:", error);
    return res.status(500).json({
      success: false,
      message: "Internal Server Error",
    });
  }
}

//Create Category
export async function createCategory(req, res) {
  try {
    const { name, parent_id = null } = req.body;

    if (!name || !name.trim()) {
      return res.status(400).json({
        success: false,
        message: "Category name is required",
      });
    }

    if (parent_id !== null) {
      const [parentCategory] = await db.execute(
        "SELECT id FROM categories WHERE id = ?",
        [parent_id]
      );

      if (parentCategory.length === 0) {
        return res.status(404).json({
          success: false,
          message: "Parent category not found",
        });
      }
    }

    const [result] = await db.execute(
      "INSERT INTO categories (name, parent_id) VALUES (?, ?)",
      [name.trim(), parent_id]
    );

    return res.status(201).json({
      success: true,
      message: "Category created successfully",
      categoryId: result.insertId,
    });
  } catch (error) {
    console.error("Create Category Error:", error);
    return res.status(500).json({
      success: false,
      message: "Internal Server Error",
    });
  }
}

//Update Category
export async function updateCategory(req, res) {
  try {
    const { id } = req.params;
    const { name, parent_id = null } = req.body;

    if (!name || !name.trim()) {
      return res.status(400).json({
        success: false,
        message: "Category name is required",
      });
    }

    const [existingCategory] = await db.execute(
      "SELECT id FROM categories WHERE id = ?",
      [id]
    );

    if (existingCategory.length === 0) {
      return res.status(404).json({
        success: false,
        message: "Category not found",
      });
    }

    if (parent_id !== null) {
      if (Number(parent_id) === Number(id)) {
        return res.status(400).json({
          success: false,
          message: "Category cannot be its own parent",
        });
      }

      const [parentCategory] = await db.execute(
        "SELECT id FROM categories WHERE id = ?",
        [parent_id]
      );

      if (parentCategory.length === 0) {
        return res.status(404).json({
          success: false,
          message: "Parent category not found",
        });
      }
    }

    await db.execute(
      "UPDATE categories SET name = ?, parent_id = ? WHERE id = ?",
      [name.trim(), parent_id, id]
    );

    return res.status(200).json({
      success: true,
      message: "Category updated successfully",
    });
  } catch (error) {
    console.error("Update Category Error:", error);
    return res.status(500).json({
      success: false,
      message: "Internal Server Error",
    });
  }
}

//Delete Category
export async function deleteCategory(req, res) {
  try {
    const { id } = req.params;

    const [existingCategory] = await db.execute(
      "SELECT id FROM categories WHERE id = ?",
      [id]
    );

    if (existingCategory.length === 0) {
      return res.status(404).json({
        success: false,
        message: "Category not found",
      });
    }

    const [products] = await db.execute(
      "SELECT id FROM products WHERE category_id = ? LIMIT 1",
      [id]
    );

    if (products.length > 0) {
      return res.status(400).json({
        success: false,
        message: "Cannot delete category because products are assigned to it",
      });
    }

    await db.execute("DELETE FROM categories WHERE id = ?", [id]);

    return res.status(200).json({
      success: true,
      message: "Category deleted successfully",
    });
  } catch (error) {
    console.error("Delete Category Error:", error);
    return res.status(500).json({
      success: false,
      message: "Internal Server Error",
    });
  }
}
