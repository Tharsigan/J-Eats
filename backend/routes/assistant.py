"""Joe, the J-Eats assistant. Everything here is a thin layer over assistant/.

GET    /api/ai/status                         {enabled, languages, betaLanguages, noticeVersion,
                                              maxMessageChars}; with a token also noticeAccepted.
                                              Never the model, key or limits' internals.
POST   /api/ai/privacy/accept                 {noticeVersion} -> {ok}
GET    /api/ai/conversations                  my last 20: [{id, title, lastMessageAt, language}]
POST   /api/ai/conversations                  a new, empty conversation (notice accepted)
GET    /api/ai/conversations/<id>             {id, title, messages[]}; cards rebuilt from the database now
DELETE /api/ai/conversations/<id>             hard delete, with its messages and feedback
DELETE /api/ai/conversations                  delete all of mine -> {ok, deleted}
POST   /api/ai/conversations/<id>/messages    {message, clientMessageId, page?} -> AssistantReply
GET    /api/ai/suggestions                    starter questions for my role
POST   /api/ai/messages/<id>/feedback         {rating: up|down, comment?}

Someone else's conversation or message answers 404, exactly like a missing one.
Errors: {"error", "code"} with 400, 428 privacy_notice_required, 404, 409, 429
(+ Retry-After) or 503. See docs/joe-assistant.md.
"""
from flask import Blueprint, jsonify, request

from assistant import conversations, service
from auth import current_user, optional_user, require_auth

bp = Blueprint("assistant", __name__)


@bp.get("/ai/status")
def status():
    return jsonify(service.status(optional_user()))


@bp.post("/ai/privacy/accept")
@require_auth
def accept_privacy():
    body = request.get_json(silent=True) or {}
    service.accept_notice(current_user(), body.get("noticeVersion"))
    return jsonify(ok=True)


@bp.get("/ai/conversations")
@require_auth
def list_conversations():
    return jsonify(conversations.list_for(current_user()))


@bp.post("/ai/conversations")
@require_auth
def create_conversation():
    user = current_user()
    service.require_on()
    service.require_notice(user)
    return jsonify(conversations.create(user)), 201


@bp.get("/ai/conversations/<conversation_id>")
@require_auth
def get_conversation(conversation_id):
    user = current_user()
    conv = conversations.get_owned(user, conversation_id)
    return jsonify(service.conversation_json(user, conv))


@bp.delete("/ai/conversations/<conversation_id>")
@require_auth
def delete_conversation(conversation_id):
    conversations.delete(current_user(), conversation_id)
    return jsonify(ok=True)


@bp.delete("/ai/conversations")
@require_auth
def delete_all_conversations():
    return jsonify(ok=True, deleted=conversations.delete_all(current_user()))


@bp.post("/ai/conversations/<conversation_id>/messages")
@require_auth
def send_message(conversation_id):
    return jsonify(service.send_message(current_user(), conversation_id, request.get_json(silent=True)))


@bp.get("/ai/suggestions")
@require_auth
def suggestions():
    return jsonify(suggestions=service.suggestions(current_user()))


@bp.post("/ai/messages/<message_id>/feedback")
@require_auth
def feedback(message_id):
    service.feedback(current_user(), message_id, request.get_json(silent=True))
    return jsonify(ok=True)
