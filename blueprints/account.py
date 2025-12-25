from flask import Blueprint, request, jsonify
from werkzeug.security import generate_password_hash
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from db import db
from werkzeug.security import check_password_hash
from mail import send_notification_email
import os
from flask import session
from datetime import datetime

bp = Blueprint("account", __name__)

@bp.route("/register", methods=["POST", "OPTIONS"])
def register():
    if request.method == "OPTIONS":
        return ("", 204)

    data = request.get_json() or {}
    account = data.get("account", "").strip()
    password = data.get("password", "").strip()
    clinic = data.get("clinic", "").strip()
    phone = data.get("phone", "").strip()
    address = data.get("address", "").strip()

    # 檢查必填
    if not all([account, password, clinic, phone, address]):
        return jsonify(ok=False, message="欄位不可為空"), 400

    # 產生密碼雜湊
    pw_hash = generate_password_hash(password)

    try:
        # 取得最新 id
        result = db.session.execute(text("SELECT id FROM clinic ORDER BY id DESC LIMIT 1")).fetchone()
        if result and result[0]:
            # 去除前面的 0 後 +1，再補滿三位數
            new_id = str(int(result[0]) + 1).zfill(3)
        else:
            new_id = "001"

        # 檢查帳號是否已存在
        exists = db.session.execute(
            text("SELECT 1 FROM clinic WHERE account = :account"),
            {"account": account}
        ).fetchone()
        if exists:
            return jsonify(ok=False, message="該帳號已註冊"), 400

        # 執行 INSERT
        db.session.execute(
            text("""
                INSERT INTO clinic (id, name, phone, account, password, address, status, create_date)
                VALUES (:id, :name, :phone, :account, :password, :address, :status, NOW())
            """),
            {
                "id": new_id,
                "name": clinic,   # 對應資料庫的 name 欄位
                "phone": phone,
                "account": account,
                "password": pw_hash,
                "address": address,
                "status": "N"  #註冊後要等審核才能變Y
            }
        )
        db.session.commit()

        send_notification_email(account,clinic,phone)
        return jsonify(ok=True, message="註冊成功", data={"id": new_id}), 201

    except IntegrityError as e:
        db.session.rollback()
        return jsonify(ok=False, message="資料完整性錯誤", detail=str(e.orig)), 400
    except SQLAlchemyError as e:
        db.session.rollback()
        return jsonify(ok=False, message="資料庫錯誤", detail=str(e)), 500




@bp.route("/login", methods=["POST", "OPTIONS"])
def login():
    if request.method == "OPTIONS":
        return ("", 204)

    data = request.get_json(silent=True) or {}
    account  = (data.get("account")  or "").strip()
    password = (data.get("password") or "").strip()

    if not account or not password:
        return jsonify(ok=False, message="帳號與密碼不可為空"), 400

    try:
        row = db.session.execute(
            text("""
                SELECT id, name, account, password, status
                FROM clinic
                WHERE account = :account
                LIMIT 1
            """),
            {"account": account}
        ).mappings().first()

        if not row:
            return jsonify(ok=False, message="帳號不存在或密碼錯誤"), 400

        # 先檢查狀態
        if (row["status"] or "").upper() != "Y":
            return jsonify(ok=False, message="審核中"), 403

        # 驗證密碼（password 欄位存的是 generate_password_hash 的結果）
        if not check_password_hash(row["password"], password):
            return jsonify(ok=False, message="帳號不存在或密碼錯誤"), 400
        
        # 判斷是否管理者帳號
        admin_accounts = set(a.strip().lower() for a in os.getenv("ADMIN_ACCOUNTS", "shiyu@gmail.com").split(",") if a.strip())
        is_admin = row["account"].lower() in admin_accounts or account.lower() in admin_accounts
        redirect_path = "/admin_order" if is_admin else "/notice"

         # ✅ 寫入 session
        session.clear()
        session.permanent = True  # 遵循 PERMANENT_SESSION_LIFETIME
        session["clinic_id"] = row["id"]
        session["is_admin"] = bool(is_admin)


        return jsonify(ok=True, message="登入成功", data={
            "id": row["id"],
            "name": row["name"],
            "account": row["account"],
            "redirect": redirect_path
        }), 200

    except SQLAlchemyError as e:
        return jsonify(ok=False, message="資料庫錯誤", detail=str(e)), 500
    



# ---------------------------
# 取得個人資料
# ---------------------------

@bp.route("/account/profile", methods=["GET", "OPTIONS"])
def get_profile():
    if request.method == "OPTIONS":
        return ("", 204)

    clinic_id = session.get("clinic_id")
    if not clinic_id:
        return jsonify(ok=False, message="尚未登入"), 401

    # 若資料庫的 id 是 '001' 形式，確保一致
    clinic_id_norm = str(clinic_id).zfill(3)

    try:
        # 如果你是 SQLAlchemy 1.4+ 可用 .mappings()
        result = db.session.execute(
            text("""
                SELECT id, name, phone, account, address, status, create_date
                FROM clinic
                WHERE id = :id
                LIMIT 1
            """),
            {"id": clinic_id_norm}
        )

        # 兼容：盡量用 _mapping 取 dict（適用 1.4 起）
        row = result.fetchone()
        if not row:
            return jsonify(ok=False, message="找不到診所資料"), 404

        data = dict(getattr(row, "_mapping", {})) if hasattr(row, "_mapping") else dict(row)

        if isinstance(data.get("create_date"), datetime):
            data["create_date"] = data["create_date"].isoformat()

        return jsonify(ok=True, data=data), 200

    except SQLAlchemyError as e:
        return jsonify(ok=False, message="資料庫錯誤", detail=str(e)), 500

@bp.route("/account/profile", methods=["PUT", "OPTIONS"])
def update_profile():
    if request.method == "OPTIONS":
        # 如需 CORS，這裡也可以加上對應 headers
        return ("", 204)

    clinic_id = session.get("clinic_id")
    if not clinic_id:
        return jsonify(ok=False, message="尚未登入"), 401

    clinic_id_norm = str(clinic_id).zfill(3)

    try:
        payload = request.get_json(silent=True) or {}
        phone = (payload.get("phone") or "").strip()
        address = (payload.get("address") or "").strip()
        password = (payload.get("password") or "").strip()

        # 簡單伺服器端驗證（可依需求加強）
        updates = {}
        if phone:
            if not all(ch in "0123456789+ -()" for ch in phone) or len(phone) < 6:
                return jsonify(ok=False, message="電話格式不正確"), 400
            updates["phone"] = phone

        if address:
            if len(address) < 2:
                return jsonify(ok=False, message="地址長度過短"), 400
            updates["address"] = address

        if password:
            if len(password) < 8:
                return jsonify(ok=False, message="密碼至少需 8 碼"), 400
            updates["password"] = generate_password_hash(password)

        if not updates:
            return jsonify(ok=False, message="沒有可更新的欄位"), 400

        # 動態組 UPDATE 語句
        set_clauses = ", ".join([f"{col} = :{col}" for col in updates.keys()])
        params = {**updates, "id": clinic_id_norm}

        # 如果資料表有 update_date 欄位，可一併更新時間戳
        # set_clauses += ", update_date = :update_date"
        # params["update_date"] = datetime.utcnow()

        sql = text(f"""
            UPDATE clinic
            SET {set_clauses}
            WHERE id = :id
        """)
        result = db.session.execute(sql, params)
        db.session.commit()

        if result.rowcount == 0:
            return jsonify(ok=False, message="找不到診所資料"), 404

        return jsonify(ok=True, message="更新成功"), 200

    except SQLAlchemyError as e:
        db.session.rollback()
        return jsonify(ok=False, message="資料庫錯誤", detail=str(e)), 500
    except Exception as e:
        db.session.rollback()
        return jsonify(ok=False, message="伺服器發生錯誤", detail=str(e)), 500