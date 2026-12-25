"""PostgreSQL access where the database itself decides what each person can read.

Every query runs in its own read-only transaction that first takes the role of
the person asking (table permissions) and their id (row-level security).
"""

from contextlib import contextmanager
from decimal import Decimal

from psycopg.errors import InsufficientPrivilege
from sqlalchemy import create_engine, text
from sqlalchemy.exc import ProgrammingError

from backend import policy as p
from backend.storage import db

# The kind of access each database role gives: an index into p.scopes.
ROLES = {"lms_homeroom": 0, "lms_subject_teacher": 1, "lms_school_admin": 2}
TABLES = {
    p.P: db.grade.name,
    p.B: db.behavior.name,
    p.A: db.attendance.name,
    p.F: db.feedback.name,
}

UNSAFE_ACCOUNT = text("""
    SELECT rolsuper OR rolbypassrls OR EXISTS (
        SELECT FROM pg_class WHERE relkind IN ('r', 'p') AND relowner = r.oid
    ) FROM pg_roles r WHERE rolname = session_user
""")
# Tables with student data that a role can read without any row filter.
UNPROTECTED = text("""
    SELECT c.relname FROM pg_class c
    WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r', 'p', 'v', 'm')
      AND NOT c.relrowsecurity AND c.relname <> ALL (:reference)
      AND EXISTS (
        SELECT FROM unnest(CAST(:roles AS text[])) AS role
        WHERE has_table_privilege(role, c.oid, 'SELECT')
      )
""")
REFERENCE = [t.name for t in (db.school, db.year, db.term, db.subject)]


def plain(value):
    # PostgreSQL returns exact decimals for sums and averages of whole numbers.
    if isinstance(value, Decimal):
        return int(value) if value.as_tuple().exponent == 0 else float(value)
    return value


class Reader:
    def __init__(self, url, timeout):
        self.checked = False
        self.timeout = str(timeout)
        self.engine = create_engine(
            url, pool_pre_ping=True, connect_args={"connect_timeout": 3}
        )

    def check(self):
        """Refuse an account that ignores RLS, and tables that forgot it."""
        if self.checked:
            return
        with self.engine.connect() as conn:
            if conn.execute(UNSAFE_ACCOUNT).scalar_one():
                raise RuntimeError(
                    "Tài khoản PostgreSQL của chatbot không được là superuser, "
                    "có BYPASSRLS hoặc sở hữu bảng."
                )
            names = conn.execute(
                UNPROTECTED, {"reference": REFERENCE, "roles": list(ROLES)}
            ).scalars()
            if names := sorted(names):
                raise RuntimeError("Bảng chưa bật RLS: " + ", ".join(names))
        self.checked = True

    @contextmanager
    def session(self, user):
        """A transaction that sees only what this person may see."""
        self.check()
        with self.engine.begin() as conn:
            conn.execute(text("SET TRANSACTION READ ONLY"))
            # "true" limits each setting to this transaction, so a pooled
            # connection never carries one person's rights to the next.
            conn.execute(
                text(
                    "SELECT set_config('app.user_id', :user, true), "
                    "set_config('statement_timeout', :timeout, true)"
                ),
                {"user": user, "timeout": self.timeout},
            )
            role = conn.execute(text("SELECT access.my_role()")).scalar_one()
            p.permit(role in ROLES)
            conn.execute(text("SELECT set_config('role', :role, true)"), {"role": role})
            try:
                yield conn, role
            except ProgrammingError as error:
                if isinstance(error.orig, InsufficientPrivilege):
                    p.permit(False)
                raise

    def execute(self, stmt, user):
        p.permit(user)
        with self.session(user) as (conn, _):
            return [
                {k: plain(v) for k, v in row.items()}
                for row in conn.execute(stmt).mappings()
            ]

    def can_read(self, user, table):
        with self.session(user) as (conn, _):
            return conn.execute(
                text(
                    "SELECT has_table_privilege(CAST(to_regclass(:name) AS oid), 'SELECT')"
                ),
                {"name": f'public."{table}"'},
            ).scalar_one()

    def context(self, user):
        """Replace the rights declared in policy.py with the ones in the database."""
        with self.session(user["id"]) as (conn, role):

            def column(sql, **values):
                return list(conn.execute(text(sql), values).scalars())

            index = ROLES[role]
            allowed = column(
                "SELECT name FROM unnest(CAST(:names AS text[])) AS name "
                "WHERE has_table_privilege(format('public.%I', name), 'SELECT')",
                names=list(TABLES.values()),
            )
            [(school_id, school)] = conn.execute(
                text(
                    "SELECT s.id, s.name FROM access.my_account() a "
                    "JOIN schools s ON s.id = a.school"
                )
            )
            return dict(
                user,
                school_id=school_id,
                school=school,
                scopes=[p.scopes[index], "selected_class"],
                operations=p.ops[:-1] if index == 1 else p.ops,
                # RLS already leaves out every class this person cannot open.
                classes=column("SELECT name FROM classes ORDER BY id"),
                subjects=column(
                    "SELECT code FROM subjects "
                    "WHERE id IN (SELECT access.my_subjects()) ORDER BY id"
                ),
                periods=column(
                    "SELECT name FROM semesters "
                    "WHERE id IN (SELECT access.my_terms()) ORDER BY id"
                ),
                permissions=[
                    p.permissions[d] for d, t in TABLES.items() if t in allowed
                ],
            )
