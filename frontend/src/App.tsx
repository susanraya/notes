import { NavLink, Navigate, Outlet, Route, Routes } from "react-router-dom";

import { Icons } from "@/lib/icons";
import Register from "@/screens/Register";
import SignIn from "@/screens/SignIn";
import Notes from "@/screens/Notes";
import NoteDetail from "@/screens/NoteDetail";
import { useNavigate } from "@/lib/navigate";
import { api } from "@/api/client";
import { clearSessionToken } from "@/lib/api";

const navLinkClass = ({ isActive }: { isActive: boolean }) =>
  [
    "flex items-center gap-2 rounded-[var(--brand-radius)] px-3 py-2 text-sm font-medium transition-colors",
    isActive ? "bg-[var(--brand-hover)] text-[var(--brand-fg)]" : "text-[var(--brand-fg-muted)]",
  ].join(" ");

// The app's menu, drawn around every screen except the ones routed outside it below.
function AppShellLayout() {
  const navigate = useNavigate();

  // AC-007: ending the session on the server, clearing it locally and sending the
  // user back to Sign in with the signed-out message, whatever the server says.
  const handleSignOut = async () => {
    await api.POST("/auth/logout", {});
    clearSessionToken();
    navigate("sign-in", { state: { reason: "signed-out" } });
  };

  return (
    <div className="flex min-h-screen flex-col">
      <header
        className="border-b"
        style={{
          backgroundColor: "var(--brand-surface)",
          borderColor: "var(--brand-border)",
        }}
      >
        <div className="flex items-center gap-6 px-6 py-2">
          <p
            className="shrink-0 text-sm font-semibold"
            style={{ fontFamily: "var(--brand-font-heading)" }}
          >
            {"Notes"}
          </p>
          <nav aria-label="App menu" className="flex flex-wrap items-center gap-1">
            <NavLink to="/notes" className={navLinkClass}>
              <Icons.Home size={16} />
              {"My notes"}
            </NavLink>
            <button
              type="button"
              data-testid="sign-out-btn"
              onClick={handleSignOut}
              className={navLinkClass({ isActive: false })}
            >
              <Icons.User size={16} />
              {"Sign out"}
            </button>
          </nav>
        </div>
      </header>
      <main className="flex-1 overflow-auto">
        <Outlet />
      </main>
    </div>
  );
}

export default function App() {
  return (
    <Routes>
      <Route element={<AppShellLayout />}>
        <Route path="/notes" element={<Notes />} />
        <Route path="/note-detail" element={<NoteDetail />} />
      </Route>
      <Route path="/register" element={<Register />} />
      <Route path="/sign-in" element={<SignIn />} />
      <Route path="*" element={<Navigate to="/register" replace />} />
    </Routes>
  );
}
