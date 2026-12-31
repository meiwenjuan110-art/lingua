"""复习闭环（PM-P0-3）后端回归：学完一节默认入本 → 首页「今日复习」有任务；到期不丢。

覆盖：
1. 新用户完成一节精听（全部一次通过、此前没有任何单词本词条）后，本课练习词自动加入单词本；
   /home/summary 返回 today_review.has_tasks / today_total ≥ 1、review_cta.label == 「今日复习」；
   /review/daily-plan 与 /review/sessions 至少有 1 张卡。
2. 跳过英文复述完成的旅程同样默认入本。
3. 老用户（有单词本新词）进入复习页有任务；到期/过期词不会因为跨天或旧 daily_plan 快照而丢失。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.db import get_session_factory
from app.models import DailyPlan, ReviewState

SUMMARY_TEXT = (
    "The talk is mainly about architecture and reliable energy. It explains how engineers analyze complex data "
    "to design sustainable systems, and why deliberate investment and global cooperation matter."
)


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _register(client, email: str) -> dict:
    resp = client.post("/api/v1/auth/register", json={"email": email, "password": "secret123", "nickname": "闭环用户"})
    assert resp.status_code == 200, resp.text
    return _auth(resp.json()["token"])


def _upload_ready_video(client, headers: dict, sample_media: dict, title: str) -> str:
    with open(sample_media["video"], "rb") as vf:
        up = client.post(
            "/api/v1/videos/upload",
            data={"subtitle_mode": "bilingual", "title": title},
            files={
                "file": ("sample.mp4", vf.read(), "video/mp4"),
                "subtitles_bilingual": ("b.srt", sample_media["srt"], "text/plain"),
            },
            headers=headers,
        )
    assert up.status_code == 202, up.text
    vid = up.json()["video_id"]
    detail = client.get(f"/api/v1/videos/{vid}", headers=headers)
    assert detail.status_code == 200 and detail.json()["video"]["status"] == "ready", detail.text
    return vid


def _complete_listening(client, sid: str, headers: dict, state: dict) -> dict:
    guard = 0
    while state["stage"] == "listening" and guard < 120:
        guard += 1
        wid = state["listening"]["current_word_id"]
        r = client.post(f"/api/v1/journey/{sid}/listening/answer", json={"word_id": wid, "passed": True}, headers=headers)
        assert r.status_code == 200, r.text
        state = r.json()["state"]
    assert state["stage"] == "video", state.get("stage")
    return state


def test_new_user_completes_lesson_then_home_and_review_have_tasks(client, sample_media):
    h = _register(client, "loop-new@example.com")
    vid = _upload_ready_video(client, h, sample_media, "复习闭环新用户")

    # 新用户此前没有任何单词本词条
    assert client.get("/api/v1/wordbook", headers=h).json()["counts"]["total"] == 0

    start = client.post(f"/api/v1/videos/{vid}/journey", json={"level": "cet4"}, headers=h)
    assert start.status_code == 200, start.text
    state = start.json()
    sid = state["session_id"]

    # 听力阶段全部一次通过（不会触发“没听对自动入本”）
    state = _complete_listening(client, sid, h, state)
    for idx in range(state["sentence_count"]):
        r = client.post(f"/api/v1/journey/{sid}/video/step", json={"step": "sentence", "sentence_index": idx}, headers=h)
        assert r.status_code == 200, r.text
        state = r.json()

    done = client.post(f"/api/v1/journey/{sid}/summary", json={"text": SUMMARY_TEXT, "used_voice": False}, headers=h)
    assert done.status_code == 200, done.text
    final = done.json()
    assert final["status"] == "completed" and final["stage"] == "done"

    # 复习闭环默认生效：完成一节即把本课练习词收入单词本
    wb = client.get("/api/v1/wordbook", headers=h).json()
    assert wb["counts"]["total"] >= 1
    assert all(w["in_wordbook"] for w in final["words"])

    # 首页「今日复习」有任务（新词也算今日任务，不再因 due_total=0 而隐藏入口）
    home = client.get("/api/v1/home/summary", headers=h).json()
    tr = home["today_review"]
    assert tr["recommended_new_count"] >= 1
    assert tr["today_total"] == tr["due_total"] + tr["recommended_new_count"] >= 1
    assert tr["has_tasks"] is True
    assert home["review_cta"]["label"] == "今日复习"
    assert home["review_cta"]["today_total"] >= 1 and home["review_cta"]["has_tasks"] is True

    # 复习页有任务：daily-plan 有建议新词，能开出至少 1 张卡
    plan = client.get("/api/v1/review/daily-plan", headers=h).json()
    assert plan["recommended_new_count"] >= 1
    assert len(plan["due_preview"]) == 0  # 新词不是“到期复习”，但计入建议新词
    sess = client.post("/api/v1/review/sessions", json={"mode": "text", "include_new": True}, headers=h)
    assert sess.status_code == 200, sess.text
    body = sess.json()
    assert body["total"] >= 1 and body["current"]["entry"]["term"]


def test_skipped_journey_still_enrolls_words(client, sample_media):
    h = _register(client, "loop-skip@example.com")
    vid = _upload_ready_video(client, h, sample_media, "复习闭环跳过复述")

    st = client.post(f"/api/v1/videos/{vid}/journey", json={"level": "cet4"}, headers=h).json()
    sid = st["session_id"]
    assert client.post(f"/api/v1/journey/{sid}/skip", json={"stage": "listening"}, headers=h).json()["stage"] == "video"
    assert client.post(f"/api/v1/journey/{sid}/skip", json={"stage": "video"}, headers=h).json()["stage"] == "summary"
    done = client.post(f"/api/v1/journey/{sid}/skip", json={"stage": "summary"}, headers=h)
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "completed"

    assert client.get("/api/v1/wordbook", headers=h).json()["counts"]["total"] >= 1
    home = client.get("/api/v1/home/summary", headers=h).json()
    assert home["today_review"]["has_tasks"] is True
    assert home["review_cta"]["label"] == "今日复习"
    sess = client.post("/api/v1/review/sessions", json={"mode": "text"}, headers=h)
    assert sess.status_code == 200 and sess.json()["total"] >= 1


def test_existing_user_review_tasks_and_overdue_not_lost(client):
    h = _register(client, "loop-old@example.com")
    entry = client.post(
        "/api/v1/wordbook",
        json={"term": "resilient", "item_type": "word", "meaning_zh": "有韧性的", "ipa": "/rɪˈzɪliənt/"},
        headers=h,
    )
    assert entry.status_code == 200, entry.text
    entry_id = entry.json()["entry"]["id"]

    # 老用户进入复习页有任务（未复习过的新词按建议新词下发）
    plan = client.get("/api/v1/review/daily-plan", headers=h).json()
    assert plan["due_total"] == 0 and plan["recommended_new_count"] == 1
    sess = client.post("/api/v1/review/sessions", json={"mode": "text"}, headers=h)
    assert sess.status_code == 200, sess.text
    sid = sess.json()["session_id"]
    assert sess.json()["total"] == 1

    # 复习一次 good → 明天到期
    r = client.post(f"/api/v1/review/sessions/{sid}/attempts", json={"entry_id": entry_id, "rating": "good"}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["review_state"]["interval_days"] == 1

    # 模拟“隔了 2 天才回来 + 昨天还留着一份旧的 daily_plan 快照”
    db = get_session_factory()()
    try:
        st = db.query(ReviewState).filter(ReviewState.entry_id == entry_id).first()
        assert st is not None
        now = datetime.now(timezone.utc)
        st.next_due_at = now - timedelta(days=2)
        yesterday = (now - timedelta(days=1)).astimezone(timezone(timedelta(hours=8))).date().isoformat()
        db.add(
            DailyPlan(
                user_id=st.user_id,
                plan_date=yesterday,
                due_ids=[],
                due_total=0,
                overdue_count=0,
                new_ids=[],
                recommended_new_count=0,
                user_override={},
                estimated_minutes=0,
            )
        )
        db.commit()
    finally:
        db.close()

    # 今日计划重新计算仍包含该到期词，且标记为过期 → 到期不丢
    plan2 = client.get("/api/v1/review/daily-plan", headers=h).json()
    assert plan2["due_total"] >= 1 and plan2["overdue_count"] >= 1
    assert entry_id in [item["id"] for item in plan2["due_preview"]]

    # 只复习到期词（include_new=False）也能拿到这张卡
    s2 = client.post("/api/v1/review/sessions", json={"mode": "text", "include_new": False}, headers=h)
    assert s2.status_code == 200, s2.text
    ids = [item["entry"]["id"] for item in s2.json()["items"]]
    assert entry_id in ids
