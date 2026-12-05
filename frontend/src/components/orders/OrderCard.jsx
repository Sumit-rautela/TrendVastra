function formatDate(value) {
  if (!value) return null;
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

function formatTotal(value, currency) {
  if (value == null || value === "") return null;
  const amount = Number(value);
  if (!Number.isFinite(amount)) return String(value);
  if (currency) {
    try { return new Intl.NumberFormat("en-IN", { style: "currency", currency }).format(amount); }
    catch { /* Unknown currency; show backend value without currency conversion. */ }
  }
  return `₹${amount.toLocaleString("en-IN")}`;
}

export default function OrderCard({ order }) {
  const id = order.id ?? order.orderId ?? order._id;
  const date = formatDate(order.createdAt ?? order.date ?? order.placedAt);
  const items = Array.isArray(order.items) ? order.items : [];
  const total = formatTotal(order.total ?? order.totalAmount ?? order.amount, order.currency);

  return (
    <article className="order-card">
      <header className="order-card-header">
        <div><p className="eyebrow">ORDER</p><h2>{id == null ? "Order details" : `#${id}`}</h2></div>
        {order.status && <span className="order-status">{String(order.status)}</span>}
      </header>
      {(date || total) && <div className="order-card-meta">{date && <time dateTime={order.createdAt || order.date || order.placedAt}>{date}</time>}{total && <strong>{total}</strong>}</div>}
      {items.length > 0 && <ul className="order-item-list">{items.map((item, index) => {
        const name = item.name || item.productName || item.product?.name;
        const quantity = item.quantity ?? item.qty;
        const variants = [item.size, item.color].filter(Boolean).join(" · ");
        return <li key={item.id || item.productId || `${name || "item"}-${index}`}><span>{name || "Product"}{variants && <small>{variants}</small>}</span>{quantity != null && <b>Qty {quantity}</b>}</li>;
      })}</ul>}
      {items.length === 0 && <p className="muted order-items-unavailable">Item details were not included in this order response.</p>}
    </article>
  );
}
