# blueprints/admin_order.py
from flask import Blueprint, request, jsonify
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from datetime import datetime, date
from db import db  # 你的 SQLAlchemy 物件
from io import StringIO
import csv

bp = Blueprint("admin_order_api", __name__)  # 在 app.py 以 url_prefix="/api" 註冊


from io import StringIO
import csv

@bp.get("/orders/export")
def export_orders_csv():
    """
    依查詢條件輸出 CSV。
    表頭：患者編號, 診所, 患者姓名, 進件日, 最晚出件日, 數量, 厚度, ATT, 生產階段
    """

    def parse_dt(d_str, t_str, is_end=False):
        if not d_str:
            return None
        hh, mm = (0, 0)
        if t_str:
            try:
                hh, mm = [int(x) for x in t_str.split(':', 1)]
            except Exception:
                pass
        if is_end and not t_str:
            hh, mm = (23, 59)
        try:
            return datetime.strptime(f"{d_str} {hh:02d}:{mm:02d}", "%Y-%m-%d %H:%M")
        except ValueError:
            return None

    # 參數
    date_from = request.args.get("date_from")
    time_from = request.args.get("time_from")
    date_to   = request.args.get("date_to")
    time_to   = request.args.get("time_to")
    clinic_kw = (request.args.get("clinic_name") or "").strip()
    only_un_param = request.args.get("only_unshipped")

    start_dt = parse_dt(date_from, time_from, is_end=False)
    end_dt   = parse_dt(date_to,   time_to,   is_end=True)

    has_date_filters = any([date_from, time_from, date_to, time_to])
    if has_date_filters:
        only_un = False
    else:
        if only_un_param is None:
            only_un = True
        else:
            only_un = str(only_un_param).lower() in ("1", "true", "y", "yes")

    # where
    where = []
    params = {}
    if only_un:
        where.append('o.status = :st')
        params['st'] = '製作中'
    if clinic_kw:
        where.append('c.name ILIKE :kw')
        params['kw'] = f"%{clinic_kw}%"
    if start_dt:
        where.append('o.create_date >= :start_dt')
        params['start_dt'] = start_dt
    if end_dt:
        where.append('o.create_date <= :end_dt')
        params['end_dt'] = end_dt
    where_sql = ('WHERE ' + ' AND '.join(where)) if where else ''

    # ✅ 修正欄位名稱：L065_NoS/E、U075_*/L075_*（三位數）
    sql = text(f"""
        SELECT
            o.id,
            o.patient_id,
            p.name  AS patient_name,
            c.name  AS clinic_name,
            o.btncut,
            o.precut,
            o.remark,
            o.picname,
            o.stlname,
            o.status,
            o.create_date,
            o.modify_date,
            o."U065",  o."U65_NoS",  o."U65_NoE",
            o."L065",  o."L065_NoS", o."L065_NoE",
            o."U075",  o."U075_NoS", o."U075_NoE",
            o."L075",  o."L075_NoS", o."L075_NoE",
            o."U1",    o."U1_NoS",   o."U1_NoE",
            o."L1",    o."L1_NoS",   o."L1_NoE",
            o."U04",   o."L04",
            o."U15",   o."L15",
            o.dental_veneer,
            o."Gums",
            o.wisdom_tooth,
            o.wisdom_tooth_remark,
            o.membrane_provided
        FROM public."order" AS o
        JOIN public.patients AS p ON p.id = o.patient_id
        JOIN public.clinic   AS c ON c.id = p.clinic_id
        {where_sql}
        ORDER BY o.create_date DESC, o.id DESC
    """)

    try:
        rows = db.session.execute(sql, params).mappings().all()
    except SQLAlchemyError as e:
        return jsonify(ok=False, message="資料庫錯誤", detail=str(e)), 500

    # ---- 輔助 ----
    def qty_or_zero(x):
        try:
            return int(str(x).strip() or "0")
        except Exception:
            return 0

    def num_or_none(x):
        if x is None:
            return None
        s = str(x).strip()
        if s == "" or s == "0":
            return None
        return s

    def join_range(start, end):
        start = num_or_none(start)
        end   = num_or_none(end)
        if start and end and start != end:
            return f"{start}-{end}"
        return start or end or ""

    def compose_att(u_s, u_e, l_s, l_e, u_present, l_present):
        u_piece = join_range(u_s, u_e)
        l_piece = join_range(l_s, l_e)
        if u_present and l_present:
            if u_piece and (u_piece == l_piece):
                return f"UL{u_piece}"
            left  = f"U{u_piece}" if u_piece else "U"
            right = f"L{l_piece}" if l_piece else "L"
            return f"{left}+{right}"
        elif u_present:
            return f"U{u_piece}" if u_piece else "U"
        elif l_present:
            return f"L{l_piece}" if l_piece else "L"
        return ""

    def mdy(d):
        if not d: return ""
        if isinstance(d, datetime):
            return f"{d.month}/{d.day}"
        if isinstance(d, date):
            return f"{d.month}/{d.day}"
        return ""

    def patient_code_from_order_id(order_id: str) -> str:
        parts = (order_id or "").strip().split("_")
        return "_".join(parts[:2]) if len(parts) >= 2 else (order_id or "")

    headers = ["患者編號", "診所", "患者姓名", "進件日", "最晚出件日", "數量", "厚度", "ATT", "生產階段","button cut","precision cut","備註"]
    output_rows = []

    for r in rows:
        base = {
            "患者編號":   patient_code_from_order_id(r["id"]),
            "診所":       r["clinic_name"] or "",
            "患者姓名":   r["patient_name"] or "",
            "進件日":     mdy(r["create_date"]),
            "最晚出件日": "",
            "生產階段":   "",
            "button cut":r["btncut"] or "",
            "precision cut":r["precut"] or "",
            "備註":r["remark"] or ""
        }

        # 0.65 mm
        u_qty = qty_or_zero(r["U065"]); l_qty = qty_or_zero(r["L065"])
        if u_qty > 0 or l_qty > 0:
            att = compose_att(r["U65_NoS"], r["U65_NoE"], r["L065_NoS"], r["L065_NoE"], u_qty > 0, l_qty > 0)
            output_rows.append({**base, "數量": u_qty + l_qty, "厚度": "0.65", "ATT": att})

        # 0.75 mm  ✅ 用 U075_*/L075_* keys
        u_qty = qty_or_zero(r["U075"]); l_qty = qty_or_zero(r["L075"])
        if u_qty > 0 or l_qty > 0:
            att = compose_att(r["U075_NoS"], r["U075_NoE"], r["L075_NoS"], r["L075_NoE"], u_qty > 0, l_qty > 0)
            output_rows.append({**base, "數量": u_qty + l_qty, "厚度": "0.75", "ATT": att})

        # 1.0 mm
        u_qty = qty_or_zero(r["U1"]); l_qty = qty_or_zero(r["L1"])
        if u_qty > 0 or l_qty > 0:
            att = compose_att(r["U1_NoS"], r["U1_NoE"], r["L1_NoS"], r["L1_NoE"], u_qty > 0, l_qty > 0)
            output_rows.append({**base, "數量": u_qty + l_qty, "厚度": "1.0", "ATT": att})

        # 0.4 mm（Template PETG：U04/L04，只有編號）
        u_has = bool(num_or_none(r["U04"]))
        l_has = bool(num_or_none(r["L04"]))
        if u_has or l_has:
            att = compose_att(r["U04"], None, r["L04"], None, u_has, l_has)
            output_rows.append({**base, "數量": "", "厚度": "0.4", "ATT": att})

        # 1.5 mm（Template TPU：U15/L15，只有編號）
        u_has = bool(num_or_none(r["U15"]))
        l_has = bool(num_or_none(r["L15"]))
        if u_has or l_has:
            att = compose_att(r["U15"], None, r["L15"], None, u_has, l_has)
            output_rows.append({**base, "數量": "", "厚度": "1.5", "ATT": att})

    # 輸出 CSV（帶 BOM 給 Excel）
    sio = StringIO()
    writer = csv.DictWriter(sio, fieldnames=headers)
    writer.writeheader()
    for row in output_rows:
        writer.writerow(row)
    csv_bytes = sio.getvalue().encode("utf-8-sig")

    ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    filename = f"orders_{ts}.csv"
    from flask import Response
    return Response(
        csv_bytes,
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'}
    )

   


@bp.get("/orders/ping")
def ping():
    return jsonify(ok=True, ts=datetime.utcnow().isoformat()), 200

@bp.get("/orders/in_progress")
def list_all_in_progress():
    """
    可選參數：
      - date_from (YYYY-MM-DD)
      - time_from (HH:MM)
      - date_to   (YYYY-MM-DD)
      - time_to   (HH:MM)
      - clinic_name (模糊比對)
      - only_unshipped: '1'/'0'（預設：沒有日期篩選時 = 1；有日期篩選時 = 0）
    回傳欄位：order_no, clinic_code, clinic_name, patient_name, order_date, status
    """
    def parse_dt(d_str, t_str, is_end=False):
        if not d_str:
            return None
        hh, mm = (0, 0)
        if t_str:
            try:
                hh, mm = [int(x) for x in t_str.split(':', 1)]
            except Exception:
                pass
        if is_end and not t_str:
            hh, mm = (23, 59)
        try:
            return datetime.strptime(f"{d_str} {hh:02d}:{mm:02d}", "%Y-%m-%d %H:%M")
        except ValueError:
            return None

    date_from = request.args.get("date_from")
    time_from = request.args.get("time_from")
    date_to   = request.args.get("date_to")
    time_to   = request.args.get("time_to")
    clinic_kw = (request.args.get("clinic_name") or "").strip()
    only_un_param = request.args.get("only_unshipped")  # None / '1' / '0' ...

    start_dt = parse_dt(date_from, time_from, is_end=False)
    end_dt   = parse_dt(date_to,   time_to,   is_end=True)

    has_date_filters = any([date_from, time_from, date_to, time_to])

    # 規則：
    # - 有日期/時間篩選 → 顯示全部（only_un = False）
    # - 沒有日期/時間篩選 → 預設只顯示製作中（only_un = True），除非明確帶 only_unshipped=0
    if has_date_filters:
        only_un = False
    else:
        if only_un_param is None:
            only_un = True
        else:
            only_un = str(only_un_param).lower() in ("1", "true", "y", "yes")

    where = []
    params = {}

    # 狀態（依規則決定是否限制為製作中）
    if only_un:
        where.append('o.status = :st')
        params['st'] = '製作中'

    # 診所名稱關鍵字（PostgreSQL 可用 ILIKE；若用 MySQL 可改成 LOWER(c.name) LIKE LOWER(:kw)）
    if clinic_kw:
        where.append('c.name ILIKE :kw')
        params['kw'] = f"%{clinic_kw}%"

    # 日期區間
    if start_dt:
        where.append('o.create_date >= :start_dt')
        params['start_dt'] = start_dt
    if end_dt:
        where.append('o.create_date <= :end_dt')
        params['end_dt'] = end_dt

    where_sql = ('WHERE ' + ' AND '.join(where)) if where else ''
    sql = text(f"""
        SELECT
            o.id          AS order_no,
            c.id          AS clinic_code,   -- 這裡直接別名成 clinic_code，和前端欄位一致
            c.name        AS clinic_name,
            p.name        AS patient_name,
            o.create_date,
            o.status
        FROM public."order" AS o
        JOIN public.patients AS p ON p.id = o.patient_id
        JOIN public.clinic   AS c ON c.id = p.clinic_id
        {where_sql}
        ORDER BY o.create_date DESC, o.id DESC
    """)

    try:
        rows = db.session.execute(sql, params).mappings().all()

        def to_iso(d):
            if isinstance(d, datetime): return d.date().isoformat()
            if isinstance(d, date):     return d.isoformat()
            return None

        data = [{
            "order_no":     r["order_no"],
            "clinic_code":  r["clinic_code"],
            "clinic_name":  r["clinic_name"],
            "patient_name": r["patient_name"],
            "order_date":   to_iso(r["create_date"]),
            "status":       r["status"],
        } for r in rows]

        return jsonify(ok=True, data=data), 200

    except SQLAlchemyError as e:
        import traceback; traceback.print_exc()
        return jsonify(ok=False, message="資料庫錯誤", detail=str(e)), 500

@bp.patch("/orders/<string:order_id>/status")
def update_order_status(order_id):
    """
    更新單一工單狀態
    body: { "status": "製作中" | "已出貨" }
    """
    data = request.get_json(silent=True) or {}
    new_status = (data.get("status") or "").strip()

    allowed = {"製作中", "已出貨"}
    if new_status not in allowed:
        return jsonify(ok=False, message="不支援的狀態"), 400

    sql = text("""
        UPDATE "order"
           SET status = :st,
               modify_date = now()
         WHERE id = :oid
    """)

    try:
        res = db.session.execute(sql, {"st": new_status, "oid": order_id})
        if res.rowcount == 0:
            db.session.rollback()
            return jsonify(ok=False, message="工單不存在"), 404
        db.session.commit()
        return jsonify(ok=True), 200
    except SQLAlchemyError as e:
        db.session.rollback()
        return jsonify(ok=False, message="資料庫錯誤", detail=str(e)), 500

# 這段在各家 DB（PostgreSQL / MySQL / SQLite）都可用
# 做兩種比對：
# 1) 不分大小寫的原字串
# 2) 去掉 -, _, 空白 後再不分大小寫
NORMALIZE_SQL = """
LOWER(REPLACE(REPLACE(REPLACE(CAST(o.id AS TEXT), '-', ''), '_', ''), ' ', ''))
"""

@bp.get("/orders/<string:order_id>")
def get_order_detail(order_id: str):
    """
    工單詳情：以字串 id 查詢（容忍 -, _, 空白、大小寫差異）
    只查 public."order"；欄位名完全對齊你提供的 schema。
    """
    sql = text(f"""
        SELECT
            o.id,
            o.patient_id,
            o.btncut,
            o.precut,
            o.remark,
            o.picname,
            o.stlname,
            o.status,
            to_char(timezone('Asia/Taipei', o.create_date), 'YYYY-MM-DD HH24:MI') AS create_date,
            to_char(timezone('Asia/Taipei', o.modify_date), 'YYYY-MM-DD HH24:MI')  AS modify_date,
            o."U065",  o."U65_NoS",  o."U65_NoE",
            o."L065",  o."L065_NoS", o."L065_NoE",
            o."U075",  o."U075_NoS", o."U075_NoE",
            o."L075",  o."L075_NoS", o."L075_NoE",
            o."U1",    o."U1_NoS",   o."U1_NoE",
            o."L1",    o."L1_NoS",   o."L1_NoE",
            o."U04",   o."L04",
            o."U15",   o."L15",
            o.dental_veneer,
            o."Gums",
            o.wisdom_tooth,
            o.wisdom_tooth_remark,
            o.membrane_provided
        FROM public."order" AS o
        WHERE
              LOWER(CAST(o.id AS TEXT)) = LOWER(:raw)
          OR  {NORMALIZE_SQL} = LOWER(REPLACE(REPLACE(REPLACE(:raw, '-', ''), '_', ''), ' ', ''))
        LIMIT 1
    """)

    raw = (order_id or "").strip()

    try:
        row = db.session.execute(sql, {"raw": raw}).mappings().first()
        if not row:
            return jsonify(ok=False, message="找不到工單"), 404
        return jsonify(ok=True, data=dict(row)), 200

    except SQLAlchemyError as e:
        db.session.rollback()
        # 同時把簡短細節回給前端（暫時，排錯用；上線可關掉 detail）
        return jsonify(ok=False, message="資料庫錯誤", detail=str(e)), 500


# 相容 query 參數版本：/api/orders/detail?id=...（你前端現在就是用這個）
@bp.get("/orders/detail")
def get_order_detail_legacy():
    order_id = (request.args.get("id") or request.args.get("order_no") or "").strip()
    if not order_id:
        return jsonify(ok=False, message="缺少 id 參數"), 400
    return get_order_detail(order_id)


@bp.patch("/orders/<string:order_id>")
def update_order(order_id: str):
    """
    更新單一工單的多個欄位（僅更新有帶進來的欄位）
    body 範例：
    {
      "Gums": "Y",
      "wisdom_tooth": "N",
      "membrane_provided": "Y",
      "wisdom_tooth_remark": "右上智齒保留",
      "U065": "2", "U65_NoS": "A01", "U65_NoE": "A02",
      "L065": "1", "L065_NoS": "B03", "L065_NoE": "B03",
      "U075": "", ...,
      "U1": "", "L1": "",
      "U04": "U-04-01", "L04": "L-04-01",
      "U15": "U-15-01", "L15": "L-15-01",
      "btncut": "13-23",
      "precut": "33-43",
      "remark": "急件",
      "picname": "IMG_1234.jpg",     # 只有前端未鎖定時才會送
      "stlname": "MODEL_555.stl"     # 只有前端未鎖定時才會送
    }
    """
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify(ok=False, message="請提供 JSON 物件"), 400

    # 允許更新的欄位白名單（左：API 欄位名；右：資料表欄位名）
    # 注意大小寫/特殊名稱需用雙引號
    FIELD_MAP = {
        # Y/N 與備註
        "Gums": '"Gums"',
        "wisdom_tooth": "wisdom_tooth",
        "membrane_provided": "membrane_provided",
        "wisdom_tooth_remark": "wisdom_tooth_remark",

        # 維持器
        "U065": '"U065"', "U65_NoS": '"U65_NoS"', "U65_NoE": '"U65_NoE"',
        "L065": '"L065"', "L065_NoS": '"L065_NoS"', "L065_NoE": '"L065_NoE"',
        "U075": '"U075"', "U075_NoS": '"U075_NoS"', "U075_NoE": '"U075_NoE"',
        "L075": '"L075"', "L075_NoS": '"L075_NoS"', "L075_NoE": '"L075_NoE"',
        "U1":   '"U1"',   "U1_NoS":  '"U1_NoS"',   "U1_NoE":  '"U1_NoE"',
        "L1":   '"L1"',   "L1_NoS":  '"L1_NoS"',   "L1_NoE":  '"L1_NoE"',

        # Template
        "U04": '"U04"', "L04": '"L04"',
        "U15": '"U15"', "L15": '"L15"',

        # 其他
        "btncut": "btncut",
        "precut": "precut",
        "remark": "remark",

        # 檔案（前端有送才更新）
        "picname": "picname",
        "stlname": "stlname",
    }

    # （可選）基本值檢查/正規化
    def norm_yn(v: str) -> str:
        v = (v or "").strip().upper()
        return "Y" if v == "Y" else "N"

    if "Gums" in data:
        data["Gums"] = norm_yn(data["Gums"])
    if "wisdom_tooth" in data:
        data["wisdom_tooth"] = norm_yn(data["wisdom_tooth"])
    if "membrane_provided" in data:
        data["membrane_provided"] = norm_yn(data["membrane_provided"])

    # 動態組 UPDATE
    sets = []
    params = {"oid": order_id}

    for api_key, col in FIELD_MAP.items():
        if api_key in data:
            sets.append(f"{col} = :{api_key}")
            params[api_key] = data[api_key]

    if not sets:
        return jsonify(ok=False, message="沒有可更新的欄位"), 400

    # 一起更新 modify_date
    sets.append("modify_date = now()")

    sql = text(f"""
        UPDATE public."order" AS o
           SET {", ".join(sets)}
         WHERE o.id = :oid
    """)

    try:
        res = db.session.execute(sql, params)
        if res.rowcount == 0:
            db.session.rollback()
            return jsonify(ok=False, message="工單不存在"), 404
        db.session.commit()
    except SQLAlchemyError as e:
        db.session.rollback()
        return jsonify(ok=False, message="資料庫錯誤", detail=str(e)), 500

    # 回傳更新後內容（重用你現有的查詢）
    return get_order_detail(order_id)



