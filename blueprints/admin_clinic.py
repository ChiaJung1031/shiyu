# admin_clinic.py
from flask import Blueprint, request, jsonify, session
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from db import db

bp = Blueprint("admin_clinic", __name__)

def require_admin():
    # 若你有更完整的權限系統，可自行擴充
    if not session.get("is_admin"):
        return jsonify(ok=False, message="需要管理者權限"), 403
    return None

@bp.route("/admin/clinics", methods=["GET", "OPTIONS"])
def list_clinics():
    if request.method == "OPTIONS":
        return ("", 204)

    # 權限檢查
    need = require_admin()
    if need: 
        return need

    try:
        sql = text("""
            SELECT id, name, phone, account, address, status
            FROM public.clinic
            ORDER BY id
        """)
        result = db.session.execute(sql).mappings().all()

        data = []
        for row in result:
            data.append({
                "id": str(row["id"]),
                "name": row["name"],
                "phone": row["phone"],
                "account": row["account"],
                "address": row["address"],
                "status": (row["status"] or "").upper()  # 預期 "Y"/"N"
            })

        return jsonify(ok=True, data=data), 200

    except SQLAlchemyError as e:
        return jsonify(ok=False, message="資料庫錯誤", detail=str(e)), 500


@bp.route("/admin/clinics/<clinic_id>/status", methods=["PUT", "OPTIONS"])
def update_clinic_status(clinic_id):
    if request.method == "OPTIONS":
        return ("", 204)

    # 權限檢查
    need = require_admin()
    if need:
        return need

    payload = request.get_json(silent=True) or {}
    new_status = (payload.get("status") or "").upper().strip()

    if new_status not in ("Y", "N"):
        return jsonify(ok=False, message="status 僅接受 'Y' 或 'N'"), 400

    try:
        sql = text("""
            UPDATE public.clinic
            SET status = :status
            WHERE id = :id
        """)
        result = db.session.execute(sql, {"status": new_status, "id": clinic_id})
        db.session.commit()

        if result.rowcount == 0:
            return jsonify(ok=False, message="找不到該診所"), 404

        return jsonify(ok=True, message="更新成功"), 200

    except SQLAlchemyError as e:
        db.session.rollback()
        return jsonify(ok=False, message="資料庫錯誤", detail=str(e)), 500
