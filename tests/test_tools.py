"""Calls every tool through a real MCP client session (in memory)."""

import json
from dataclasses import replace
from datetime import date, timedelta

import pytest
from mcp.client.client import Client

from crm_mcp.server import create_server

pytestmark = pytest.mark.anyio


def data(result):
    assert not result.is_error, result.content
    if result.structured_content is not None:
        sc = result.structured_content
        return sc.get("result", sc) if isinstance(sc, dict) else sc
    return json.loads(result.content[0].text)


async def test_lists_all_tools_with_safety_annotations(settings):
    async with Client(create_server(settings)) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
    assert set(tools) == {"search_customers", "get_customer_summary", "list_inactive_customers", "sales_report",
                          "add_note", "create_followup_task", "update_customer_status"}
    assert tools["search_customers"].annotations.read_only_hint is True
    assert tools["add_note"].annotations.read_only_hint is False
    assert tools["update_customer_status"].annotations.destructive_hint is True


async def test_read_only_mode_hides_write_tools(settings):
    async with Client(create_server(replace(settings, read_only=True))) as client:
        names = {t.name for t in (await client.list_tools()).tools}
    assert names == {"search_customers", "get_customer_summary", "list_inactive_customers", "sales_report"}


async def test_search_and_summary(settings):
    async with Client(create_server(settings)) as client:
        found = data(await client.call_tool("search_customers", {"limit": 5}))
        assert found["count"] == 5
        top = found["customers"][0]
        assert top["lifetime_value"] >= found["customers"][-1]["lifetime_value"]
        summary = data(await client.call_tool("get_customer_summary", {"customer_id": top["id"]}))
    assert summary["customer"]["id"] == top["id"]
    assert summary["lifetime_value"] == top["lifetime_value"]
    assert len(summary["recent_orders"]) <= 5


async def test_inactive_customers_are_really_inactive(settings):
    async with Client(create_server(settings)) as client:
        res = data(await client.call_tool("list_inactive_customers", {"days": 60}))
    assert res["count"] > 0
    assert all(c["days_since_last_order"] >= 60 for c in res["customers"])


async def test_sales_report_totals_match(settings):
    async with Client(create_server(settings)) as client:
        rep = data(await client.call_tool("sales_report", {"period_days": 90}))
    assert rep["orders"] == sum(p["orders"] for p in rep["by_product"])
    assert abs(rep["revenue"] - sum(p["revenue"] for p in rep["by_product"])) < 0.05


async def test_write_tools_and_audit_log(settings):
    async with Client(create_server(settings)) as client:
        note = data(await client.call_tool("add_note", {"customer_id": 1, "text": "Sent win-back offer."}))
        assert note["saved"]
        due = (date.today() + timedelta(days=3)).isoformat()
        task = data(await client.call_tool("create_followup_task",
                                           {"customer_id": 1, "title": "Call about renewal", "due_date": due}))
        assert task["due_date"] == due
        upd = data(await client.call_tool("update_customer_status", {"customer_id": 1, "status": "at_risk"}))
        assert upd["new_status"] == "at_risk"
        summary = data(await client.call_tool("get_customer_summary", {"customer_id": 1}))
    assert any(n["body"] == "Sent win-back offer." for n in summary["notes"])
    assert any(t["title"] == "Call about renewal" for t in summary["open_tasks"])
    log = [json.loads(line) for line in settings.audit_log_path.read_text().splitlines()]
    assert [e["tool"] for e in log] == ["add_note", "create_followup_task", "update_customer_status",
                                       "get_customer_summary"]
    assert log[0]["kind"] == "write" and log[0]["args"]["customer_id"] == 1


@pytest.mark.parametrize("tool,args", [
    ("get_customer_summary", {"customer_id": 0}),            # below minimum
    ("get_customer_summary", {"customer_id": 99999}),        # unknown customer
    ("search_customers", {"limit": 500}),                    # over limit
    ("update_customer_status", {"customer_id": 1, "status": "deleted"}),  # not an allowed status
    ("add_note", {"customer_id": 1, "text": ""}),            # too short
    ("create_followup_task", {"customer_id": 1, "title": "Call", "due_date": "2020-01-01"}),  # past date
])
async def test_bad_input_is_rejected(settings, tool, args):
    async with Client(create_server(settings)) as client:
        result = await client.call_tool(tool, args)
    assert result.is_error


async def test_sql_injection_is_treated_as_text(settings):
    async with Client(create_server(settings)) as client:
        res = data(await client.call_tool("search_customers", {"query": "x' OR 1=1; DROP TABLE customers; --"}))
        assert res["count"] == 0
        still_there = data(await client.call_tool("search_customers", {"limit": 1}))
    assert still_there["count"] == 1
