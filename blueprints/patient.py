from flask import Blueprint, request, jsonify, session
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError, IntegrityError
from datetime import datetime
from db import db

bp = Blueprint("patient", __name__)  # 前綴交給 app.py 的 url_prefix

def _dialect():
    return db.session.get_bind().dialect.name  # 'postgresql' / 'sqlite' / 其他

@bp.route("/me", methods=["GET"])
def get_me():
    clinic_id = session.get("clinic_id")
    if not clinic_id:
        return jsonify(ok=False, message="未登入"), 401
    return jsonify(ok=True, clinic_id=clinic_id), 200


@bp.route("/patients", methods=["GET"])
def list_patients():
    clinic_id = session.get("clinic_id")
    if not clinic_id:
        return jsonify(ok=False, message="未登入"), 401

    # 取參數
    raw_name = (request.args.get("name") or "").strip()

    # --- Debug：看一下實際收到參數與 DB 方言 ---
    dialect = db.session.get_bind().dialect.name  # 'postgresql' 或 'sqlite'
    print(f"[list_patients] dialect={dialect}, clinic_id={clinic_id}, name='{raw_name}'")

    # 構造 where/params
    where = ["clinic_id = :clinic_id"]
    params = {"clinic_id": clinic_id}

    # 安全處理：把萬用字元轉義，並去空白做模糊比對
    def escape_like(s: str) -> str:
        # 先轉義反斜線，避免之後 ESCAPE '\' 出事
        s = s.replace("\\", "\\\\")
        s = s.replace("%", "\\%").replace("_", "\\_")
        return s

    if raw_name:
        kw = escape_like(raw_name)
        if dialect == "postgresql":
            # 以不分大小寫的比對，並忽略名字中的空白
            where.append("REPLACE(LOWER(COALESCE(name,'')), ' ', '') LIKE :name_kw ESCAPE '\\'")
            params["name_kw"] = f"%{kw.lower().replace(' ', '')}%"
        else:
            # SQLite：COLLATE NOCASE 對中文沒差，但我們同樣用 LOWER 保險
            where.append("REPLACE(LOWER(COALESCE(name,'')), ' ', '') LIKE :name_kw ESCAPE '\\'")
            params["name_kw"] = f"%{kw.lower().replace(' ', '')}%"

  

    sql = f"""
      SELECT id, clinic_id, name, birthday, gender, create_date, caseid, note
      FROM patients
      WHERE {' AND '.join(where)}
      ORDER BY id
    """

    try:
        rows = db.session.execute(text(sql), params).mappings().all()
        data = [{
            "id": r["id"],
            "clinic_id": r["clinic_id"],
            "name": r["name"],
            "birthday": str(r["birthday"]) if r["birthday"] is not None else None,
            "gender": r["gender"],
            "create_date": str(r["create_date"]) if r["create_date"] is not None else None,
            "caseid": r["caseid"],
            "note": r["note"],
        } for r in rows]
        return jsonify(ok=True, data=data), 200
    except SQLAlchemyError as e:
        print("[list_patients] DB error:", repr(e))
        return jsonify(ok=False, message="資料庫錯誤", detail=str(e)), 500



@bp.route("/patients", methods=["POST"])
def create_patient():
    clinic_id = session.get("clinic_id")
    if not clinic_id:
        return jsonify(ok=False, message="未登入"), 401

    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    birthday = (data.get("birthday") or "").strip()
    caseid = (data.get("caseid") or "").strip()
    gender = (data.get("gender") or "").strip()
    note = (data.get("note") or "").strip()

    # 依你目前前端，必填：name/birthday/gender
    missing = [k for k, v in {"name": name, "birthday": birthday, "gender": gender}.items() if not v]
    if missing:
        return jsonify(ok=False, message=f"缺少必要欄位: {', '.join(missing)}"), 400

    try:
        datetime.strptime(birthday, "%Y-%m-%d")
    except ValueError:
        return jsonify(ok=False, message="生日格式需為 YYYY-MM-DD"), 400

    # 依 DB 方言切換語法
    dialect = db.session.get_bind().dialect.name  # 'postgresql' / 'sqlite' / ...
    if dialect == "postgresql":
        insert_sql = text("""
            INSERT INTO patients (id, clinic_id, name, birthday, gender, create_date, caseid, note)
            VALUES (
                LPAD(
                    (COALESCE(
                        (SELECT MAX(id)::int FROM patients WHERE clinic_id = :clinic_id),
                        0
                    ) + 1)::text,
                    5,'0'
                ),
                :clinic_id, :name, :birthday, :gender, CURRENT_DATE, :caseid, :note
            )
            RETURNING id, clinic_id, name, birthday, gender, create_date, caseid, note
        """)
    elif dialect == "sqlite":
        # SQLite 用 printf + CAST + DATE('now')
        insert_sql = text("""
            INSERT INTO patients (id, clinic_id, name, birthday, gender, create_date, caseid, note)
            VALUES (
                printf('%05d',
                    COALESCE(
                        (SELECT CAST(id AS INTEGER)
                         FROM patients
                         WHERE clinic_id = :clinic_id
                         ORDER BY CAST(id AS INTEGER) DESC
                         LIMIT 1),
                        0
                    ) + 1
                ),
                :clinic_id, :name, :birthday, :gender, DATE('now'), :caseid, :note
            )
            RETURNING id, clinic_id, name, birthday, gender, create_date, caseid, note
        """)
    else:
        return jsonify(ok=False, message=f"暫不支援的資料庫：{dialect}"), 500

    MAX_RETRIES = 3
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            res = db.session.execute(insert_sql, {
                "clinic_id": clinic_id,
                "name": name,
                "birthday": birthday,
                "gender": gender,
                "caseid": caseid,
                "note": note
            })
            row = res.mappings().first()
            db.session.commit()

            return jsonify(ok=True, patient={
                "id": row["id"],                 # '00001' 這種 5 碼字串
                "clinic_id": row["clinic_id"],
                "name": row["name"],
                "birthday": str(row["birthday"]),
                "gender": row["gender"],
                "create_date": str(row["create_date"]),
                "caseid": row["caseid"],
                "note": row["note"],
            }), 201

        except IntegrityError as e:
            db.session.rollback()
            # 可能是 (clinic_id, id) 或 caseid 唯一性衝突
            if attempt < MAX_RETRIES:
                continue
            print("[create_patient] IntegrityError:", repr(e))
            return jsonify(ok=False, message="資料完整性錯誤（可能為併發造成的號碼衝突或唯一值重複）", detail=str(e.orig)), 409
        except SQLAlchemyError as e:
            db.session.rollback()
            print("[create_patient] DB error:", repr(e))
            return jsonify(ok=False, message="資料庫錯誤", detail=str(e)), 500
