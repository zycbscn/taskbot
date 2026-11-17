import os

from dotenv import load_dotenv

load_dotenv()


def _get_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


FEISHU_APP_ID = os.getenv("FEISHU_APP_ID", "")
FEISHU_APP_SECRET = os.getenv("FEISHU_APP_SECRET", "")

DINGTALK_APP_KEY = os.getenv("DINGTALK_APP_KEY", "")
DINGTALK_APP_SECRET = os.getenv("DINGTALK_APP_SECRET", "")

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./taskbot.db")

HOST = os.getenv("HOST", "0.0.0.0")
PORT = _get_int("PORT", 8000)

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

DEFAULT_REPORT_TIMES = ["18:00"]
DEFAULT_REMINDER_TIMES = ["09:30"]

# 临时文件目录
TEMP_DIR = os.getenv("TEMP_DIR", "./temp")

# 微信小程序配置
WX_MINI_APP_ID = os.getenv("WX_MINI_APP_ID", "")
WX_MINI_APP_SECRET = os.getenv("WX_MINI_APP_SECRET", "")
WX_MINI_TOKEN_SECRET = os.getenv("WX_MINI_TOKEN_SECRET", "taskbot-mini-secret-key-change-me")

# 企业微信群机器人 Webhook
WECOM_WEBHOOK_URL = os.getenv("WECOM_WEBHOOK_URL", "")

# 企业微信自建应用配置（用于发送个人消息）
WECOM_CORP_ID = os.getenv("WECOM_CORP_ID", "")
WECOM_AGENT_ID = os.getenv("WECOM_AGENT_ID", "")
WECOM_SECRET = os.getenv("WECOM_SECRET", "")
WECOM_USER_IDS = os.getenv("WECOM_USER_IDS", "")

# 企业微信回调配置（用于接收消息，实现双向通信）
WECOM_TOKEN = os.getenv("WECOM_TOKEN", "")
WECOM_ENCODING_AES_KEY = os.getenv("WECOM_ENCODING_AES_KEY", "")
