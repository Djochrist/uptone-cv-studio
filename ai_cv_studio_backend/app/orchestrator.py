"""Orchestrateur de l'agent de chat Uptone.

Boucle : message utilisateur -> modèle (API OpenAI-compatible) -> appel d'outil
validé -> exécution backend (ou action en attente de confirmation) -> réponse.
Le format des messages reproduit exactement celui vu à l'entraînement.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import desc, select, update
from sqlalchemy.orm import Session

from app.agent_prompt import (
    build_model_messages,
    clean_model_text,
    format_tool_error,
    format_tool_result,
    parse_tool_call,
    summarize_pending_action,
)
from app.config import (
    AGENT_MAX_HISTORY_MESSAGES,
    AGENT_MAX_TOOL_ITERATIONS,
    AGENT_PENDING_TTL_MINUTES,
)
from app.model_client import ModelClient, ModelClientError
from app.models import ChatMessage, Conversation, PendingAction, utcnow
from app.tool_service import (
    POLICY,
    canonical_hash,
    create_confirmation,
    execute_tool,
    validate_tool_args,
)

_TOOL_CALL_BLOCK_RE = re.compile(r"<tool_call>.*?</tool_call>", re.DOTALL)


def _uid(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex}"


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _iso(dt: datetime | None) -> str | None:
    return _as_utc(dt).isoformat() if dt is not None else None


def requires_confirmation(tool_name: str) -> bool:
    policy = POLICY.get(tool_name) or {}
    return bool(policy.get("requires_candidate_confirmation")) or tool_name == "update_cv_experience"


def _get_owned_conversation(db: Session, user_id: str, conversation_id: str) -> Conversation:
    conv = db.get(Conversation, conversation_id)
    if conv is None or conv.user_id != user_id:
        raise HTTPException(status_code=404, detail="Conversation introuvable.")
    return conv


def _load_history(db: Session, conversation_id: str) -> list[ChatMessage]:
    return list(
        db.scalars(
            select(ChatMessage)
            .where(ChatMessage.conversation_id == conversation_id)
            .order_by(ChatMessage.id.asc())
        ).all()
    )


def _add_message(
    db: Session,
    conversation: Conversation,
    role: str,
    content: str,
    tool_name: str | None = None,
    tool_arguments: dict | None = None,
) -> ChatMessage:
    message = ChatMessage(
        conversation_id=conversation.id,
        user_id=conversation.user_id,
        role=role,
        content=content,
        tool_name=tool_name,
        tool_arguments=tool_arguments,
    )
    conversation.updated_at = utcnow()
    db.add(message)
    db.add(conversation)
    return message


def _serialize_pending(pending: PendingAction) -> dict[str, Any]:
    return {
        "id": pending.id,
        "tool_name": pending.tool_name,
        "arguments": pending.arguments,
        "summary": pending.summary,
        "expires_at": _iso(pending.expires_at),
    }


def _record_tool_result(
    db: Session,
    conversation: Conversation,
    tool_name: str,
    arguments: dict,
    result: dict,
    tool_results: list[dict],
    client_actions: list[dict],
) -> None:
    content = format_tool_result(tool_name, result)
    _add_message(
        db, conversation, "tool", content,
        tool_name=tool_name, tool_arguments=arguments,
    )
    tool_results.append({"tool_name": tool_name, "arguments": arguments, "result": result})
    if isinstance(result, dict) and isinstance(result.get("client_action"), dict):
        client_actions.append(result["client_action"])


async def _run_loop(
    db: Session,
    conversation: Conversation,
    model_client: ModelClient,
    tool_results: list[dict],
    client_actions: list[dict],
) -> dict[str, Any]:
    user_id = conversation.user_id
    max_iterations = max(1, AGENT_MAX_TOOL_ITERATIONS)

    for _ in range(max_iterations):
        history = _load_history(db, conversation.id)
        messages = build_model_messages(history, AGENT_MAX_HISTORY_MESSAGES)
        raw = await model_client.generate(messages)
        text = clean_model_text(raw)
        has_tag, call = parse_tool_call(text)

        if not has_tag:
            reply = text or "Je n'ai pas de réponse à proposer pour le moment."
            _add_message(db, conversation, "assistant", reply)
            db.commit()
            return {
                "conversation_id": conversation.id,
                "status": "completed",
                "reply": reply,
                "pending_action": None,
                "tool_results": tool_results,
                "client_actions": client_actions,
            }

        _add_message(db, conversation, "assistant", text)

        if call is None:
            _add_message(
                db, conversation, "tool",
                "Erreur : appel d'outil illisible. Réémets un unique appel au format "
                '<tool_call>{"name": "...", "arguments": {...}}</tool_call>.',
            )
            db.commit()
            continue

        tool_name, arguments = call["name"], call["arguments"]
        try:
            validate_tool_args(tool_name, arguments)
        except HTTPException as exc:
            if exc.status_code == 404:
                error_text = f"Outil inconnu : {tool_name}. Utilise uniquement un outil disponible."
            else:
                error_text = format_tool_error(exc.detail)
            _add_message(
                db, conversation, "tool", error_text,
                tool_name=tool_name, tool_arguments=arguments,
            )
            db.commit()
            continue

        if requires_confirmation(tool_name):
            pending = PendingAction(
                id=_uid("pending"),
                user_id=user_id,
                conversation_id=conversation.id,
                tool_name=tool_name,
                arguments=arguments,
                args_hash=canonical_hash(arguments),
                summary=summarize_pending_action(tool_name, arguments),
                status="pending",
                expires_at=utcnow() + timedelta(minutes=AGENT_PENDING_TTL_MINUTES),
            )
            db.add(pending)
            db.commit()
            return {
                "conversation_id": conversation.id,
                "status": "awaiting_confirmation",
                "reply": None,
                "pending_action": _serialize_pending(pending),
                "tool_results": tool_results,
                "client_actions": client_actions,
            }

        try:
            result = execute_tool(db, user_id, tool_name, arguments)
        except HTTPException as exc:
            _add_message(
                db, conversation, "tool", format_tool_error(exc.detail),
                tool_name=tool_name, tool_arguments=arguments,
            )
            db.commit()
            continue

        _record_tool_result(
            db, conversation, tool_name, arguments, result, tool_results, client_actions
        )
        db.commit()

    reply = "Je n'ai pas pu terminer cette demande. Peux-tu préciser ce que tu souhaites faire ?"
    _add_message(db, conversation, "assistant", reply)
    db.commit()
    return {
        "conversation_id": conversation.id,
        "status": "completed",
        "reply": reply,
        "pending_action": None,
        "tool_results": tool_results,
        "client_actions": client_actions,
    }


async def chat_turn(
    db: Session,
    user_id: str,
    conversation_id: str | None,
    message: str,
    model_client: ModelClient,
) -> dict[str, Any]:
    text = (message or "").strip()
    if not text:
        raise HTTPException(status_code=422, detail="Message vide.")
    if conversation_id:
        conversation = _get_owned_conversation(db, user_id, conversation_id)
    else:
        conversation = Conversation(
            id=_uid("conv"), user_id=user_id, title=text[:80],
        )
        db.add(conversation)
    _add_message(db, conversation, "user", text)
    db.flush()

    try:
        return await _run_loop(db, conversation, model_client, [], [])
    except ModelClientError as exc:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Le service modèle est momentanément indisponible.",
        ) from exc


async def resolve_pending_action(
    db: Session,
    user_id: str,
    conversation_id: str,
    pending_id: str,
    approve: bool,
    model_client: ModelClient,
) -> dict[str, Any]:
    conversation = _get_owned_conversation(db, user_id, conversation_id)
    pending = db.get(PendingAction, pending_id)
    if (
        pending is None
        or pending.user_id != user_id
        or pending.conversation_id != conversation.id
    ):
        raise HTTPException(status_code=404, detail="Action en attente introuvable.")
    if pending.status != "pending":
        raise HTTPException(status_code=409, detail="Cette action a déjà été traitée.")
    now = utcnow()
    if _as_utc(pending.expires_at) <= now:
        db.execute(
            update(PendingAction)
            .where(PendingAction.id == pending.id, PendingAction.status == "pending")
            .values(status="expired", resolved_at=now)
            .execution_options(synchronize_session=False)
        )
        db.commit()
        raise HTTPException(status_code=409, detail="Cette action a expiré. Demandez à l'agent de la refaire.")

    if canonical_hash(pending.arguments) != pending.args_hash:
        db.execute(
            update(PendingAction)
            .where(PendingAction.id == pending.id, PendingAction.status == "pending")
            .values(status="cancelled", resolved_at=now)
            .execution_options(synchronize_session=False)
        )
        db.commit()
        raise HTTPException(
            status_code=409,
            detail="Les arguments de cette action ne correspondent plus. Demandez à l'agent de la refaire.",
        )

    tool_name = pending.tool_name
    arguments = pending.arguments
    new_status = "approved" if approve else "cancelled"
    result = db.execute(
        update(PendingAction)
        .where(
            PendingAction.id == pending.id,
            PendingAction.user_id == user_id,
            PendingAction.status == "pending",
        )
        .values(status=new_status, resolved_at=now)
        .execution_options(synchronize_session=False)
    )
    db.commit()
    if result.rowcount != 1:
        raise HTTPException(status_code=409, detail="Cette action a déjà été traitée.")

    tool_results: list[dict] = []
    client_actions: list[dict] = []

    if approve:
        try:
            create_confirmation(db, user_id, tool_name, arguments)
            executed = execute_tool(db, user_id, tool_name, arguments)
        except HTTPException as exc:
            error_text = format_tool_error(exc.detail)
            _add_message(
                db, conversation, "tool", error_text,
                tool_name=tool_name, tool_arguments=arguments,
            )
            db.commit()
            tool_results.append({
                "tool_name": tool_name,
                "arguments": arguments,
                "error": error_text,
            })
        else:
            _record_tool_result(
                db, conversation, tool_name, arguments, executed, tool_results, client_actions
            )
            db.commit()
    else:
        _add_message(
            db, conversation, "tool",
            "L'utilisateur a annulé cette action. Ne l'exécute pas.",
            tool_name=tool_name, tool_arguments=arguments,
        )
        db.commit()

    try:
        return await _run_loop(db, conversation, model_client, tool_results, client_actions)
    except ModelClientError as exc:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Le service modèle est momentanément indisponible.",
        ) from exc


def list_conversations(db: Session, user_id: str) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(Conversation)
        .where(Conversation.user_id == user_id)
        .order_by(desc(Conversation.updated_at), desc(Conversation.created_at))
    ).all()
    return [
        {
            "id": row.id,
            "title": row.title,
            "created_at": _iso(row.created_at),
            "updated_at": _iso(row.updated_at),
        }
        for row in rows
    ]


def _visible_messages(db: Session, conversation_id: str) -> list[dict[str, Any]]:
    visible = []
    for message in _load_history(db, conversation_id):
        if message.role == "user":
            visible.append({
                "role": "user",
                "content": message.content,
                "created_at": _iso(message.created_at),
            })
        elif message.role == "assistant":
            cleaned = _TOOL_CALL_BLOCK_RE.sub("", message.content or "").strip()
            if cleaned:
                visible.append({
                    "role": "assistant",
                    "content": cleaned,
                    "created_at": _iso(message.created_at),
                })
    return visible


def get_conversation(db: Session, user_id: str, conversation_id: str) -> dict[str, Any]:
    conversation = _get_owned_conversation(db, user_id, conversation_id)
    now = utcnow()
    pending_rows = db.scalars(
        select(PendingAction)
        .where(
            PendingAction.conversation_id == conversation.id,
            PendingAction.user_id == user_id,
            PendingAction.status == "pending",
        )
        .order_by(desc(PendingAction.created_at))
    ).all()
    pending = next(
        (p for p in pending_rows if _as_utc(p.expires_at) > now),
        None,
    )
    return {
        "id": conversation.id,
        "title": conversation.title,
        "created_at": _iso(conversation.created_at),
        "messages": _visible_messages(db, conversation.id),
        "pending_action": _serialize_pending(pending) if pending else None,
    }
