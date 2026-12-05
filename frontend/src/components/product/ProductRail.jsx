import ProductCard from "./ProductCard";
import { Link } from "react-router-dom";
export default function ProductRail({ title, eyebrow, products }) {
    return (
        <section className="section">
            <div className="section-title">
                <div>
                    <p className="eyebrow">{eyebrow}</p>
                    <h2>{title}</h2>
                </div>
                <Link to="/products">View all →</Link>
            </div>
            <div className="product-grid">
                {products.map((p) => (
                <ProductCard product={p} key={p.id} />
                ))}
            </div>
        </section>
    );
}
