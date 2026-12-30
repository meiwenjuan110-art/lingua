from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.deps import COOKIE_NAME, extract_request_token, get_current_user, require_admin
from app.models import User
from app.schemas import (
    AdminResetPasswordRequest,
    AdminUserUpdateRequest,
    AdminVideoVisibilityRequest,
    ChangePasswordRequest,
    LoginRequest,
    ProfileUpdateRequest,
    RegisterRequest,
    WechatLoginRequest,
)
from app.services import auth_service
from app.services.auth_service import AuthError

router = APIRouter(tags=["auth"])


def _auth_payload(db: Session, user: User, token: str, expires) -> dict:
    return {
        "token": token,
        "token_type": "bearer",
        "expires_at": expires.isoformat() if hasattr(expires, "isoformat") else str(expires),
        "user": auth_service.user_public(user),
    }


def _raise(exc: AuthError):
    raise HTTPException(exc.status_code, exc.message) from exc


@router.post("/auth/register")
def register(payload: RegisterRequest, request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    try:
        user = auth_service.register_user(
            db, email=payload.email, phone=payload.phone, password=payload.password, nickname=payload.nickname
        )
    except AuthError as exc:
        _raise(exc)
    token, expires = auth_service.create_token(db, user, user_agent=request.headers.get("user-agent", ""))
    response.set_cookie(
        key=COOKIE_NAME, value=token, httponly=True, samesite="lax",
        max_age=max(1, int(get_settings().auth_token_days or 30)) * 86400, path="/",
    )
    return _auth_payload(db, user, token, expires)


@router.post("/auth/login")
def login(payload: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    identifier = (payload.identifier or payload.email or payload.phone or "").strip()
    if not identifier:
        raise HTTPException(422, "请填写邮箱或手机号")
    try:
        user = auth_service.authenticate(db, identifier, payload.password)
    except AuthError as exc:
        _raise(exc)
    token, expires = auth_service.create_token(db, user, user_agent=request.headers.get("user-agent", ""))
    response.set_cookie(
        key=COOKIE_NAME, value=token, httponly=True, samesite="lax",
        max_age=max(1, int(get_settings().auth_token_days or 30)) * 86400, path="/",
    )
    return _auth_payload(db, user, token, expires)


@router.post("/auth/wechat/login")
def wechat_login(payload: WechatLoginRequest, request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    try:
        user = auth_service.wechat_login(
            db, payload.code, nickname=payload.nickname, avatar_url=payload.avatar_url
        )
    except AuthError as exc:
        _raise(exc)
    token, expires = auth_service.create_token(db, user, user_agent=request.headers.get("user-agent", ""))
    response.set_cookie(
        key=COOKIE_NAME, value=token, httponly=True, samesite="lax",
        max_age=max(1, int(get_settings().auth_token_days or 30)) * 86400, path="/",
    )
    return _auth_payload(db, user, token, expires)


@router.post("/auth/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    token = extract_request_token(request)
    if token:
        auth_service.revoke_token(db, token)
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/auth/me")
def me(user: User = Depends(get_current_user)) -> dict:
    return {"user": auth_service.user_public(user)}


@router.patch("/auth/me")
def update_me(payload: ProfileUpdateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    try:
        updated = auth_service.update_profile(db, user, nickname=payload.nickname, avatar_url=payload.avatar_url)
    except AuthError as exc:
        _raise(exc)
    return {"user": auth_service.user_public(updated)}


@router.post("/auth/change-password")
def change_password(payload: ChangePasswordRequest, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    token = extract_request_token(request)
    try:
        auth_service.change_password(db, user, payload.old_password, payload.new_password, keep_token=token)
    except AuthError as exc:
        _raise(exc)
    return {"ok": True}


# --------------------------------------------------------------------------- admin user management

@router.get("/admin/overview")
def admin_overview(_admin: User = Depends(require_admin), db: Session = Depends(get_db)) -> dict:
    from app.models import BatchJob, JourneySession, Memo, Video, WordbookEntry
    from app.services import tutor

    users = db.query(User).all()
    videos = db.query(Video).all()
    return {
        "users": {
            "total": len(users),
            "active": sum(1 for u in users if u.status == "active"),
            "admins": sum(1 for u in users if u.role == "admin"),
            "refuse_non_english_on": sum(1 for u in users if tutor.refuse_enabled(u)),
        },
        "videos": {
            "total": len(videos),
            "ready": sum(1 for v in videos if v.status == "ready"),
            "public_demo": sum(1 for v in videos if v.is_demo),
            "private": sum(1 for v in videos if not v.is_demo),
        },
        "wordbook_entries": db.query(WordbookEntry).count(),
        "journey_sessions": db.query(JourneySession).count(),
        "batch_jobs": db.query(BatchJob).count(),
        "memos": db.query(Memo).count(),
    }


@router.get("/admin/users")
def admin_list_users(
    q: str = Query(default="", max_length=80),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    from app.models import BatchJob, JourneySession, Memo, Video, WordbookEntry
    from sqlalchemy import func

    data = auth_service.list_users(db, q, limit, offset)
    ids = [item["id"] for item in data["items"]]
    if ids:
        wc = dict(db.query(WordbookEntry.user_id, func.count(WordbookEntry.id)).filter(WordbookEntry.user_id.in_(ids)).group_by(WordbookEntry.user_id).all())
        vc = dict(db.query(Video.owner_user_id, func.count(Video.id)).filter(Video.owner_user_id.in_(ids)).group_by(Video.owner_user_id).all())
        jc = dict(db.query(JourneySession.user_id, func.count(JourneySession.id)).filter(JourneySession.user_id.in_(ids)).group_by(JourneySession.user_id).all())
        bc = dict(db.query(BatchJob.user_id, func.count(BatchJob.id)).filter(BatchJob.user_id.in_(ids)).group_by(BatchJob.user_id).all())
        mc = dict(db.query(Memo.user_id, func.count(Memo.id)).filter(Memo.user_id.in_(ids)).group_by(Memo.user_id).all())
        for item in data["items"]:
            uid = item["id"]
            item["counts"] = {
                "wordbook": int(wc.get(uid, 0)),
                "videos": int(vc.get(uid, 0)),
                "journeys": int(jc.get(uid, 0)),
                "batch_jobs": int(bc.get(uid, 0)),
                "memos": int(mc.get(uid, 0)),
            }
    return data


@router.patch("/admin/users/{user_id}")
def admin_update_user(
    user_id: int,
    payload: AdminUserUpdateRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    from app.services import tutor

    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, "用户不存在")
    try:
        updated = auth_service.admin_update_user(db, user, role=payload.role, status=payload.status, nickname=payload.nickname)
    except AuthError as exc:
        _raise(exc)
    if payload.refuse_non_english is not None:
        tutor.set_refuse_enabled(updated, payload.refuse_non_english)
        db.commit()
        db.refresh(updated)
    if updated.status != "active":
        auth_service.revoke_all_tokens(db, updated.id)
    return {"user": auth_service.user_public(updated)}


@router.post("/admin/users/{user_id}/reset-password")
def admin_reset_password(
    user_id: int,
    payload: AdminResetPasswordRequest,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, "用户不存在")
    try:
        auth_service.admin_reset_password(db, user, payload.new_password)
    except AuthError as exc:
        _raise(exc)
    return {"ok": True}


@router.delete("/admin/users/{user_id}")
def admin_delete_user(
    user_id: int,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    import shutil

    from app.models import BatchJob, JourneySession, Video, WordbookEntry

    if user_id == admin.id:
        raise HTTPException(409, "不能删除当前登录的管理员账号")
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, "用户不存在")
    if user.role == "admin":
        admins = db.query(User).filter(User.role == "admin", User.status == "active").count()
        if admins <= 1:
            raise HTTPException(409, "至少保留一个可用的管理员账号")

    from app.models import ChatMessage, ChatSession, Memo, MemoReview

    settings = get_settings()
    for msg in db.query(ChatMessage).filter(ChatMessage.user_id == user_id).all():
        db.delete(msg)
    for sess in db.query(ChatSession).filter(ChatSession.user_id == user_id).all():
        db.delete(sess)
    for memo in db.query(Memo).filter(Memo.user_id == user_id).all():
        db.delete(memo)
    for rev in db.query(MemoReview).filter(MemoReview.user_id == user_id).all():
        db.delete(rev)
    db.flush()
    entry_ids = [row[0] for row in db.query(WordbookEntry.id).filter(WordbookEntry.user_id == user_id).all()]
    for eid in entry_ids:
        shutil.rmtree(settings.recordings_path / str(eid), ignore_errors=True)
    db.query(WordbookEntry).filter(WordbookEntry.user_id == user_id).delete(synchronize_session=False)
    db.query(JourneySession).filter(JourneySession.user_id == user_id).delete(synchronize_session=False)
    db.query(BatchJob).filter(BatchJob.user_id == user_id).delete(synchronize_session=False)
    videos = db.query(Video).filter(Video.owner_user_id == user_id, Video.is_demo.is_(False)).all()
    for video in videos:
        vid = video.id
        db.delete(video)
        shutil.rmtree(settings.media_path / "videos" / vid, ignore_errors=True)
        shutil.rmtree(settings.media_path / "uploads" / vid, ignore_errors=True)
    db.delete(user)
    db.commit()
    return {"ok": True, "deleted_id": user_id}


@router.get("/admin/videos")
def admin_list_videos(
    limit: int = Query(default=80, ge=1, le=300),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    from app.models import Video
    from app.services import serializers

    rows = db.query(Video).order_by(Video.created_at.desc()).limit(limit).all()
    items = []
    for v in rows:
        item = serializers.video_to_dict(v)
        owner = db.get(User, v.owner_user_id) if v.owner_user_id else None
        item["owner"] = auth_service.user_public(owner) if owner else None
        items.append(item)
    return {"items": items}


@router.patch("/admin/videos/{video_id}/visibility")
def admin_set_video_visibility(
    video_id: str,
    payload: AdminVideoVisibilityRequest,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """Admin decides whether a lesson is visible to every signed-in user.

    visible=True publishes the lesson to all users (also records the uploader's share opt-in if the
    video was uploaded without it, since the admin explicitly chose to share it);
    visible=False hides it from other users again (the uploader still keeps access).
    """
    from app.models import Video
    from app.services import serializers

    video = db.get(Video, video_id)
    if video is None:
        raise HTTPException(404, "视频不存在或已删除")
    if video.is_demo:
        raise HTTPException(409, "演示课默认对所有用户可见，无需设置")
    if payload.visible:
        video.is_shared = True
        video.shared_approved = True
    else:
        # Revoke sharing completely: the lesson goes back to uploader + admin only.
        video.is_shared = False
        video.shared_approved = False
    db.commit()
    db.refresh(video)
    return {"ok": True, "video": serializers.video_to_dict(video)}
