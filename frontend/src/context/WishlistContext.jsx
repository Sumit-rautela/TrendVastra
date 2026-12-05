import { createContext, useContext, useEffect, useState } from "react";

const WishlistContext = createContext(null);
export const useWishlist = () => useContext(WishlistContext);

export function WishlistProvider({ children }) {
  const [items, setItems] = useState(() => {
    try {
      const stored = JSON.parse(localStorage.getItem("tv-wishlist") || "[]");
      return Array.isArray(stored) ? stored.filter((item) => item && typeof item.id === "string" && typeof item.name === "string") : [];
    }
    catch { return []; }
  });
  useEffect(() => localStorage.setItem("tv-wishlist", JSON.stringify(items)), [items]);
  const addToWishlist = (product) => setItems((current) =>
    current.some((item) => item.id === product.id) ? current : [...current, product]);
  const removeFromWishlist = (id) => setItems((current) => current.filter((item) => item.id !== id));
  const isWishlisted = (id) => items.some((item) => item.id === id);
  const toggleWishlist = (product) => isWishlisted(product.id)
    ? removeFromWishlist(product.id) : addToWishlist(product);
  return <WishlistContext.Provider value={{ items, addToWishlist, removeFromWishlist, toggleWishlist, isWishlisted }}>{children}</WishlistContext.Provider>;
}
