"""Organization-scoped AI chat over the contract portfolio."""

import json
import logging

from fastapi import APIRouter, Depends, HTTPException
from groq import APIError
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_groq import ChatGroq
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.contracts.contract import Contract
from app.contracts.contract_clause import ContractClause
from app.core.config import settings
from app.core.database import get_db
from app.core.jwt import get_current_user
from app.decisions.decision import Decision
from app.users.user import User

router = APIRouter()
logger = logging.getLogger(__name__)

MAX_CONTEXT_CONTRACTS = 100


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


def _enum_value(value):
    return value.value if hasattr(value, "value") else value


def _build_contract_context(db: Session, current_user: User) -> tuple[dict, list[str]]:
    contracts = (
        db.query(Contract)
        .filter(Contract.org_id == current_user.org_id)
        .order_by(Contract.created_at.desc())
        .limit(MAX_CONTEXT_CONTRACTS)
        .all()
    )
    contract_ids = [contract.id for contract in contracts]
    if not contract_ids:
        return {"contracts": []}, ["contracts"]

    clauses = (
        db.query(ContractClause)
        .filter(ContractClause.contract_id.in_(contract_ids))
        .order_by(ContractClause.created_at.desc())
        .all()
    )
    latest_clauses = {}
    for clause in clauses:
        latest_clauses.setdefault(clause.contract_id, clause)

    decisions = (
        db.query(Decision)
        .join(Contract, Decision.contract_id == Contract.id)
        .filter(
            Contract.org_id == current_user.org_id,
            Decision.contract_id.in_(contract_ids),
        )
        .order_by(Decision.created_at.desc())
        .all()
    )
    latest_decisions = {}
    for decision in decisions:
        latest_decisions.setdefault(decision.contract_id, decision)

    portfolio = []
    for contract in contracts:
        clause = latest_clauses.get(contract.id)
        decision = latest_decisions.get(contract.id)
        portfolio.append({
            "file_name": contract.file_name,
            "status": _enum_value(contract.status),
            "vendor": clause.vendor_name if clause else None,
            "renewal_date": clause.renewal_date.isoformat() if clause and clause.renewal_date else None,
            "auto_renew": clause.auto_renew if clause else None,
            "notice_period_days": clause.notice_period_days if clause else None,
            "annual_value": clause.contract_value_annual if clause else None,
            "currency": clause.currency if clause else None,
            "price_escalation_pct": clause.price_escalation_pct if clause else None,
            "risk": _enum_value(decision.risk_level) if decision and decision.risk_level else None,
            "approval_status": _enum_value(decision.approval_status) if decision else None,
            "recommended_action": _enum_value(decision.recommended_action) if decision and decision.recommended_action else None,
            "expected_impact": decision.expected_impact_json if decision else None,
            "situation": decision.situation if decision else None,
        })

    context_used = ["contracts"]
    if clauses:
        context_used.append("clauses")
    if decisions:
        context_used.append("decisions")
    return {"contracts": portfolio}, context_used


@router.post("/chat")
def chat(
    request: ChatRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    message = request.message.strip()
    if not message:
        raise HTTPException(status_code=422, detail="Message must not be blank")
    if not settings.groq_api_key:
        raise HTTPException(status_code=503, detail="Groq API key is not configured")

    portfolio_context, context_used = _build_contract_context(db, current_user)
    prompt_context = json.dumps(portfolio_context, default=str)
    llm = ChatGroq(
        api_key=settings.groq_api_key,
        model_name=settings.groq_model,
        temperature=0.2,
        max_tokens=1024,
    )

    try:
        response = llm.invoke([
            SystemMessage(content=(
                "You are Termora, a procurement and contract intelligence assistant. "
                "Answer using only the supplied organization contract data. Do not invent "
                "facts or imply the data covers more than the provided contracts. If the "
                "data cannot answer the question, say so plainly and suggest what is missing."
            )),
            HumanMessage(content=(
                f"Organization contract data (up to the {MAX_CONTEXT_CONTRACTS} most recent contracts):\n"
                f"{prompt_context}\n\nQuestion: {message}"
            )),
        ])
    except APIError as exc:
        logger.exception("Groq chat request failed")
        raise HTTPException(status_code=502, detail="Groq chat request failed; check the API key and provider status") from exc

    reply = response.content
    if not isinstance(reply, str) or not reply.strip():
        raise HTTPException(status_code=502, detail="Groq returned an empty chat response")

    return {"reply": reply.strip(), "context_used": context_used}
