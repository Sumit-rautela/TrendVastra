import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { products } from "../data/products";
import { addCompareId, clearCompareIds, COMPARE_LIMIT, removeCompareId, sanitizeCompareIds } from "./compareState";

const CompareContext = createContext(null);
const STORAGE_KEY = "tv-compare";
const productIds = new Set(products.map((product) => product.id));

function readIds() {
  try {
    const stored = JSON.parse(localStorage.getItem(STORAGE_KEY) || "[]");
    return sanitizeCompareIds(stored, productIds);
  } catch {
    return [];
  }
}

export const useCompare = () => useContext(CompareContext);

export function CompareProvider({ children }) {
  const [ids, setIds] = useState(readIds);
  const [notice, setNotice] = useState("");
  const selectedProducts = useMemo(() => ids.map((id) => products.find((product) => product.id === id)).filter(Boolean), [ids]);

  useEffect(() => {
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(ids)); } catch { /* Keep the comparison usable for this visit. */ }
  }, [ids]);

  useEffect(() => {
    if (!notice) return undefined;
    const timer = window.setTimeout(() => setNotice(""), 3800);
    return () => window.clearTimeout(timer);
  }, [notice]);

  useEffect(() => {
    const syncFromAnotherTab = (event) => {
      if (event.key === STORAGE_KEY) setIds(readIds());
    };
    window.addEventListener("storage", syncFromAnotherTab);
    return () => window.removeEventListener("storage", syncFromAnotherTab);
  }, []);

  const add = useCallback((product) => {
    const update = addCompareId(ids, product?.id, productIds);
    if (update.result === "invalid") return false;
    if (update.result === "duplicate") {
      setNotice(`${product.name} is already in your comparison.`);
      return false;
    }
    if (update.result === "limit") {
      setNotice("You can compare up to 3 pieces. Remove one to add another.");
      return false;
    }
    setIds(update.ids);
    setNotice(`${product.name} added to comparison.`);
    return true;
  }, [ids]);

  const remove = useCallback((id) => {
    setIds((current) => removeCompareId(current, id));
    setNotice("Piece removed from comparison.");
  }, []);

  const clear = useCallback(() => {
    setIds(clearCompareIds());
    setNotice("Comparison cleared.");
  }, []);

  const isCompared = useCallback((id) => ids.includes(id), [ids]);
  const value = useMemo(() => ({ ids, selectedProducts, notice, add, remove, clear, isCompared, maxCompare: COMPARE_LIMIT }), [ids, selectedProducts, notice, add, remove, clear, isCompared]);
  return <CompareContext.Provider value={value}>{children}</CompareContext.Provider>;
}
