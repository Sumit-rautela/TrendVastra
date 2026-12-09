import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";
import { useCart } from "../../context/CartContext";
import { useAuth } from "../../context/AuthContext";
import { useWishlist } from "../../context/WishlistContext";
import { useCompare } from "../../context/CompareContext";
import CompareTray from "../comparison/CompareTray";
import { useState } from "react";
export default function Layout() {
    const { count } = useCart(),
        { items: wishlist } = useWishlist(),
        { selectedProducts: compareProducts } = useCompare(),
        { user, logout } = useAuth(),
        navigate = useNavigate(),
        [accountOpen, setAccountOpen] = useState(false),
        [mobileOpen, setMobileOpen] = useState(false),
        [logoutError, setLogoutError] = useState("");
    const handleLogout = async () => {
        setLogoutError("");
        try {
            await logout();
            setAccountOpen(false);
            navigate("/");
        } catch (error) {
            setLogoutError(error.message || "Unable to log out. Please try again.");
        }
    };
    return (
        <>
        <header className="nav">
            <Link className="brand" to="/">
            Trend<span>Vastra</span>
            </Link>
            <nav>
            <NavLink to="/products">Shop</NavLink>
            <NavLink to="/visual-search">Visual Search</NavLink>
            <NavLink to="/ai-stylist">AI Stylist</NavLink>
            </nav>
            <button type="button" className="mobile-menu-toggle" aria-label={mobileOpen ? "Close navigation" : "Open navigation"} aria-expanded={mobileOpen} aria-controls="mobile-navigation" onClick={() => setMobileOpen((open) => !open)}>{mobileOpen ? "×" : "☰"}</button>
            <div className="nav-actions">
                <button
                    className="icon-btn"
                    onClick={() => navigate("/search")}
                    aria-label="Search"
                >
                    <img src="https://img.icons8.com/ios-filled/50/000000/search--v1.png" alt="Search" />
                </button>
                <Link className="icon-btn wishlist-link" to="/wishlist" aria-label={`Wishlist, ${wishlist.length} saved`} title="Wishlist">♡<b>{wishlist.length}</b></Link>
                <Link className="cart-link" to="/cart">
                    <img src="https://img.icons8.com/ios-filled/50/000000/shopping-cart.png" alt="Cart" />
                    <b>{count}</b>
                </Link>
                {user ? (
                    <button className="profile-btn" aria-label="Open account menu" aria-expanded={accountOpen} onClick={() => setAccountOpen((open) => !open)}>
                    {user.name?.[0]?.toUpperCase()}
                    </button>
                    ) : (
                    <Link className="login-link" to="/login">
                    <img 
                        src="https://img.icons8.com/ios-filled/50/000000/login-rounded-right.png"
                        alt="Login"
                    />
                    </Link>
                )}
                {user && accountOpen && <div className="account-menu"><Link to="/profile" onClick={() => setAccountOpen(false)}>My profile</Link><Link to="/orders" onClick={() => setAccountOpen(false)}>Orders</Link>{logoutError && <p role="alert">{logoutError}</p>}<button type="button" onClick={handleLogout}>Log out</button></div>}
            </div>
        </header>
        {mobileOpen && <nav className="mobile-nav" id="mobile-navigation" aria-label="Mobile navigation"><NavLink to="/products" onClick={() => setMobileOpen(false)}>Shop</NavLink><NavLink to="/visual-search" onClick={() => setMobileOpen(false)}>Visual Search</NavLink><NavLink to="/ai-stylist" onClick={() => setMobileOpen(false)}>AI Stylist</NavLink><NavLink to="/wishlist" onClick={() => setMobileOpen(false)}>Wishlist</NavLink><NavLink to="/cart" onClick={() => setMobileOpen(false)}>Bag</NavLink></nav>}
        <main className={compareProducts.length ? "has-compare-tray" : ""}>
            <Outlet />
        </main>
        <CompareTray />
        <footer>
            <div className="brand">
            Trend<span>Vastra</span>
            </div>
            <p>Fashion discovery, made personal.</p>
            <small>© 2026 TrendVastra · A smarter way to find your style.</small>
        </footer>
        </>
    );
}
