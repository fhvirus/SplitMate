# Seed data

| File | What | Status |
|---|---|---|
| `reference_data.sql` | Currencies + categories. Loaded automatically by Docker on first start. | Done |
| `load_rates.py` | Real daily exchange rates (ECB history) into `exchange_rates` | TODO |
| `generate.py` | Realistic users, groups, expenses, repayments (≥1M `expenses`) | TODO |

Generated files go in `db/seed/out/` (git-ignored).
