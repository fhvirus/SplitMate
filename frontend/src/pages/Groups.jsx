import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { friendGroupIds, isFriendGroup, rememberFriendGroup } from "../format";

export default function Groups() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const [groups, setGroups] = useState([]);
  const [membersByGroup, setMembersByGroup] = useState({});
  const [currencies, setCurrencies] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [adding, setAdding] = useState(null); // "friend" | "group" | null

  const friendIds = friendGroupIds();
  const friends = groups.filter((g) => isFriendGroup(g, friendIds));
  const bigger = groups.filter((g) => !isFriendGroup(g, friendIds));

  function load() {
    setError("");
    setLoading(true);
    api("/groups")
      .then(async (rows) => {
        setGroups(rows);
        const pair = rows.filter((g) => isFriendGroup(g, friendGroupIds()));
        const entries = await Promise.all(pair.map(async (g) => {
          try {
            return [g.group_id, await api(`/groups/${g.group_id}/members`)];
          } catch {
            return [g.group_id, []];
          }
        }));
        setMembersByGroup(Object.fromEntries(entries));
      })
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }

  useEffect(() => {
    load();
    api("/currencies").then(setCurrencies).catch(() => {});
  }, []);

  return (
    <>
      <h1>Home</h1>
      {error && <p className="error">{error}</p>}

      <section className="section">
        <div className="section-head">
          <h2>Friends</h2>
          <button type="button" onClick={() => setAdding(adding === "friend" ? null : "friend")}>Add friend</button>
        </div>
        <p className="muted">A friend is a group of two people. Share the group ID on their page so they can join.</p>
        {adding === "friend" && (
          <CreateForm
            kind="friend"
            currencies={currencies}
            onCancel={() => setAdding(null)}
            onCreated={(g) => {
              rememberFriendGroup(g.group_id);
              navigate(`/groups/${g.group_id}`);
            }}
          />
        )}
        {loading ? (
          <p className="muted">Loading…</p>
        ) : friends.length === 0 ? (
          <p className="muted">No friends yet.</p>
        ) : null}
        <ul className="list">
          {friends.map((g) => {
            const members = membersByGroup[g.group_id] || [];
            const other = members.find((m) => !m.left_at && m.user_id !== user.user_id);
            const label = other ? other.user_name : g.group_name;
            return (
              <li key={g.group_id} className="card row">
                <Link to={`/groups/${g.group_id}`}>{label}</Link>
                <span className="muted">
                  {other ? g.group_name : "Waiting for them to join"} · {g.base_currency}
                </span>
              </li>
            );
          })}
        </ul>
      </section>

      <section className="section">
        <div className="section-head">
          <h2>Groups</h2>
          <button type="button" onClick={() => setAdding(adding === "group" ? null : "group")}>Add group</button>
        </div>
        <p className="muted">Three or more people. A group of exactly two is listed under Friends.</p>
        {adding === "group" && (
          <CreateForm
            kind="group"
            currencies={currencies}
            onCancel={() => setAdding(null)}
            onCreated={(g) => navigate(`/groups/${g.group_id}`)}
          />
        )}
        {loading ? (
          <p className="muted">Loading…</p>
        ) : bigger.length === 0 ? (
          <p className="muted">No groups yet.</p>
        ) : null}
        <ul className="list">
          {bigger.map((g) => (
            <li key={g.group_id} className="card row">
              <Link to={`/groups/${g.group_id}`}>{g.group_name}</Link>
              <span className="muted">
                {g.member_count} {g.member_count === 1 ? "member" : "members"} · {g.base_currency}
                {" · "}{g.settlement_mode === "original" ? "original debts" : "simplified net"}
              </span>
            </li>
          ))}
        </ul>
      </section>

      <JoinForm />
    </>
  );
}

function CreateForm({ kind, currencies, onCreated, onCancel }) {
  const [groupName, setGroupName] = useState("");
  const [baseCurrency, setBaseCurrency] = useState("TWD");
  const [settlementMode, setSettlementMode] = useState("original");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const created = await api("/groups", {
        method: "POST",
        body: {
          group_name: groupName.trim(),
          base_currency: baseCurrency,
          settlement_mode: kind === "friend" ? "original" : settlementMode,
        },
      });
      onCreated(created);
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  return (
    <form className="card stack" onSubmit={submit}>
      <h2>{kind === "friend" ? "New friend" : "New group"}</h2>
      <div className="form-grid">
        <label>
          {kind === "friend" ? "Name" : "Group name"}
          <input value={groupName} onChange={(e) => setGroupName(e.target.value)} maxLength={50} required />
        </label>
        <label>
          Standard currency
          <select value={baseCurrency} onChange={(e) => setBaseCurrency(e.target.value)}>
            {(currencies.length > 0 ? currencies : [{ code: "TWD" }]).map((c) => (
              <option key={c.code} value={c.code}>{c.code}</option>
            ))}
          </select>
        </label>
        {kind === "group" && (
          <label>
            Settlement
            <select value={settlementMode} onChange={(e) => setSettlementMode(e.target.value)}>
              <option value="original">Original debts</option>
              <option value="simplified">Simplified net</option>
            </select>
          </label>
        )}
      </div>
      {error && <p className="error">{error}</p>}
      <div className="row">
        <button type="submit" disabled={busy}>{busy ? "Saving…" : "Create"}</button>
        <button type="button" className="secondary" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}

function JoinForm() {
  const [joinId, setJoinId] = useState("");
  const [joinError, setJoinError] = useState("");
  const navigate = useNavigate();

  async function join(e) {
    e.preventDefault();
    setJoinError("");
    const id = joinId.trim();
    try {
      await api(`/groups/${encodeURIComponent(id)}/members/me`, { method: "POST" });
      navigate(`/groups/${id}`);
    } catch (err) {
      setJoinError(err.status === 422 ? "That doesn't look like a group ID." : err.message);
    }
  }

  return (
    <form className="card" onSubmit={join}>
      <h2>Join with a group ID</h2>
      <p className="muted">Friends and groups use the same ID. Ask a member for the ID on their page.</p>
      <div className="row">
        <input placeholder="Group ID" value={joinId} onChange={(e) => setJoinId(e.target.value)} required />
        <button type="submit">Join</button>
      </div>
      {joinError && <p className="error">{joinError}</p>}
    </form>
  );
}
