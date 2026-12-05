import { Link } from "react-router-dom";
import { useCompare } from "../../context/CompareContext";

export default function CompareTray() {
  const { selectedProducts, notice, remove, clear, maxCompare } = useCompare();
  if (!selectedProducts.length && !notice) return null;

  return <>
    {notice && <div className="compare-toast" role="status" aria-live="polite">{notice}</div>}
    {selectedProducts.length > 0 && <aside className="compare-tray" aria-label="Selected products for comparison">
      <div className="compare-tray-summary"><span className="eyebrow">COMPARE EDIT</span><strong>{selectedProducts.length} of {maxCompare} pieces</strong></div>
      <div className="compare-tray-products">
        {selectedProducts.map((product) => <article className="compare-tray-product" key={product.id}>
          <img src={product.image} alt="" />
          <span title={product.name}>{product.name}</span>
          <button type="button" onClick={() => remove(product.id)} aria-label={`Remove ${product.name} from comparison`} title={`Remove ${product.name}`}>×</button>
        </article>)}
        {Array.from({ length: Math.max(0, maxCompare - selectedProducts.length) }, (_, index) => <div className="compare-tray-slot" aria-hidden="true" key={`empty-${index}`}>Add a piece</div>)}
      </div>
      <div className="compare-tray-actions">
        <button type="button" className="compare-clear-button" onClick={clear}>Clear all</button>
        {selectedProducts.length >= 2
          ? <Link className="primary compare-now-button" to="/compare">Compare now <span aria-hidden="true">→</span></Link>
          : <button type="button" className="primary compare-now-button" disabled aria-describedby="compare-minimum">Compare now <span aria-hidden="true">→</span></button>}
        {selectedProducts.length < 2 && <span className="sr-only" id="compare-minimum">Choose at least two pieces to compare.</span>}
      </div>
    </aside>}
  </>;
}
