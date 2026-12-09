import { useEffect, useMemo, useState } from "react";
import {
    Link,
    useParams,
    useSearchParams,
    useNavigate,
    } from "react-router-dom";
    import ProductCard from "../components/product/ProductCard";
    import ProductRail from "../components/product/ProductRail";
    import { products } from "../data/products";
import { cartItemKey, useCart } from "../context/CartContext";
    import { useWishlist } from "../context/WishlistContext";
    import { useAuth } from "../context/AuthContext";
    import { orderApi } from "../services/orderApi";
import { mlApi } from "../services/mlApi";
import { EmptyState, ErrorState, LoadingState, SuccessState } from "../components/feedback/ApiFeedback";
import { ClassificationReview, normalizeClassificationResponse } from "../components/admin/ClassificationReview";
import OrderCard from "../components/orders/OrderCard";
    const chips = ["All", "Women", "Men", "Unisex"];
    export function Home() {
    const categoryTiles = [
        { name: "Women", label: "The women's edit", note: "Soft structure · considered layers" },
        { name: "Men", label: "The men's edit", note: "Everyday pieces · modern form" },
        { name: "Unisex", label: "Made to move", note: "Easy silhouettes · shared style" },
    ].map((tile) => ({ ...tile, image: products.find((product) => product.category === tile.name)?.image }));
    const trending = [...products].sort((a, b) => (b.rating ?? 0) - (a.rating ?? 0)).slice(0, 4);
    const newToEdit = products.slice(-4).reverse();
    const lookAnchor = products.find((product) => product.id === "linen-set") || products[0];
    const lookItems = products.filter((product) => product.id !== lookAnchor.id && product.style === lookAnchor.style).slice(0, 3);
    return (
        <>
        <section className="hero editorial-hero">
            <div className="editorial-copy"><p className="eyebrow">THE TRENDVASTRA EDIT · 01 / 26</p><h1>Wear what<br /><i>moves you.</i></h1><p className="hero-text">A considered collection for the way you live, layer, and make it your own.</p><div className="hero-actions"><Link className="primary" to="/products">Explore the collection <span aria-hidden="true">↗</span></Link><Link className="text-link" to="/visual-search">Find a look visually</Link></div><span className="hero-index">01 — 04&nbsp;&nbsp; / &nbsp;&nbsp; THE PERSONAL EDIT</span></div>
            <div className="hero-visual"><img src="https://images.unsplash.com/photo-1529139574466-a303027c1d8b?auto=format&fit=crop&w=1200&q=85" alt="Model in a sculptural contemporary outfit" /><div className="hero-image-caption"><span>01 / THE NEW SILHOUETTE</span><b>Quiet confidence,<br />every day.</b></div></div>
        </section>
        <section className="category-editorial"><div className="editorial-section-head"><div><p className="eyebrow">FIND YOUR POINT OF VIEW</p><h2>Collections with character.</h2></div><Link to="/products">Shop all categories ↗</Link></div><div className="category-tiles">{categoryTiles.map((tile, index) => <Link className={`category-tile category-tile-${index + 1}`} key={tile.name} to={`/products?category=${tile.name}`} style={{ "--tile-image": `url(${tile.image})` }}><span className="tile-number">0{index + 1} / COLLECTION</span><div><span>{tile.note}</span><h3>{tile.label}</h3><b>Explore edit ↗</b></div></Link>)}</div></section>
        <section className="occasion-section"><div className="editorial-section-head"><div><p className="eyebrow">DRESSED FOR THE MOMENT</p><h2>Shop by occasion.</h2></div></div><div className="occasion-links"><Link to="/products?style=Casual"><span>01</span><b>Off-duty</b><i>Casual</i></Link><Link to="/products?style=Formal"><span>02</span><b>In good form</b><i>Formal</i></Link><Link to="/products?style=Evening"><span>03</span><b>After hours</b><i>Evening</i></Link><Link to="/products?style=Street"><span>04</span><b>On the move</b><i>Street</i></Link></div></section>
        <ProductRail
            eyebrow="A COMMUNITY FAVOURITE EDIT"
            title="Trending now."
            products={trending}
        />
        <section className="campaign-banner"><div><p className="eyebrow">STYLE, SEEN DIFFERENTLY</p><h2>Found your feeling.<br /><i>Now find the fit.</i></h2><p>Start with an image, a colour, or the idea you can’t quite name yet.</p><Link className="primary" to="/visual-search">Try visual search ↗</Link></div><div className="campaign-mark" aria-hidden="true">V<span>01</span></div></section>
        <ProductRail
            eyebrow="NEW TO THE EDIT"
            title="Just in focus."
            products={newToEdit}
        />
        <section className="complete-look"><div className="complete-look-intro"><p className="eyebrow">A LITTLE INSPIRATION</p><h2>Complete<br /><i>the look.</i></h2><p>Build around {lookAnchor.name}, then find complementary pieces from the same style edit.</p><Link className="text-link" to={`/products?style=${lookAnchor.style}`}>Shop the {lookAnchor.style} edit ↗</Link></div><div className="complete-look-products"><ProductCard product={lookAnchor} />{lookItems.slice(0, 2).map((product) => <ProductCard product={product} key={product.id} />)}</div></section>
        <ProductRail eyebrow="CURATED FOR RIGHT NOW" title="The considered edit." products={products.slice(0, 4)} />
        <section className="stylist-promo"><p className="eyebrow">YOUR DIGITAL STYLIST</p><h2>Not sure what works?<br /><i>Ask away.</i></h2><Link className="text-link" to="/ai-stylist">Meet your AI Stylist →</Link></section>
        </>
    );
    }
    export function Products() {
    const [params, setParams] = useSearchParams();
    const category = params.get("category") || "All";
    const style = params.get("style") || "";
    const term = params.get("search") || "";
    const sort = params.get("sort") || "featured";
    const [filtersOpen, setFiltersOpen] = useState(false);
    const setFilter = (key, value) => {
        const next = new URLSearchParams(params);
        value ? next.set(key, value) : next.delete(key);
        setParams(next, { replace: true });
    };
    const styles = useMemo(() => [...new Set(products.map((product) => product.style).filter(Boolean))].sort(), []);
    const visible = useMemo(
        () => {
        const matching = products.filter(
            (p) =>
            (category === "All" || p.category === category) &&
            (!style || p.style === style) &&
            (p.name + p.style + p.color + p.category)
                .toLowerCase()
                .includes(term.trim().toLowerCase()),
        );
        if (sort === "price-asc") matching.sort((a, b) => a.price - b.price);
        if (sort === "price-desc") matching.sort((a, b) => b.price - a.price);
        if (sort === "rating") matching.sort((a, b) => (b.rating ?? -Infinity) - (a.rating ?? -Infinity));
        return matching;
        }, [category, style, term, sort],
    );
    return (
        <section className="catalogue">
        <div className="page-head">
            <p className="eyebrow">THE CATALOGUE</p>
            <h1>Find your next favourite.</h1>
        </div>
        <div className="toolbar">
            <input
            placeholder="Search pieces, colours, styles…"
            value={term}
            onChange={(e) => {
                const value = e.target.value;
                setFilter("search", value.trim() ? value : "");
            }}
            aria-label="Search products"
            />
            {term && <button type="button" aria-label="Clear search" onClick={() => setFilter("search", "")}>Clear</button>}
            <select value={sort} onChange={(e) => setFilter("sort", e.target.value === "featured" ? "" : e.target.value)} aria-label="Sort products">
            <option value="featured">Sort: Featured</option>
            <option value="price-asc">Price: Low to high</option>
            <option value="price-desc">Price: High to low</option>
            <option value="rating">Top rated</option>
            </select>
        </div>
        <button className="filters-toggle" type="button" aria-expanded={filtersOpen} onClick={() => setFiltersOpen((open) => !open)}>Filters &amp; categories <span aria-hidden="true">{filtersOpen ? "−" : "+"}</span></button>
        <div className={`catalogue-facets ${filtersOpen ? "is-open" : ""}`}>
        <div className="filter-row">
            {chips.map((c) => (
            <button
                type="button"
                className={category === c ? "selected" : ""}
                aria-pressed={category === c}
                onClick={() => {
                setFilter("category", c === "All" ? "" : c);
                }}
                key={c}
            >
                {c}
            </button>
            ))}
        </div>
        <div className="filter-row style-filters" aria-label="Filter by style">
            <span className="filter-label">Style</span>
            {styles.map((item) => <button type="button" className={style === item ? "selected" : ""} aria-pressed={style === item} key={item} onClick={() => setFilter("style", style === item ? "" : item)}>{item}</button>)}
        </div>
        </div>
        {(term || category !== "All" || style) && <div className="active-filters">
            {term && <button type="button" onClick={() => setFilter("search", "")}>Search: {term} ×</button>}
            {category !== "All" && <button type="button" onClick={() => setFilter("category", "")}>{category} ×</button>}
            {style && <button type="button" onClick={() => setFilter("style", "")}>{style} ×</button>}
            <button type="button" className="clear-filters" onClick={() => { const next = new URLSearchParams(params); ["search", "category", "style"].forEach((key) => next.delete(key)); setParams(next); }}>Clear all filters</button>
        </div>}
        <p className="result-count">{visible.length} pieces selected for you</p>
        <div className="product-grid">
            {visible.length ? visible.map((p) => (
            <ProductCard product={p} key={p.id} />
            )) : <div className="empty-state"><h2>No pieces found</h2><p className="muted">Try another search or clear your filters to see the full collection.</p><button className="primary" onClick={() => { const next = new URLSearchParams(params); ["search", "category", "style"].forEach((key) => next.delete(key)); setParams(next); }}>Clear all filters</button></div>}
        </div>
        </section>
    );
    }
    export function ProductDetails() {
    const { id } = useParams();
    const product = products.find((p) => p.id === id);
    const { add } = useCart();
    const { isWishlisted, toggleWishlist } = useWishlist();
    const [size, setSize] = useState("");
    const [color, setColor] = useState(product?.color || "");
    const [dialog, setDialog] = useState("");
    if (!product) return <section className="simple-page"><p className="eyebrow">CATALOGUE</p><h1>Product not found.</h1><p className="muted">This piece may have moved out of the collection.</p><Link className="primary" to="/products">Browse the collection</Link></section>;
    const productSizes = Array.isArray(product.sizes) ? product.sizes : [];
    const related = products.filter((item) => item.id !== id && (item.category === product.category || item.style === product.style)).slice(0, 4);
    return (
        <div className="product-detail-page">
        <section className="detail product-detail-card">
            <div className="detail-gallery">
            <div className="detail-image">
            <img src={product.image} alt={product.name} />
            </div>
            <button type="button" className="gallery-thumb selected" aria-label={`Selected image of ${product.name}`} aria-pressed="true"><img src={product.image} alt="" /></button>
            </div>
            <div className="detail-info">
            <p className="eyebrow">
                {product.category} · {product.style}
            </p>
            <h1>{product.name}</h1>
            <p className="price">₹{product.price.toLocaleString("en-IN")}</p>
            <p className="rating">
                ★ {product.rating} · Catalogue rating
            </p>
            <p className="product-delivery-note">Delivery availability and timing are confirmed for your address at checkout.</p>
            <div>
                <b>Select size <span className="variant-required">(required)</span></b>
                {productSizes.length ? <div className="sizes" role="group" aria-label="Select size">
                {productSizes.map((s) => (
                    <button
                    type="button"
                    key={s}
                    className={size === s ? "selected" : ""}
                    onClick={() => setSize(s)}
                    aria-pressed={size === s}
                    >
                    {s}
                    </button>
                ))}
                </div> : <p className="muted">Size options are not listed for this product.</p>}
            </div>
            <div className="variant-color"><b>Color</b><button type="button" className="color-choice selected" onClick={() => setColor(product.color)} aria-pressed={color === product.color}><span aria-hidden="true" />{product.color}</button></div>
            <div className="product-detail-actions"><button className="primary full" type="button" disabled={!size || !color} onClick={() => add({ ...product, size, color })}>{size ? "Add to bag" : "Select a size to continue"}</button><button type="button" className={`detail-wishlist ${isWishlisted(product.id) ? "saved" : ""}`} aria-label={isWishlisted(product.id) ? "Remove from wishlist" : "Add to wishlist"} aria-pressed={isWishlisted(product.id)} onClick={() => toggleWishlist(product)}> {isWishlisted(product.id) ? "♥" : "♡"}</button></div>
            <button type="button" className="detail-size-link" onClick={() => setDialog("size")}>Size guide</button>
            <div className="detail-accordions">
              <details open><summary>Product details</summary><p>{product.name} · {product.category} · {product.style}. Colour: {product.color}. Select a size above before adding this piece to your bag.</p></details>
              <details><summary>Delivery and returns</summary><p>Delivery availability, estimated timing, and any applicable return information depend on your address and are confirmed during checkout.</p><button type="button" className="detail-size-link" onClick={() => setDialog("delivery")}>Delivery information</button></details>
            </div>
            </div>
        </section>
        {dialog && <div className="modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setDialog(""); }}><section className="info-modal" role="dialog" aria-modal="true" aria-labelledby="modal-title"><button type="button" className="modal-close" onClick={() => setDialog("")} aria-label="Close">×</button><h2 id="modal-title">{dialog === "size" ? "Size guide" : "Delivery information"}</h2>{dialog === "size" ? <><p>Choose the size that best matches your preferred fit. Detailed garment measurements are not available in this catalogue.</p><div className="size-guide">{productSizes.map((item) => <span key={item}>{item}</span>)}</div></> : <p>Enter your delivery address at checkout to review the available delivery information. This catalogue does not provide a delivery estimate in advance.</p>}<button className="primary" onClick={() => setDialog("")}>Got it</button></section></div>}
        <ProductRail
            eyebrow="YOU MAY ALSO LIKE"
            title="More in your orbit"
            products={related}
        />
        </div>
    );
    }
    export function Search() {
    const [params] = useSearchParams();
    const [q, setQ] = useState(params.get("search") || "");
    const navigate = useNavigate();
    useEffect(() => setQ(params.get("search") || ""), [params]);
    return (
        <section className="simple-page">
        <p className="eyebrow">SEARCH</p>
        <h1>What are you looking for?</h1>
        <form
            className="big-search"
            onSubmit={(e) => {
            e.preventDefault();
            navigate(`/products?${new URLSearchParams({ search: q.trim() })}`);
            }}
        >
            <input
            autoFocus
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Try “black oversized hoodie”"
            />
            <button className="primary">Search</button>
        </form>
        <p className="muted">
            Popular: linen sets · denim · wedding guest · white sneakers
        </p>
        {params.get("search") && <Link to={`/products?search=${encodeURIComponent(params.get("search"))}`}>View results for “{params.get("search")}”</Link>}
        </section>
    );
    }
    export function Wishlist() {
    const { items, removeFromWishlist } = useWishlist();
    return <section className="catalogue"><div className="page-head"><p className="eyebrow">SAVED FOR LATER</p><h1>Your wishlist.</h1></div>
      {items.length ? <div className="product-grid">{items.map((product) => <div key={product.id}><ProductCard product={product} /><div className="product-bottom"><Link to={`/products/${product.id}`}>Choose options</Link><button className="remove" onClick={() => removeFromWishlist(product.id)}>Remove</button></div></div>)}</div>
      : <div className="empty-state"><p>Your wishlist is waiting for a little inspiration.</p><Link className="primary" to="/products">Explore the collection</Link></div>}</section>;
    }
    export function Cart() {
    const { items, total, count, remove, change } = useCart();
    const navigate = useNavigate();
    const [shipping, setShipping] = useState({ country: "India", region: "", postalCode: "" });
    const [shippingNote, setShippingNote] = useState("");
    const [coupon, setCoupon] = useState("");
    const [couponNote, setCouponNote] = useState("");
    return (
        <section className="shopping-bag-page">
          <div className="bag-heading"><div><p className="eyebrow">YOUR BAG</p><h1>Shopping Bag</h1><p>{count} {count === 1 ? "item" : "items"} in your bag.</p></div><Link className="text-link" to="/products">Continue shopping</Link></div>
          {items.length === 0 ? <div className="bag-empty"><span aria-hidden="true">♡</span><h2>Your bag is waiting.</h2><p className="muted">Explore the collection and save a piece for later.</p><Link className="primary" to="/products">Explore the collection</Link></div> : <>
            <div className="bag-layout">
              <section className="bag-items-card" aria-label="Shopping bag items">
                <div className="bag-columns" aria-hidden="true"><span>Product</span><span>Price</span><span>Quantity</span><span>Total price</span></div>
                {items.map((item) => <article className="bag-item" key={cartItemKey(item)}>
                  <div className="bag-product"><Link to={`/products/${item.id}`}><img src={item.image} alt={item.name} /></Link><div><span className="bag-category">{item.category}</span><Link to={`/products/${item.id}`}><h2>{item.name}</h2></Link><p>{item.color && <span>Color · {item.color}</span>}{item.size && <span>Size · {item.size}</span>}</p><button className="bag-remove" type="button" onClick={() => remove(cartItemKey(item))}>Remove</button></div></div>
                  <div className="bag-unit-price"><span className="mobile-label">Price</span>₹{item.price.toLocaleString("en-IN")}</div>
                  <div className="bag-quantity"><span className="mobile-label">Quantity</span><div className="quantity-control"><button type="button" aria-label={`Decrease quantity of ${item.name}`} onClick={() => change(cartItemKey(item), item.qty - 1)}>−</button><span>{item.qty}</span><button type="button" aria-label={`Increase quantity of ${item.name}`} onClick={() => change(cartItemKey(item), item.qty + 1)}>+</button></div></div>
                  <strong className="bag-line-total"><span className="mobile-label">Total price</span>₹{(item.price * item.qty).toLocaleString("en-IN")}</strong>
                </article>)}
              </section>
              <aside className="bag-sidebar">
                <section className="bag-side-section"><h2>Calculated shipping</h2><label><span className="sr-only">Country</span><select value={shipping.country} onChange={(event) => setShipping((value) => ({ ...value, country: event.target.value }))}><option>India</option><option disabled>More countries coming soon</option></select></label><div className="shipping-fields"><label><span className="sr-only">State or city</span><input placeholder="State / City" value={shipping.region} onChange={(event) => setShipping((value) => ({ ...value, region: event.target.value }))} /></label><label><span className="sr-only">PIN code</span><input inputMode="numeric" placeholder="PIN code" value={shipping.postalCode} onChange={(event) => setShipping((value) => ({ ...value, postalCode: event.target.value }))} /></label></div><button className="bag-dark-button" type="button" onClick={() => setShippingNote("Shipping rates are confirmed after you enter your full delivery address at checkout.")}>Update</button>{shippingNote && <p className="bag-note" role="status">{shippingNote}</p>}</section>
                <section className="bag-side-section"><h2>Coupon code</h2><p className="bag-helper">Discount codes are not configured yet. No discount will be applied in this cart.</p><form onSubmit={(event) => { event.preventDefault(); setCouponNote(coupon.trim() ? "Coupon application is not available yet." : "Enter a coupon code first."); }}><input value={coupon} onChange={(event) => { setCoupon(event.target.value); setCouponNote(""); }} placeholder="Coupon code" aria-label="Coupon code" /><button className="bag-dark-button" type="submit">Apply</button></form>{couponNote && <p className="bag-note" role="status">{couponNote}</p>}</section>
                <section className="bag-total-card"><h2>Cart total</h2><p><span>Cart subtotal</span><b>₹{total.toLocaleString("en-IN")}</b></p><p><span>Shipping</span><b>At checkout</b></p><hr /><p className="bag-total"><span>Estimated total</span><b>₹{total.toLocaleString("en-IN")}</b></p><button className="bag-checkout-button" type="button" onClick={() => navigate("/checkout")}>Proceed to checkout</button><small>Final shipping and order totals are confirmed at checkout.</small></section>
              </aside>
            </div>
            <div className="bag-benefits"><article><span className="benefit-icon">✓</span><div><b>Saved on this device</b><small>Your bag stays here when you return.</small></div></article><article><span className="benefit-icon">↗</span><div><b>Checkout securely</b><small>Sign in before continuing to checkout.</small></div></article><article><span className="benefit-icon">⌁</span><div><b>Easy quantity updates</b><small>Change or remove items any time.</small></div></article><article><span className="benefit-icon">♡</span><div><b>Need more time?</b><small>Save a piece to your wishlist.</small></div></article></div>
          </>}
        </section>
    );
    }
    export function Checkout() {
    const { items, total, clear } = useCart();
    const [form, setForm] = useState({ name: "", phone: "", email: "", address: "", city: "", state: "", postalCode: "" });
    const [message, setMessage] = useState("");
    const [submitting, setSubmitting] = useState(false);
    const changeField = (event) => setForm((current) => ({ ...current, [event.target.name]: event.target.value }));
    const submitOrder = async (event) => {
        event.preventDefault(); setMessage("");
        if (!items.length) { setMessage("Your bag is empty. Add a piece before placing an order."); return; }
        if (!/^\+?[0-9\s()-]{10,15}$/.test(form.phone)) { setMessage("Enter a valid phone number."); return; }
        if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(form.email)) { setMessage("Enter a valid email address."); return; }
        setSubmitting(true);
        try { await orderApi.create({ items: items.map(({ id, qty, size, color }) => ({ productId: id, quantity: qty, size, color })), shippingAddress: form }); clear(); setMessage("Order placed successfully."); }
        catch (error) { setMessage(error.message || "We couldn't place your order. Please try again."); }
        finally { setSubmitting(false); }
    };
    return (
        <section className="checkout">
        <div>
            <p className="eyebrow">SECURE CHECKOUT</p>
            <h1>Almost yours.</h1>
            <form className="checkout-card" onSubmit={submitOrder}>
            <h2>Delivery details</h2>
            {[ ["name", "Recipient name"], ["phone", "Phone number"], ["email", "Email address"], ["address", "Address"], ["city", "City"], ["state", "State"], ["postalCode", "PIN code"] ].map(([name, label]) => <input key={name} name={name} placeholder={label} value={form[name]} onChange={changeField} required type={name === "email" ? "email" : "text"} pattern={name === "phone" ? "[+]?[0-9 ()-]{10,15}" : name === "postalCode" ? "[0-9]{6}" : undefined} title={name === "phone" ? "Enter a valid phone number" : name === "postalCode" ? "Enter a 6-digit PIN code" : undefined} />)}
            <p className="muted">Payment is not configured. Your order will be submitted without collecting payment details.</p>
            {message === "Order placed successfully." ? <SuccessState message={message} /> : message && <ErrorState message={message} compact />}
            <button className="primary full" disabled={submitting || !items.length}>{submitting ? "Placing order…" : `Place order · ₹${total.toLocaleString("en-IN")}`}</button>
            </form>
        </div>
        <aside className="summary">
            <h2>Order summary</h2>
            <p>
            <span>Items total</span>
            <b>₹{total.toLocaleString("en-IN")}</b>
            </p>
            <p>
            <span>Delivery</span>
            <b>Free</b>
            </p>
        </aside>
        </section>
    );
    }
    export function VisualSearch() {
    const [file, setFile] = useState(null);
    const [searching, setSearching] = useState(false);
    const [error, setError] = useState("");
    const [results, setResults] = useState(null);
    const previewUrl = useMemo(() => file ? URL.createObjectURL(file) : "", [file]);
    useEffect(() => () => { if (previewUrl) URL.revokeObjectURL(previewUrl); }, [previewUrl]);
    const acceptFile = (nextFile) => {
        setError(""); setResults(null);
        if (!nextFile) return;
        if (!nextFile.type.startsWith("image/")) { setError("Choose an image file to continue."); return; }
        if (nextFile.size > 10 * 1024 * 1024) { setError("Choose an image smaller than 10 MB."); return; }
        setFile(nextFile);
    };
    const searchImage = async () => {
        if (!file) return;
        setSearching(true); setError(""); setResults(null);
        try {
            const response = await mlApi.visualSearch(file);
            const productsFromService = Array.isArray(response) ? response : response?.products;
            setResults(Array.isArray(productsFromService) ? productsFromService.filter((product) => product && product.id && product.name && product.image && Number.isFinite(Number(product.price))) : []);
        } catch (requestError) { setError(requestError.message || "Visual search is unavailable right now."); }
        finally { setSearching(false); }
    };
    return (
        <section className="visual-page">
        <div>
            <p className="eyebrow">POWERED BY VISUAL SIMILARITY</p>
            <h1>
            Search the way
            <br />
            <i>you see.</i>
            </h1>
            <p>
            Have an outfit saved from somewhere? Upload it. We’ll surface visually
            similar pieces from TrendVastra.
            </p>
        </div>
        <div className="upload-card">
            <input
            id="image-upload"
            type="file"
            accept="image/*"
            onChange={(e) => acceptFile(e.target.files?.[0])}
            />
            {file ? (
            <>
                <img
                className="preview"
                src={previewUrl}
                alt="Uploaded reference"
                />
                <div className="form-actions"><label className="text-link" htmlFor="image-upload">Replace image</label><button type="button" className="remove" onClick={() => { setFile(null); setResults(null); }}>Remove image</button></div>
            </>
            ) : (
            <label htmlFor="image-upload" onDragOver={(event) => event.preventDefault()} onDrop={(event) => { event.preventDefault(); acceptFile(event.dataTransfer.files?.[0]); }}>
                <span>↑</span>
                <b>Drop an image here or browse</b>
                <small>JPG, PNG, WEBP · up to 10 MB</small>
            </label>
            )}
            <button
            className="primary full"
            disabled={!file || searching}
            onClick={searchImage}
            >
            {searching ? "Finding close matches…" : "Find similar styles"}
            </button>
            {error && <ErrorState message={error} onRetry={searchImage} compact />}
        </div>
        {results && (
            <div className="visual-results">
            <p className="eyebrow">CLOSEST MATCHES</p>
            <h2>{results.length ? "Matches from visual search" : "No matching products found."}</h2>
            <p className="muted">Results returned by the connected visual-search service.</p>
            <div className="product-grid">
                {results.map((p) => (
                <ProductCard product={p} key={p.id} />
                ))}
            </div>
            </div>
        )}
        </section>
    );
    }
    export function AIStylist() {
    const [prompt, setPrompt] = useState("");
    const [messages, setMessages] = useState([{ role: "assistant", text: "Hello! I’m your TrendVastra stylist. Tell me what’s on your calendar." }]);
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState("");
    const [recommendations, setRecommendations] = useState([]);
    const ask = async (e) => {
        e?.preventDefault();
        const question = prompt.trim();
        if (!question || loading) return;
        setMessages((current) => [...current, { role: "user", text: question }]);
        setPrompt(""); setError(""); setLoading(true);
        try {
            const response = await mlApi.stylist(question);
            const text = response?.reply || response?.message;
            if (typeof text !== "string" || !text.trim()) throw new Error("The stylist service returned no response.");
            setMessages((current) => [...current, { role: "assistant", text }]);
            setRecommendations(Array.isArray(response.products) ? response.products.filter((product) => product?.id && product?.name && product?.image && Number.isFinite(Number(product?.price))) : []);
        } catch (requestError) { setError(requestError.message || "The stylist is unavailable. Please try again."); setPrompt(question); }
        finally { setLoading(false); }
    };
    return (
        <section className="stylist-page">
        <div className="stylist-intro">
            <p className="eyebrow">YOUR PERSONAL AI STYLIST</p>
            <h1>
            What are we
            <br />
            <i>wearing?</i>
            </h1>
            <p>
            Describe the occasion, your mood, or a piece you want to style. We’ll
            turn the thought into an outfit direction.
            </p>
            <div className="suggestions">
            <button onClick={() => setPrompt("Suggest an outfit for college")}>
                Suggest an outfit for college
            </button>
            <button onClick={() => setPrompt("Style an outfit for a party")}>
                Style an outfit for a party
            </button>
            <button onClick={() => setPrompt("Recommend a casual look")}>
                Recommend a casual look
            </button>
            </div>
        </div>
        <div className="chat-card">
            {messages.map((message, index) => <div className={`chat-message ${message.role}`} key={`${message.role}-${index}`}>{message.text}</div>)}
            {loading && <div className="chat-message ai" role="status">The stylist is thinking…</div>}
            {error && <ErrorState message={error} onRetry={() => ask()} compact />}
            <form onSubmit={ask}>
            <textarea
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
                placeholder="I need something for…"
            />
            <button className="primary" disabled={loading || !prompt.trim()}>
                {loading ? "Thinking…" : "Ask stylist ↗"}
            </button>
            </form>
        </div>
        {recommendations.length > 0 && (
            <div className="stylist-products">
            <ProductRail
                eyebrow="THE STYLIST'S PICKS"
                title="Your outfit direction"
                products={recommendations}
            />
            </div>
        )}
        </section>
    );
    }
    export function AdminProducts() {
    const [file, setFile] = useState(null);
    const [predictions, setPredictions] = useState(null);
    const [hasClassified, setHasClassified] = useState(false);
    const [classifying, setClassifying] = useState(false);
    const [error, setError] = useState("");
    const tagPreviewUrl = useMemo(() => file ? URL.createObjectURL(file) : "", [file]);
    useEffect(() => () => { if (tagPreviewUrl) URL.revokeObjectURL(tagPreviewUrl); }, [tagPreviewUrl]);
    const selectImage = (nextFile) => {
        setError("");
        setPredictions(null);
        setHasClassified(false);
        if (!nextFile) {
            setFile(null);
            return;
        }
        const extension = nextFile.name.split(".").pop()?.toLowerCase();
        const supportedType = (
            (nextFile.type === "image/jpeg" && ["jpg", "jpeg"].includes(extension))
            || (nextFile.type === "image/png" && extension === "png")
            || (nextFile.type === "image/webp" && extension === "webp")
        );
        if (!supportedType) {
            setFile(null);
            setError("Choose a JPEG, PNG, or WebP image.");
            return;
        }
        if (nextFile.size > 5 * 1024 * 1024) {
            setFile(null);
            setError("Choose an image no larger than 5 MB.");
            return;
        }
        setFile(nextFile);
    };
    const runClassification = async () => {
        if (!file) return;
        setClassifying(true); setError(""); setPredictions(null); setHasClassified(false);
        try {
            const response = await mlApi.classify(file);
            setPredictions(normalizeClassificationResponse(response));
            setHasClassified(true);
        } catch (requestError) { setError(requestError.message || "Product classification is unavailable."); }
        finally { setClassifying(false); }
    };
    return (
        <section className="admin-page">
        <p className="eyebrow">ADMIN · PRODUCT INTELLIGENCE</p>
        <h1>Prepare a product for the catalogue.</h1>
        <div className="admin-grid">
            <div className="checkout-card">
            <h2>1. Upload product image</h2>
            <input
                type="file"
                accept=".jpg,.jpeg,.png,.webp,image/jpeg,image/png,image/webp"
                disabled={classifying}
                onChange={(event) => selectImage(event.target.files?.[0])}
            />
            {file && <><p className="muted">{file.name} selected</p><img className="tag-preview" src={tagPreviewUrl} alt="Product preview" /></>}
            <button
                className="primary"
                disabled={!file || classifying}
                onClick={runClassification}
            >
                {classifying ? "Classifying image…" : "Suggest category and attributes"}
            </button>
            </div>
            <ClassificationReview
                loading={classifying}
                error={error}
                result={predictions}
                hasRequested={hasClassified}
                onRetry={runClassification}
                onCategoryChange={(label) => setPredictions((current) => current && current.category ? {
                    ...current,
                    category: { ...current.category, label },
                } : current)}
                onAttributeChange={(index, label) => setPredictions((current) => current ? ({
                    ...current,
                    attributes: current.attributes.map((attribute, attributeIndex) => (
                        attributeIndex === index ? { ...attribute, label } : attribute
                    )),
                }) : current)}
                onRemoveAttribute={(index) => setPredictions((current) => current ? ({
                    ...current,
                    attributes: current.attributes.filter((_attribute, attributeIndex) => attributeIndex !== index),
                }) : current)}
            />
        </div>
        </section>
    );
    }
    export function Orders() {
    const [orders, setOrders] = useState([]);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState("");
    const [retryKey, setRetryKey] = useState(0);
    useEffect(() => {
        const controller = new AbortController();
        setLoading(true);
        setError("");
        orderApi.list({ signal: controller.signal })
            .then((response) => {
                const list = Array.isArray(response) ? response : response?.orders;
                if (!Array.isArray(list)) throw new Error("The order service returned a response format this page cannot display.");
                setOrders(list);
            })
            .catch((requestError) => {
                if (!controller.signal.aborted) setError(requestError.message || "Your orders could not be loaded.");
            })
            .finally(() => { if (!controller.signal.aborted) setLoading(false); });
        return () => controller.abort();
    }, [retryKey]);
    return (
        <section className="orders-page">
          <p className="eyebrow">ORDER HISTORY</p><h1>Your orders.</h1>
          {loading ? <LoadingState label="Loading your orders…" /> : error ? <ErrorState message={error} onRetry={() => setRetryKey((current) => current + 1)} /> : orders.length === 0 ? <EmptyState title="No orders yet" message="When the order service returns your purchases, they will appear here." action="Browse the collection" /> : <div className="orders-list">{orders.map((order, index) => <OrderCard order={order} key={order.id || order.orderId || order._id || `order-${index}`} />)}</div>}
        </section>
    );
    }
    export function Profile() {
    const { user } = useAuth();
    const [editing, setEditing] = useState(false);
    const [saved, setSaved] = useState(false);
    const [form, setForm] = useState({ name: user?.name || "", email: user?.email || "" });
    const update = (event) => setForm((current) => ({ ...current, [event.target.name]: event.target.value }));
    return (
        <section className="catalogue account-page"><p className="eyebrow">YOUR PROFILE</p><h1>Your style, your space.</h1><p className="muted">Account details are provided by your sign-in session. Profile edits on this screen are a local demo only.</p>
        <form className="checkout-card profile-card" onSubmit={(event) => { event.preventDefault(); setEditing(false); setSaved(true); }}>
            <label>Name<input name="name" value={form.name} onChange={update} disabled={!editing} required /></label>
            <label>Email<input name="email" type="email" value={form.email} onChange={update} disabled={!editing} required /></label>
            {saved && <p role="status" className="muted">Demo: changes were not sent to an account service.</p>}
            {editing ? <div className="form-actions"><button className="primary" type="submit">Save demo changes</button><button type="button" onClick={() => { setForm({ name: user?.name || "", email: user?.email || "" }); setEditing(false); setSaved(false); }}>Cancel</button></div> : <button type="button" className="primary" onClick={() => { setSaved(false); setEditing(true); }}>Edit profile</button>}
        </form></section>
    );
}
