import { Router } from "express";
import { verifyToken } from "../middlewares/auth.middleware.js";
import {
  addAddress,
  getMyAddress,
  updateAddress,
  deleteAddress,
  setDefaultAddress,
} from "../controllers/address.controller.js";
const addressRouter = Router();

//add address route
addressRouter.post("/", verifyToken, addAddress);

//get my address route
addressRouter.get("/", verifyToken, getMyAddress);

//update address route
addressRouter.put("/:id", verifyToken, updateAddress);

//delete address route
addressRouter.delete("/:id", verifyToken, deleteAddress);

//set default address route
addressRouter.put("/:id/default", verifyToken, setDefaultAddress);

export default addressRouter;
