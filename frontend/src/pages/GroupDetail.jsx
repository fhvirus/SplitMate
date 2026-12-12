import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import NotFound from "./NotFound";

// Sections still to build. Their endpoints are ready (shapes: backend/tests/test_spec_*.py); only the UI is missing.
const TODO_SECTIONS = [
  ["Expenses", "expenses"],
  ["Balances", "balances"],
  ["Suggested repayments", "suggestions"],
  ["Repayments", "repayments"],
  ["History", "history"],
];

export default function GroupDetail() {
  const { groupId } = useParams();
  const navigate = useNavigate();
  const [group, setGroup] = useState(null);
  const [members, setMembers] = useState([]);
  const [error, setError] = useState("");
  const [notFound, setNotFound] = useState(false);

  useEffect(() => {
    setGroup(null); setError(""); setNotFound(false);
    api(`/groups/${groupId}`).then(setGroup).catch((e) => {
      // 404: no such group or not a member; 422: the id isn't a valid UUID
      if (e.status === 404 || e.status === 422) setNotFound(true);
      else setError(e.message);
    });
    api(`/groups/${groupId}/members`).then(setMembers).catch(() => {});
  }, [groupId]);

  async function leave() {
    if (!window.confirm("Leave this group? Your records stay; you can re-join with the Group ID.")) return;
    try {
      await api(`/groups/${groupId}/members/me`, { method: "DELETE" });
      navigate("/");
    } catch (err) {
      window.alert(err.message);  // e.g. unsettled balance: stay on the page
    }
  }

  if (notFound) return <NotFound what="group" />;
  if (error) return <p className="error">{error}</p>;
  if (!group) return <p className="muted">Loading…</p>;

  return (
    <>
      <h1>{group.group_name}</h1>
      <p className="muted">
        Base currency {group.base_currency} · {group.settlement_mode === "original" ? "原始債權" : "簡化淨額"} ·
        Group ID <code>{group.group_id}</code>
      </p>

      <section className="card">
        <div className="row">
          <h2>Members</h2>
          <button className="link" onClick={leave}>Leave group</button>
        </div>
        <ul>
          {members.map((m) => (
            <li key={m.user_id}>{m.user_name}{m.left_at && <span className="muted"> (left)</span>}</li>
          ))}
        </ul>
      </section>

      {TODO_SECTIONS.map(([title, path]) => (
        <section key={path} className="card todo">
          <h2>{title}</h2>
          <p className="muted">TODO: <code>GET /api/groups/{"{id}"}/{path}</code></p>
        </section>
      ))}
    </>
  );
}
