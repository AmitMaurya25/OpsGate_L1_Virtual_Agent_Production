import re
import time
from typing import Optional
from opsgate.config import settings
from opsgate.db_center import OpsGateDataCenter
from opsgate.guardrails import evaluate_input_guardrails
from opsgate.mcp_tools import MCPToolset
from opsgate.rag_engine import HybridSelfRAG
from opsgate.schemas import AgentResponse, TicketDraft


class OpsGateL1Agent:
    """4-path context-engineered L1 IT Support Agent with guardrails, Hybrid Self-RAG, MCP tools, and HITL escalation."""

    def __init__(self, db: Optional[OpsGateDataCenter] = None) -> None:
        self.db = db or OpsGateDataCenter()
        self.rag = HybridSelfRAG(self.db)
        self.tools = MCPToolset(self.db)

    def _synthesize_with_optional_llm(self, prompt: str, kb_context: str) -> Optional[str]:
        if settings.groq_api_key:
            try:
                from groq import Groq

                client = Groq(api_key=settings.groq_api_key)
                completion = client.chat.completions.create(
                    model=settings.groq_model,
                    messages=[
                        {
                            "role": "system",
                            "content": "You are OpsGate L1 Virtual Agent. Answer concisely using ONLY the verified KB context provided.",
                        },
                        {"role": "user", "content": f"User issue: {prompt}\n\nVerified KB:\n{kb_context}"},
                    ],
                    temperature=0.2,
                    max_tokens=260,
                )
                return completion.choices[0].message.content
            except Exception:
                return None
        return None

    def _classify_category_and_priority(self, lower: str) -> tuple[str, str]:
        if any(k in lower for k in ["stolen", "phishing", "breach", "security", "ransomware"]):
            return "Security", "P1"
        if any(k in lower for k in ["mfa", "iam", "admin account", "lockout", "authenticator", "otp"]):
            return "Identity & Access", "P2"
        if any(k in lower for k in ["laptop", "screen", "battery", "dock", "monitor", "hardware", "power on"]):
            return "Hardware", "P2"
        if any(k in lower for k in ["outlook", "printer", "office", "teams", "app"]):
            return "Software & Apps", "P3"
        return "Network", "P3"

    def run(self, raw_prompt: str) -> AgentResponse:
        t0 = time.perf_counter()

        # Stage 1: Input Guardrails
        guard = evaluate_input_guardrails(raw_prompt)
        if not guard.allowed:
            latency = max(12, int((time.perf_counter() - t0) * 1000))
            self.db.record_telemetry("Procedural", "guardrail_block", f"{guard.matched_rule}: {raw_prompt[:60]}", latency, 0.0)
            return AgentResponse(
                route="guardrail_block",
                badge=f"Guardrail · {guard.matched_rule}",
                content=guard.reason,
                latency_ms=latency,
            )

        prompt = raw_prompt.strip()
        lower = prompt.lower()

        # Path 1: Direct Chat
        direct_exact = {
            "hi",
            "hello",
            "hello opsgate",
            "who are you",
            "who are you?",
            "what is your role",
            "what is your role?",
            "are you available right now",
            "are you available right now?",
            "thanks",
            "thank you",
        }
        if lower in direct_exact or lower.startswith(("hi ", "hello ", "good morning", "thanks ", "thank you")):
            latency = max(25, int((time.perf_counter() - t0) * 1000))
            self.db.record_telemetry("Episodic", "normal_chat", "Direct greeting handled", latency, 0.0)
            return AgentResponse(
                route="normal_chat",
                badge="L1 Assistant · Direct",
                content="Hello! I am OpsGate L1 Virtual Agent. Describe your IT issue (VPN, Wi-Fi, MFA, Outlook, hardware, or security) or ask to check an existing ticket.",
                latency_ms=latency,
            )

        # Path 4: HITL Ticket Escalation
        escalation_triggers = [
            "cannot resolve",
            "still can't",
            "still get error",
            "not satisfied",
            "raise a ticket",
            "create a ticket",
            "escalate",
            "stolen",
            "won't power on",
            "none of the",
        ]
        if any(trig in lower for trig in escalation_triggers):
            category, priority = self._classify_category_and_priority(lower)
            routing = self.tools.lookup_team_routing(category)
            ticket_num = 1411 + len(self.db.get_tickets())
            ticket_id = f"INC00{ticket_num}"
            subject = prompt[:72] + ("..." if len(prompt) > 72 else "")
            draft = TicketDraft(
                ticket_id=ticket_id,
                subject=subject,
                category=category,
                priority=priority,  # type: ignore[arg-type]
                routed_team=routing["team"],
                team_email=routing["email"],
                assigned_person=routing["assignee"],
                actions_taken=[
                    "Validated user session & endpoint context",
                    f"Checked {category} runbook procedures",
                    "Prepared HITL escalation payload for user approval",
                ],
                approved=False,
            )
            latency = max(45, int((time.perf_counter() - t0) * 1000))
            self.db.record_telemetry(
                "Procedural",
                "ticket_escalation_hitl",
                f"Prepared HITL ticket {ticket_id} for {routing['team']}",
                latency,
                0.0,
            )
            return AgentResponse(
                route="ticket_escalation_hitl",
                badge=f"HITL Escalation · {priority}",
                content=(
                    f"Automatic L1 resolution is exhausted or escalated by policy. "
                    f"Review and approve the ticket below to assign it to **{routing['assignee']}** ({routing['team']})."
                ),
                latency_ms=latency,
                tool_outputs={"routing": routing},
                hitl=draft,
            )

        # Path 3: Deferred MCP Tools & Diagnostics
        diag_triggers = [
            "device context",
            "diagnostic",
            "open it support tickets",
            "open tickets",
            "inc00",
            "which team handles",
            "error log",
            "failure logs",
            "endpoint os",
            "sla priority",
            "adapter status",
        ]
        if any(trig in lower for trig in diag_triggers):
            device = self.tools.inspect_device_context()
            inc_match = re.search(r"inc\d+", lower)
            ticket_id = inc_match.group(0).upper() if inc_match else ""
            ticket_info = self.tools.lookup_tickets(ticket_id)

            if "identity" in lower or "mfa" in lower:
                routing = self.tools.lookup_team_routing("Identity & Access")
                content = (
                    f"Identity/MFA escalations route to **{routing['team']}** (`{routing['email']}`), "
                    f"lead assignee **{routing['assignee']}**."
                )
                outputs = {"routing": routing, "device": device}
            elif "matched_ticket" in ticket_info:
                tk = ticket_info["matched_ticket"]
                content = (
                    f"Ticket **{tk['ticket_id']}** (*{tk['subject']}*) is currently **{tk['status']}** "
                    f"with SLA priority **{tk['priority']}**, assigned to **{tk['assignee']}**."
                )
                outputs = {"ticket": tk, "device": device}
            else:
                open_list = ticket_info.get("tickets", [])
                top_tk = open_list[0] if open_list else {}
                content = (
                    f"Endpoint **{device['hostname']}** ({device['os_version']}, {device['vpn_client']}) checked. "
                    f"Latest diagnostic event: `{device['recent_vpn_event']}`. "
                    f"Active tickets in queue: **{len(open_list)}** (latest: **{top_tk.get('ticket_id', 'N/A')}** — {top_tk.get('status', 'N/A')})."
                )
                outputs = {"device": device, "tickets": ticket_info}

            latency = max(38, int((time.perf_counter() - t0) * 1000))
            self.db.record_telemetry("Semantic", "mcp_tool_lookup", "Executed MCP diagnostic & ITSM lookup", latency, 0.0)
            return AgentResponse(
                route="mcp_tool_lookup",
                badge="MCP Tool · Diagnostics",
                content=content,
                latency_ms=latency,
                tool_outputs=outputs,
            )

        # Path 2: Hybrid Self-RAG
        docs, confidence = self.rag.search(prompt, top_k=2)
        if docs and confidence >= 0.25:
            primary = docs[0]
            citations = [d["section"] for d in docs]
            kb_text = "\n".join([f"[{d['section']}] {d['title']}: {d['content']}" for d in docs])
            llm_answer = self._synthesize_with_optional_llm(prompt, kb_text)
            final_text = llm_answer or (
                f"Retrieved runbook guidance from **{primary['section']}** (**{primary['title']}**):\n\n{primary['content']}"
            )
            latency = max(55, int((time.perf_counter() - t0) * 1000))
            self.db.record_telemetry(
                "Semantic",
                "hybrid_rag",
                f"Retrieved {', '.join(citations)} (conf={confidence})",
                latency,
                confidence,
            )
            return AgentResponse(
                route="hybrid_rag",
                badge=f"Hybrid RAG · {primary['section']}",
                content=final_text,
                latency_ms=latency,
                rag_confidence=confidence,
                citations=citations,
            )

        # RAG Miss Fallback -> Auto-escalate to HITL Ticket Draft
        category, priority = self._classify_category_and_priority(lower)
        routing = self.tools.lookup_team_routing(category)
        ticket_id = f"INC00{1411 + len(self.db.get_tickets())}"
        draft = TicketDraft(
            ticket_id=ticket_id,
            subject=prompt[:72],
            category=category,
            priority=priority,  # type: ignore[arg-type]
            routed_team=routing["team"],
            team_email=routing["email"],
            assigned_person=routing["assignee"],
            actions_taken=["Searched Hybrid RAG knowledge base (low confidence)", "Prepared HITL ticket draft"],
            approved=False,
        )
        latency = max(50, int((time.perf_counter() - t0) * 1000))
        self.db.record_telemetry("Procedural", "ticket_escalation_hitl", f"RAG miss escalated to {ticket_id}", latency, confidence)
        return AgentResponse(
            route="ticket_escalation_hitl",
            badge="RAG Miss -> HITL",
            content=f"No high-confidence runbook matched your query. Approve below to raise **{ticket_id}** with **{routing['team']}**.",
            latency_ms=latency,
            rag_confidence=confidence,
            hitl=draft,
        )
