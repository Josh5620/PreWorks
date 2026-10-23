"""Print a Mermaid erDiagram of the run database, read from the live schema.

The schema is applied to an in-memory database and read back with PRAGMA table_info and
foreign_key_list, so the diagram always matches `src/sandbox/runner/schema.sql`.

Usage:  python scripts/gen_erd.py [OUTPUT]      (stdout when no output path is given)
"""

import sqlite3
import sys
from contextlib import closing
from pathlib import Path

from sandbox.runner.db import apply_schema


def _type(declared: str) -> str:
    return (declared or "ANY").split()[0].upper()


def erd_from_connection(conn: sqlite3.Connection) -> str:
    tables = [
        name
        for (name,) in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
            " AND name NOT LIKE 'sqlite_%' ORDER BY rowid"
        )
    ]
    lines = ["erDiagram"]
    edges: list[str] = []
    for table in tables:
        columns = conn.execute(f"PRAGMA table_info({table})").fetchall()
        fks = conn.execute(f"PRAGMA foreign_key_list({table})").fetchall()
        fk_columns = {fk[3] for fk in fks}
        lines.append(f"    {table} {{")
        for _cid, name, declared, _notnull, _default, pk in columns:
            keys = [k for k, on in (("PK", pk), ("FK", name in fk_columns)) if on]
            key_text = f" {', '.join(keys)}" if keys else ""
            lines.append(f"        {_type(declared)} {name}{key_text}")
        lines.append("    }")
        by_id: dict[int, list[tuple]] = {}
        for fk in fks:
            by_id.setdefault(fk[0], []).append(fk)
        for parts in by_id.values():
            parent = parts[0][2]
            child_cols = [p[3] for p in sorted(parts, key=lambda p: p[1])]
            nullable = any(not c[3] for c in columns if c[1] in child_cols)
            parent_end = "|o" if nullable else "||"
            edges.append(f'    {parent} {parent_end}--o{{ {table} : "{", ".join(child_cols)}"')
    return "\n".join(lines + edges) + "\n"


def schema_erd() -> str:
    with closing(sqlite3.connect(":memory:", isolation_level=None)) as conn:
        apply_schema(conn)
        return erd_from_connection(conn)


def main(argv: list[str] | None = None) -> None:
    args = sys.argv[1:] if argv is None else argv
    text = schema_erd()
    if args:
        out = Path(args[0])
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print(f"ERD -> {out}")
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
