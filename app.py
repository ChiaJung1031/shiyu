from flask import Flask, render_template, request, jsonify
import os
from urllib.parse import quote_plus  # 用來處理密碼中的特殊字元

# SQLAlchemy 實例改由 db.py 統一管理
from db import db
from dotenv import load_dotenv
load_dotenv()

print("DATABASE_URL =", os.getenv("DATABASE_URL"))

def create_app():
    app = Flask(__name__)
    app.secret_key = "secret-key"
    

    # 1) 先拿 DATABASE_URL，如果沒有就用分段組
    database_url = os.getenv("DATABASE_URL")
    """
    if not database_url:
        db_user = os.getenv("DB_USER", "postgres")
        db_password = os.getenv("DB_PASSWORD", "123456")
        db_host = os.getenv("DB_HOST", "127.0.0.1")
        db_port = os.getenv("DB_PORT", "5432")
        db_name = os.getenv("DB_NAME", "shiyu")

        # 建議指定驅動：+psycopg2
        database_url = (
            f"postgresql+psycopg2://{db_user}:{quote_plus(db_password)}"
            f"@{db_host}:{db_port}/{db_name}"
        )
    """
    # 2) 不管哪種來源都做 prefix 修正（Heroku/Render）
    if database_url.startswith("postgres://"):
        database_url = database_url.replace("postgres://", "postgresql://", 1)

    # 3) 統一在這裡設定 Flask config
    app.config["SQLALCHEMY_DATABASE_URI"] = database_url
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    app.config["JSON_AS_ASCII"] = False
    # app.config["SQLALCHEMY_ECHO"] = True  # 除錯時可打開

    # 初始化 SQLAlchemy
    db.init_app(app)

    # ---- 註冊 Blueprints ----
    from blueprints.notices import bp as notices_bp
    from blueprints.account import bp as account_bp
    from blueprints.patient import bp as patient_bp
    from blueprints.order import bp as order_bp
    from blueprints.form import bp as form_bp
    app.register_blueprint(notices_bp, url_prefix="/api")
    app.register_blueprint(account_bp, url_prefix="/api")
    app.register_blueprint(patient_bp, url_prefix="/api")
    app.register_blueprint(order_bp, url_prefix="/api")
    app.register_blueprint(form_bp, url_prefix="/api")

    

    from blueprints.admin_clinic import bp as admin_clinic_bp
    app.register_blueprint(admin_clinic_bp, url_prefix="/api")

    from blueprints.admin_order import bp as admin_order_bp
    app.register_blueprint(admin_order_bp, url_prefix="/api")

    from blueprints.admin_pages import pages_bp
    app.register_blueprint(pages_bp)


    # ================== 頁面路由 ==================
    @app.route("/")
    def index():
        return render_template("shiyu.html")

    @app.route("/search")
    def search():
        return render_template("search.html")

    @app.route("/login")
    def login_form():
        return render_template("login.html")

    @app.route("/register")
    def register():
        return render_template("register.html")

    @app.route("/form")
    def show_form():
        return render_template("form.html")

    @app.route("/patient")
    def patient():
        return render_template("patient.html")

    @app.route("/clinic_info")
    def clinic():
        return render_template("clinic_info.html")

    @app.route("/notice")
    def notice_page():
        return render_template("notice.html")

    @app.route("/order")
    def order():
        patient_id = request.args.get("id")
        return render_template("order.html", patient_id=patient_id)

    @app.route("/admin_clinic")
    def admin_clinic():
        return render_template("admin_clinic.html")

    @app.route("/admin_notice")
    def admin_notice():
        return render_template("admin_notice.html")

    @app.route("/admin_order")
    def admin_order():
        return render_template("admin_order.html")

    # ✅ 最後回傳 Flask app 實例
    return app


# 本機執行
if __name__ == "__main__":
    app = create_app()
    app.run(debug=True)
