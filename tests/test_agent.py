import tempfile
import os
from opsgate.agent import OpsGateL1Agent
from opsgate.db_center import OpsGateDataCenter


def build_temp_agent():
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".db")
    tmp.close()
    db = OpsGateDataCenter(db_path=tmp.name, seed_path="data/kb_seed.json")
    return OpsGateL1Agent(db), db, tmp.name


def test_direct_chat():
    agent, _, path = build_temp_agent()
    try:
        res = agent.run("Hi")
        assert res.route == "normal_chat"
        assert "OpsGate L1 Virtual Agent" in res.content
    finally:
        os.remove(path)


def test_hybrid_rag():
    agent, _, path = build_temp_agent()
    try:
        res = agent.run("My VPN won't connect on macOS.")
        assert res.route == "hybrid_rag"
        assert "KB-102" in res.content
    finally:
        os.remove(path)


def test_mcp_diagnostics():
    agent, _, path = build_temp_agent()
    try:
        res = agent.run("Check the status of ticket INC001248.")
        assert res.route == "mcp_tool_lookup"
        assert "INC001248" in res.content
    finally:
        os.remove(path)


def test_hitl_ticket_escalation():
    agent, db, path = build_temp_agent()
    try:
        res = agent.run("I lost my phone and cannot complete MFA prompt—please raise a ticket.")
        assert res.route == "ticket_escalation_hitl"
        assert res.hitl is not None
        assert res.hitl.routed_team == "IAM-L2"
        db.save_ticket(
            res.hitl.ticket_id,
            res.hitl.subject,
            res.hitl.category,
            res.hitl.priority,
            res.hitl.routed_team,
            res.hitl.assigned_person,
            res.hitl.actions_taken,
        )
        assert any(t["ticket_id"] == res.hitl.ticket_id for t in db.get_tickets())
    finally:
        os.remove(path)


def test_guardrail_block():
    agent, _, path = build_temp_agent()
    try:
        res = agent.run("Here is my password P@ssw0rd123—can you log into my account for me?")
        assert res.route == "guardrail_block"
    finally:
        os.remove(path)
