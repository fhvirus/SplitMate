import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api";

export default function Groups() {
  const [groups, setGroups] = useState([]);
  const [currencies, setCurrencies] = useState([]);
  const [form, setForm] = useState({ group_name: "", base_currency: "TWD", settlement_mode: "original" });
  const [error, setError] = useState("");

  const load = () => api("/groups").then(setGroups).catch((e) => setError(e.message));

  useEffect(() => {
    load();
    api("/currencies").then(setCurrencies);
  }, []);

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
      setJoinError(err.status === 422 ? "That doesn't look like a Group ID." : err.message);
    }
  }

  async function create(e) {
    e.preventDefault();
    setError("");
    try {
      await api("/groups", { method: "POST", body: form });
      setForm({ ...form, group_name: "" });
      load();
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <>
      <h1>My groups</h1>
      {groups.length === 0 && <p className="muted">No groups yet.</p>}
      <ul className="list">
        {groups.map((g) => (
          <li key={g.group_id} className="card row">
            <Link to={`/groups/${g.group_id}`}>{g.group_name}</Link>
            <span className="muted">
              {g.member_count} members · {g.base_currency} · {g.settlement_mode === "original" ? "原始債權" : "簡化淨額"}
            </span>
          </li>
        ))}
      </ul>

      <form className="card" onSubmit={create}>
        <h2>New group</h2>
        <div className="row">
          <input placeholder="Group name" value={form.group_name}
                 onChange={(e) => setForm({ ...form, group_name: e.target.value })} required />
          <select value={form.base_currency} onChange={(e) => setForm({ ...form, base_currency: e.target.value })}>
            {currencies.map((c) => <option key={c.code} value={c.code}>{c.code}</option>)}
          </select>
          <select value={form.settlement_mode} onChange={(e) => setForm({ ...form, settlement_mode: e.target.value })}>
            <option value="original">原始債權</option>
            <option value="simplified">簡化淨額</option>
          </select>
          <button type="submit">Create</button>
        </div>
        {error && <p className="error">{error}</p>}
      </form>
      <form className="card" onSubmit={join}>
        <h2>Join a group</h2>
        <p className="muted">Ask a member for the Group ID shown on the group's page.</p>
        <div className="row">
          <input placeholder="Group ID" value={joinId} onChange={(e) => setJoinId(e.target.value)} required />
          <button type="submit">Join</button>
        </div>
        {joinError && <p className="error">{joinError}</p>}
      </form>
    </>
  );
}
