# gen_token.py
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
import json, pathlib

# 這個 scope 建議用 drive.file，允許你的程式上傳/存取自己建立的檔案
SCOPES = ["https://www.googleapis.com/auth/drive.file"]

CREDENTIALS_FILE = "credentials.json"
TOKEN_FILE = "token.json"

def main():
    # 建立授權流程
    flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, SCOPES)
    creds = flow.run_local_server(port=0)  # 本機會自動開瀏覽器登入
    
    # 將 access token / refresh token 存成 JSON 檔
    data = {
        "token": creds.token,
        "refresh_token": creds.refresh_token,
        "token_uri": creds.token_uri,
        "client_id": creds.client_id,
        "client_secret": creds.client_secret,
        "scopes": creds.scopes,
    }
    pathlib.Path(TOKEN_FILE).write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(f"token.json 已經產生，路徑：{TOKEN_FILE}")

if __name__ == "__main__":
    main()
