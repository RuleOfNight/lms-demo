"""Read-only ClickHouse access over HTTP. Values are always sent as parameters."""

import re

import httpx

from backend.query import compiler

TYPES = {int: "Int64", float: "Float64", str: "String"}
ESCAPES = str.maketrans({"\\": "\\\\", "\t": "\\t", "\n": "\\n", "\r": "\\r"})


def convert(stmt):
    """Turn SQLAlchemy's :name placeholders into typed ClickHouse parameters."""
    compiled = compiler.render(stmt)
    values = compiled.params
    # The statement has no text literals, so every :name is a placeholder.
    sql = re.sub(
        r":(\w+)", lambda m: f"{{{m[1]}:{TYPES[type(values[m[1]])]}}}", str(compiled)
    )
    return sql, {"param_" + k: str(v).translate(ESCAPES) for k, v in values.items()}


class Reader:
    def __init__(self, url, database, user, password, timeout):
        self.checked = False
        self.database = database
        self.client = httpx.Client(
            base_url=url,
            auth=(user, password),
            # The server's own limit should fire first and stop the query.
            timeout=timeout / 1000 + 1,
            trust_env=False,
        )

    def query(self, sql, params=None):
        response = self.client.post(
            "/",
            params={"database": self.database, **(params or {})},
            content=(sql + "\nFORMAT JSONCompact").encode(),
        )
        if response.is_error:
            raise RuntimeError("ClickHouse: " + response.text[:300])
        body = response.json()
        # A failure after the first rows arrives inside a successful response.
        if "exception" in body:
            raise RuntimeError("ClickHouse: " + body["exception"][:300])
        names = [column["name"] for column in body["meta"]]
        # Some versions send 64-bit integers as text.
        whole = [bool(re.search(r"\bU?Int64\b", c["type"])) for c in body["meta"]]
        return [
            {
                name: int(value) if integer and isinstance(value, str) else value
                for name, integer, value in zip(names, whole, row)
            }
            for row in body["data"]
        ]

    def check(self):
        """Refuse an account that could write, or that turns missing data into 0."""
        if self.checked:
            return
        found = self.query(
            "SELECT toInt64(getSetting('readonly')) AS readonly, "
            "toInt64(getSetting('join_use_nulls')) AS nulls"
        )[0]
        if not found["readonly"] or not found["nulls"]:
            raise RuntimeError(
                "Tài khoản ClickHouse cần readonly = 1 và join_use_nulls = 1."
            )
        self.checked = True

    def execute(self, stmt):
        self.check()
        return self.query(*convert(stmt))
