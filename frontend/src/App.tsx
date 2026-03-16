import { AuthenticatedTemplate, UnauthenticatedTemplate } from "@azure/msal-react";
import { useAuth } from "./auth";
import ChatView from "./components/ChatView";
import LoginPage from "./components/LoginPage";

export default function App() {
  const { getUserInfo, logout } = useAuth();
  const user = getUserInfo();

  return (
    <>
      <AuthenticatedTemplate>
        <ChatView
          userName={user?.name ?? "User"}
          userEmail={user?.email ?? ""}
          onLogout={logout}
        />
      </AuthenticatedTemplate>
      <UnauthenticatedTemplate>
        <LoginPage />
      </UnauthenticatedTemplate>
    </>
  );
}
