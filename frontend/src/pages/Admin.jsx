// Operator (業務經營者) pages. Backend routes are in backend/app/routers/admin.py.
export default function Admin() {
  const todo = ["Currencies", "Exchange rates", "Categories", "Users (suspend / reactivate)", "Reports"];
  return (
    <>
      <h1>Operator</h1>
      {todo.map((t) => (
        <section key={t} className="card todo">
          <h2>{t}</h2>
          <p className="muted">TODO</p>
        </section>
      ))}
    </>
  );
}
