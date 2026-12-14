"""Joe, the J-Eats assistant. Everything here is a thin layer over assistant/.

GET    /api/ai/status                         {enabled, languages, betaLanguages, noticeVersion,
                                              maxMessageChars, voice}; with a token also noticeAccepted.
                                              Never the model, key or limits' internals.
POST   /api/ai/privacy/accept                 {noticeVersion} -> {ok}
GET    /api/ai/conversations                  my last 20: [{id, title, lastMessageAt, language}]
POST   /api/ai/conversations                  a new, empty conversation (notice accepted)
GET    /api/ai/conversations/<id>             {id, title, messages[]}; cards rebuilt from the database now
DELETE /api/ai/conversations/<id>             hard delete, with its messages and feedback
DELETE /api/ai/conversations                  delete all of mine -> {ok, deleted}
POST   /api/ai/conversations/<id>/messages    {message, clientMessageId, page?} -> AssistantReply
GET    /api/ai/suggestions                    starter questions for my role
GET    /api/ai/hint?page=&cart=               Joe 2.0: page-aware greeting and chips (no Gemini call)
POST   /api/ai/messages/<id>/feedback         {rating: up|down, comment?}

Joe 2.0 confirmed actions (assistant/actions.py). Only the action's owner; anyone else gets 404.
GET    /api/ai/actions/<id>                   the action card now
PATCH  /api/ai/actions/<id>                   {quantities?, fulfillment?, slot?, payment?, addressId?,
                                              dropLocationId?, destination?, building?, currentLocation? {lat, lng}, date?, category?, description?}
                                              -> the card re-quoted (no Gemini call)
POST   /api/ai/actions/<id>/confirm           the user's confirmation: runs the existing J-Eats route as the
                                              user, verifies the result in the database -> the card with result
POST   /api/ai/actions/<id>/cancel

Voice input (assistant/transcribe.py): speech to editable text, never sent to Joe from here.
POST   /api/ai/transcribe                     multipart: audio (webm/ogg/mp4/wav/mp3), language auto|en|ta,
                                              durationMs -> {text, language, requestedLanguage, provider, ms}
                                              (413 too long, 415 not audio, 422 no speech, 429 limits)

Someone else's conversation or message answers 404, exactly like a missing one.
Errors: {"error", "code"} with 400, 428 privacy_notice_required, 404, 409, 429
(+ Retry-After) or 503. See docs/joe-assistant.md.
"""
from flask import Blueprint, jsonify, request

import json

from assistant import actions, conversations, service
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


@bp.get("/ai/hint")
@require_auth
def hint():
    try:
        cart = json.loads(request.args.get("cart") or "[]")
    except ValueError:
        cart = []
    return jsonify(service.page_hint(current_user(), request.args.get("page"), cart))


@bp.get("/ai/actions/<action_id>")
@require_auth
def get_action(action_id):
    return jsonify(actions.card(actions._row(current_user(), action_id)))


@bp.patch("/ai/actions/<action_id>")
@require_auth
def update_action(action_id):
    service.require_on()
    return jsonify(actions.update(current_user(), action_id, request.get_json(silent=True)))


@bp.post("/ai/actions/<action_id>/confirm")
@require_auth
def confirm_action(action_id):
    service.require_on()
    return jsonify(actions.confirm(current_user(), action_id))


@bp.post("/ai/actions/<action_id>/cancel")
@require_auth
def cancel_action(action_id):
    return jsonify(actions.cancel(current_user(), action_id))


@bp.post("/ai/transcribe")
@require_auth
def transcribe_audio():
    from assistant import transcribe
    user = current_user()
    service.require_on()
    service.require_notice(user)
    if (request.content_length or 0) > transcribe.max_bytes() + 64_000:
        raise transcribe.AssistantError(f"That recording is too long. Keep it under {transcribe.max_seconds()} seconds.",
                                        code="audio_too_large", status=413)
    f = request.files.get("audio")
    try:
        audio = f.read(transcribe.max_bytes() + 1) if f else b""
        mime = (f.mimetype if f else "") or request.form.get("mimeType", "")
        return jsonify(transcribe.transcribe(user, audio, mime, request.form.get("language", "auto"),
                                             request.form.get("durationMs")))
    finally:
        if f:
            f.close()  # Werkzeug may have spooled a large upload to a temporary file: gone now
        audio = None  # nothing of the recording outlives the request
