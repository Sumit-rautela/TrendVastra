import { db } from "../db/connectToDB.js";

//Get Wishlist
export async function getWishlist(req, res) {
  try {
    const userId = req.user.id;

    const [wishlist] = await db.execute(
      `SELECT
        w.id AS wishlist_id,
        w.product_id,
        w.added_at,
        p.name,
        p.description,
        p.price,
        p.stock_quantity,
        p.gender,
        p.color,
        p.style,
        pi.image_url
      FROM wishlist w
      JOIN products p ON w.product_id = p.id
      LEFT JOIN product_images pi
        ON p.id = pi.product_id AND pi.is_primary = 1
      WHERE w.user_id = ?
      ORDER BY w.added_at DESC`,
      [userId]
    );

    return res.status(200).json({
      success: true,
      wishlist,
    });
  } catch (error) {
    console.error("Get Wishlist Error:", error);
    return res.status(500).json({
      success: false,
      message: "Internal Server Error",
    });
  }
}

//Add To Wishlist
export async function addToWishlist(req, res) {
  try {
    const userId = req.user.id;
    const { product_id } = req.body;

    if (!product_id) {
      return res.status(400).json({
        success: false,
        message: "Product ID is required",
      });
    }

    const [products] = await db.execute(
      "SELECT id FROM products WHERE id = ?",
      [product_id]
    );

    if (products.length === 0) {
      return res.status(404).json({
        success: false,
        message: "Product not found",
      });
    }

    const [existingItem] = await db.execute(
      "SELECT id FROM wishlist WHERE user_id = ? AND product_id = ?",
      [userId, product_id]
    );

    if (existingItem.length > 0) {
      return res.status(409).json({
        success: false,
        message: "Product already exists in wishlist",
      });
    }

    const [result] = await db.execute(
      "INSERT INTO wishlist (user_id, product_id) VALUES (?, ?)",
      [userId, product_id]
    );

    return res.status(201).json({
      success: true,
      message: "Product added to wishlist successfully",
      wishlistId: result.insertId,
    });
  } catch (error) {
    console.error("Add To Wishlist Error:", error);
    return res.status(500).json({
      success: false,
      message: "Internal Server Error",
    });
  }
}

//Remove From Wishlist
export async function removeFromWishlist(req, res) {
  try {
    const userId = req.user.id;
    const { id } = req.params;

    const [result] = await db.execute(
      "DELETE FROM wishlist WHERE id = ? AND user_id = ?",
      [id, userId]
    );

    if (result.affectedRows === 0) {
      return res.status(404).json({
        success: false,
        message: "Wishlist item not found",
      });
    }

    return res.status(200).json({
      success: true,
      message: "Product removed from wishlist successfully",
    });
  } catch (error) {
    console.error("Remove From Wishlist Error:", error);
    return res.status(500).json({
      success: false,
      message: "Internal Server Error",
    });
  }
}
