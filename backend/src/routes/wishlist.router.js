import { Router } from "express";
import { verifyToken } from "../middlewares/auth.middleware.js";
import {
  getWishlist,
  addToWishlist,
  removeFromWishlist,
} from "../controllers/wishlist.controller.js";
const wishlistRouter = Router();

wishlistRouter.get("/", verifyToken, getWishlist);

wishlistRouter.post("/", verifyToken, addToWishlist);

wishlistRouter.delete("/:id", verifyToken, removeFromWishlist);

export default wishlistRouter;
