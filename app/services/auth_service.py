"""Account registration / login / sessions / WeChat mini-program login."""
from __future__ import annotations

import logging
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.models import AuthToken, User, iso, now_utc
from app.services import security

logger = logging.getLogger("lingua.auth")

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
PHONE_RE = re.compile(r"^\+?\d[\d\-\s]{5,19}$")


class AuthError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def norm_email(value: str | None) -> str | None:
    text = (value or "").strip().lower()
    if not text:
        return None
    if not EMAIL_RE.match(text):
        raise AuthError("邮箱格式不正确", 422)
    return text


def norm_phone(value: str | None) -> str | None:
    text = re.sub(r"[\s\-]", "", (value or "").strip())
    if not text:
        return None
    if not PHONE_RE.match(text):
        raise AuthError("手机号格式不正确", 422)
    return text


def validate_password(password: str | None) -> str:
    raw = str(password or "")
    if len(raw) < 6:
        raise AuthError("密码至少需要 6 位", 422)
    if len(raw) > 128:
        raise AuthError("密码过长", 422)
    return raw


def user_public(user: User) -> dict:
    prefs = user.prefs if isinstance(user.prefs, dict) else {}
    ai_prefs = prefs.get("ai") if isinstance(prefs.get("ai"), dict) else {}
    return {
        "id": user.id,
        "email": user.email or "",
        "phone": user.phone or "",
        "nickname": user.nickname or "",
        "avatar_url": user.avatar_url or "",
        "role": user.role or "user",
        "status": user.status or "active",
        "has_password": bool(user.password_hash),
        "wechat_bound": bool(user.wechat_openid),
        # 「拒绝回答」标签：是否开启仅回答英语学习范围（默认关闭）
        "refuse_non_english": bool(ai_prefs.get("refuse_non_english", False)),
        "created_at": iso(user.created_at),
        "last_login_at": iso(user.last_login_at),
    }


def _ensure_active(user: User) -> None:
    if (user.status or "active") != "active":
        raise AuthError("账号已被停用，请联系管理员", 403)


def register_user(
    db: Session,
    *,
    email: str | None = None,
    phone: str | None = None,
    password: str | None = None,
    nickname: str | None = None,
    role: str = "user",
) -> User:
    email_n = norm_email(email)
    phone_n = norm_phone(phone)
    if not email_n and not phone_n:
        raise AuthError("请填写邮箱或手机号", 422)
    pwd = validate_password(password)
    if email_n and db.query(User).filter(func.lower(User.email) == email_n).first():
        raise AuthError("该邮箱已注册，请直接登录", 409)
    if phone_n and db.query(User).filter(User.phone == phone_n).first():
        raise AuthError("该手机号已注册，请直接登录", 409)
    display = (nickname or "").strip()
    if not display:
        if email_n:
            display = email_n.split("@", 1)[0]
        elif phone_n:
            display = f"用户{phone_n[-4:]}"
        else:
            display = "学习者"
    user = User(
        email=email_n,
        phone=phone_n,
        password_hash=security.hash_password(pwd),
        nickname=display[:40],
        role="admin" if role == "admin" else "user",
        status="active",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def authenticate(db: Session, identifier: str, password: str) -> User:
    ident = (identifier or "").strip()
    if "@" in ident:
        user = db.query(User).filter(func.lower(User.email) == ident.lower()).first()
    else:
        digits = norm_phone(ident) if ident else None
        user = db.query(User).filter(User.phone == digits).first() if digits else None
    if user is None or not security.verify_password(password, user.password_hash):
        raise AuthError("账号或密码不正确", 401)
    _ensure_active(user)
    user.last_login_at = now_utc()
    db.commit()
    db.refresh(user)
    return user


def create_token(db: Session, user: User, settings: Settings | None = None, user_agent: str | None = None) -> tuple[str, datetime]:
    settings = settings or get_settings()
    raw = security.new_token()
    expires = now_utc() + timedelta(days=max(1, int(settings.auth_token_days or 30)))
    token = AuthToken(
        user_id=user.id,
        token_hash=security.hash_token(raw),
        expires_at=expires,
        user_agent=(user_agent or "")[:280] or None,
    )
    db.add(token)
    user.last_login_at = user.last_login_at or now_utc()
    db.commit()
    return raw, expires


def user_from_token(db: Session, raw_token: str | None) -> User | None:
    if not raw_token:
        return None
    row = (
        db.query(AuthToken)
        .filter(AuthToken.token_hash == security.hash_token(raw_token.strip()))
        .first()
    )
    if row is None or row.revoked_at is not None:
        return None
    expires = row.expires_at
    if expires is not None:
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        if expires <= now_utc():
            return None
    user = db.get(User, row.user_id)
    if user is None or (user.status or "active") != "active":
        return None
    return user


def revoke_token(db: Session, raw_token: str | None) -> None:
    if not raw_token:
        return
    row = (
        db.query(AuthToken)
        .filter(AuthToken.token_hash == security.hash_token(raw_token.strip()))
        .first()
    )
    if row is not None and row.revoked_at is None:
        row.revoked_at = now_utc()
        db.commit()


def revoke_all_tokens(db: Session, user_id: int, *, keep: str | None = None) -> int:
    keep_hash = security.hash_token(keep.strip()) if keep else None
    query = db.query(AuthToken).filter(AuthToken.user_id == user_id, AuthToken.revoked_at.is_(None))
    if keep_hash:
        query = query.filter(AuthToken.token_hash != keep_hash)
    count = query.update({"revoked_at": now_utc()}, synchronize_session=False)
    db.commit()
    return int(count or 0)


def change_password(db: Session, user: User, old_password: str | None, new_password: str, *, keep_token: str | None = None) -> None:
    if user.password_hash:
        if not security.verify_password(old_password or "", user.password_hash):
            raise AuthError("当前密码不正确", 400)
    pwd = validate_password(new_password)
    user.password_hash = security.hash_password(pwd)
    user.updated_at = now_utc()
    db.commit()
    revoke_all_tokens(db, user.id, keep=keep_token)


def update_profile(db: Session, user: User, *, nickname: str | None = None, avatar_url: str | None = None) -> User:
    if nickname is not None:
        nick = nickname.strip()
        if not nick:
            raise AuthError("昵称不能为空", 422)
        user.nickname = nick[:40]
    if avatar_url is not None:
        user.avatar_url = avatar_url.strip()[:500]
    user.updated_at = now_utc()
    db.commit()
    db.refresh(user)
    return user


def wechat_code2session(code: str, settings: Settings | None = None) -> dict:
    """Exchange mini-program wx.login code for openid/unionid via official jscode2session API."""
    settings = settings or get_settings()
    appid = (getattr(settings, "wechat_app_id", "") or "").strip()
    secret = (getattr(settings, "wechat_app_secret", "") or "").strip()
    if not appid or not secret:
        raise AuthError("微信登录尚未配置：请设置 WECHAT_APP_ID / WECHAT_APP_SECRET", 503)
    if not (code or "").strip():
        raise AuthError("缺少微信登录 code", 422)
    try:
        resp = httpx.get(
            "https://api.weixin.qq.com/sns/jscode2session",
            params={"appid": appid, "secret": secret, "js_code": code.strip(), "grant_type": "authorization_code"},
            timeout=10.0,
        )
        data = resp.json()
    except Exception as exc:  # noqa: BLE001
        raise AuthError(f"微信登录服务暂不可用：{str(exc)[:120]}", 502) from exc
    if data.get("errcode"):
        message = data.get("errmsg") or "微信登录失败"
        raise AuthError(f"微信登录失败：{message}", 400)
    if not data.get("openid"):
        raise AuthError("微信登录未返回 openid", 502)
    return data


def wechat_login(
    db: Session,
    code: str,
    *,
    nickname: str | None = None,
    avatar_url: str | None = None,
    settings: Settings | None = None,
) -> User:
    data = wechat_code2session(code, settings)
    openid = str(data["openid"])
    user = db.query(User).filter(User.wechat_openid == openid).first()
    if user is None:
        display = (nickname or "").strip() or "微信用户"
        user = User(
            email=None,
            phone=None,
            password_hash=None,
            nickname=display[:40],
            avatar_url=(avatar_url or "").strip()[:500],
            role="user",
            status="active",
            wechat_openid=openid,
            wechat_unionid=str(data.get("unionid") or "") or None,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
    else:
        _ensure_active(user)
        if data.get("unionid") and not user.wechat_unionid:
            user.wechat_unionid = str(data["unionid"])
        if nickname and (not user.nickname or user.nickname == "微信用户"):
            user.nickname = nickname.strip()[:40]
        if avatar_url and not user.avatar_url:
            user.avatar_url = avatar_url.strip()[:500]
        user.last_login_at = now_utc()
        db.commit()
        db.refresh(user)
    return user


# --------------------------------------------------------------------------- admin user management

def list_users(db: Session, q: str = "", limit: int = 50, offset: int = 0) -> dict:
    query = db.query(User)
    text = (q or "").strip()
    if text:
        like = f"%{text.lower()}%"
        query = query.filter(
            or_(
                func.lower(User.email).like(like),
                func.lower(User.phone).like(like),
                func.lower(User.nickname).like(like),
            )
        )
    total = query.count()
    rows = query.order_by(User.id.asc()).offset(max(0, offset)).limit(max(1, min(200, limit))).all()
    return {"items": [user_public(u) for u in rows], "total": total}


def admin_update_user(db: Session, user: User, *, role: str | None = None, status: str | None = None, nickname: str | None = None) -> User:
    if role is not None:
        if role not in {"user", "admin"}:
            raise AuthError("角色仅支持 user / admin", 422)
        if user.role == "admin" and role != "admin":
            admins = db.query(User).filter(User.role == "admin", User.status == "active").count()
            if admins <= 1:
                raise AuthError("至少保留一个可用的管理员账号", 409)
        user.role = role
    if status is not None:
        if status not in {"active", "disabled"}:
            raise AuthError("状态仅支持 active / disabled", 422)
        if user.role == "admin" and status != "active":
            admins = db.query(User).filter(User.role == "admin", User.status == "active").count()
            if admins <= 1:
                raise AuthError("至少保留一个可用的管理员账号", 409)
        user.status = status
    if nickname is not None:
        nick = nickname.strip()
        if nick:
            user.nickname = nick[:40]
    user.updated_at = now_utc()
    db.commit()
    db.refresh(user)
    return user


def admin_reset_password(db: Session, user: User, new_password: str) -> None:
    pwd = validate_password(new_password)
    user.password_hash = security.hash_password(pwd)
    user.updated_at = now_utc()
    db.commit()
    revoke_all_tokens(db, user.id)


# --------------------------------------------------------------------------- schema migration / default admin

def migrate_account_schema(db_path: Path, settings: Settings) -> None:
    """Idempotent SQLite schema migration for multi-user support.

    - Creates a default admin account if the users table is empty (existing single-user data is
      assigned to it so the current owner keeps their wordbook / uploads / progress).
    - Adds owner_user_id / user_id columns to videos, journey_sessions, batch_jobs.
    - Rebuilds wordbook_entries with (user_id, lemma_key, item_type) uniqueness.
    """
    if not db_path.exists():
        return
    conn = sqlite3.connect(str(db_path), timeout=30)
    try:
        conn.execute("PRAGMA foreign_keys=OFF")
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "users" not in tables:
            return

        admin_id = None
        row = conn.execute("SELECT id, role FROM users ORDER BY id LIMIT 1").fetchone()
        if row is not None:
            admin_id = int(row[0])
        else:
            email = (settings.admin_email or "admin@lingua.local").strip().lower()
            phone = (settings.admin_phone or "").strip() or None
            pwd = settings.admin_password or "lingua123456"
            now = datetime.now(timezone.utc).isoformat()
            cur = conn.execute(
                "INSERT INTO users (email, phone, password_hash, nickname, avatar_url, role, status, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, '', 'admin', 'active', ?, ?)",
                (email, phone, security.hash_password(pwd), "管理员", now, now),
            )
            admin_id = int(cur.lastrowid)

        def columns(table: str) -> set[str]:
            return {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}

        for table, col in (("videos", "owner_user_id"), ("journey_sessions", "user_id"), ("batch_jobs", "user_id")):
            if table in tables and col not in columns(table):
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} INTEGER")

        if "videos" in tables:
            conn.execute(
                "UPDATE videos SET owner_user_id=? WHERE (is_demo IS NULL OR is_demo=0) AND owner_user_id IS NULL",
                (admin_id,),
            )
        if "journey_sessions" in tables:
            conn.execute("UPDATE journey_sessions SET user_id=? WHERE user_id IS NULL", (admin_id,))
        if "batch_jobs" in tables:
            conn.execute("UPDATE batch_jobs SET user_id=? WHERE user_id IS NULL", (admin_id,))

        if "wordbook_entries" in tables:
            wb_cols = columns("wordbook_entries")
            indexes = list(conn.execute("PRAGMA index_list(wordbook_entries)"))
            needs_rebuild = "user_id" not in wb_cols
            if not needs_rebuild:
                # Check the unique index covers user_id (old unique was lemma_key+item_type only).
                for idx in indexes:
                    idx_name = idx[1]
                    idx_cols = [r[2] for r in conn.execute(f"PRAGMA index_info('{idx_name}')")]
                    if set(idx_cols) == {"lemma_key", "item_type"}:
                        needs_rebuild = True
                        break
            if needs_rebuild:
                conn.execute("DROP TABLE IF EXISTS wordbook_entries_new")
                conn.execute(
                    """CREATE TABLE wordbook_entries_new (
                        id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER,
                        term VARCHAR(160) NOT NULL,
                        lemma VARCHAR(120) NOT NULL,
                        lemma_key VARCHAR(140) NOT NULL,
                        item_type VARCHAR(20) NOT NULL,
                        ipa VARCHAR(160),
                        meaning_zh TEXT NOT NULL DEFAULT '',
                        en_def TEXT,
                        usage_pattern TEXT,
                        level VARCHAR(20) NOT NULL DEFAULT 'cet4',
                        cet_tags JSON NOT NULL DEFAULT '[]',
                        audio_us TEXT,
                        audio_uk TEXT,
                        contexts JSON NOT NULL DEFAULT '[]',
                        source_video_id VARCHAR(40),
                        source_title VARCHAR(300),
                        status VARCHAR(20) NOT NULL DEFAULT 'new',
                        mastery INTEGER NOT NULL DEFAULT 0,
                        created_at DATETIME,
                        updated_at DATETIME,
                        CONSTRAINT uq_wordbook_user_term UNIQUE (user_id, lemma_key, item_type)
                    )"""
                )
                src_cols = [
                    c for c in (
                        "id", "user_id", "term", "lemma", "lemma_key", "item_type", "ipa", "meaning_zh", "en_def",
                        "usage_pattern", "level", "cet_tags", "audio_us", "audio_uk", "contexts", "source_video_id",
                        "source_title", "status", "mastery", "created_at", "updated_at",
                    ) if c in wb_cols or c == "user_id"
                ]
                select_exprs = []
                for c in src_cols:
                    if c == "user_id":
                        select_exprs.append(f"COALESCE(user_id, {int(admin_id)})" if "user_id" in wb_cols else str(int(admin_id)))
                    elif c in {"cet_tags", "contexts"}:
                        select_exprs.append(f"COALESCE({c}, '[]')")
                    elif c in {"meaning_zh"}:
                        select_exprs.append(f"COALESCE({c}, '')")
                    elif c in {"level", "status"}:
                        select_exprs.append(f"COALESCE({c}, 'cet4')" if c == "level" else f"COALESCE({c}, 'new')")
                    elif c in {"mastery"}:
                        select_exprs.append(f"COALESCE({c}, 0)")
                    else:
                        select_exprs.append(c)
                conn.execute(
                    f"INSERT INTO wordbook_entries_new ({', '.join(src_cols)}) SELECT {', '.join(select_exprs)} FROM wordbook_entries"
                )
                conn.execute("DROP TABLE wordbook_entries")
                conn.execute("ALTER TABLE wordbook_entries_new RENAME TO wordbook_entries")
                conn.execute("CREATE INDEX IF NOT EXISTS ix_wordbook_entries_user_id ON wordbook_entries (user_id)")
                conn.execute("CREATE INDEX IF NOT EXISTS ix_wordbook_status ON wordbook_entries (status)")
            else:
                conn.execute("UPDATE wordbook_entries SET user_id=? WHERE user_id IS NULL", (admin_id,))
                conn.execute("CREATE INDEX IF NOT EXISTS ix_wordbook_entries_user_id ON wordbook_entries (user_id)")
        conn.commit()
    finally:
        conn.close()
