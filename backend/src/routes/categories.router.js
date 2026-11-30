import { Router } from "express";
import { verifyToken, isAdmin } from "../middlewares/auth.middleware.js";
import {
  getCategories,
  createCategory,
  updateCategory,
  deleteCategory,
} from "../controllers/categories.controller.js";
const categoriesRouter = Router();

//getting all categories
categoriesRouter.get("/", getCategories);

//adding new category (admin)
categoriesRouter.post("/", verifyToken, isAdmin, createCategory);

//updating category (admin)
categoriesRouter.post("/:id", verifyToken, isAdmin, updateCategory);

//deleting category (admin)
categoriesRouter.delete("/:id", verifyToken, isAdmin, deleteCategory);

export default categoriesRouter;
