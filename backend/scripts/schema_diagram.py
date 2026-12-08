"""Print the live database schema as a Mermaid ER diagram (renders on GitHub and in VS Code).

    docker compose exec -T backend python -m scripts.schema_diagram > docs/schema-diagram.md

Reads information_schema, so it always shows what the database really has.
created_by / actor_id links to users are left out: every table has one, and
drawing them hides the other relationships.
"""

from collections import defaultdict

import psycopg

from app.config import settings

SHORT = {"character varying": "varchar", "character": "char", "timestamp with time zone": "timestamptz"}
ORDER = ["users", "groups", "group_members", "expenses", "expense_payers", "expense_splits", "debt_items",
         "repayments", "repayment_allocations", "exchanges", "debt_transfers", "audit_logs",
         "currencies", "exchange_rates", "categories"]

with psycopg.connect(settings.database_url) as conn:
    cols = defaultdict(list)
    for t, c, typ, length, prec, scale, null in conn.execute("""
        SELECT c.table_name, c.column_name, c.data_type, c.character_maximum_length,
               c.numeric_precision, c.numeric_scale, c.is_nullable = 'YES'
        FROM information_schema.columns c JOIN information_schema.tables t USING (table_schema, table_name)
        WHERE c.table_schema = 'public' AND t.table_type = 'BASE TABLE'
        ORDER BY c.table_name, c.ordinal_position"""):
        typ = SHORT.get(typ, typ)
        if length:
            typ += str(length)
        elif typ == "numeric" and prec:
            typ += f"_{prec}_{scale}"  # Mermaid types can't contain "(" or ","
        cols[t].append((c, typ, null))
    keys, fks = defaultdict(set), {}
    for t, c, kind, ref, n in conn.execute("""
        SELECT tc.table_name, kcu.column_name, tc.constraint_type, ccu.table_name,
               count(*) OVER (PARTITION BY tc.constraint_name)
        FROM information_schema.table_constraints tc
        JOIN information_schema.key_column_usage kcu USING (constraint_schema, constraint_name)
        LEFT JOIN information_schema.constraint_column_usage ccu
               ON ccu.constraint_name = tc.constraint_name AND tc.constraint_type = 'FOREIGN KEY'
        WHERE tc.table_schema = 'public' AND tc.constraint_type IN ('PRIMARY KEY', 'FOREIGN KEY', 'UNIQUE')"""):
        if kind == "UNIQUE" and n > 1:
            continue  # a UNIQUE over several columns doesn't make each column unique
        keys[(t, c)].add({"PRIMARY KEY": "PK", "FOREIGN KEY": "FK", "UNIQUE": "UK"}[kind])
        if kind == "FOREIGN KEY":
            fks[(t, c)] = ref

lines = ["# Database schema (generated)", "",
         "Generated from the live database by `backend/scripts/schema_diagram.py`. Do not edit by hand.",
         "How it differs from the revised proposal: [`schema.md`](schema.md).", "", "```mermaid", "erDiagram"]
for t in ORDER + sorted(set(cols) - set(ORDER)):
    lines.append(f"    {t} {{")
    for c, typ, _ in cols[t]:
        k = ",".join(sorted(keys[(t, c)], key=["PK", "FK", "UK"].index))
        lines.append(f"        {typ} {c} {k}".rstrip())
    lines.append("    }")
nullable = {(t, c): null for t in cols for c, _, null in cols[t]}
for (t, c), ref in sorted(fks.items()):
    if c in ("created_by", "actor_id"):
        continue
    one = "|o" if nullable[(t, c)] else "||"
    many = "o|" if "UK" in keys[(t, c)] else "o{"
    lines.append(f'    {ref} {one}--{many} {t} : "{c}"')
lines.append("```")
print("\n".join(lines))
