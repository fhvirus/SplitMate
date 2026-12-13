import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import {
  absMoney, friendGroupIds, fromMinor, isFriendGroup, isNegative, isZero,
  money, nameOf, parseMoney, parseWeight, today, toMinor,
} from "../format";
import NotFound from "./NotFound";
import GroupHistory from "./GroupHistory";

export default function GroupDetail() {
  const { groupId } = useParams();
  const navigate = useNavigate();
  const { user } = useAuth();
  const [group, setGroup] = useState(null);
  const [members, setMembers] = useState([]);
  const [expenses, setExpenses] = useState([]);
  const [openDebts, setOpenDebts] = useState([]);
  const [repayments, setRepayments] = useState([]);
  const [balances, setBalances] = useState(null);
  const [suggestions, setSuggestions] = useState([]);
  const [currencies, setCurrencies] = useState([]);
  const [categories, setCategories] = useState([]);
  const [showDeleted, setShowDeleted] = useState(true);
  const [prefillPayoff, setPrefillPayoff] = useState(null);
  const [actionError, setActionError] = useState("");
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState("");
  const [notFound, setNotFound] = useState(false);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    setGroup(null);
    setBalances(null);
    setPrefillPayoff(null);
    setActionError("");
  }, [groupId]);

  useEffect(() => {
    let cancel = false;
    setError("");
    setNotFound(false);
    Promise.all([
      api(`/groups/${groupId}`),
      api(`/groups/${groupId}/members`),
      api(`/groups/${groupId}/expenses?limit=200`),
      api(`/groups/${groupId}/debts?status=open&limit=200`),
      api(`/groups/${groupId}/repayments?limit=200`),
      api(`/groups/${groupId}/balances`),
      api(`/groups/${groupId}/suggestions`),
      api("/currencies"),
      api("/categories"),
    ]).then(([g, m, ex, debtRows, rep, bal, sug, cur, cat]) => {
      if (cancel) return;
      setGroup(g);
      setMembers(m);
      setExpenses(ex);
      setOpenDebts(debtRows);
      setRepayments(rep);
      setBalances(bal);
      setSuggestions(sug);
      setCurrencies(cur.filter((c) => c.is_active));
      setCategories(cat.filter((c) => c.is_active));
    }).catch((e) => {
      if (cancel) return;
      if (e.status === 404 || e.status === 422) setNotFound(true);
      else setError(e.message);
    });
    return () => { cancel = true; };
  }, [groupId, tick]);

  const reload = () => setTick((t) => t + 1);

  async function leave() {
    if (!window.confirm("Leave? You can re-join with the group ID once your balance is zero.")) return;
    setActionError("");
    try {
      await api(`/groups/${groupId}/members/me`, { method: "DELETE" });
      navigate("/");
    } catch (err) {
      setActionError(err.message);
    }
  }

  async function switchMode() {
    if (!window.confirm(
      "Switch this group to simplified net mode? This cannot be undone. Existing unpaid debts stay counted in balances."
    )) return;
    setActionError("");
    try {
      await api(`/groups/${groupId}/settlement-mode`, { method: "PATCH" });
      reload();
    } catch (err) {
      setActionError(err.message);
    }
  }

  async function deleteExpense(expenseId) {
    if (!window.confirm("Delete this debt record?")) return;
    setActionError("");
    try {
      await api(`/expenses/${expenseId}`, { method: "DELETE" });
      reload();
    } catch (err) {
      setActionError(err.message);
    }
  }

  async function deleteRepayment(repaymentId) {
    if (!window.confirm("Delete this payoff record?")) return;
    setActionError("");
    try {
      await api(`/repayments/${repaymentId}`, { method: "DELETE" });
      reload();
    } catch (err) {
      setActionError(err.message);
    }
  }

  function copyId() {
    if (!group || !navigator.clipboard) return;
    navigator.clipboard.writeText(group.group_id).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    }).catch(() => {});
  }

  if (notFound) return <NotFound what="group" />;
  if (error) return <p className="error">{error}</p>;
  if (!group || !balances) return <p className="muted">Loading…</p>;

  const current = members.filter((m) => !m.left_at);
  const friend = isFriendGroup(group, friendGroupIds());
  const other = current.find((m) => m.user_id !== user.user_id);
  const title = friend && other ? other.user_name : group.group_name;
  const scaleOf = (code) => currencies.find((c) => c.code === code)?.minor_unit ?? 2;

  const visibleExpenses = showDeleted ? expenses : expenses.filter((e) => !e.is_deleted);
  const visibleRepayments = showDeleted ? repayments : repayments.filter((r) => !r.is_deleted);

  return (
    <>
      <div className="row">
        <h1>{title}</h1>
        <div className="actions">
          {group.settlement_mode === "original" && (
            <button type="button" className="secondary" onClick={switchMode}>Switch to simplified</button>
          )}
          <button type="button" className="link" onClick={leave}>Leave</button>
        </div>
      </div>
      <p className="muted">
        {friend ? "Friend · " : ""}
        {group.group_name !== title ? `${group.group_name} · ` : ""}
        Standard currency <strong>{group.base_currency}</strong>
        {" · "}{group.settlement_mode === "original" ? "original debts" : "simplified net"}
        {" · "}ID <code>{group.group_id}</code>{" "}
        <button type="button" className="link" onClick={copyId}>{copied ? "Copied" : "Copy ID"}</button>
      </p>
      {friend && current.length < 2 && (
        <p className="muted">Share the ID above. This page works like a group once your friend joins.</p>
      )}
      {actionError && <p className="error">{actionError}</p>}

      {/* Add buttons at the top: no scrolling past long tables to add a record. */}
      <div className="toolbar">
        <ExpenseForm
          group={group}
          members={current}
          me={user.user_id}
          scaleOf={scaleOf}
          currencies={currencies}
          categories={categories}
          onSaved={reload}
        />
        <PayoffForm
          group={group}
          members={current}
          openDebts={openDebts}
          scaleOf={scaleOf}
          currencies={currencies}
          prefill={prefillPayoff}
          onSaved={() => { setPrefillPayoff(null); reload(); }}
        />
      </div>

      <div className="group-layout">
        <div className="group-col">
          <section className="card">
            <h2>Payoff records</h2>
            <p className="muted">Money paid back. The debtor pays; the creditor receives it.</p>
            {suggestions.length > 0 && (
              <div className="suggestions">
                <span className="muted small">Suggested payoffs:</span>
                <ul className="people">
                  {suggestions.map((s, idx) => (
                    <li key={`${s.payer_id}-${s.payee_id}-${s.currency}-${idx}`} className="suggestion-row">
                      <span>
                        {nameOf(members, s.payer_id)} → {nameOf(members, s.payee_id)}{" "}
                        <strong className="num">{money(s.amount)} {s.currency}</strong>
                      </span>
                      <button
                        type="button"
                        className="link"
                        onClick={() => setPrefillPayoff({
                          payerId: s.payer_id,
                          payeeId: s.payee_id,
                          currency: s.currency,
                          amount: String(s.amount),
                          seq: Date.now(),
                        })}
                      >
                        Fill payoff
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            <RecordTable
              rows={visibleRepayments}
              empty="No payoff records yet."
              columns={["Date", "Amount", "Currency", "Creditor", "Debtor", "Note", ""]}
              render={(r) => (
                <tr key={r.repayment_id} className={r.is_deleted ? "deleted" : undefined}>
                  <td className="nowrap">{r.repayment_date}</td>
                  <td className="num">{money(r.amount)}</td>
                  <td className="num">{r.currency}</td>
                  <td>{nameOf(members, r.payee_id)}</td>
                  <td>{nameOf(members, r.payer_id)}{r.is_deleted && " (deleted)"}</td>
                  <td>
                    {r.notes && <div>{r.notes}</div>}
                    {r.allocations?.length > 0 && (
                      <div className="muted small">
                        {r.allocations.map((a) => `${a.expense_title} (${money(a.applied_amount)} ${a.debt_currency})`).join(", ")}
                      </div>
                    )}
                  </td>
                  <td className="nowrap">
                    {!r.is_deleted && !r.transfer_id && (
                      <button type="button" className="link" onClick={() => deleteRepayment(r.repayment_id)}>Delete</button>
                    )}
                  </td>
                </tr>
              )}
            />
          </section>
          <section className="card">
            <div className="section-head">
              <h2>Debt records</h2>
              <label className="inline-check muted">
                <input type="checkbox" checked={showDeleted} onChange={(e) => setShowDeleted(e.target.checked)} />
                Show deleted
              </label>
            </div>
            <p className="muted">
              Creditors paid the bill. Debtors owe their share. Either side can have multiple people.
            </p>
            <RecordTable
              rows={visibleExpenses}
              empty="No debt records yet."
              columns={["Date", "Description", "Amount", "Currency", "Creditors", "Debtors", ""]}
              render={(e) => (
                <tr key={e.expense_id} className={e.is_deleted ? "deleted" : undefined}>
                  <td className="nowrap">{e.expense_date}</td>
                  <td>
                    <div>
                      {e.title}
                      {e.category && <span className="tag">{e.category}</span>}
                      {e.is_deleted && <span className="muted"> (deleted)</span>}
                    </div>
                    {e.notes && <div className="muted small">{e.notes}</div>}
                  </td>
                  <td className="num">{money(e.amount)}</td>
                  <td className="num">{e.currency}</td>
                  <td><People members={members} rows={e.payers} amountKey="paid_amount" /></td>
                  <td><People members={members} rows={e.splits} amountKey="owed_amount" /></td>
                  <td className="nowrap">
                    {!e.is_deleted && !e.transfer_id && (
                      <button type="button" className="link" onClick={() => deleteExpense(e.expense_id)}>Delete</button>
                    )}
                  </td>
                </tr>
              )}
            />
          </section>
        </div>
        <div className="group-col">
          <section className="card">
            <h2>Members</h2>
            <ul>
              {members.map((m) => (
                <li key={m.user_id}>
                  {m.user_name}
                  {m.user_id === user.user_id && <span className="muted"> (you)</span>}
                  {m.left_at && <span className="muted"> (left)</span>}
                </li>
              ))}
            </ul>
          </section>

          <BalanceTable
            group={group}
            members={members}
            balances={balances}
            openDebts={openDebts}
            scaleOf={scaleOf}
          />
          <GroupHistory groupId={groupId} tick={tick} />
        </div>
      </div>
    </>
  );
}

function People({ members, rows, amountKey }) {
  if (!rows?.length) return <span className="muted">—</span>;
  return (
    <ul className="people">
      {rows.map((r) => (
        <li key={r.user_id}>
          {nameOf(members, r.user_id)} <span className="num">{money(r[amountKey])}</span>
        </li>
      ))}
    </ul>
  );
}

function RecordTable({ rows, empty, columns, render }) {
  if (rows.length === 0) return <p className="muted">{empty}</p>;
  return (
    <div className="table-wrap">
      <table className="grid">
        <thead>
          <tr>{columns.map((c, i) => <th key={`${c}-${i}`}>{c}</th>)}</tr>
        </thead>
        <tbody>{rows.map(render)}</tbody>
      </table>
      {rows.length === 200 && <p className="muted">Showing the latest 200.</p>}
    </div>
  );
}

// In original mode, sum open debt_items per (user, currency) so a member who
// both owes someone and is owed by someone else sees their full asset AND debt.
// In simplified mode (or if openDebts hit the page cap), use v_member_balances.
function sumOpenDebts(openDebts, scaleOf) {
  const assets = new Map();
  const debts = new Map();
  const add = (map, userId, currency, minor) => {
    if (!map.has(userId)) map.set(userId, new Map());
    const byCur = map.get(userId);
    byCur.set(currency, (byCur.get(currency) ?? 0n) + minor);
  };
  for (const d of openDebts) {
    const scale = scaleOf(d.currency);
    const rem = toMinor(d.remaining, scale);
    if (rem == null || rem <= 0n) continue;
    add(assets, d.creditor_id, d.currency, rem);
    add(debts, d.debtor_id, d.currency, rem);
  }
  const toList = (byCur) => {
    if (!byCur) return [];
    return [...byCur.entries()]
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([currency, minor]) => ({ currency, balance: fromMinor(minor, scaleOf(currency)) }));
  };
  return {
    assetsOf: (uid) => toList(assets.get(uid)),
    debtsOf: (uid) => toList(debts.get(uid)),
  };
}

function BalanceTable({ group, members, balances, openDebts, scaleOf }) {
  const shown = [];
  const seen = new Set();
  const pushUser = (uid) => {
    if (seen.has(uid)) return;
    seen.add(uid);
    shown.push(
      members.find((m) => m.user_id === uid)
      || { user_id: uid, user_name: `#${uid}`, left_at: true },
    );
  };
  for (const m of members) {
    if (!m.left_at) pushUser(m.user_id);
  }
  for (const row of balances.balances) pushUser(row.user_id);
  for (const d of openDebts) {
    pushUser(d.creditor_id);
    pushUser(d.debtor_id);
  }

  const useOriginalDebts = group.settlement_mode === "original" && openDebts.length < 200;
  const openSummary = useOriginalDebts ? sumOpenDebts(openDebts, scaleOf) : null;
  const totalOf = (id) => balances.totals.find((t) => t.user_id === id);

  return (
    <section className="card">
      <h2>Balances</h2>
      <p>
        Standard currency <strong>{group.base_currency}</strong>
        {balances.rate_date && <span className="muted"> · rates as of {balances.rate_date}</span>}
      </p>
      <p className="muted">
        Asset is what others owe this person. Debt is what they owe. Net converts both into {group.base_currency}.
      </p>
      <div className="table-wrap">
        <table className="grid">
          <thead>
            <tr>
              <th>Person</th>
              <th>Total asset</th>
              <th>Total debt</th>
              <th>Net ({group.base_currency})</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((m) => {
              let assets;
              let debts;
              if (openSummary) {
                assets = openSummary.assetsOf(m.user_id);
                debts = openSummary.debtsOf(m.user_id);
              } else {
                const rows = balances.balances.filter((b) => b.user_id === m.user_id);
                assets = rows.filter((b) => !isNegative(b.balance) && !isZero(b.balance));
                debts = rows.filter((b) => isNegative(b.balance));
              }
              const total = totalOf(m.user_id);
              return (
                <tr key={m.user_id}>
                  <td>{m.user_name}{m.left_at && <span className="muted"> (left)</span>}</td>
                  <td>{assets.length === 0 ? <span className="muted">—</span> : <AmountList rows={assets} />}</td>
                  <td>{debts.length === 0 ? <span className="muted">—</span> : <AmountList rows={debts} debt />}</td>
                  <td><Net total={total} currency={group.base_currency} /></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function AmountList({ rows, debt = false }) {
  return (
    <ul className="people">
      {rows.map((r) => (
        <li key={r.currency} className={debt ? "debt" : "asset"}>
          <span className="num">{debt ? absMoney(r.balance) : money(r.balance)}</span> {r.currency}
        </li>
      ))}
    </ul>
  );
}

function Net({ total, currency }) {
  if (!total) return <span className="num muted">0 {currency}</span>;
  if (total.amount_in_base == null) return <span className="muted">No exchange rate</span>;
  if (isZero(total.amount_in_base)) return <span className="num muted">{absMoney(total.amount_in_base)} {currency}</span>;
  const neg = isNegative(total.amount_in_base);
  return (
    <span className={neg ? "debt" : "asset"}>
      <span className="num">{neg ? `-${absMoney(total.amount_in_base)}` : `+${money(total.amount_in_base)}`}</span> {currency}
    </span>
  );
}

function ExpenseForm({ group, members, me, scaleOf, currencies, categories, onSaved }) {
  const [open, setOpen] = useState(false);
  const [title, setTitle] = useState("");
  const [date, setDate] = useState(today);
  const [currency, setCurrency] = useState(group.base_currency);
  const [amount, setAmount] = useState("");
  const [splitMethod, setSplitMethod] = useState("equal");
  const [categoryId, setCategoryId] = useState("");
  const [notes, setNotes] = useState("");
  const [creditors, setCreditors] = useState(() => new Set(members.some((m) => m.user_id === me) ? [me] : []));
  const [paid, setPaid] = useState({});
  const [debtors, setDebtors] = useState(() => new Set(members.map((m) => m.user_id)));
  const [owed, setOwed] = useState({});
  const [weights, setWeights] = useState({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  // Keep selections valid if members join or leave while the page is open.
  const memberIdsKey = members.map((m) => m.user_id).join(",");
  useEffect(() => {
    const valid = new Set(members.map((m) => m.user_id));
    setCreditors((prev) => {
      const kept = new Set([...prev].filter((id) => valid.has(id)));
      if (kept.size > 0) return kept;
      if (valid.has(me)) return new Set([me]);
      return members[0] ? new Set([members[0].user_id]) : new Set();
    });
    setDebtors((prev) => {
      const kept = new Set([...prev].filter((id) => valid.has(id)));
      return kept.size > 0 ? kept : new Set(valid);
    });
  }, [memberIdsKey, me]);

  function toggle(set, id) {
    set((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  async function submit(e) {
    e.preventDefault();
    setError("");
    const scale = scaleOf(currency);
    const total = parseMoney(amount, scale);
    if (!total) {
      setError(scale === 0 ? "Enter a whole-number amount." : `Enter an amount with at most ${scale} decimal places.`);
      return;
    }
    if (creditors.size === 0) { setError("Choose at least one creditor."); return; }
    if (debtors.size === 0) { setError("Choose at least one debtor."); return; }

    let payers;
    if (creditors.size === 1) {
      payers = [...creditors].map((id) => ({ user_id: id, paid_amount: total.text }));
    } else {
      payers = [];
      let sum = 0n;
      for (const id of creditors) {
        const part = parseMoney(paid[id] ?? "", scale);
        if (!part) { setError("Enter how much each creditor paid."); return; }
        payers.push({ user_id: id, paid_amount: part.text });
        sum += part.minor;
      }
      if (sum !== total.minor) { setError("The creditors' amounts must add up to the total."); return; }
    }

    let splits;
    if (splitMethod === "equal") {
      splits = [...debtors].map((id) => ({ user_id: id }));
    } else if (splitMethod === "exact") {
      splits = [];
      let sum = 0n;
      for (const id of debtors) {
        const part = parseMoney(owed[id] ?? "", scale);
        if (!part) { setError("Enter how much each debtor owes."); return; }
        splits.push({ user_id: id, owed_amount: part.text });
        sum += part.minor;
      }
      if (sum !== total.minor) { setError("The debtors' amounts must add up to the total."); return; }
    } else {
      splits = [];
      for (const id of debtors) {
        const w = parseWeight(weights[id] ?? "1");
        if (!w) { setError("Enter a positive ratio weight (up to 4 decimals) for each debtor."); return; }
        splits.push({ user_id: id, weight: w });
      }
    }

    setBusy(true);
    try {
      await api(`/groups/${group.group_id}/expenses`, {
        method: "POST",
        body: {
          title: title.trim(),
          expense_date: date,
          currency,
          amount: total.text,
          split_method: splitMethod,
          category_id: categoryId ? Number(categoryId) : null,
          notes: notes.trim() || null,
          payers,
          splits,
        },
      });
      setTitle("");
      setAmount("");
      setNotes("");
      setPaid({});
      setOwed({});
      setWeights({});
      setOpen(false);
      onSaved();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  if (members.length === 0) return null;
  if (!open) return <p><button type="button" onClick={() => setOpen(true)}>Add debt record</button></p>;

  const currencyOptions = currencies.length > 0 ? currencies : [{ code: group.base_currency }];

  return (
    <form className="stack" onSubmit={submit}>
      <div className="form-grid">
        <label>Description<input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={50} required /></label>
        <label>Date<input type="date" value={date} onChange={(e) => setDate(e.target.value)} required /></label>
        <label>
          Currency
          <select value={currency} onChange={(e) => setCurrency(e.target.value)}>
            {currencyOptions.map((c) => <option key={c.code} value={c.code}>{c.code}</option>)}
          </select>
        </label>
        <label>Amount<input value={amount} onChange={(e) => setAmount(e.target.value)} inputMode="decimal" required /></label>
        <label>
          Split
          <select value={splitMethod} onChange={(e) => setSplitMethod(e.target.value)}>
            <option value="equal">Equal</option>
            <option value="exact">Exact amounts</option>
            <option value="ratio">By ratio</option>
          </select>
        </label>
        {categories.length > 0 && (
          <label>
            Category
            <select value={categoryId} onChange={(e) => setCategoryId(e.target.value)}>
              <option value="">None</option>
              {categories.map((c) => <option key={c.category_id} value={c.category_id}>{c.name}</option>)}
            </select>
          </label>
        )}
        <label>Note<input value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={255} /></label>
      </div>
      <div>
        <span>Creditors (who paid)</span>
        <div className="check-list">
          {members.map((m) => (
            <div key={m.user_id}>
              <label>
                <input type="checkbox" checked={creditors.has(m.user_id)} onChange={() => toggle(setCreditors, m.user_id)} />
                {m.user_name}
              </label>
              {creditors.size > 1 && creditors.has(m.user_id) && (
                <input
                  type="text"
                  inputMode="decimal"
                  placeholder="paid"
                  value={paid[m.user_id] ?? ""}
                  onChange={(e) => setPaid((prev) => ({ ...prev, [m.user_id]: e.target.value }))}
                />
              )}
            </div>
          ))}
        </div>
      </div>
      <div>
        <span>
          Debtors ({splitMethod === "equal" ? "split equally" : splitMethod === "exact" ? "exact share each" : "ratio weights"})
        </span>
        <div className="check-list">
          {members.map((m) => (
            <div key={m.user_id}>
              <label>
                <input type="checkbox" checked={debtors.has(m.user_id)} onChange={() => toggle(setDebtors, m.user_id)} />
                {m.user_name}
              </label>
              {splitMethod === "exact" && debtors.has(m.user_id) && (
                <input
                  type="text"
                  inputMode="decimal"
                  placeholder="owes"
                  value={owed[m.user_id] ?? ""}
                  onChange={(e) => setOwed((prev) => ({ ...prev, [m.user_id]: e.target.value }))}
                />
              )}
              {splitMethod === "ratio" && debtors.has(m.user_id) && (
                <input
                  type="text"
                  inputMode="decimal"
                  placeholder="weight"
                  value={weights[m.user_id] ?? "1"}
                  onChange={(e) => setWeights((prev) => ({ ...prev, [m.user_id]: e.target.value }))}
                />
              )}
            </div>
          ))}
        </div>
      </div>
      {error && <p className="error">{error}</p>}
      <div className="row">
        <button type="submit" disabled={busy}>{busy ? "Saving…" : "Save debt record"}</button>
        <button type="button" className="secondary" onClick={() => setOpen(false)}>Cancel</button>
      </div>
    </form>
  );
}

function PayoffForm({ group, members, openDebts, scaleOf, currencies, prefill, onSaved }) {
  const [open, setOpen] = useState(false);
  const [date, setDate] = useState(today);
  const [currency, setCurrency] = useState(group.base_currency);
  const [amount, setAmount] = useState("");
  const [payerId, setPayerId] = useState(members[0]?.user_id ?? "");
  const [payeeId, setPayeeId] = useState(members[1]?.user_id ?? members[0]?.user_id ?? "");
  const [notes, setNotes] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const memberIdsKey = members.map((m) => m.user_id).join(",");
  useEffect(() => {
    if (members.length < 2) return;
    const valid = new Set(members.map((m) => m.user_id));
    if (!valid.has(Number(payerId))) setPayerId(members[0].user_id);
    if (!valid.has(Number(payeeId)) || Number(payeeId) === Number(payerId)) {
      const other = members.find((m) => m.user_id !== Number(payerId)) ?? members[1];
      setPayeeId(other.user_id);
    }
  }, [memberIdsKey]);

  useEffect(() => {
    if (!prefill) return;
    setPayerId(prefill.payerId);
    setPayeeId(prefill.payeeId);
    setCurrency(prefill.currency);
    setAmount(prefill.amount);
    setError("");
    setOpen(true);
  }, [prefill]);

  // Show how much is currently open for this (debtor -> creditor, currency) in original mode.
  const matchingOpenMinor = group.settlement_mode === "original"
    ? openDebts
      .filter((d) => d.debtor_id === Number(payerId) && d.creditor_id === Number(payeeId) && d.currency === currency)
      .reduce((acc, d) => acc + (toMinor(d.remaining, scaleOf(currency)) ?? 0n), 0n)
    : null;

  async function submit(e) {
    e.preventDefault();
    setError("");
    if (Number(payerId) === Number(payeeId)) { setError("The debtor and the creditor must be different people."); return; }
    const scale = scaleOf(currency);
    const total = parseMoney(amount, scale);
    if (!total) {
      setError(scale === 0 ? "Enter a whole-number amount." : `Enter an amount with at most ${scale} decimal places.`);
      return;
    }

    setBusy(true);
    try {
      let allocations = [];
      if (group.settlement_mode === "original") {
        const debts = await api(`/groups/${group.group_id}/debts?status=open&limit=200`);
        const mine = debts
          .filter((d) => d.debtor_id === Number(payerId) && d.creditor_id === Number(payeeId) && d.currency === currency)
          .sort((a, b) => (a.expense_date < b.expense_date ? -1 : a.expense_date > b.expense_date ? 1 : a.debt_id - b.debt_id));
        let left = total.minor;
        for (const d of mine) {
          if (left <= 0n) break;
          const rem = toMinor(d.remaining, scale);
          if (rem == null || rem <= 0n) continue;
          const take = rem < left ? rem : left;
          const paid = fromMinor(take, scale);
          allocations.push({ debt_id: d.debt_id, paid_amount: paid, applied_amount: paid });
          left -= take;
        }
        if (allocations.length === 0) {
          setError("No open debt from this debtor to this creditor in this currency.");
          setBusy(false);
          return;
        }
        if (left > 0n) {
          setError("That payoff is larger than the open debt in this currency.");
          setBusy(false);
          return;
        }
      }
      await api(`/groups/${group.group_id}/repayments`, {
        method: "POST",
        body: {
          payer_id: Number(payerId),
          payee_id: Number(payeeId),
          currency,
          amount: total.text,
          repayment_date: date,
          notes: notes.trim() || null,
          allocations,
        },
      });
      setAmount("");
      setNotes("");
      setOpen(false);
      onSaved();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  if (members.length < 2) return <p className="muted">A payoff needs two members.</p>;
  if (!open) return <p><button type="button" onClick={() => setOpen(true)}>Add payoff record</button></p>;

  const currencyOptions = currencies.length > 0 ? currencies : [{ code: group.base_currency }];

  return (
    <form className="stack" onSubmit={submit}>
      <div className="form-grid">
        <label>Date<input type="date" value={date} onChange={(e) => setDate(e.target.value)} required /></label>
        <label>
          Currency
          <select value={currency} onChange={(e) => setCurrency(e.target.value)}>
            {currencyOptions.map((c) => <option key={c.code} value={c.code}>{c.code}</option>)}
          </select>
        </label>
        <label>Amount<input value={amount} onChange={(e) => setAmount(e.target.value)} inputMode="decimal" required /></label>
        <label>
          Debtor (pays)
          <select value={payerId} onChange={(e) => setPayerId(e.target.value)}>
            {members.map((m) => <option key={m.user_id} value={m.user_id}>{m.user_name}</option>)}
          </select>
        </label>
        <label>
          Creditor (receives)
          <select value={payeeId} onChange={(e) => setPayeeId(e.target.value)}>
            {members.map((m) => <option key={m.user_id} value={m.user_id}>{m.user_name}</option>)}
          </select>
        </label>
        <label>Note<input value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={255} /></label>
      </div>
      {matchingOpenMinor !== null && (
        <p className="muted small">
          Open debt in {currency}:{" "}
          <span className="num">{fromMinor(matchingOpenMinor, scaleOf(currency))} {currency}</span>
        </p>
      )}
      {error && <p className="error">{error}</p>}
      <div className="row">
        <button type="submit" disabled={busy}>{busy ? "Saving…" : "Save payoff"}</button>
        <button type="button" className="secondary" onClick={() => setOpen(false)}>Cancel</button>
      </div>
    </form>
  );
}
