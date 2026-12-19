"""Restores the data of an old database dump into the current schema.

We edit ``migrations/0001_baseline.sql`` in place, so a dump of an older
instance may not match the current schema. This script:

1. empties the configured database and loads the dump (a plain-SQL
   ``pg_dump`` file) with ``psql``;
2. renames the loaded schema to ``legacy`` and builds a fresh ``public``
   from the migrations;
3. copies every legacy table into its ``public`` table, keeping ids, using
   the columns both tables share;
4. adds the baseline's seed rows (roles, role grants, lists) that the old
   data lacks. Old rows win where both have one. Permissions come only from
   the baseline, because the code defines them;
5. converts settings whose stored shape has changed (``convert_grading_schemes``:
   grade categories, and the policy settings of each grading scheme).

Steps 2 to 5 run in one transaction. If any of them fails, the database is
left holding the dump just as it was loaded, in ``public``.

The script will not drop data without telling you. It stops if a legacy
table with rows no longer exists, if a dropped column holds values, or if a
new NOT NULL column has no default. It also stops if a grade of the
grading_schemes setting has old flags that no grade category matches, since
converting it would change how the grade counts in the GPAs. Handle a new
column in ``FILL`` (and, if its values come from a dropped column, name that
column in ``CARRIED``), and anything bigger with code here. A type change or
a new constraint that the old data breaks makes the copy fail as well.

Only the database is restored. Uploaded files live on disk, not in the dump.
``psql`` must be installed where the script runs, and the database must
already exist. Its current contents are destroyed.

From ``api_service/``:
    python restore_dump.py config.json path/to/dump.sql --yes
"""

import argparse
import copy
import json
import os
import subprocess
from graphlib import TopologicalSorter

import migrate
import models as M
import settings

# Values for new columns that the old data lacks, as SQL expressions over the
# legacy row: {table: {column: expression}}, e.g.
#   {"studentattendance": {"class_type": "'L'"}}
# Only needed when the legacy table has rows; a dump that already has the
# column keeps its own values.
FILL: dict[str, dict[str, str]] = {
    "academicsession": {"kind": "CASE WHEN is_additional THEN 'ADDITIONAL' ELSE 'REG' END"},
    # Old dumps did not record when an enrolment was approved; the request's
    # day is the nearest they have
    "courseenrollment": {"enrolled_on": "CASE WHEN enrol_status = 'ENRO' THEN ins_ts::date END"},
}

# Dropped columns whose values a FILL expression carries into a new column:
# {table: {column}}. Their values are not lost, so they don't stop the restore.
CARRIED: dict[str, set[str]] = {"academicsession": {"is_additional"}}

# The migrations own these tables; their legacy copies are not restored.
NOT_RESTORED = {"schema_migrations", "permission"}

# The flags each grade of the grading_schemes setting had before grades got a
# category (settings._GRADE_KEYS).
_OLD_GRADE_FLAGS = {"earns_credit", "in_cgpa", "credit_without_gpa", "excluded_from_gpa"}


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _rows(query: str, params=()) -> list[tuple]:
    return M.db.execute_sql(query, params).fetchall()


def _columns(schema: str) -> dict[str, dict[str, tuple[bool, bool]]]:
    """{table: {column: (is_nullable, has_default)}} for the schema's tables."""
    result = {}
    for table, column, nullable, default in _rows(
            """SELECT c.table_name, c.column_name, c.is_nullable = 'YES', c.column_default IS NOT NULL
               FROM information_schema.columns c
               JOIN information_schema.tables t USING (table_schema, table_name)
               WHERE c.table_schema = %s AND t.table_type = 'BASE TABLE'
               ORDER BY c.ordinal_position""", (schema,)):
        result.setdefault(table, {})[column] = (nullable, default)
    return result


def _fk_order(tables) -> list[str]:
    """The public tables, each after the tables its foreign keys reference."""
    graph = {t: set() for t in tables}
    for child, parent in _rows(
            """SELECT c.relname, p.relname FROM pg_constraint k
               JOIN pg_class c ON c.oid = k.conrelid
               JOIN pg_class p ON p.oid = k.confrelid
               WHERE k.contype = 'f' AND k.connamespace = 'public'::regnamespace"""):
        graph[child].add(parent)
    return list(TopologicalSorter(graph).static_order())


def _count(schema: str, table: str) -> int:
    return _rows(f"SELECT count(*) FROM {_q(schema)}.{_q(table)}")[0][0]


def _check(old: dict, new: dict) -> list[str]:
    """What copying the legacy tables would lose or cannot fill."""
    problems = []
    for table, fill in FILL.items():
        for column in fill:
            if column not in new.get(table, {}):
                problems.append(f"FILL names {table}.{column}, which the schema does not have")
    for table, old_cols in old.items():
        if table in NOT_RESTORED or not _count("legacy", table):
            continue
        if table not in new:
            problems.append(f"{table}: the table is gone, but the dump has rows in it")
            continue
        for column in old_cols.keys() - new[table].keys() - CARRIED.get(table, set()):
            if _rows(f"SELECT EXISTS (SELECT 1 FROM legacy.{_q(table)} WHERE {_q(column)} IS NOT NULL)")[0][0]:
                problems.append(f"{table}.{column}: the column is gone, but the dump has values in it")
        for column, (nullable, has_default) in new[table].items():
            if (column not in old_cols and column not in FILL.get(table, {})
                    and not nullable and not has_default):
                problems.append(f"{table}.{column}: new NOT NULL column with no default; add it to FILL")
    return problems


def _reset_sequences():
    """Moves each sequence owned by a public column past the column's highest value."""
    for seq, table, column in _rows(
            """SELECT s.relname, t.relname, a.attname FROM pg_class s
               JOIN pg_depend d ON d.objid = s.oid AND d.deptype = 'a'
               JOIN pg_class t ON t.oid = d.refobjid
               JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = d.refobjsubid
               WHERE s.relkind = 'S' AND s.relnamespace = 'public'::regnamespace"""):
        M.db.execute_sql(f"SELECT setval('public.{_q(seq)}', "
                         f"COALESCE((SELECT max({_q(column)}) FROM public.{_q(table)}), 0) + 1, false)")


def copy_legacy_data() -> list[tuple]:
    """Fills the freshly migrated ``public`` schema from the ``legacy`` one.
    Run it inside a transaction. Returns (table, legacy rows, copied rows,
    seed rows added) for every table, in the order they were filled. Instead
    of a count, copied rows says "baseline" for a table the migrations own and
    "dropped" for a legacy table the schema no longer has."""
    old, new = _columns("legacy"), _columns("public")
    problems = _check(old, new)
    if problems:
        raise RuntimeError("Restoring the dump would lose data or cannot fill a column:\n  "
                           + "\n  ".join(problems))

    order = _fk_order(new)
    seeded = [t for t in order if t not in NOT_RESTORED and _count("public", t)]
    for table in seeded:
        M.db.execute_sql(f"CREATE TEMP TABLE {_q('seed_' + table)} ON COMMIT DROP "
                         f"AS SELECT * FROM public.{_q(table)}")
    emptied = [t for t in order if t not in NOT_RESTORED]
    M.db.execute_sql(f"TRUNCATE {', '.join('public.' + _q(t) for t in emptied)} RESTART IDENTITY CASCADE")

    copied = {}
    for table in emptied:
        if table not in old:
            continue
        values = {c: _q(c) for c in new[table] if c in old[table]}
        values.update({c: e for c, e in FILL.get(table, {}).items() if c not in old[table]})
        cols = ", ".join(_q(c) for c in values)
        copied[table] = M.db.execute_sql(
            f"INSERT INTO public.{_q(table)} ({cols}) "
            f"SELECT {', '.join(values.values())} FROM legacy.{_q(table)}").rowcount

    _reset_sequences()

    added = {}
    for table in seeded:
        cols = ", ".join(_q(c) for c in new[table] if c != "id")
        added[table] = M.db.execute_sql(
            f"INSERT INTO public.{_q(table)} ({cols}) SELECT {cols} FROM {_q('seed_' + table)} "
            f"ON CONFLICT DO NOTHING").rowcount
    _reset_sequences()  # The skipped seed rows used up sequence values too.

    report = [(t, _count("legacy", t) if t in old else None,
               "baseline" if t in NOT_RESTORED else copied.get(t, 0), added.get(t, 0))
              for t in order if t != "schema_migrations"]
    # Legacy tables that are gone; _check made sure they are empty.
    report += [(t, 0, "dropped", 0) for t in sorted(old.keys() - new.keys())]
    return report


def _old_grade_to_category(grade: dict) -> dict | None:
    """A grade of the grading_schemes setting with the old flags, as a grade
    with a category; None if no category has the same effect on the GPAs.
    For example, a grade with points that earned credit but was not in_cgpa
    kept its credits in the CGPA without its points, and one without points
    that earned credit but was not credit_without_gpa did the same."""
    graded, earns = grade["points"] is not None, grade["earns_credit"]
    without_gpa = grade["credit_without_gpa"] or grade["excluded_from_gpa"]
    if graded and not without_gpa and grade["in_cgpa"] == earns:
        category = "PASS" if earns else "FAIL"
    elif not graded and not grade["in_cgpa"] and (grade["credit_without_gpa"] or not earns):
        # A grade without points stays out of the GPAs, whichever of the two
        # flags it has.
        category = "CREDIT_NO_GPA" if earns else "EXCLUDED"
    else:
        return None
    return {"grade": grade["grade"], "points": grade["points"], "category": category,
            "allowed_for_audit": grade["allowed_for_audit"]}


def _convert_scheme(scheme: dict, problems: list[str]) -> dict:
    """A grading scheme as an older version stored it, in the current shape:
    its grades get a category if they have the old flags, and the scheme gets
    the default value of each policy setting it lacks. A grade whose flags
    match no category is added to problems and left as None."""
    grades = []
    for g in scheme["grades"]:
        if _OLD_GRADE_FLAGS <= g.keys():
            converted = _old_grade_to_category(g)
            if converted is None:
                flags = ", ".join(f"{f}={g[f]}" for f in sorted(_OLD_GRADE_FLAGS))
                problems.append(f"{scheme['name']}, grade {g['grade']}: points={g['points']}, {flags}")
            g = converted
        grades.append(g)
    return {**{k: copy.deepcopy(v) for k, v in settings.DEFAULT_POLICY.items()}, **scheme,
            "grades": grades}


def convert_grading_schemes():
    """Brings a restored grading_schemes setting into the current shape
    (_convert_scheme); otherwise it would fail its check and the default
    schemes would be used instead. Raises RuntimeError, changing nothing, if
    a grade's flags match no category."""
    row = M.Setting.get_or_none(M.Setting.key == "grading_schemes")
    if row is None:
        return
    problems = []
    value = [_convert_scheme(s, problems) for s in row.value]
    if problems:
        raise RuntimeError(
            "These grades of the grading_schemes setting match no grade category, so converting "
            "them would change how they count in the GPAs. Correct them in the dump and restore "
            "again:\n  " + "\n  ".join(problems))
    if value != row.value:
        M.Setting.update(value=value).where(M.Setting.id == row.id).execute()


def _pg_env(cfg: dict) -> dict:
    """The environment for a Postgres client program to reach the configured server."""
    env = dict(os.environ)
    for key, var in (("host", "PGHOST"), ("port", "PGPORT"), ("user", "PGUSER"), ("password", "PGPASSWORD")):
        if cfg["db_args"].get(key) is not None:
            env[var] = str(cfg["db_args"][key])
    return env


def _load_dump(cfg: dict, dump_path: str):
    subprocess.run(["psql", "-X", "-q", "-v", "ON_ERROR_STOP=1", "-d", cfg["db_name"], "-f", dump_path],
                   env=_pg_env(cfg), check=True, stdout=subprocess.DEVNULL)


def restore(cfg: dict, dump_path: str) -> list[tuple]:
    """Replaces the contents of the configured database with the dump's data,
    in the current schema. ``M.db`` must be initialised. Returns the report
    of ``copy_legacy_data``."""
    with M.db.connection_context():
        M.db.execute_sql("DROP SCHEMA IF EXISTS legacy CASCADE; DROP SCHEMA IF EXISTS public CASCADE; "
                         "CREATE SCHEMA public")
    _load_dump(cfg, dump_path)
    with M.db.connection_context(), M.db.atomic():
        M.db.execute_sql("ALTER SCHEMA public RENAME TO legacy; CREATE SCHEMA public")
        migrate.apply_migrations()
        report = copy_legacy_data()
        convert_grading_schemes()
        M.db.execute_sql("DROP SCHEMA legacy CASCADE")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("cfg_file_path", help="Configuration file path.")
    parser.add_argument("dump_path", help="A plain-SQL pg_dump file.")
    parser.add_argument("--yes", action="store_true", help="Confirm that the database's contents may be destroyed.")
    args = parser.parse_args()
    with open(args.cfg_file_path, "r") as cfg_file:
        cfg = json.load(cfg_file)
    if not args.yes:
        parser.exit(1, f"This destroys everything in database {cfg['db_name']!r}. Re-run with --yes.\n")
    M.db.init(cfg["db_name"], **cfg["db_args"])
    report = restore(cfg, args.dump_path)
    print(f"{'table':<28}{'in dump':>9}{'restored':>10}{'seeded':>8}")
    for table, legacy_rows, copied, added in report:
        print(f"{table:<28}{'-' if legacy_rows is None else legacy_rows:>9}{copied:>10}{added:>8}")
