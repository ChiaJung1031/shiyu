from flask import Blueprint, request, jsonify
from sqlalchemy.exc import SQLAlchemyError, IntegrityError
from sqlalchemy import text
from db import db

bp = Blueprint("notices", __name__)

# 取得公告（單筆：id=1）
@bp.route("/notices/1", methods=["GET"])
def get_notice_one():
    row = db.session.execute(
        text("SELECT id, info FROM notice WHERE id = :id"),
        {"id": 1}
    ).mappings().first()            # ← 用 mappings() 取 dict-like 結果，比 result.id 穩定
    if not row:
        return jsonify(ok=True, data={"id": 1, "info": ""}), 200
    return jsonify(ok=True, data={"id": row["id"], "info": row["info"]}), 200


# 更新/新增公告（單筆：id=1）
@bp.route("/notices/1", methods=["PUT"])
def update_notice_one():
    data = request.get_json(silent=True) or {}
    content = (data.get("content") or data.get("info") or "").strip()
    if not content:
        return jsonify(ok=False, message="content 不可為空"), 400

    try:
        # SQLite upsert（需要 SQLite 3.24+；id 是 PRIMARY KEY 就行）
        db.session.execute(
            text("""
                INSERT INTO notice (id, info)
                VALUES (:id, :info)
                ON CONFLICT(id) DO UPDATE SET info = excluded.info
            """),
            {"id": 1, "info": content}
        )
        db.session.commit()
        return jsonify(ok=True, data={"id": 1, "info": content}), 200

    except IntegrityError as e:
        db.session.rollback()
        return jsonify(ok=False, message="資料完整性錯誤", detail=str(e.orig)), 400
    except SQLAlchemyError as e:
        db.session.rollback()
        return jsonify(ok=False, message="資料庫錯誤", detail=str(e)), 500
