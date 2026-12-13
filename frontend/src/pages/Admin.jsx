// Operator (業務經營者) pages. Backend routes: backend/app/routers/admin.py.
import { useEffect, useState } from "react";
import { api } from "../api";
import { money, today } from "../format";

export default function Admin() {
  const [error, setError] = useState("");
  const [tick, setTick] = useState(0);
  const reload = () => setTick((t) => t + 1);

  // Every action: clear the old error, run, reload on success, show the API's detail on failure.
  const run = (fn) => async (...args) => {
    setError("");
    try {
      await fn(...args);
      reload();
      return true;
    } catch (err) {
      setError(err.message);
      return false;
    }
  };

  return (
    <>
      <h1>Operator</h1>
      {error && <p className="error">{error}</p>}
      <Overview tick={tick} />
      <Users tick={tick} run={run} />
      <Currencies tick={tick} run={run} />
      <Rates run={run} />
      <Categories tick={tick} run={run} />
    </>
  );
}

function Overview({ tick }) {
  const [r, setR] = useState(null);
  useEffect(() => { api("/admin/reports/overview").then(setR).catch(() => setR(null)); }, [tick]);
  if (!r) return null;
  return (
    <section className="card">
      <h2>Overview</h2>
      <div className="form-grid">
        <Stat title="Users" rows={r.users.map((u) => [u.status, u.n])} />
        <Stat title="Groups" rows={r.groups.map((g) => [`${g.settlement_mode} (active 30 days: ${g.active_30d})`, g.n])} />
        <Stat title="Expenses per currency" rows={r.volume.map((v) => [v.currency, `${v.expenses} · ${money(v.total)}`])} />
        <Stat title="Top categories" rows={r.top_categories.slice(0, 5).map((c) => [c.name, c.expenses])} />
      </div>
    </section>
  );
}

function Stat({ title, rows }) {
  return (
    <div>
      <div className="muted small">{title}</div>
      {rows.length === 0 ? <div className="muted">—</div> : (
        <ul className="people">
          {rows.map(([k, v]) => <li key={k}>{k}: <span className="num">{v}</span></li>)}
        </ul>
      )}
    </div>
  );
}

function Users({ tick, run }) {
  const [q, setQ] = useState("");
  const [users, setUsers] = useState([]);
  const search = () => api(`/admin/users?limit=50${q ? `&q=${encodeURIComponent(q)}` : ""}`).then(setUsers).catch(() => {});
  useEffect(() => { search(); }, [tick]);  // eslint-disable-line react-hooks/exhaustive-deps

  const setStatus = run((id, status) => api(`/admin/users/${id}/status`, { method: "PATCH", body: { status } }));

  return (
    <section className="card">
      <div className="section-head">
        <h2>Users</h2>
        <form className="row" onSubmit={(e) => { e.preventDefault(); search(); }}>
          <input placeholder="Name or email" value={q} onChange={(e) => setQ(e.target.value)} />
          <button type="submit" className="secondary">Search</button>
        </form>
      </div>
      <div className="table-wrap">
        <table className="grid">
          <thead><tr><th>ID</th><th>Name</th><th>Email</th><th>Role</th><th>Status</th><th /></tr></thead>
          <tbody>
            {users.map((u) => (
              <tr key={u.user_id} className={u.status !== "active" ? "deleted" : undefined}>
                <td className="num">{u.user_id}</td>
                <td>{u.user_name}</td>
                <td>{u.email}</td>
                <td>{u.role}</td>
                <td>{u.status}</td>
                <td className="nowrap">
                  {u.role !== "operator" && u.status === "active" && (
                    <button type="button" className="link" onClick={() => setStatus(u.user_id, "suspended")}>Suspend</button>
                  )}
                  {u.status === "suspended" && (
                    <button type="button" className="link" onClick={() => setStatus(u.user_id, "active")}>Reactivate</button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {users.length === 50 && <p className="muted small">Showing the first 50. Search to narrow down.</p>}
    </section>
  );
}

function Currencies({ tick, run }) {
  const [rows, setRows] = useState([]);
  const [form, setForm] = useState({ code: "", name: "", minor_unit: 2 });
  useEffect(() => { api("/admin/currencies").then(setRows).catch(() => {}); }, [tick]);

  const toggle = run((c) => api(`/admin/currencies/${c.code}`, { method: "PATCH", body: { is_active: !c.is_active } }));
  const add = run(() => api("/admin/currencies", {
    method: "POST", body: { ...form, code: form.code.trim().toUpperCase(), minor_unit: Number(form.minor_unit) },
  }));

  return (
    <section className="card">
      <h2>Currencies</h2>
      <p className="muted small">A deactivated currency stays on old records but can't be chosen for new ones.</p>
      <div className="table-wrap">
        <table className="grid">
          <thead><tr><th>Code</th><th>Name</th><th>Decimals</th><th>Status</th><th /></tr></thead>
          <tbody>
            {rows.map((c) => (
              <tr key={c.code} className={c.is_active ? undefined : "deleted"}>
                <td className="num">{c.code}</td>
                <td>{c.name}</td>
                <td className="num">{c.minor_unit}</td>
                <td>{c.is_active ? "active" : "inactive"}</td>
                <td>
                  <button type="button" className="link" onClick={() => toggle(c)}>
                    {c.is_active ? "Deactivate" : "Activate"}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <form className="form-grid" onSubmit={async (e) => {
        e.preventDefault();
        if (await add()) setForm({ code: "", name: "", minor_unit: 2 });
      }}>
        <label>Code<input value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} maxLength={3} placeholder="VND" required /></label>
        <label>Name<input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} maxLength={50} required /></label>
        <label>
          Decimals
          <select value={form.minor_unit} onChange={(e) => setForm({ ...form, minor_unit: e.target.value })}>
            {[0, 1, 2].map((n) => <option key={n} value={n}>{n}</option>)}
          </select>
        </label>
        <button type="submit">Add currency</button>
      </form>
    </section>
  );
}

function Rates({ run }) {
  const empty = { base_code: "USD", quote_code: "TWD", rate_date: today(), rate: "" };
  const [form, setForm] = useState(empty);
  const [saved, setSaved] = useState("");
  const add = run(() => api("/admin/rates", { method: "POST", body: { ...form, source: "manual" } }));

  return (
    <section className="card">
      <h2>Exchange rates</h2>
      <p className="muted small">
        Add a rate, or correct the stored one: a rate for the same pair and day replaces it. 1 base = rate × quote.
      </p>
      <form className="form-grid" onSubmit={async (e) => {
        e.preventDefault();
        setSaved("");
        if (await add()) { setSaved(`Saved: 1 ${form.base_code} = ${form.rate} ${form.quote_code} on ${form.rate_date}`); setForm(empty); }
      }}>
        <label>Base<input value={form.base_code} onChange={(e) => setForm({ ...form, base_code: e.target.value.toUpperCase() })} maxLength={3} required /></label>
        <label>Quote<input value={form.quote_code} onChange={(e) => setForm({ ...form, quote_code: e.target.value.toUpperCase() })} maxLength={3} required /></label>
        <label>Date<input type="date" value={form.rate_date} onChange={(e) => setForm({ ...form, rate_date: e.target.value })} required /></label>
        <label>Rate<input value={form.rate} onChange={(e) => setForm({ ...form, rate: e.target.value })} inputMode="decimal" required /></label>
        <button type="submit">Save rate</button>
      </form>
      {saved && <p className="muted small">{saved}</p>}
    </section>
  );
}

function Categories({ tick, run }) {
  const [rows, setRows] = useState([]);
  const [name, setName] = useState("");
  useEffect(() => { api("/categories").then(setRows).catch(() => {}); }, [tick]);
  const add = run(() => api("/admin/categories", { method: "POST", body: { name: name.trim() } }));

  return (
    <section className="card">
      <h2>Categories</h2>
      <p>{rows.map((c) => <span key={c.category_id} className="tag">{c.name}</span>)}</p>
      <form className="row start" onSubmit={async (e) => {
        e.preventDefault();
        if (await add()) setName("");
      }}>
        <input placeholder="New category" value={name} onChange={(e) => setName(e.target.value)} maxLength={30} required />
        <button type="submit">Add category</button>
      </form>
    </section>
  );
}
