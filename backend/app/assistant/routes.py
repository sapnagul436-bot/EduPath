"""/api/v1/assistant - grounded guidance chat. Students only; every conversation is private to its owner."""
from flask import Blueprint, current_app, request
from flask_login import current_user

from ..extensions import db, limiter
from ..schemas.assistant import ChatIn, PageQuery
from ..services import assistant as svc
from ..utils.api import audit, fail, login_required_api, ok, parse, students_only_guard

bp = Blueprint("assistant_api", __name__, url_prefix="/api/v1/assistant")
bp.before_request(students_only_guard)


@bp.errorhandler(svc.AssistantError)
def _handle(e):
    db.session.rollback()
    return fail(e.message, e.status, e.code)


def _limit():
    return limiter.limit(lambda: current_app.config["RATELIMIT_ASSISTANT"])


@bp.post("/chat")
@login_required_api
@_limit()
def chat():
    body, err = parse(ChatIn)
    if err:
        return err
    result = svc.chat(current_user, body.message, conversation_id=body.conversation_id, language=body.language)
    audit("assistant.chat", "ai_conversation", result["conversation_id"],
          {"intent": result["intent"], "generated_by": result["generated_by"], "language": result["language"]})
    db.session.commit()
    return ok(result, 201)


@bp.get("/conversations")
@login_required_api
def conversations():
    q, err = parse(PageQuery, request.args.to_dict())
    if err:
        return err
    items, meta = svc.list_conversations(current_user, q.page, q.per_page)
    return ok(items, **meta)


@bp.get("/conversations/<int:cid>")
@login_required_api
def conversation(cid):
    return ok(svc.get_conversation(current_user, cid))


@bp.delete("/conversations/<int:cid>")
@login_required_api
@_limit()
def delete_conversation(cid):
    svc.delete_conversation(current_user, cid)
    audit("assistant.delete_conversation", "ai_conversation", cid)
    db.session.commit()
    return ok({"deleted": True})
