import { Link } from "react-router-dom";

export function LoadingState({ label = "Loading…", compact = false }) {
  return <div className={`api-state api-state-loading ${compact ? "compact" : ""}`} role="status" aria-live="polite"><span className="api-spinner" aria-hidden="true" />{label}</div>;
}

export function ErrorState({ title = "Something went wrong", message, onRetry, compact = false }) {
  return <section className={`api-state api-state-error ${compact ? "compact" : ""}`} role="alert"><strong>{title}</strong><p>{message || "Please try again."}</p>{onRetry && <button type="button" className="api-retry" onClick={onRetry}>Try again</button>}</section>;
}

export function SuccessState({ title = "Done", message }) {
  return <section className="api-state api-state-success" role="status" aria-live="polite"><strong>{title}</strong><p>{message}</p></section>;
}

export function EmptyState({ title = "Nothing here yet", message, action, to = "/products" }) {
  return <section className="api-state api-state-empty"><strong>{title}</strong>{message && <p>{message}</p>}{action && <Link className="primary" to={to}>{action}</Link>}</section>;
}

export function ProductSkeletons({ count = 4 }) {
  return <div className="api-skeleton-grid" role="status" aria-label="Loading products">{Array.from({ length: count }, (_, index) => <div className="api-skeleton-card" key={index}><span /><i /><i /></div>)}</div>;
}

export function UnauthorizedState({ message = "Your session may need attention." }) {
  return <section className="api-state api-state-error" role="alert"><strong>Sign-in required</strong><p>{message}</p><Link className="api-retry" to="/login">Sign in</Link></section>;
}
