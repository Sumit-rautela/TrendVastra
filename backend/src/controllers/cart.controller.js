import { db } from "../db/connectToDB.js";

//Get Cart
export async function getCart(req, res) {
  try {
    const userId = req.user.id;

    const [cart] = await db.execute("SELECT id FROM cart WHERE user_id = ?", [
      userId,
    ]);

    if (cart.length === 0) {
      return res.status(200).json({
        success: true,
        items: [],
      });
    }

    const cartId = cart[0].id;

    const [items] = await db.execute(
      `SELECT 
        ci.id AS item_id,
        ci.product_id,
        ci.quantity,
        ci.size,
        p.name,
        p.price,
        p.stock_quantity,
        p.color,
        p.style,
        pi.image_url
      FROM cart_items ci
      JOIN products p ON ci.product_id = p.id
      LEFT JOIN product_images pi 
        ON p.id = pi.product_id AND pi.is_primary = 1
      WHERE ci.cart_id = ?`,
      [cartId]
    );

    return res.status(200).json({
      success: true,
      items,
    });
  } catch (error) {
    console.error("Get Cart Error:", error);
    return res.status(500).json({
      success: false,
      message: "Internal Server Error",
    });
  }
}

//Add To Cart
export async function addToCart(req, res) {
  try {
    const userId = req.user.id;
    const { product_id, quantity = 1, size } = req.body;

    if (!product_id || !size || !Number.isInteger(quantity) || quantity < 1) {
      return res.status(400).json({
        success: false,
        message: "Valid product, size and quantity are required",
      });
    }

    const [products] = await db.execute(
      "SELECT id, stock_quantity FROM products WHERE id = ?",
      [product_id]
    );

    if (products.length === 0) {
      return res.status(404).json({
        success: false,
        message: "Product not found",
      });
    }

    const stock = products[0].stock_quantity;

    const [cartResult] = await db.execute(
      `INSERT INTO cart (user_id)
       VALUES (?)
       ON DUPLICATE KEY UPDATE id = LAST_INSERT_ID(id)`,
      [userId]
    );

    const cartId = cartResult.insertId;

    const [existingItem] = await db.execute(
      `SELECT id, quantity FROM cart_items
       WHERE cart_id = ? AND product_id = ? AND size = ?`,
      [cartId, product_id, size]
    );

    const currentQuantity =
      existingItem.length > 0 ? existingItem[0].quantity : 0;

    if (currentQuantity + quantity > stock) {
      return res.status(400).json({
        success: false,
        message: "Requested quantity exceeds available stock",
      });
    }

    if (existingItem.length > 0) {
      await db.execute(
        "UPDATE cart_items SET quantity = quantity + ? WHERE id = ?",
        [quantity, existingItem[0].id]
      );
    } else {
      await db.execute(
        `INSERT INTO cart_items (cart_id, product_id, quantity, size)
         VALUES (?, ?, ?, ?)`,
        [cartId, product_id, quantity, size]
      );
    }

    return res.status(200).json({
      success: true,
      message: "Product added to cart successfully",
    });
  } catch (error) {
    console.error("Add To Cart Error:", error);
    return res.status(500).json({
      success: false,
      message: "Internal Server Error",
    });
  }
}

//Update Cart Item
export async function updateCartItem(req, res) {
  try {
    const userId = req.user.id;
    const { itemId } = req.params;
    const { quantity } = req.body;

    if (!Number.isInteger(quantity) || quantity < 1) {
      return res.status(400).json({
        success: false,
        message: "Quantity must be a positive integer",
      });
    }

    const [items] = await db.execute(
      `SELECT ci.id, p.stock_quantity
       FROM cart_items ci
       JOIN cart c ON ci.cart_id = c.id
       JOIN products p ON ci.product_id = p.id
       WHERE ci.id = ? AND c.user_id = ?`,
      [itemId, userId]
    );

    if (items.length === 0) {
      return res.status(404).json({
        success: false,
        message: "Cart item not found",
      });
    }

    if (quantity > items[0].stock_quantity) {
      return res.status(400).json({
        success: false,
        message: "Requested quantity exceeds available stock",
      });
    }

    await db.execute("UPDATE cart_items SET quantity = ? WHERE id = ?", [
      quantity,
      itemId,
    ]);

    return res.status(200).json({
      success: true,
      message: "Cart item updated successfully",
    });
  } catch (error) {
    console.error("Update Cart Error:", error);
    return res.status(500).json({
      success: false,
      message: "Internal Server Error",
    });
  }
}

//Delete Cart Item
export async function deleteCartItem(req, res) {
  try {
    const userId = req.user.id;
    const { itemId } = req.params;

    const [result] = await db.execute(
      `DELETE ci FROM cart_items ci
       JOIN cart c ON ci.cart_id = c.id
       WHERE ci.id = ? AND c.user_id = ?`,
      [itemId, userId]
    );

    if (result.affectedRows === 0) {
      return res.status(404).json({
        success: false,
        message: "Cart item not found",
      });
    }

    return res.status(200).json({
      success: true,
      message: "Cart item deleted successfully",
    });
  } catch (error) {
    console.error("Delete Cart Item Error:", error);
    return res.status(500).json({
      success: false,
      message: "Internal Server Error",
    });
  }
}

//Clear Cart
export async function clearCart(req, res) {
  try {
    const userId = req.user.id;

    await db.execute(
      `DELETE ci FROM cart_items ci
       JOIN cart c ON ci.cart_id = c.id
       WHERE c.user_id = ?`,
      [userId]
    );

    return res.status(200).json({
      success: true,
      message: "Cart cleared successfully",
    });
  } catch (error) {
    console.error("Clear Cart Error:", error);
    return res.status(500).json({
      success: false,
      message: "Internal Server Error",
    });
  }
}
