import { db } from "../db/connectToDB.js";

//Add Address
export async function addAddress(req, res) {
  try {
    const userId = req.user.id;
    const { full_name, phone, street, city, state, pincode } = req.body;

    if (!full_name || !phone || !street || !city || !state || !pincode) {
      return res.status(400).json({
        success: false,
        message: "All address fields are required",
      });
    }

    const [existingAddress] = await db.execute(
      "SELECT id FROM addresses WHERE user_id = ?",
      [userId]
    );

    const isDefault = existingAddress.length === 0 ? 1 : 0;

    const [result] = await db.execute(
      `INSERT INTO addresses
      (user_id, full_name, phone, street, city, state, pincode, is_default)
      VALUES (?, ?, ?, ?, ?, ?, ?, ?)`,
      [userId, full_name, phone, street, city, state, pincode, isDefault]
    );

    return res.status(201).json({
      success: true,
      message: "Address added successfully",
      addressId: result.insertId,
    });
  } catch (error) {
    console.error("Add Address Error:", error);
    return res.status(500).json({
      success: false,
      message: "Internal Server Error",
    });
  }
}

//Get My Addresses
export async function getMyAddress(req, res) {
  try {
    const userId = req.user.id;

    const [addresses] = await db.execute(
      "SELECT * FROM addresses WHERE user_id = ? ORDER BY is_default DESC",
      [userId]
    );

    return res.status(200).json({
      success: true,
      addresses,
    });
  } catch (error) {
    console.error("Get Address Error:", error);
    return res.status(500).json({
      success: false,
      message: "Internal Server Error",
    });
  }
}

//Update Address
export async function updateAddress(req, res) {
  try {
    const userId = req.user.id;
    const { id } = req.params;
    const { full_name, phone, street, city, state, pincode } = req.body;

    const [existingAddress] = await db.execute(
      "SELECT id FROM addresses WHERE id = ? AND user_id = ?",
      [id, userId]
    );

    if (existingAddress.length === 0) {
      return res.status(404).json({
        success: false,
        message: "Address not found",
      });
    }

    const [result] = await db.execute(
      `UPDATE addresses
       SET full_name = ?, phone = ?, street = ?, city = ?, state = ?, pincode = ?
       WHERE id = ? AND user_id = ?`,
      [full_name, phone, street, city, state, pincode, id, userId]
    );

    return res.status(200).json({
      success: true,
      message: "Address updated successfully",
    });
  } catch (error) {
    console.error("Update Address Error:", error);
    return res.status(500).json({
      success: false,
      message: "Internal Server Error",
    });
  }
}

//Delete Address
export async function deleteAddress(req, res) {
  try {
    const userId = req.user.id;
    const { id } = req.params;

    const [existingAddress] = await db.execute(
      "SELECT id FROM addresses WHERE id = ? AND user_id = ?",
      [id, userId]
    );

    if (existingAddress.length === 0) {
      return res.status(404).json({
        success: false,
        message: "Address not found",
      });
    }

    await db.execute("DELETE FROM addresses WHERE id = ? AND user_id = ?", [
      id,
      userId,
    ]);

    return res.status(200).json({
      success: true,
      message: "Address deleted successfully",
    });
  } catch (error) {
    console.error("Delete Address Error:", error);
    return res.status(500).json({
      success: false,
      message: "Internal Server Error",
    });
  }
}

//Set Default Address
export async function setDefaultAddress(req, res) {
  try {
    const userId = req.user.id;
    const { id } = req.params;

    const [existingAddress] = await db.execute(
      "SELECT id FROM addresses WHERE id = ? AND user_id = ?",
      [id, userId]
    );

    if (existingAddress.length === 0) {
      return res.status(404).json({
        success: false,
        message: "Address not found",
      });
    }

    await db.execute("UPDATE addresses SET is_default = 0 WHERE user_id = ?", [
      userId,
    ]);

    await db.execute(
      "UPDATE addresses SET is_default = 1 WHERE id = ? AND user_id = ?",
      [id, userId]
    );

    return res.status(200).json({
      success: true,
      message: "Default address updated successfully",
    });
  } catch (error) {
    console.error("Set Default Address Error:", error);
    return res.status(500).json({
      success: false,
      message: "Internal Server Error",
    });
  }
}
