import { useState, useEffect } from "react";

interface SwaClientPrincipal {
  identityProvider: string;
  userId: string;
  userDetails: string;
  userRoles: string[];
  claims: { typ: string; val: string }[];
}

interface UserInfo {
  id: string;
  name: string;
  email: string;
}

export function useAuth() {
  const [user, setUser] = useState<UserInfo | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    // In local dev, skip SWA auth and use a mock user
    if (import.meta.env.DEV) {
      setUser({ id: "dev-user", name: "Dev User", email: "dev@microsoft.com" });
      setLoading(false);
      return;
    }

    fetch("/.auth/me")
      .then((res) => res.json())
      .then((data) => {
        const principal: SwaClientPrincipal | null =
          data.clientPrincipal ?? null;
        if (principal) {
          const email =
            principal.claims?.find(
              (c) =>
                c.typ === "preferred_username" ||
                c.typ ===
                  "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/emailaddress"
            )?.val ?? principal.userDetails;
          const name =
            principal.claims?.find((c) => c.typ === "name")?.val ??
            principal.userDetails;
          setUser({ id: principal.userId, name, email });
        }
      })
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  const login = () => {
    window.location.href = "/.auth/login/aad";
  };

  const logout = () => {
    window.location.href = "/.auth/logout";
  };

  const getUserInfo = () => user;

  return { account: user, login, logout, getUserInfo, isAuthenticated: !!user, loading };
}
