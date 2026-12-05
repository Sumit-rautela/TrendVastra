import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { catalogueProductSource, products } from "../data/products";
import { useCart } from "../context/CartContext";
import { useCompare } from "../context/CompareContext";

const unavailable = "Not specified";

function productValue(product, keys, format = (value) => String(value)) {
  const value = keys.map((key) => product?.[key]).find((item) => item !== undefined && item !== null && item !== "");
  return value === undefined ? unavailable : format(value);
}

function listValue(value) {
  return Array.isArray(value) && value.length ? value.join(", ") : value ? String(value) : unavailable;
}

function priceValue(value) {
  if (value === undefined || value === null || value === "") return unavailable;
  const amount = Number(value);
  return Number.isFinite(amount) ? `₹${amount.toLocaleString("en-IN")}` : String(value);
}

function ComparisonCell({ value, differences = false }) {
  return <td className={differences ? "comparison-different" : ""}>{value || unavailable}</td>;
}

export default function ComparePage() {
  const { selectedProducts, remove } = useCompare();
  const { add: addToCart } = useCart();
  const [variants, setVariants] = useState({});
  const [cartNotice, setCartNotice] = useState("");
  const availableForCompare = useMemo(() => products.filter((product) => !selectedProducts.some((selected) => selected.id === product.id)), [selectedProducts]);

  const rows = [
    { label: "Brand", get: (product) => productValue(product, ["brand", "vendor"]) },
    { label: "Price", get: (product) => priceValue(product.price) },
    { label: "Discount", get: (product) => product.discountPercent != null || product.discountPercentage != null ? `${product.discountPercent ?? product.discountPercentage}%` : productValue(product, ["discount"]) },
    { label: "Category", get: (product) => productValue(product, ["category"]) },
    { label: "Style", get: (product) => productValue(product, ["style"]) },
    { label: "Color", get: (product) => productValue(product, ["color"]) },
    { label: "Material", get: (product) => productValue(product, ["material", "fabric"]) },
    { label: "Available sizes", get: (product) => productValue(catalogueProductSource.find((source) => source.id === product.id), ["sizes", "availableSizes"], listValue) },
    { label: "Rating", get: (product) => productValue(product, ["rating"], (value) => `★ ${value}`) },
    { label: "Description", get: (product) => productValue(product, ["description", "details"]) },
  ];

  const addVariant = (product) => variants[product.id] || {};
  const handleCartAdd = (product) => {
    const variant = addVariant(product);
    const size = variant.size || "";
    const color = variant.color ?? product.color ?? "";
    if (product.sizes?.length && !size) {
      setCartNotice(`Choose a size for ${product.name} before adding it to your bag.`);
      return;
    }
    addToCart({ ...product, size, color });
    setCartNotice(`${product.name} added to your bag.`);
  };

  if (!selectedProducts.length) return <section className="compare-empty-page">
    <p className="eyebrow">THE SIDE-BY-SIDE EDIT</p><h1>Compare your shortlist.</h1>
    <p className="muted">Choose pieces from the collection to compare their details in one place.</p>
    <Link className="primary" to="/products">Browse the collection <span aria-hidden="true">→</span></Link>
  </section>;

  return <section className="compare-page">
    <div className="compare-page-heading"><div><p className="eyebrow">THE SIDE-BY-SIDE EDIT</p><h1>Compare your shortlist.</h1><p className="muted">Review the details together, then choose the piece that feels right.</p></div><Link className="text-link" to="/products">Add more pieces <span aria-hidden="true">↗</span></Link></div>
    {selectedProducts.length === 1 && <div className="compare-prompt" role="status">Add one more piece to make a comparison. <Link to="/products">Browse the collection</Link></div>}
    <div className="compare-table-scroller" role="region" aria-label="Product comparison table" tabIndex="0">
      <table className="compare-table">
        <thead><tr><th className="compare-label-column" scope="col">Product</th>{selectedProducts.map((product) => <th className="compare-product-column" scope="col" key={product.id}>
          <div className="compare-product-summary">
            <div className="compare-product-image"><img src={product.image} alt={product.name} /></div>
            <button className="compare-remove-button" type="button" onClick={() => remove(product.id)} aria-label={`Remove ${product.name} from comparison`}>Remove <span aria-hidden="true">×</span></button>
            <h2>{product.name}</h2>
            <p>{priceValue(product.price)}</p>
            <div className="compare-variant-controls">
              {product.sizes?.length > 0 && <label>Size<select aria-label={`Choose size for ${product.name}`} value={addVariant(product).size || ""} onChange={(event) => setVariants((current) => ({ ...current, [product.id]: { ...current[product.id], size: event.target.value } }))}><option value="">Choose size</option>{product.sizes.map((size) => <option key={size} value={size}>{size}</option>)}</select></label>}
              {Array.isArray(product.colors) && product.colors.length > 0 && <label>Color<select aria-label={`Choose color for ${product.name}`} value={addVariant(product).color ?? product.color ?? ""} onChange={(event) => setVariants((current) => ({ ...current, [product.id]: { ...current[product.id], color: event.target.value } }))}>{product.colors.map((color) => <option key={color} value={color}>{color}</option>)}</select></label>}
              {!product.sizes?.length && !product.colors?.length && <p className="compare-variant-note">Use product details to choose variants.</p>}
            </div>
            <button className="primary compare-cart-button" type="button" disabled={Boolean(product.sizes?.length && !addVariant(product).size)} onClick={() => handleCartAdd(product)}>Add to bag</button>
            <Link className="compare-view-link" to={`/products/${product.id}`}>View product <span aria-hidden="true">↗</span></Link>
          </div>
        </th>)}</tr></thead>
        <tbody>
          {rows.map((row) => {
            const values = selectedProducts.map(row.get);
            const differs = new Set(values).size > 1;
            return <tr key={row.label}><th className="compare-label-column" scope="row">{row.label}</th>{selectedProducts.map((product, index) => <ComparisonCell key={product.id} value={values[index]} differences={differs} />)}</tr>;
          })}
        </tbody>
      </table>
    </div>
    {cartNotice && <p className="compare-cart-notice" role="status" aria-live="polite">{cartNotice}</p>}
    {availableForCompare.length > 0 && <div className="compare-more-row"><span>Want to include another piece?</span><Link to="/products">Continue browsing the edit →</Link></div>}
  </section>;
}
