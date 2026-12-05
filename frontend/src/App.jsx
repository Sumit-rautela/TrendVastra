import { Routes, Route, Navigate, useLocation, Link } from "react-router-dom";
import { useAuth } from "./context/AuthContext";
import Layout from "./components/layout/Layout";
import {
  Home,
  Products,
  ProductDetails,
  Cart,
  Checkout,
  VisualSearch,
  AIStylist,
  AdminProducts,
  Orders,
  Profile,
  Search,
  Wishlist,
} from "./pages/StorePages";
import AuthPage from "./pages/AuthPage";
import ComparePage from "./pages/ComparePage";
import { LoadingState } from "./components/feedback/ApiFeedback";

function AccessDenied() {
  return <section className="simple-page"><p className="eyebrow">ACCOUNT ACCESS</p><h1>Access unavailable.</h1><p className="muted">Your current account does not include the role required for this page.</p><Link className="primary" to="/">Return to the shop</Link></section>;
}

function hasRole(user, requiredRole) {
  const roles = [...(Array.isArray(user?.roles) ? user.roles : []), user?.role].filter(Boolean);
  return roles.some((role) => String(role).toLowerCase() === requiredRole.toLowerCase());
}

function ProtectedRoute({ children, requiredRole }) {
  const { user, status, sessionError } = useAuth();
  const location = useLocation();
  if (status === "checking") return <section className="simple-page"><LoadingState label="Checking your session…" /></section>;
  if (!user) return <Navigate to="/login" replace state={{ from: location, sessionError: sessionError || undefined }} />;
  if (requiredRole && !hasRole(user, requiredRole)) return <AccessDenied />;
  return children;
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<AuthPage initialMode="login" />} />
      <Route path="/register" element={<AuthPage initialMode="register" />} />
      <Route element={<Layout />}>
        <Route path="/" element={<Home />} />
        <Route path="/products" element={<Products />} />
        <Route path="/products/:id" element={<ProductDetails />} />
        <Route path="/search" element={<Search />} />
        <Route path="/cart" element={<Cart />} />
        <Route path="/wishlist" element={<Wishlist />} />
        <Route path="/compare" element={<ComparePage />} />
        <Route path="/checkout" element={<ProtectedRoute><Checkout /></ProtectedRoute>} />
        <Route path="/orders" element={<ProtectedRoute><Orders /></ProtectedRoute>} />
        <Route path="/profile" element={<ProtectedRoute><Profile /></ProtectedRoute>} />
        <Route path="/visual-search" element={<VisualSearch />} />
        <Route path="/ai-stylist" element={<AIStylist />} />
        <Route path="/admin/products" element={<ProtectedRoute requiredRole="admin"><AdminProducts /></ProtectedRoute>} />
      </Route>
    </Routes>
  );
}
