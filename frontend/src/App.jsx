import { Link, Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./auth";
import Admin from "./pages/Admin";
import GroupDetail from "./pages/GroupDetail";
import Groups from "./pages/Groups";
import Login from "./pages/Login";
import NotFound from "./pages/NotFound";
import Register from "./pages/Register";

function RequireAuth({ children, operator = false }) {
  const { user, loading } = useAuth();
  if (loading) return <p className="muted">Loading…</p>;
  if (!user) return <Navigate to="/login" replace />;
  if (operator && user.role !== "operator") return <Navigate to="/" replace />;
  return children;
}

export default function App() {
  const { user, logout } = useAuth();
  return (
    <>
      <header className="topbar">
        <Link to="/" className="brand">SplitMate</Link>
        {user && (
          <nav>
            <Link to="/">Groups</Link>
            {user.role === "operator" && <Link to="/admin">Operator</Link>}
            <span className="muted">{user.user_name}</span>
            <button className="link" onClick={logout}>Log out</button>
          </nav>
        )}
      </header>
      <main>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route path="/register" element={<Register />} />
          <Route path="/" element={<RequireAuth><Groups /></RequireAuth>} />
          <Route path="/groups/:groupId" element={<RequireAuth><GroupDetail /></RequireAuth>} />
          <Route path="/admin" element={<RequireAuth operator><Admin /></RequireAuth>} />
          <Route path="*" element={<NotFound />} />
        </Routes>
      </main>
    </>
  );
}
