from flask import Blueprint, render_template

pages_bp = Blueprint("admin_pages", __name__)

@pages_bp.get("/admin_order/detail")
def order_detail_page():
    # 前端會自己 AJAX call /api/orders/<order_no>
    return render_template("admin_order_detail.html")
