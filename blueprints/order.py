# blueprints/patient.py（或你也可放到 blueprints/orders.py）
from flask import Blueprint, request, jsonify, session
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from db import db

bp = Blueprint("order", __name__)  # app.py 用 url_prefix="/api" 掛載

@bp.route("/orders", methods=["GET"])
def list_orders_by_patient():
    clinic_id = session.get("clinic_id")
    if not clinic_id:
        return jsonify(ok=False, message="未登入"), 401

    patient_id = (request.args.get("patient_id") or "").strip()
    if not patient_id:
        return jsonify(ok=False, message="缺少 patient_id"), 400

    # 以 JOIN patients 來限制同診所（避免拿到別家診所工單）
    # 欄位只回你要的三個：id（工單編號）、create_date（送出日期）、status（狀態）
    sql = text("""
        SELECT o.id, o.create_date, o.status
        FROM "order" AS o
        JOIN patients AS p
          ON p.id = o.patient_id
        WHERE p.clinic_id = :clinic_id
          AND o.patient_id = :pid
        ORDER BY o.create_date DESC, o.id DESC
    """)

    try:
        rows = db.session.execute(sql, {"clinic_id": clinic_id, "pid": patient_id}).mappings().all()
        data = [{
            "id": r["id"],
            "create_date": str(r["create_date"]) if r["create_date"] is not None else None,
            "status": r["status"]
        } for r in rows]
        return jsonify(ok=True, data=data), 200
    except SQLAlchemyError as e:
        print("[list_orders_by_patient] DB error:", repr(e))
        return jsonify(ok=False, message="資料庫錯誤", detail=str(e)), 500


@bp.route("/orders/<string:order_id>", methods=["GET"])
def get_order_detail(order_id):
    clinic_id = session.get("clinic_id")
    if not clinic_id:
        return jsonify(ok=False, message="未登入"), 401

    # 取單筆工單詳細（用 JOIN patients 限制同診所）
    sql = text("""
        SELECT
            o.id, o.patient_id, o.status, o.create_date, o.modify_date,
            o.btncut, o.precut, o.remark,
            o.picname,            -- 上傳圖片檔名
            o.stlname,            -- 上傳牙模檔名
            o."Gums"    AS gums,  -- 牙齦選項（Y/N）
            o.wisdom_tooth,       -- 智齒選項（Y/N）
            o.wisdom_tooth_remark,
            o.membrane_provided,  -- 自行提供膜片（Y/N）

            -- 維持器 0.65 / 0.75 / 1.0 mm：數量與編號（起訖）
            o."U065", o."U65_NoS", o."U65_NoE",
            o."L065", o."L065_NoS", o."L065_NoE",
            o."U075", o."U075_NoS", o."U075_NoE",
            o."L075", o."L075_NoS", o."L075_NoE",
            o."U1",   o."U1_NoS",  o."U1_NoE",
            o."L1",   o."L1_NoS",  o."L1_NoE",

            -- Template
            o."U04", o."L04",     -- 0.4mm 上/下
            o."U15", o."L15",     -- 1.5mm 上/下

            -- 其他
            o.dental_veneer
        FROM "order" AS o
        JOIN patients AS p
          ON p.id = o.patient_id
        WHERE p.clinic_id = :clinic_id
          AND o.id = :oid
        LIMIT 1
    """)

    try:
        row = db.session.execute(sql, {"clinic_id": clinic_id, "oid": order_id}).mappings().first()
        if not row:
            return jsonify(ok=False, message="工單不存在"), 404

        # ---- 顯示文字轉換邏輯 ----
        def yes_no_label_for_wrap(val: str, target: str) -> str:
            """val: 'Y'/'N' ；target: '牙齦' or '智齒'"""
            v = (val or "").strip().upper()
            if v == "Y":
                return f"要包{target}"
            elif v == "N":
                return f"不包{target}"
            return ""  # 其他狀況回空字串

        def yes_no_to_vx(val: str) -> str:
            """'Y'->'V' ; 'N'->'X' ; 其他 -> ''"""
            v = (val or "").strip().upper()
            if v == "Y":
                return "V"
            elif v == "N":
                return "X"
            return ""

        def upload_label(filename: str) -> str:
            """有非空檔名 → 有上傳；否則 無上傳"""
            if filename and str(filename).strip():
                return "有上傳"
            return "無上傳"

        gums_label    = yes_no_label_for_wrap(row["gums"], "牙齦")
        wisdom_label  = yes_no_label_for_wrap(row["wisdom_tooth"], "智齒")
        membrane_mark = yes_no_to_vx(row["membrane_provided"])
        pic_label     = upload_label(row["picname"])
        stl_label     = upload_label(row["stlname"])

        data = {
            # 基本
            "id": row["id"],
            "patient_id": row["patient_id"],
            "status": row["status"],
            "create_date": str(row["create_date"]) if row["create_date"] else None,
            "modify_date": str(row["modify_date"]) if row["modify_date"] else None,

            # 一般資訊
            "btncut": row["btncut"],
            "precut": row["precut"],
            "remark": row["remark"],

            # 上傳顯示結果（依你規則轉字）
            "upload_image_label": pic_label,  # 有上傳 / 無上傳（依 picname）
            "upload_model_label": stl_label,  # 有上傳 / 無上傳（依 stlname）

            # 牙齦/智齒顯示結果（依 Y/N 轉字）
            "gums_label": gums_label,               # 要包牙齦 / 不包 / 空
            "wisdom_tooth_label": wisdom_label,     # 要包智齒 / 不包 / 空
            "wisdom_tooth_remark": row["wisdom_tooth_remark"],

            # 自行提供膜片（Y/N → V/X）
            "membrane_provided_label": membrane_mark,

            # 也把原始值一併回傳（如前端想顯示原始 Y/N 或檔名）
            "raw": {
                "picname": row["picname"],
                "stlname": row["stlname"],
                "Gums": row["gums"],
                "wisdom_tooth": row["wisdom_tooth"],
                "membrane_provided": row["membrane_provided"],
            },

            # 維持器：0.65 / 0.75 / 1.0 mm（上/下的數量與編號）
            "retainer": {
                "0_65mm": {
                    "upper": {
                        "qty": row["U065"],
                        "no_start": row["U65_NoS"],
                        "no_end": row["U65_NoE"],
                    },
                    "lower": {
                        "qty": row["L065"],
                        "no_start": row["L065_NoS"],
                        "no_end": row["L065_NoE"],
                    },
                },
                "0_75mm": {
                    "upper": {
                        "qty": row["U075"],
                        "no_start": row["U075_NoS"],
                        "no_end": row["U075_NoE"],
                    },
                    "lower": {
                        "qty": row["L075"],
                        "no_start": row["L075_NoS"],
                        "no_end": row["L075_NoE"],
                    },
                },
                "1_0mm": {
                    "upper": {
                        "qty": row["U1"],
                        "no_start": row["U1_NoS"],
                        "no_end": row["U1_NoE"],
                    },
                    "lower": {
                        "qty": row["L1"],
                        "no_start": row["L1_NoS"],
                        "no_end": row["L1_NoE"],
                    },
                },
                "wisdom_tooth_remark": row["wisdom_tooth_remark"],
            },

            # Template（0.4mm / 1.5mm）
            "template": {
                "0_4mm": {"upper": row["U04"], "lower": row["L04"]},
                "1_5mm": {"upper": row["U15"], "lower": row["L15"]},
            },

            # 其他（例如貼片）
            "dental_veneer": row["dental_veneer"],
        }

        return jsonify(ok=True, data=data), 200

    except SQLAlchemyError as e:
        print("[get_order_detail] DB error:", repr(e))
        return jsonify(ok=False, message="資料庫錯誤", detail=str(e)), 500
