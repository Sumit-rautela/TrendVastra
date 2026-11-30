import { Router } from "express";
import { verifyToken } from "../middlewares/auth.middleware.js";
import {
  getCart,
  addToCart,
  updateCartItem,
  deleteCartItem,
  clearCart,
} from "../controllers/cart.controller.js";
const cartRouter = Router();

//get cart items
cartRouter.get("/", verifyToken, getCart);

//add cart items
cartRouter.post("/", verifyToken, addToCart);

//update cart items
cartRouter.put("/:itemId", verifyToken, updateCartItem);

//delete cart items
cartRouter.delete("/:itemId", verifyToken, deleteCartItem);

//clear cart items
cartRouter.delete("/", verifyToken, clearCart);

export default cartRouter;
