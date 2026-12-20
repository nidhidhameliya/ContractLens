"""
ContractLens — AI Chat API Router
Answers user questions grounded in their org's contracts, clauses, decisions, outcomes, and ChromaDB RAG.
"""

import json
import logging
import re

from fastapi import APIRouter, Depends, HTTPException
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_groq import ChatGroq
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.actions.outcome import Outcome
from app.contracts.contract import Contract
from app.contracts.contract_clause import ContractClause
from app.core.config import settings
from app.core.database import get_db
from app.core.jwt import get_current_user
from app.decisions.decision import Decision
from app.intelligence.decision import _query_historical_outcomes
from app.users.user import User

router = APIRouter()
logger = logging.getLogger(__name__)

CHAT_SYSTEM_PROMPT = """You are ContractLens AI, a procurement and contract intelligence assistant.
Answer the user's question clearly and concisely using ONLY the organization's contract, decision, and outcome data provided below.
If the data doesn't contain enough information, say so plainly. Format lists and figures cleanly with Markdown."""


class ChatRequest(BaseModel):
    message: str


class ChatResponse(BaseModel):
    reply: str
    context_used: list[str]


def _strip_think_tags(text: str) -> str:
    return re.sub(r"<think>.*?</think>", "", text or "", flags=re.DOTALL).strip()


def _build_org_context(org_id, query: str, db: Session) -> tuple[str, list[str]]:
    """Collects org-scoped contracts, decisions, outcomes, and ChromaDB matches."""
    context_used: list[str] = []
    sections: list[str] = []

    contracts = (
        db.query(Contract)
        .filter(Contract.org_id == org_id)
        .order_by(Contract.created_at.desc())
        .limit(20)
        .all()
    )
    if contracts:
        context_used.append("contracts")
        contract_rows = []
        for c in contracts:
            clause = (
                db.query(ContractClause)
                .filter(ContractClause.contract_id == c.id)
                .order_by(ContractClause.created_at.desc())
                .first()
            )
            contract_rows.append({
                "file_name": c.file_name,
                "status": c.status.value if c.status else None,
                "vendor_name": clause.vendor_name if clause else None,
                "annual_value": clause.contract_value_annual if clause else None,
                "currency": clause.currency if clause else "USD",
                "renewal_date": clause.renewal_date.isoformat() if clause and clause.renewal_date else None,
                "auto_renew": clause.auto_renew if clause else None,
                "notice_period_days": clause.notice_period_days if clause else None,
                "price_escalation_pct": clause.price_escalation_pct if clause else None,
            })
        sections.append(f"Contracts ({len(contract_rows)}):\n{json.dumps(contract_rows, indent=2)}")

    decisions = (
        db.query(Decision)
        .join(Contract, Decision.contract_id == Contract.id)
        .filter(Contract.org_id == org_id)
        .order_by(Decision.created_at.desc())
        .limit(20)
        .all()
    )
    if decisions:
        context_used.append("decisions")
        decision_rows = [
            {
                "situation": d.situation,
                "root_cause": d.root_cause,
                "recommended_action": d.recommended_action.value if d.recommended_action else None,
                "risk_level": d.risk_level.value if d.risk_level else None,
                "approval_status": d.approval_status.value if d.approval_status else None,
                "expected_impact": d.expected_impact_json,
            }
            for d in decisions
        ]
        sections.append(f"Decisions ({len(decision_rows)}):\n{json.dumps(decision_rows, indent=2)}")

    outcomes = (
        db.query(Outcome)
        .join(Decision, Outcome.decision_id == Decision.id)
        .join(Contract, Decision.contract_id == Contract.id)
        .filter(Contract.org_id == org_id)
        .order_by(Outcome.created_at.desc())
        .limit(10)
        .all()
    )
    if outcomes:
        context_used.append("outcomes")
        outcome_rows = [
            {
                "expected_outcome": o.expected_outcome,
                "actual_outcome": o.actual_outcome,
                "result": o.result.value if o.result else None,
                "spend_delta_amount": o.spend_delta_amount,
            }
            for o in outcomes
        ]
        sections.append(f"Verified Outcomes ({len(outcome_rows)}):\n{json.dumps(outcome_rows, indent=2)}")

    rag_history = _query_historical_outcomes(vendor="", risk_type=query)
    if rag_history and rag_history != "None":
        context_used.append("chromadb_rag")
        sections.append(f"Similar Past Decisions (RAG):\n{rag_history}")

    return ("\n\n".join(sections) if sections else "No contracts or decisions found for this organization yet."), context_used


@router.post("", response_model=ChatResponse)
def chat_with_contracts(
    payload: ChatRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Answers natural-language questions about the org's contracts, risks, and savings."""
    message = payload.message.strip()
    if not message:
        raise HTTPException(status_code=400, detail="Message cannot be empty")

    if not settings.groq_api_key or settings.groq_api_key == "your_groq_api_key_here":
        raise HTTPException(status_code=503, detail="GROQ_API_KEY is not configured")

    context_text, context_used = _build_org_context(current_user.org_id, message, db)

    try:
        llm = ChatGroq(
            api_key=settings.groq_api_key,
            model_name=settings.groq_model,
            temperature=0.2,
            max_tokens=1024,
        )
        response = llm.invoke([
            SystemMessage(content=CHAT_SYSTEM_PROMPT),
            HumanMessage(content=f"Organization Data:\n{context_text}\n\nUser Question: {message}"),
        ])
        reply = _strip_think_tags(response.content)
        return ChatResponse(reply=reply or "I couldn't generate a response.", context_used=context_used)
    except Exception as exc:
        logger.error(f"[Chat] LLM invocation failed: {exc}")
        raise HTTPException(status_code=502, detail=f"AI service error: {exc}")
