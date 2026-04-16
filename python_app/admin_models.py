import secrets
import string
from sqlalchemy import Column, Integer, String, Boolean, DateTime, Text
from sqlalchemy.orm import declarative_base
from datetime import datetime

Base = declarative_base()

def generate_random_cdkey():
    """生成 16 位随机大写字母和数字，格式如: A8F9-B2C1-D4E5-F6G7"""
    alphabet = string.ascii_uppercase + string.digits
    raw_key = ''.join(secrets.choice(alphabet) for _ in range(16))
    return '-'.join(raw_key[i:i+4] for i in range(0, len(raw_key), 4))

class User(Base):
    __tablename__ = "users"
    id = Column(String, primary_key=True)
    email = Column(String, unique=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    credits = Column(Integer, default=0)
    register_ip = Column(String)
    device_id = Column(String)
    created_at = Column(DateTime, default=datetime.utcnow)

class CDKey(Base):
    __tablename__ = "cdkeys"
    key = Column(String, primary_key=True, default=generate_random_cdkey, index=True)
    value = Column(Integer, default=10)
    is_used = Column(Boolean, default=False)

class ApiLog(Base):
    __tablename__ = "api_logs"
    id = Column(Integer, primary_key=True, autoincrement=True)
    email = Column(String)
    module = Column(String)
    prompt_tokens = Column(Integer)
    completion_tokens = Column(Integer)
    total_tokens = Column(Integer)
    created_at = Column(DateTime, default=datetime.utcnow)

class TrialRedeemLog(Base):
    __tablename__ = "trial_redeem_logs"
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(String, nullable=False)
    device_id = Column(String, nullable=False)
    redeemed_at = Column(DateTime, default=datetime.utcnow)

class History(Base):
    __tablename__ = "history"
    id = Column(String, primary_key=True)
    user_id = Column(String, nullable=False)
    module_type = Column(String, nullable=False)
    title = Column(String, nullable=False)
    content_md = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

class SystemAnnouncement(Base):
    __tablename__ = "system_announcements"
    id = Column(Integer, primary_key=True, index=True)
    title = Column(String, nullable=False)
    content = Column(Text, nullable=False) # 存纯文本或简单 Markdown
    type = Column(String, default="info") # info(普通), warning(维护), event(活动)
    is_active = Column(Boolean, default=True) # 控制是否展示
    created_at = Column(DateTime, default=datetime.utcnow)

class PasswordResetCode(Base):
    __tablename__ = "password_reset_codes"
    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, index=True, nullable=False)
    otp_code = Column(String, nullable=False) # 6位数字字符串
    created_at = Column(DateTime, default=datetime.utcnow)
