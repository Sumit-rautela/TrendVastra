import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useCart } from "../../context/CartContext";
import { useWishlist } from "../../context/WishlistContext";
import { useCompare } from "../../context/CompareContext";

const imageFallback = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='600' height='800'%3E%3Crect width='100%25' height='100%25' fill='%23eee8df'/%3E%3Ctext x='50%25' y='48%25' text-anchor='middle' fill='%2372675c' font-family='sans-serif' font-size='23'%3EImage pending%3C/text%3E%3Ctext x='50%25' y='53%25' text-anchor='middle' fill='%2372675c' font-family='sans-serif' font-size='14'%3ESource review in progress%3C/text%3E%3C/svg%3E";

export default function ProductCard({ product }) {
  const { add } = useCart();
  const { toggleWishlist, isWishlisted } = useWishlist();
  const { add: addToCompare, remove: removeFromCompare, isCompared } = useCompare();
  const [quickAdd, setQuickAdd] = useState(false);
  const [size, setSize] = useState("");
  const openButtonRef = useRef(null);
  const dialogRef = useRef(null);
  const availableSizes = Array.isArray(product.sizes)
    ? product.sizes.filter((option) => typeof option === "string" && option.trim())
    : [];
  const saved = isWishlisted(product.id);
  const compared = isCompared(product.id);

  useEffect(() => {
    setSize("");
    setQuickAdd(false);
  }, [product.id]);

  useEffect(() => {
    if (!quickAdd) return undefined;
    const dialog = dialogRef.current;
    const focusable = () => [...(dialog?.querySelectorAll("button:not(:disabled), a[href]") || [])];
    const initialFocus = dialog?.querySelector("[data-quick-size]") || focusable()[0];
    initialFocus?.focus();

    const handleKeyDown = (event) => {
      if (event.key === "Escape") {
        event.preventDefault();
        setQuickAdd(false);
        return;
      }
      if (event.key !== "Tab") return;
      const elements = focusable();
      if (!elements.length) return;
      const first = elements[0];
      const last = elements[elements.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("keydown", handleKeyDown);
      openButtonRef.current?.focus();
    };
  }, [quickAdd]);

  const openQuickAdd = (event) => {
    openButtonRef.current = event.currentTarget;
    setSize("");
    setQuickAdd(true);
  };

  return (
    <article className="product-card">
      <div className="product-image">
        <Link to={`/products/${product.id}`}>
          <img src={product.image || imageFallback} onError={(event) => { event.currentTarget.src = imageFallback; }} alt={product.name || "Product"} />
        </Link>
        {product.style && <span className="product-style-badge">{product.style}</span>}
        <button
          className="heart"
          onClick={() => toggleWishlist(product)}
          aria-label={saved ? `Remove ${product.name} from wishlist` : `Add ${product.name} to wishlist`}
          aria-pressed={saved}
          type="button"
        >{saved ? "♥" : "♡"}</button>
      </div>
      <div className="product-copy">
        <div className="product-meta">
          <span>{product.category}</span>
          {Number.isFinite(Number(product.rating)) && <span>★ {product.rating}</span>}
        </div>
        <Link to={`/products/${product.id}`}><h3>{product.name}</h3></Link>
        <div className="product-bottom">
          <strong>₹{Number(product.price || 0).toLocaleString("en-IN")}</strong>
          <button ref={openButtonRef} className="add-link" type="button" onClick={openQuickAdd}>Quick add</button>
        </div>
        <button className={`compare-product-button${compared ? " is-selected" : ""}`} type="button" aria-pressed={compared} aria-label={compared ? `Remove ${product.name} from comparison` : `Add ${product.name} to comparison`} title={compared ? "Remove from comparison" : "Add to comparison"} onClick={() => compared ? removeFromCompare(product.id) : addToCompare(product)}>
          <span aria-hidden="true">⇄</span> {compared ? "Added to compare" : "Compare"}
        </button>
      </div>
      {quickAdd && (
        <div className="quick-add-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setQuickAdd(false); }}>
          <section ref={dialogRef} className="quick-add-panel" role="dialog" aria-modal="true" aria-labelledby={`quick-add-${product.id}`} aria-describedby={`quick-add-description-${product.id}`}>
            <button className="quick-add-close" type="button" aria-label="Close quick add" onClick={() => setQuickAdd(false)}>×</button>
            <p className="eyebrow">QUICK ADD</p>
            <h2 id={`quick-add-${product.id}`}>{product.name}</h2>
            <p id={`quick-add-description-${product.id}`} className="quick-add-color">Color · {product.color || "Not specified"}</p>
            {availableSizes.length ? <>
              <p className="quick-add-label">Select a size</p>
              <div className="sizes" role="group" aria-label="Select size">
                {availableSizes.map((option, index) => <button data-quick-size={index === 0 ? "" : undefined} type="button" key={option} className={size === option ? "selected" : ""} aria-pressed={size === option} onClick={() => setSize(option)}>{option}</button>)}
              </div>
              <button type="button" className="primary full" disabled={!size} onClick={() => { add({ ...product, size, color: product.color }); setQuickAdd(false); }}>{size ? `Add to bag · ₹${Number(product.price || 0).toLocaleString("en-IN")}` : "Choose a size to continue"}</button>
            </> : <p className="muted">Size options have not been supplied for this product.</p>}
            <Link className="quick-add-details" to={`/products/${product.id}`} onClick={() => setQuickAdd(false)}>View full details</Link>
          </section>
        </div>
      )}
    </article>
  );
}
