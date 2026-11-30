import { Router } from "express";
import { verifyToken } from "../middlewares/auth.middleware.js";
import {
  getProductReview,
  addReview,
  deleteReview,
} from "../controllers/reviews.controller.js";

const reviewsRouter = Router();

//get all reviews of product
reviewsRouter.get("/product/:productId", getProductReview);

//add review by logged in user
reviewsRouter.post("/", verifyToken, addReview);

//delete users own review
reviewsRouter.delete("/:id", verifyToken, deleteReview);

export default reviewsRouter;
