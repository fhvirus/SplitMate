// A5 (MongoDB): which features are used most, how fast and how often they fail,
// and at what hours (Taipei time). Reads activity_logs: one document per API request
// (backend/app/logging_mw.py; synthetic data: db/seed/generate_mongo.py).
//
// Run from the repo folder (the file isn't mounted into the mongo container, so pass its text):
//   docker compose exec -T mongo mongosh --quiet splitmate --eval "$(cat db/analysis/a5.js)"
// Benchmark data (db/seed/generate_mongo.py): use splitmate_bench instead of splitmate.
//
// Decision value: the busiest and slowest features are where indexes and caching pay off;
// the quiet hours are when to run backups and maintenance; a high error rate points at a
// confusing form or a broken client.

const [result] = db.activity_logs.aggregate([
  { $match: { route: { $ne: null } } },          // requests to unknown URLs have no route
  {
    $facet: {
      by_feature: [
        {
          $group: {
            _id: { method: "$method", route: "$route" },
            requests: { $sum: 1 },
            users: { $addToSet: "$user_id" },
            avg_ms: { $avg: "$duration_ms" },
            p95_ms: { $percentile: { input: "$duration_ms", p: [0.95], method: "approximate" } },
            errors: { $sum: { $cond: [{ $gte: ["$status", 400] }, 1, 0] } },
          },
        },
        {
          $project: {
            _id: 0,
            feature: { $concat: ["$_id.method", " ", "$_id.route"] },
            requests: 1,
            users: { $size: { $setDifference: ["$users", [null]] } },   // null = not logged in
            avg_ms: { $round: ["$avg_ms", 1] },
            p95_ms: { $round: [{ $arrayElemAt: ["$p95_ms", 0] }, 1] },
            error_pct: { $round: [{ $multiply: [100, { $divide: ["$errors", "$requests"] }] }, 1] },
          },
        },
        { $sort: { requests: -1, feature: 1 } },
        { $limit: 10 },
      ],
      by_hour: [
        {
          $group: {
            _id: { $hour: { date: "$at", timezone: "Asia/Taipei" } },
            requests: { $sum: 1 },
            avg_ms: { $avg: "$duration_ms" },
          },
        },
        { $project: { _id: 0, hour: "$_id", requests: 1, avg_ms: { $round: ["$avg_ms", 1] } } },
        { $sort: { hour: 1 } },
      ],
    },
  },
]).toArray();

print("Top features (requests, distinct users, avg / p95 ms, error %)");
for (const f of result.by_feature) {
  print(`  ${f.feature.padEnd(44)} ${String(f.requests).padStart(8)} ${String(f.users).padStart(6)}`
      + `  ${String(f.avg_ms).padStart(7)} / ${String(f.p95_ms).padStart(7)} ms  ${f.error_pct}%`);
}
print("\nRequests per hour (Asia/Taipei)");
const peak = Math.max(...result.by_hour.map((h) => h.requests));
for (const h of result.by_hour) {
  const bar = "#".repeat(Math.round((40 * h.requests) / peak));
  print(`  ${String(h.hour).padStart(2, "0")}:00 ${String(h.requests).padStart(8)}  ${bar}`);
}
