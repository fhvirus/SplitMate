// Group history: who changed what, newest first (GET /groups/{id}/history, audit_logs, proposal 1.2.4).
import { useEffect, useState } from "react";
import { api } from "../api";

const PAGE = 50;

export default function GroupHistory({ groupId, tick }) {
  const [rows, setRows] = useState([]);
  const [more, setMore] = useState(false);

  const load = (offset) => api(`/groups/${groupId}/history?limit=${PAGE}&offset=${offset}`).then((page) => {
    setRows((old) => (offset === 0 ? page : [...old, ...page]));
    setMore(page.length === PAGE);
  }).catch(() => {});

  useEffect(() => { load(0); }, [groupId, tick]);  // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <section className="card">
      <h2>History</h2>
      {rows.length === 0 ? <p className="muted">No changes yet.</p> : (
        <ul className="history">
          {rows.map((h) => (
            <li key={h.log_id}>
              <span className="muted small nowrap">{formatTime(h.acted_at)}</span>{" "}
              <strong>{h.actor_name}</strong> {describe(h)}
            </li>
          ))}
        </ul>
      )}
      {more && <button type="button" className="link" onClick={() => load(rows.length)}>Show older</button>}
    </section>
  );
}

function formatTime(iso) {
  const d = new Date(iso);
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getMonth() + 1}/${d.getDate()} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

// One readable line per audit row. `summary` is what the backend saved with it (write_audit).
function describe({ entity_type: type, entity_id: id, action, summary }) {
  const s = summary || {};
  const amount = s.amount != null ? ` ${s.amount} ${s.currency ?? ""}`.trimEnd() : "";
  const changed = s.changed?.length ? ` (${s.changed.join(", ")})` : "";
  switch (`${type}/${action}`) {
    case "group/create": return "created the group";
    case "group/switch": return "switched the group to simplified mode";
    case "member/join": return "joined the group";
    case "member/leave": return "left the group";
    case "expense/create": return `added debt record "${s.title ?? `#${id}`}"${amount}`;
    case "expense/update": return `edited debt record #${id}${changed}`;
    case "expense/delete": return `deleted debt record "${s.title ?? `#${id}`}"`;
    case "repayment/create": return `added payoff #${id}${amount}`;
    case "repayment/update": return `edited payoff #${id}${changed}`;
    case "repayment/delete": return `deleted payoff #${id}${s.amount != null ? ` ${s.amount}` : ""}`;
    case "exchange/create": return `added exchange ${s.from_amount} ${s.from_currency} → ${s.to_amount} ${s.to_currency}`;
    case "exchange/delete": return `deleted exchange #${id}`;
    default: return `${action} ${type} #${id}`;
  }
}
