import { Link } from "react-router-dom";

// Unknown page, or a group that doesn't exist / you're not a member of
// (the API answers both with 404, so ids can't be probed).
export default function NotFound({ what = "page" }) {
  return (
    <section className="card">
      <h1>Not found</h1>
      <p className="muted">This {what} doesn't exist, or you don't have access to it.</p>
      <Link to="/">Back to your groups</Link>
    </section>
  );
}
