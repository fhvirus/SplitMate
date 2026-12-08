import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../auth";

export default function Register() {
  const { register } = useAuth();
  const navigate = useNavigate();
  const [form, setForm] = useState({ user_name: "", email: "", password: "" });
  const [error, setError] = useState("");
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  async function submit(e) {
    e.preventDefault();
    setError("");
    try {
      await register(form.user_name, form.email, form.password);
      navigate("/");
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <form className="card narrow" onSubmit={submit} noValidate>
      <h1>Register</h1>
      <label>Name<input value={form.user_name} onChange={set("user_name")} maxLength={30} required /></label>
      <label>Email<input type="email" value={form.email} onChange={set("email")} required /></label>
      <label>Password (8+ characters)<input type="password" value={form.password} onChange={set("password")} minLength={8} required /></label>
      {error && <p className="error">{error}</p>}
      <button type="submit">Create account</button>
      <p className="muted">Have an account? <Link to="/login">Log in</Link></p>
    </form>
  );
}
