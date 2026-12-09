import { createContext, useContext, useEffect, useRef, useState } from "react";
import { authApi } from "../services/authApi";

const AuthContext = createContext(null);
export const useAuth = () => useContext(AuthContext);

function clearLegacyAuthStorage() {
  try {
    localStorage.removeItem("tv-token");
    localStorage.removeItem("tv-user");
  } catch { /* Storage may be disabled; in-memory auth is still cleared. */ }
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [status, setStatus] = useState("checking");
  const [sessionError, setSessionError] = useState("");
  const operationRef = useRef(0);

  useEffect(() => {
    let active = true;
    const operation = ++operationRef.current;
    clearLegacyAuthStorage();
    setStatus("checking");
    setSessionError("");
    Promise.resolve()
      .then(() => authApi.getMe())
      .then((response) => {
        const validatedUser = response?.user;
        if (!validatedUser || typeof validatedUser !== "object") throw new Error("Session validation returned no user.");
        if (active && operationRef.current === operation) {
          setUser(validatedUser);
          setStatus("authenticated");
        }
      })
      .catch((validationError) => {
        if (!active || operationRef.current !== operation) return;
        setUser(null);
        setStatus("anonymous");
        setSessionError(validationError?.status === 401
          ? ""
          : "We could not check your session. Please try signing in again when the service is available.");
      });

    return () => { active = false; };
  }, []);

  useEffect(() => {
    const handleInvalidSession = () => {
      operationRef.current += 1;
      clearLegacyAuthStorage();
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
    if (!response?.user) {
      throw new Error("Authentication response was incomplete. Please try again.");
    }
    if (operationRef.current !== operation) throw new Error("Authentication was interrupted. Please try again.");
    const next = response.user;
    setUser(next);
    setStatus("authenticated");
    setSessionError("");
    clearLegacyAuthStorage();
    return next;
  };

  const logout = async () => {
    const operation = ++operationRef.current;
    await authApi.logout();
    if (operationRef.current !== operation) return;
    clearLegacyAuthStorage();
    setUser(null);
    setStatus("anonymous");
    setSessionError("");
  };

  return <AuthContext.Provider value={{ user, status, sessionError, authenticate, logout }}>{children}</AuthContext.Provider>;
}
