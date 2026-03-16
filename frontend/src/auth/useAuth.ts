import { useMsal } from "@azure/msal-react";
import type { AccountInfo } from "@azure/msal-browser";
import { loginRequest } from "./msalConfig";

export function useAuth() {
  const { instance, accounts } = useMsal();

  const account: AccountInfo | null = accounts[0] ?? null;

  const login = async () => {
    await instance.loginPopup(loginRequest);
  };

  const logout = async () => {
    await instance.logoutPopup();
  };

  const getUserInfo = () => {
    if (!account) return null;
    return {
      id: account.localAccountId,
      name: account.name ?? "User",
      email: account.username ?? "",
    };
  };

  return { account, login, logout, getUserInfo, isAuthenticated: !!account };
}
