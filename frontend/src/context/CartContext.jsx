import { createContext, useContext, useEffect, useState } from "react";
const CartContext = createContext();
export const useCart = () => useContext(CartContext);
export const cartItemKey = (item) => `${item.id}::${item.size || ""}::${item.color || ""}`;
export function CartProvider({ children }) {
    const [items, setItems] = useState(() => {
        try {
            const stored = JSON.parse(localStorage.getItem("tv-cart") || "[]");
            return Array.isArray(stored) ? stored.filter((item) => item && typeof item.id === "string" && Number.isFinite(Number(item.price)) && Number(item.price) >= 0).map((item) => ({ ...item, price: Number(item.price), qty: Math.max(1, Math.floor(Number(item.qty) || 1)) })) : [];
        }
        catch { return []; }
    });
    useEffect(() => localStorage.setItem("tv-cart", JSON.stringify(items)), [items]);
    const add = (p) => setItems((current) => {
        const key = cartItemKey(p);
        return current.some((item) => cartItemKey(item) === key)
            ? current.map((item) => cartItemKey(item) === key ? { ...item, qty: item.qty + 1 } : item)
            : [...current, { ...p, qty: 1 }];
    });
    const remove = (key) => setItems((current) => current.filter((item) => cartItemKey(item) !== key));
    const clear = () => setItems([]);
    const change = (key, qty) => setItems((current) => qty < 1
        ? current.filter((item) => cartItemKey(item) !== key)
        : current.map((item) => cartItemKey(item) === key ? { ...item, qty: Math.floor(qty) } : item));
    return (
    <CartContext.Provider
        value={{
        items,
        add,
        remove,
        clear,
        change,
        count: items.reduce((n, i) => n + i.qty, 0),
        total: items.reduce((n, i) => n + i.price * i.qty, 0),
    }}
    >
    {children}
    </CartContext.Provider>
    );
}
