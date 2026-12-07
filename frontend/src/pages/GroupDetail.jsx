import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { api } from "../api";

// Sections still to build. Each one calls an endpoint that currently returns 501.
const TODO_SECTIONS = [
  ["Expenses", "expenses"],
  ["Balances", "balances"],
  ["Suggested repayments", "suggestions"],
  ["Repayments", "repayments"],
  ["History", "history"],
];

export default function GroupDetail() {
  const { groupId } = useParams();
  const [group, setGroup] = useState(null);
  const [members, setMembers] = useState([]);
  const [error, setError] = useState("");

  useEffect(() => {
    api(`/groups/${groupId}`).then(setGroup).catch((e) => setError(e.message));
    api(`/groups/${groupId}/members`).then(setMembers).catch(() => {});
  }, [groupId]);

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
        <h2>Members</h2>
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
