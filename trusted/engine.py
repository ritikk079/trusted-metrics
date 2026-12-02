"""Turn a metric request into SQL. Only certified names get into the SQL text; values are parameters."""
from datetime import date

import yaml

from . import db


class Refused(Exception):
    """The question cannot be answered reliably. The message says why."""


class Engine:
    def __init__(self, folder=None):
        self.folder = folder or db.data_dir()
        self.con = db.connect(self.folder)
        spec = yaml.safe_load((db.ROOT / "metrics.yaml").read_text(encoding="utf-8"))
        self.metrics = spec["metrics"]
        self.dimensions = spec["dimensions"]
        self.first, self.last = self.con.execute(
            "SELECT MIN(date), MAX(date) FROM session_facts").fetchone()
        self.blocked = db.blocked_metrics(self.con, self.metrics)

    def values(self, dimension):
        self._known_dimension(dimension)
        return [r[0] for r in self.con.execute(
            f"SELECT DISTINCT {dimension} FROM session_facts ORDER BY 1")]

    def _known_dimension(self, name):
        if name not in self.dimensions:
            raise Refused(f"'{name}' is not a certified dimension.")

    def query(self, metric, start_date, end_date, filters=None, group_by=None):
        if metric not in self.metrics:
            raise Refused(f"'{metric}' is not a certified metric.")
        if metric in self.blocked:
            raise Refused(f"'{metric}' is blocked because the data failed its quality checks.")
        try:
            start, end = date.fromisoformat(start_date), date.fromisoformat(end_date)
        except (TypeError, ValueError):
            raise Refused("Dates must be written as YYYY-MM-DD.")
        if start > end:
            raise Refused("The start date is after the end date.")
        if start.isoformat() < self.first or end.isoformat() > self.last:
            raise Refused(f"The data only covers {self.first} to {self.last}.")

        where, params = ["date BETWEEN ? AND ?"], [start.isoformat(), end.isoformat()]
        for name, value in (filters or {}).items():
            if not value:
                continue
            known = self.values(name)
            if value not in known:
                raise Refused(f"No data for {name} = '{value}'.")
            where.append(f"{name} = ?")
            params.append(value)

        select, tail = f"{self.metrics[metric]['sql']} AS value, COUNT(*) AS sessions", ""
        if group_by:
            self._known_dimension(group_by)
            select = f"{group_by}, {select}"
            tail = f" GROUP BY {group_by} ORDER BY sessions DESC, {group_by}"
        sql = f"SELECT {select} FROM session_facts WHERE {' AND '.join(where)}{tail}"

        rows = self.con.execute(sql, params).fetchall()
        if group_by:
            result = [{group_by: r[0], "value": r[1], "sessions": r[2]} for r in rows]
        else:
            result = [{"value": rows[0][0], "sessions": rows[0][1]}]
        if not result or all(r["sessions"] == 0 for r in result):
            raise Refused("No sessions match this question.")
        return {
            "metric": metric,
            "definition": self.metrics[metric]["description"],
            "unit": self.metrics[metric]["unit"],
            "period": [start.isoformat(), end.isoformat()],
            "filters": {k: v for k, v in (filters or {}).items() if v},
            "sql": sql,
            "params": params,
            "rows": result,
        }
