import { db } from "../db/connectToDB.js";

// Get Reviews Of A Product
export async function getProductReview(req, res) {
  try {
    const { productId } = req.params;

    const [rows] = await db.execute(
      `SELECT 
        reviews.id,
        reviews.user_id,
        users.name,
        reviews.product_id,
        reviews.rating,
        reviews.comment,
        reviews.created_at
      FROM reviews
      JOIN users ON reviews.user_id = users.id
      WHERE reviews.product_id = ?
      ORDER BY reviews.created_at DESC`,
      [productId]
    );

    return res.status(200).json({
      success: true,
      reviews: rows,
    });
  } catch (error) {
    console.error("Get Product Reviews Error:", error);
    return res.status(500).json({
      success: false,
      message: "Failed to fetch reviews",
    });
  }
}

// Add Review
export async function addReview(req, res) {
  try {
    const userId = req.user.id;
    const { product_id, rating, comment } = req.body;

    if (!product_id || rating === undefined) {
      return res.status(400).json({
        success: false,
        message: "Product ID and rating are required",
      });
    }

    if (
      !Number.isInteger(Number(rating)) ||
      Number(rating) < 1 ||
      Number(rating) > 5
    ) {
      return res.status(400).json({
        success: false,
        message: "Rating must be between 1 and 5",
      });
    }

    // Check Product Exists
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

    const [result] = await db.execute(
      `INSERT INTO reviews (product_id, user_id, rating, comment)
       VALUES (?, ?, ?, ?)`,
      [product_id, userId, rating, comment || null]
    );

    return res.status(201).json({
      success: true,
      message: "Review added successfully",
      reviewId: result.insertId,
    });
  } catch (error) {
    if (error.code === "ER_DUP_ENTRY") {
      return res.status(409).json({
        success: false,
        message: "You have already reviewed this product",
      });
    }

    console.error("Add Review Error:", error);
    return res.status(500).json({
      success: false,
      message: "Failed to add review",
    });
  }
}

// Delete Review
export async function deleteReview(req, res) {
  try {
    const userId = req.user.id;
    const { id } = req.params;

    const [result] = await db.execute(
      "DELETE FROM reviews WHERE id = ? AND user_id = ?",
      [id, userId]
    );

    if (result.affectedRows === 0) {
      return res.status(404).json({
        success: false,
        message: "Review not found or you are not authorized to delete it",
      });
    }

    return res.status(200).json({
      success: true,
      message: "Review deleted successfully",
    });
  } catch (error) {
    console.error("Delete Review Error:", error);
    return res.status(500).json({
      success: false,
      message: "Failed to delete review",
    });
  }
}
