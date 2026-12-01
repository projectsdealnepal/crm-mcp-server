"""The MCP server: CRM tools that Claude, ChatGPT, Cursor or any MCP client can call.

Safety design
- Every tool validates its input (types, ranges, lengths) before touching the database.
- Read tools and write tools are separate; set CRM_READ_ONLY=true and write tools are not exposed at all.
- Tools carry MCP annotations (read-only / destructive hints) so clients can ask the user before writes.
- Every call is written to an audit log (data/audit.jsonl by default).
- No tool deletes data, and no tool accepts raw SQL.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta, timezone
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from . import __version__
from .audit import AuditLog
from .config import Settings
from .db import connect, rows

Status = Literal["lead", "active", "at_risk", "churned"]
Segment = Literal["SMB", "Mid-Market", "Enterprise"]
CustomerId = Annotated[int, Field(ge=1, description="Customer ID, from search_customers")]

READ = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)
WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False)
UPDATE = ToolAnnotations(read_only_hint=False, destructive_hint=True, idempotent_hint=True, open_world_hint=False)

INSTRUCTIONS = """Tools for a B2B CRM: customers, orders, notes and follow-up tasks.
Start with search_customers or list_inactive_customers to find customer IDs.
Money amounts are in USD. Before using a write tool, tell the user what you are about to change."""


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def create_server(settings: Settings | None = None) -> MCPServer:
    settings = settings or Settings.from_env()
    conn = connect(settings.db_path)
    audit = AuditLog(settings.audit_log_path)
    mcp = MCPServer(name="crm", title="CRM MCP Server", version=__version__, instructions=INSTRUCTIONS)

    def customer_or_error(customer_id: int) -> sqlite3.Row:
        row = conn.execute("SELECT * FROM customers WHERE id = ?", (customer_id,)).fetchone()
        if row is None:
            raise ToolError(f"No customer with id {customer_id}. Use search_customers to find the right id.")
        return row

    # ---------------------------------------------------------------- read tools

    def search_customers(
        query: Annotated[str, Field(max_length=100, description="Name, company or email fragment. Empty = all.")] = "",
        status: Status | None = None,
        segment: Segment | None = None,
        limit: Annotated[int, Field(ge=1, le=50)] = 10,
    ) -> dict[str, Any]:
        """Find customers by name, company or email, optionally filtered by status and segment."""
        sql = """
            SELECT c.id, c.name, c.company, c.email, c.country, c.segment, c.status,
                   COALESCE(SUM(o.amount), 0) AS lifetime_value, MAX(o.ordered_at) AS last_order_at
            FROM customers c LEFT JOIN orders o ON o.customer_id = c.id
            WHERE (c.name LIKE :q OR c.company LIKE :q OR c.email LIKE :q)
              AND (:status IS NULL OR c.status = :status)
              AND (:segment IS NULL OR c.segment = :segment)
            GROUP BY c.id ORDER BY lifetime_value DESC LIMIT :limit
        """
        found = rows(conn.execute(sql, {"q": f"%{query.strip()}%", "status": status, "segment": segment, "limit": limit}))
        for r in found:
            r["lifetime_value"] = round(r["lifetime_value"], 2)
        return {"count": len(found), "customers": found}

    def get_customer_summary(customer_id: CustomerId) -> dict[str, Any]:
        """Everything about one customer: profile, revenue, recent orders, notes and open tasks."""
        c = dict(customer_or_error(customer_id))
        stats = conn.execute(
            "SELECT COUNT(*) AS orders, COALESCE(SUM(amount),0) AS revenue, MAX(ordered_at) AS last_order_at "
            "FROM orders WHERE customer_id = ?", (customer_id,)).fetchone()
        last = stats["last_order_at"]
        days_since = (_now() - datetime.fromisoformat(last)).days if last else None
        return {
            "customer": c,
            "lifetime_value": round(stats["revenue"], 2),
            "order_count": stats["orders"],
            "last_order_at": last,
            "days_since_last_order": days_since,
            "recent_orders": rows(conn.execute(
                "SELECT id, product, amount, ordered_at FROM orders WHERE customer_id = ? "
                "ORDER BY ordered_at DESC LIMIT 5", (customer_id,))),
            "notes": rows(conn.execute(
                "SELECT id, body, author, created_at FROM notes WHERE customer_id = ? "
                "ORDER BY created_at DESC LIMIT 10", (customer_id,))),
            "open_tasks": rows(conn.execute(
                "SELECT id, title, due_date FROM tasks WHERE customer_id = ? AND status = 'open' "
                "ORDER BY due_date", (customer_id,))),
        }

    def list_inactive_customers(
        days: Annotated[int, Field(ge=7, le=730, description="No orders in at least this many days")] = 60,
        min_lifetime_value: Annotated[float, Field(ge=0)] = 0,
        limit: Annotated[int, Field(ge=1, le=100)] = 20,
    ) -> dict[str, Any]:
        """Customers who have bought before but not in the last N days, most valuable first.
        Use it to find churn risks and win-back opportunities."""
        cutoff = (_now() - timedelta(days=days)).isoformat()
        sql = """
            SELECT c.id, c.name, c.company, c.segment, c.status,
                   ROUND(SUM(o.amount), 2) AS lifetime_value, MAX(o.ordered_at) AS last_order_at
            FROM customers c JOIN orders o ON o.customer_id = c.id
            GROUP BY c.id
            HAVING MAX(o.ordered_at) < :cutoff AND SUM(o.amount) >= :minv
            ORDER BY lifetime_value DESC LIMIT :limit
        """
        found = rows(conn.execute(sql, {"cutoff": cutoff, "minv": min_lifetime_value, "limit": limit}))
        for r in found:
            r["days_since_last_order"] = (_now() - datetime.fromisoformat(r["last_order_at"])).days
        return {"days": days, "count": len(found), "customers": found}

    def sales_report(
        period_days: Annotated[int, Field(ge=1, le=365, description="Report on the last N days")] = 30,
    ) -> dict[str, Any]:
        """Revenue, order count, top customers and revenue by product and segment for the last N days."""
        since = (_now() - timedelta(days=period_days)).isoformat()
        total = conn.execute(
            "SELECT COUNT(*) AS orders, COALESCE(ROUND(SUM(amount),2),0) AS revenue FROM orders WHERE ordered_at >= ?",
            (since,)).fetchone()
        return {
            "period_days": period_days,
            "revenue": total["revenue"],
            "orders": total["orders"],
            "top_customers": rows(conn.execute(
                "SELECT c.id, c.name, c.company, ROUND(SUM(o.amount),2) AS revenue FROM orders o "
                "JOIN customers c ON c.id = o.customer_id WHERE o.ordered_at >= ? "
                "GROUP BY c.id ORDER BY revenue DESC LIMIT 5", (since,))),
            "by_product": rows(conn.execute(
                "SELECT product, COUNT(*) AS orders, ROUND(SUM(amount),2) AS revenue FROM orders "
                "WHERE ordered_at >= ? GROUP BY product ORDER BY revenue DESC", (since,))),
            "by_segment": rows(conn.execute(
                "SELECT c.segment, COUNT(*) AS orders, ROUND(SUM(o.amount),2) AS revenue FROM orders o "
                "JOIN customers c ON c.id = o.customer_id WHERE o.ordered_at >= ? "
                "GROUP BY c.segment ORDER BY revenue DESC", (since,))),
        }

    # --------------------------------------------------------------- write tools

    def add_note(
        customer_id: CustomerId,
        text: Annotated[str, Field(min_length=3, max_length=2000, description="The note to save")],
    ) -> dict[str, Any]:
        """Add a note to a customer's record. Adds only; never edits or deletes existing notes."""
        customer_or_error(customer_id)
        cur = conn.execute(
            "INSERT INTO notes (customer_id, body, author, created_at) VALUES (?,?,?,?)",
            (customer_id, text.strip(), "ai-assistant", _now().isoformat()))
        conn.commit()
        return {"saved": True, "note_id": cur.lastrowid, "customer_id": customer_id}

    def create_followup_task(
        customer_id: CustomerId,
        title: Annotated[str, Field(min_length=3, max_length=200)],
        due_date: Annotated[date, Field(description="YYYY-MM-DD, today or later")],
    ) -> dict[str, Any]:
        """Create a follow-up task for a customer (for example a call or a renewal email)."""
        customer_or_error(customer_id)
        if due_date < _now().date():
            raise ToolError("due_date is in the past. Pick today or a later date.")
        if due_date > _now().date() + timedelta(days=365):
            raise ToolError("due_date is more than a year away.")
        cur = conn.execute(
            "INSERT INTO tasks (customer_id, title, due_date, created_at) VALUES (?,?,?,?)",
            (customer_id, title.strip(), due_date.isoformat(), _now().isoformat()))
        conn.commit()
        return {"created": True, "task_id": cur.lastrowid, "customer_id": customer_id, "due_date": due_date.isoformat()}

    def update_customer_status(customer_id: CustomerId, status: Status) -> dict[str, Any]:
        """Change a customer's status (lead, active, at_risk, churned). Returns the old and new value."""
        old = customer_or_error(customer_id)["status"]
        conn.execute("UPDATE customers SET status = ? WHERE id = ?", (status, customer_id))
        conn.commit()
        return {"updated": old != status, "customer_id": customer_id, "old_status": old, "new_status": status}

    # ------------------------------------------------------------------ register

    for fn in (search_customers, get_customer_summary, list_inactive_customers, sales_report):
        mcp.add_tool(audit.wrap(fn, kind="read"), annotations=READ, structured_output=True)

    if not settings.read_only:
        mcp.add_tool(audit.wrap(add_note, kind="write"), annotations=WRITE, structured_output=True)
        mcp.add_tool(audit.wrap(create_followup_task, kind="write"), annotations=WRITE, structured_output=True)
        mcp.add_tool(audit.wrap(update_customer_status, kind="write"), annotations=UPDATE, structured_output=True)

    return mcp
