
import smtplib
from email.mime.text import MIMEText

# ================== 寄信函數（可放 utils/mail.py 另拆） ==================
def send_notification_email(account, clinic, phone):
    sender_email = "shiyumed3677@gmail.com"
    app_password = "tcci dnqy aggn yxpg"   # 建議改用環境變數

    subject = "📢 有新診所註冊"
    body = f"新診所註冊資訊：\n\n帳號：{account}\n診所名稱：{clinic}\n電話：{phone}"

    msg = MIMEText(body)
    msg["Subject"] = subject
    msg["From"] = sender_email
    msg["To"] = "shiyumed@gmail.com"

    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login(sender_email, app_password)
            server.send_message(msg)
        print("✅ 管理者通知信已發送")
    except Exception as e:
        print("❌ 發信失敗：", e)

