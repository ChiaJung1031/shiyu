# blueprints/form.py
from flask import Blueprint, request, jsonify, session, current_app
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.utils import secure_filename
from db import db

import os
import smtplib
import ssl
import zipfile
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders

bp = Blueprint("form", __name__)

# ============ 郵件設定 ============
SENDER_EMAIL = "shiyumed3677@gmail.com"     # 寄件者
APP_PASSWORD = "tcci dnqy aggn yxpg"         # Gmail App 密碼（建議改用環境變數）
RECEIVER_EMAIL = "shiyumed@gmail.com"        # 收件人，可改成多個
UPLOAD_DIR = os.path.join("uploads", "orders")
MAIL_TMP_DIR = os.path.join("uploads", "mail_zip")
SEQ_WIDTH = 3


def _ensure_dir(path: str):
    os.makedirs(path, exist_ok=True)


def _dialect() -> str:
    return db.session.get_bind().dialect.name


# ============ 郵件工具 ============
def send_order_mail(subject, body, zip_path):
    """寄出工單附件 ZIP"""
    msg = MIMEMultipart()
    msg["From"] = SENDER_EMAIL
    msg["To"] = RECEIVER_EMAIL
    msg["Subject"] = subject

    msg.attach(MIMEText(body, "plain"))

    # 加入 ZIP 附件
    with open(zip_path, "rb") as f:
        part = MIMEBase("application", "zip")
        part.set_payload(f.read())
        encoders.encode_base64(part)
        part.add_header("Content-Disposition", f'attachment; filename="{os.path.basename(zip_path)}"')
        msg.attach(part)

    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context()) as server:
            server.login(SENDER_EMAIL, APP_PASSWORD)
            server.send_message(msg)
        current_app.logger.info(f"✅ 郵件已寄出：{subject}")
    except Exception as e:
        current_app.logger.error(f"❌ 郵件發送失敗：{e}")
        raise


def zip_files(zip_path, files):
    """壓縮上傳的圖片和模型成一個 zip"""
    _ensure_dir(os.path.dirname(zip_path))
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for abs_path, arcname in files:
            if os.path.exists(abs_path):
                zf.write(abs_path, arcname)


# ============ API ============
@bp.route("/orders", methods=["POST"])
def create_order():
    clinic_id = session.get("clinic_id")
    if not clinic_id:
        return jsonify(ok=False, message="未登入"), 401

    form = request.form
    patient_id = (form.get("patient_id") or "").strip()
    if not patient_id:
        return jsonify(ok=False, message="缺少 patient_id"), 400

    _ensure_dir(UPLOAD_DIR)
    _ensure_dir(MAIL_TMP_DIR)

    # 取得流水號
    d = _dialect()
    seq_sql = text("""
        SELECT COALESCE(MAX(CAST(split_part(o.id, '_', 3) AS INTEGER)), 0) AS max_no
        FROM "order" AS o
        JOIN patients AS p ON p.id = o.patient_id
        WHERE p.clinic_id = :clinic_id
          AND o.patient_id = :patient_id
    """) if d == "postgresql" else text("""
        SELECT COALESCE(MAX(CAST(substr(o.id, length(o.id) - 2, 3) AS INTEGER)), 0) AS max_no
        FROM "order" AS o
        JOIN patients AS p ON p.id = o.patient_id
        WHERE p.clinic_id = :clinic_id
          AND o.patient_id = :patient_id
    """)

    row = db.session.execute(seq_sql, {"clinic_id": clinic_id, "patient_id": patient_id}).mappings().first()
    next_no = int(row["max_no"] or 0) + 1
    order_id = f"{clinic_id}_{patient_id}_{str(next_no).zfill(SEQ_WIDTH)}"

    # 收集檔案
    files_to_zip = []
    saved_images = []
    images = request.files.getlist("images")
    for i, f in enumerate(images, start=1):
        if f and f.filename:
            ext = os.path.splitext(f.filename)[1].lower() or ".jpg"
            new_name = f"{order_id}_{i:02d}{ext}"
            local_path = os.path.join(UPLOAD_DIR, new_name)
            f.save(local_path)
            files_to_zip.append((local_path, f"images/{new_name}"))
            saved_images.append(new_name)

    model = request.files.get("model")
    stlname = ""
    if model and model.filename:
        ext = os.path.splitext(model.filename)[1].lower() or ".zip"
        new_name = f"{order_id}{ext}"
        local_path = os.path.join(UPLOAD_DIR, new_name)
        model.save(local_path)
        stlname = new_name
        files_to_zip.append((local_path, f"model/{new_name}"))

    # 壓成 zip
    zip_path = os.path.join(MAIL_TMP_DIR, f"{order_id}.zip")
    zip_files(zip_path, files_to_zip)

    # 寄信
    subject = f"🦷 新工單上傳：{order_id}"
    body = (
        f"診所ID：{clinic_id}\n"
        f"病患ID：{patient_id}\n"
        f"圖片：{len(saved_images)} 張\n"
        f"模型檔：{stlname or '無'}\n\n"
        f"系統自動通知。"
    )

    try:
        send_order_mail(subject, body, zip_path)
    except Exception as e:
        return jsonify(ok=False, message=f"寄信失敗：{e}"), 500

    # 寫入資料庫（簡化）
    insert_sql = text("""
        INSERT INTO "order" (id, patient_id, picname, stlname, status, create_date)
        VALUES (:id, :patient_id, :picname, :stlname, '製作中', CURRENT_TIMESTAMP)
    """)
    db.session.execute(insert_sql, {
        "id": order_id,
        "patient_id": patient_id,
        "picname": ",".join(saved_images),
        "stlname": stlname,
    })
    db.session.commit()

    return jsonify(ok=True, message="工單已寄出", order_id=order_id), 201
