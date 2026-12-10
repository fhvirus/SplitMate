# Seed data

| File | What | Status |
|---|---|---|
| `reference_data.sql` | Currencies + categories. Loaded automatically by Docker on first start. | Done |
| `load_rates.py` | Real daily exchange rates (ECB history) into `exchange_rates` | Done |
| `generate.py` | Realistic users, groups, expenses, repayments (≥1M `expenses`) | Done |
| `generate_mongo.py` | Synthetic MongoDB activity logs (100k documents) | Done |

Generated files go in `db/seed/out/` (git-ignored). How to run them: [docs/data-generation.md](../../docs/data-generation.md#reproduce).
