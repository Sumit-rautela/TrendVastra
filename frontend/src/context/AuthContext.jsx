import { createContext, useContext, useEffect, useRef, useState } from "react";
import { authApi } from "../services/authApi";

const AuthContext = createContext(null);
export const useAuth = () => useContext(AuthContext);

function readStoredToken() {
  try { return localStorage.getItem("tv-token"); }
  catch { return null; }
}

function removeStoredToken() {
  try {
    localStorage.removeItem("tv-token");
    localStorage.removeItem("tv-user");
  } catch { /* Storage may be disabled; in-memory auth is still cleared. */ }
}

export function AuthProvider({ children, sessionValidator }) {
  const [user, setUser] = useState(null);
  const [status, setStatus] = useState("checking");
  const [sessionError, setSessionError] = useState("");
  const operationRef = useRef(0);

  useEffect(() => {
    let active = true;
    const operation = ++operationRef.current;
    const token = readStoredToken();
    if (!token) {
      setUser(null);
      setStatus("anonymous");
      setSessionError("");
      return () => { active = false; };
    }

    if (typeof sessionValidator !== "function") {
      // A stored user/token alone is not session validation. A validator can
      // be injected after the backend team agrees on the actual mechanism.
      setUser(null);
      setStatus("anonymous");
      setSessionError("Saved sessions cannot be restored until session validation is configured. Please sign in again.");
      return () => { active = false; };
    }

    setStatus("checking");
    setSessionError("");
    Promise.resolve()
      .then(() => sessionValidator(token))
      .then((response) => {
        const validatedUser = response?.user || response;
        if (!validatedUser || typeof validatedUser !== "object") throw new Error("Session validation returned no user.");
        if (active && operationRef.current === operation) {
          setUser(validatedUser);
          setStatus("authenticated");
        }
      })
      .catch((validationError) => {
        if (!active || operationRef.current !== operation) return;
        // Only a definitive unauthorized response proves this token is invalid.
        // Network failures and server errors must not destroy a recoverable session.
        if (validationError?.status === 401) removeStoredToken();
        setUser(null);
        setStatus("anonymous");
        setSessionError(validationError?.status === 401
          ? "Your saved session has expired or is no longer valid. Please sign in again."
          : "We could not check your saved session. Please try signing in again when the service is available.");
      });

    return () => { active = false; };
  }, [sessionValidator]);

  useEffect(() => {
    const handleInvalidSession = () => {
      operationRef.current += 1;
      removeStoredToken();
      setUser(null);
      setStatus("anonymous");
      setSessionError("Your session expired or is no longer valid. Please sign in again.");
    };
    window.addEventListener("trendvastra:session-invalid", handleInvalidSession);
    return () => window.removeEventListener("trendvastra:session-invalid", handleInvalidSession);
  }, []);

  const authenticate = async (mode, payload) => {
    const operation = ++operationRef.current;
    const response = await authApi[mode](payload);
    if (!response || (!response.user && !response.token)) {
      throw new Error("Authentication response was incomplete. Please try again.");
    }
    if (operationRef.current !== operation) throw new Error("Authentication was interrupted. Please try again.");
    const next = response.user || { name: payload.name || payload.email.split("@")[0], email: payload.email };
    setUser(next);
    setStatus("authenticated");
    setSessionError("");
    try {
      localStorage.removeItem("tv-user");
      if (response.token) localStorage.setItem("tv-token", response.token);
    } catch { /* Current in-memory session remains usable until reload. */ }
    return next;
  };

  const logout = () => {
    operationRef.current += 1;
    setUser(null);
    setStatus("anonymous");
    setSessionError("");
    removeStoredToken();
  };

  return <AuthContext.Provider value={{ user, status, sessionError, authenticate, logout }}>{children}</AuthContext.Provider>;
}
