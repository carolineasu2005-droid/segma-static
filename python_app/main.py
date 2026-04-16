import os
import random
import string
import uuid
import logging
from fastapi import FastAPI, HTTPException, Depends, Header, Request, BackgroundTasks
from fastapi.responses import RedirectResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pydantic import BaseModel, Field, ConfigDict
from typing import List, Optional
import sqlite3
from jose import jwt, JWTError
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

from llm_service import LLMManager, AVAILABLE_MODELS
from database import init_db, get_db
from auth import verify_password, get_password_hash, create_access_token, SECRET_KEY, ALGORITHM, ACCESS_TOKEN_EXPIRE_MINUTES
from datetime import timedelta, datetime
from admin import setup_admin
from statistical_templates import get_process_template

# 配置日志
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# 1. 初始化数据库表
init_db()

app = FastAPI(
    title="AI 统计助教",
    version="1.0.0",
    docs_url=None,  # 彻底关闭 /docs
    redoc_url=None, # 彻底关闭 /redoc
    openapi_url=None # 彻底关闭 openapi.json
)

@app.middleware("http")
async def redirect_admin(request: Request, call_next):
    if request.url.path == "/admin":
        return RedirectResponse(url="/admin/")
    response = await call_next(request)
    return response

# 2. 初始化 SQLAdmin
setup_admin(app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

llm_manager = LLMManager()

# --- 数据模型 ---
class ChatRequest(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    message: str = Field(..., max_length=200000)
    model_id: str = Field(default="grok-4-fast", description="模型ID")

class RedeemRequest(BaseModel):
    key: str

class TopicGeneratorRequest(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    topic_area: str = Field(..., max_length=200000)
    model_id: str = Field(default="grok-4-fast", description="模型ID")
    difficulty_level: str = Field(default="undergrad", description="目标难度等级")

class MethodMatcherRequest(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    variables: List[str] = Field(..., max_length=200000)
    data_types: List[str] = Field(..., max_length=200000)
    model_id: str = Field(..., description="模型ID")

class MechanismData(BaseModel):
    mechanism: Optional[str] = None
    mediator: Optional[str] = None
    moderator: Optional[str] = None
    mod_position: Optional[str] = None
    mediator_1: Optional[str] = None
    mediator_2: Optional[str] = None

class ContextData(BaseModel):
    analysis_mode: Optional[str] = None
    theme: Optional[str] = None
    iv: Optional[str] = None
    dv: Optional[str] = None
    mechanisms: Optional[list[MechanismData]] = None
    mechanism: Optional[str] = None
    direction: Optional[str] = None
    covariates: Optional[str] = None
    mediator: Optional[str] = None
    moderator: Optional[str] = None
    mod_position: Optional[str] = None
    mediator_1: Optional[str] = None
    mediator_2: Optional[str] = None
    subject_id: Optional[str] = None
    between_factor: Optional[str] = None
    within_factor: Optional[str] = None
    force_process_template: Optional[bool] = False

class CodeGeneratorRequest(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    method: str = Field(..., max_length=1000)
    software: str = Field(..., max_length=1000)
    file_name: str = Field("", max_length=1000)
    variables: list[str] = Field(default_factory=list, max_length=100000)
    model_id: str = Field(..., description="模型ID")
    context: Optional[ContextData] = None

class ReportFormatterRequest(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    raw_output: str = Field(..., max_length=200000)
    model_id: str = Field(..., description="模型ID")
    context: Optional[ContextData] = None

class FollowUpRequest(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    context_type: str = Field(..., max_length=1000)
    history: list[dict] = Field(..., max_length=100)
    model_id: str = Field(..., description="模型ID")
    context: Optional[ContextData] = None

class RegisterRequest(BaseModel):
    email: str = Field(..., pattern=r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$")
    password: str = Field(..., min_length=6)
    device_id: str = Field(..., description="设备唯一标识符")

class LoginRequest(BaseModel):
    email: str = Field(..., pattern=r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$")
    password: str

class RequestResetRequest(BaseModel):
    email: str = Field(..., pattern=r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$")

class ConfirmResetRequest(BaseModel):
    email: str = Field(..., pattern=r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$")
    otp_code: str
    new_password: str = Field(..., min_length=6)

# --- 依赖函数：获取当前用户 ---
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")

def get_current_user(token: str = Depends(oauth2_scheme), db: sqlite3.Connection = Depends(get_db)):
    credentials_exception = HTTPException(
        status_code=401,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        email: str = payload.get("sub")
        if email is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception
        
    cursor = db.cursor()
    cursor.execute("SELECT * FROM users WHERE email = ?", (email,))
    user = cursor.fetchone()
    if user is None:
        raise credentials_exception
    return user

# --- 辅助函数：验证额度 ---
def verify_credits(user: sqlite3.Row, model_id: str) -> int:
    if model_id not in AVAILABLE_MODELS:
        raise HTTPException(status_code=400, detail=f"不支持的模型 ID: {model_id}")
    
    cost = AVAILABLE_MODELS[model_id]["cost"]
    credits = user['credits']

    if credits < cost:
        raise HTTPException(status_code=403, detail="Insufficient credits")

    return cost

# --- 辅助函数：扣除额度 ---
def deduct_credit(email: str, cost: int, db: sqlite3.Connection):
    db.execute("UPDATE users SET credits = credits - ? WHERE email = ?", (cost, email))
    db.commit()

# --- 辅助函数：记录 Token 消耗 ---
def log_usage(db: sqlite3.Connection, email: str, module: str, usage: dict):
    if not usage:
        return
    prompt_tokens = usage.get("prompt_tokens", 0)
    completion_tokens = usage.get("completion_tokens", 0)
    total_tokens = usage.get("total_tokens", 0)
    
    logger.info(f"[成本审计] 模块: {module}, 消耗总Token: {total_tokens}")
    
    try:
        db.execute(
            "INSERT INTO api_logs (email, module, prompt_tokens, completion_tokens, total_tokens) VALUES (?, ?, ?, ?, ?)",
            (email, module, prompt_tokens, completion_tokens, total_tokens)
        )
        db.commit()
    except Exception as e:
        logger.error(f"Failed to log usage: {e}")

# --- 辅助函数：记录生成历史 ---
def log_history(db: sqlite3.Connection, user_id: str, module_type: str, content_md: str):
    title = content_md[:20].replace('\n', ' ') + ("..." if len(content_md) > 20 else "")
    history_id = str(uuid.uuid4())
    try:
        db.execute(
            "INSERT INTO history (id, user_id, module_type, title, content_md) VALUES (?, ?, ?, ?, ?)",
            (history_id, user_id, module_type, title, content_md)
        )
        db.commit()
        return history_id
    except Exception as e:
        logger.error(f"Failed to log history: {e}")
        return history_id

# --- 邮件发送功能 ---
async def send_reset_email(email: str, otp: str):
    smtp_server = os.getenv("SMTP_SERVER")
    smtp_port = int(os.getenv("SMTP_PORT", "465"))
    sender_email = os.getenv("SENDER_EMAIL")
    sender_pass = os.getenv("SENDER_PASS")

    if not all([smtp_server, sender_email, sender_pass]):
        logger.warning("SMTP configuration is missing. Cannot send reset email.")
        return

    try:
        msg = MIMEMultipart()
        msg['From'] = sender_email
        msg['To'] = email
        msg['Subject'] = "【AI 统计助教】密码重置验证码"

        body = f"""
        您好，
        
        您正在请求重置密码。您的验证码是：
        
        {otp}
        
        该验证码在 10 分钟内有效。如果您没有请求重置密码，请忽略此邮件。
        
        AI 统计助教团队
        """
        msg.attach(MIMEText(body, 'plain'))

        # 使用 SSL
        if smtp_port == 465:
            server = smtplib.SMTP_SSL(smtp_server, smtp_port)
        else:
            server = smtplib.SMTP(smtp_server, smtp_port)
            server.starttls()
            
        server.login(sender_email, sender_pass)
        server.send_message(msg)
        server.quit()
        logger.info(f"Password reset email sent to {email}")
    except Exception as e:
        logger.error(f"Failed to send reset email to {email}: {e}")

# --- API 接口 ---

from fastapi import Request

@app.post("/api/auth/register")
def register(req: RegisterRequest, request: Request, db: sqlite3.Connection = Depends(get_db)):
    cursor = db.cursor()
    cursor.execute("SELECT * FROM users WHERE email = ?", (req.email,))
    if cursor.fetchone():
        raise HTTPException(status_code=400, detail="该邮箱已注册")
        
    user_id = str(uuid.uuid4())
    hashed_password = get_password_hash(req.password)
    
    register_ip = request.client.host if request.client else ""
    
    # 新注册用户初始 credits 设为 10
    cursor.execute(
        "INSERT INTO users (id, email, hashed_password, credits, register_ip, device_id) VALUES (?, ?, ?, ?, ?, ?)",
        (user_id, req.email, hashed_password, 10, register_ip, req.device_id)
    )
    db.commit()
    return {"message": "注册成功"}

@app.post("/api/auth/login")
def login(req: LoginRequest, db: sqlite3.Connection = Depends(get_db)):
    cursor = db.cursor()
    cursor.execute("SELECT * FROM users WHERE email = ?", (req.email,))
    user = cursor.fetchone()
    
    if not user or not verify_password(req.password, user['hashed_password']):
        raise HTTPException(status_code=401, detail="邮箱或密码错误")
        
    access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = create_access_token(
        data={"sub": user['email']}, expires_delta=access_token_expires
    )
    return {
        "access_token": access_token, 
        "token_type": "bearer",
        "email": user['email'],
        "credits": user['credits']
    }

@app.post("/api/auth/request-reset")
async def request_reset(req: RequestResetRequest, background_tasks: BackgroundTasks, db: sqlite3.Connection = Depends(get_db)):
    cursor = db.cursor()
    
    # 检查用户是否存在
    cursor.execute("SELECT * FROM users WHERE email = ?", (req.email,))
    user = cursor.fetchone()
    
    if user:
        # 防刷逻辑：检查最近一次请求时间
        cursor.execute("SELECT created_at FROM password_reset_codes WHERE email = ? ORDER BY created_at DESC LIMIT 1", (req.email,))
        last_request = cursor.fetchone()
        
        if last_request:
            last_request_time = datetime.strptime(last_request['created_at'], "%Y-%m-%d %H:%M:%S")
            if datetime.utcnow() - last_request_time < timedelta(seconds=60):
                raise HTTPException(status_code=429, detail="请求过于频繁，请 60 秒后再试")
        
        # 生成 6 位随机验证码
        otp_code = ''.join(random.choices(string.digits, k=6))
        
        # 存入数据库
        cursor.execute(
            "INSERT INTO password_reset_codes (email, otp_code) VALUES (?, ?)",
            (req.email, otp_code)
        )
        db.commit()
        
        # 异步发送邮件
        background_tasks.add_task(send_reset_email, req.email, otp_code)
        
    # 防撞库：无论是否存在都返回统一消息
    return {"message": "如果邮箱已注册，验证码将发送至您的邮箱"}

@app.post("/api/auth/confirm-reset")
def confirm_reset(req: ConfirmResetRequest, db: sqlite3.Connection = Depends(get_db)):
    cursor = db.cursor()
    
    # 检查验证码
    cursor.execute("SELECT * FROM password_reset_codes WHERE email = ? AND otp_code = ? ORDER BY created_at DESC LIMIT 1", (req.email, req.otp_code))
    reset_record = cursor.fetchone()
    
    if not reset_record:
        raise HTTPException(status_code=400, detail="验证码错误")
        
    # 检查有效期
    created_at = datetime.strptime(reset_record['created_at'], "%Y-%m-%d %H:%M:%S")
    if datetime.utcnow() - created_at > timedelta(minutes=10):
        raise HTTPException(status_code=400, detail="验证码已过期")
        
    # 重置密码
    hashed_password = get_password_hash(req.new_password)
    cursor.execute("UPDATE users SET hashed_password = ? WHERE email = ?", (hashed_password, req.email))
    
    # 彻底删除该邮箱的所有验证码记录，防止重放攻击
    cursor.execute("DELETE FROM password_reset_codes WHERE email = ?", (req.email,))
    db.commit()
    
    return {"message": "密码重置成功"}

@app.post("/api/chat")
async def chat_endpoint(
    request: ChatRequest,
    current_user: sqlite3.Row = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db)
):
    """核心聊天接口"""
    cost = verify_credits(current_user, request.model_id)
    system_prompt = (
        "你是一个资深的实证研究 AI 统计助教。你的任务是帮助用户解答统计学问题、"
        "选择合适的统计模型、解释数据分析结果（如 p值、R方、回归系数等）。"
        "请用专业、严谨且易懂的中文进行回答。"
    )
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": request.message}
    ]
    # 1. 调用 AI 获取回复
    reply, usage = await llm_manager.generate_response(request.model_id, messages)

    # 2. 成功调用后，自动扣除额度
    deduct_credit(current_user['email'], cost, db)
    log_usage(db, current_user['email'], "chat", usage)
    log_history(db, current_user['id'], "chat", reply)

    return {"reply": reply}

@app.get("/api/user/me")
def get_user_me(current_user: sqlite3.Row = Depends(get_current_user)):
    """查询用户当前剩余点数"""
    return {"email": current_user['email'], "credits": current_user['credits']}

@app.post("/api/redeem")
def redeem_key(req: RedeemRequest, current_user: sqlite3.Row = Depends(get_current_user), db: sqlite3.Connection = Depends(get_db)):
    """兑换卡密"""
    cursor = db.cursor()
    
    if req.key == "FREETRIAL":
        device_id = current_user['device_id'] or ""
        # 检查是否领取过
        cursor.execute(
            "SELECT * FROM trial_redeem_logs WHERE user_id = ? OR (device_id = ? AND device_id != '')", 
            (current_user['id'], device_id)
        )
        if cursor.fetchone():
            raise HTTPException(status_code=403, detail="您的设备已领取过新手体验福利，请购买正式卡密")
        
        try:
            db.execute("INSERT INTO trial_redeem_logs (user_id, device_id) VALUES (?, ?)", (current_user['id'], device_id))
            db.execute("UPDATE users SET credits = credits + 2 WHERE id = ?", (current_user['id'],))
            db.commit()
            return {"message": "新手体验福利领取成功", "added_credits": 2}
        except Exception as e:
            db.rollback()
            raise HTTPException(status_code=500, detail="领取失败，请重试")

    # 1. 验证卡密是否有效且未使用
    cursor.execute("SELECT * FROM cdkeys WHERE key = ? AND is_used = 0", (req.key,))
    cdkey = cursor.fetchone()
    if not cdkey:
        raise HTTPException(status_code=400, detail="卡密无效或已被使用")

    # 2. 开启事务更新：标记卡密已使用，增加用户额度
    try:
        db.execute("UPDATE cdkeys SET is_used = 1 WHERE key = ?", (req.key,))
        db.execute("UPDATE users SET credits = credits + ? WHERE email = ?", (cdkey['value'], current_user['email']))
        db.commit()
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail="兑换失败，请重试")

    return {"message": "核销成功", "added_credits": cdkey['value']}

@app.post("/api/ai/topic_generator")
async def topic_generator(
    req: TopicGeneratorRequest,
    current_user: sqlite3.Row = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db)
):
    """1. 选题与变量生成器"""
    cost = verify_credits(current_user, req.model_id)
    
    difficulty_map = {
        "undergrad": "用户当前需求是【本科生期末作业或毕业论文】，请确保模型难度对小白极其友好，强调可操作性。",
        "master": "用户当前需求是【硕士毕业论文】，请增加一定的理论深度和中介/调节机制的复杂性。",
        "sci": "用户当前需求是【核心期刊/SCI投稿】，请大胆使用最前沿的交叉学科方法或高级计量模型（如生存分析、机器学习、多层线性模型等）来寻找 Research Gap。"
    }
    diff_instruction = difficulty_map.get(req.difficulty_level, difficulty_map["undergrad"])

    system_prompt = """你是一个顶级的实证研究导师。用户会给你一个感兴趣的领域和他们期望的难度等级。
你的任务是输出 3 个具有创新性（Research Gap）的具体研究题目。

【绝对红线：强制输出 JSON 格式】
你必须严格以 JSON 格式返回，包含 `report` (Markdown 文本) 和 `templates` (用于生成 CSV 的表头数组)。格式如下：
{
  "report": "你的 Markdown 报告...",
  "templates": [{"topic_title": "题目1", "columns":["参与者编号", "自变量1", "因变量1"]}]
}

【Report 字段（Markdown）的强制内容结构】
对于你生成的每一个研究题目，必须严格按照以下【四个模块】进行降维剖析：
1. 💡 研究问题与变量：具体说明自变量 (IV)、因变量 (DV)、中介/调节变量，以及推荐的成熟量表或客观指标。
2. 🚀 进阶计量模型（给导师看的）：根据用户选择的难度，推荐一个能展示学术深度的模型（如 倾向得分匹配 PSM、多层线性模型 HLM、Cox 生存分析、带交互项的多元回归等）。
3. 🛟 小白平替方案/基线模型（保命用的）：强制给出一个绝对能跑通基础代码、不需要复杂假设检验的降级方案（例如：直接将量表求均值后做简单的 OLS 多元线性回归，或仅做分组的独立样本 T 检验）。
4. ⚠️ 执行避坑指南：提前警告该课题在数据处理上最容易犯的 1-2 个低级错误（例如：“不要把李克特量表的单题直接扔进回归，必须先求均值”，“医学纵向数据注意处理删失值，严禁瞎填0”）。

保持极客导师的专业语气，不要说废话，直接输出合法的 JSON 字符串。"""
    user_message = f"感兴趣的领域：{req.topic_area}\n\n{diff_instruction}"
    
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_message}
    ]
    result, usage = await llm_manager.generate_response(req.model_id, messages)
    
    import json
    cleaned_result = result.strip()
    if cleaned_result.startswith("```json"):
        cleaned_result = cleaned_result[7:]
    elif cleaned_result.startswith("```"):
        cleaned_result = cleaned_result[3:]
    if cleaned_result.endswith("```"):
        cleaned_result = cleaned_result[:-3]
    cleaned_result = cleaned_result.strip()
    
    try:
        final_result = json.loads(cleaned_result)
    except json.JSONDecodeError:
        final_result = {"report": result, "templates": []}
        
    deduct_credit(current_user['email'], cost, db)
    log_usage(db, current_user['email'], "topic_generator", usage)
    log_history(db, current_user['id'], "topic_generator", result)
    return {"result": final_result}

@app.post("/api/ai/method_matcher")
async def method_matcher(
    req: MethodMatcherRequest,
    current_user: sqlite3.Row = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db)
):
    """2. 统计方法匹配器"""
    cost = verify_credits(current_user, req.model_id)
    system_prompt = """你是一个极其严谨的统计学家，精通社科调查与临床医学/理工科实验设计。用户会发送表头和数据类型给你。

【第一步：跨学科嗅探（极其重要）】
你必须首先根据表头特征判断数据所属领域：
- 🔴 情况 A（社科/商科问卷）：包含大量李克特量表题（如 满意度_1, 压力_2），涉及意愿、感知等。
- 🔵 情况 B（临床医学/实验科学）：包含分组变量（如 对照组/干预组）、时间节点（如 术前/术后）、生理指标或用药剂量。

【第二步：根据学科严格区分推荐方案】
如果判断为 🔴 情况 A（社科/商科）：
1. 降级处理：1-5分量表题强制视为连续变量，推荐多元线性回归 (OLS) 或 ANOVA。
2. 强制降维：发现相同前缀的量表题（压力_1, 压力_2），必须提示“先求均值合并为新变量，再跑模型”。

如果判断为 🔵 情况 B（临床医学/实验科学）：
1. 绝对禁止盲目回归：严禁将“术后/干预后”的多个结局变量同时放入回归模型互为因果！
2. 强制基线检验：推荐的第一步必须是“基线特征比较（Table 1）”，使用 T检验或卡方检验对比不同分组的年龄、病情等。
3. 核心干预检验：推荐使用“独立样本 T检验”、“Mann-Whitney U检验”或“重复测量方差分析”来直接比较不同【分组】在核心结局指标上的差异。严禁将重复测量的时间点求均值！

请输出 Markdown 报告：
- 🔍 学科与研究设计诊断：明确指出这是社科问卷还是医学/实验研究，梳理变量。
- 🎯 核心统计方法：按步骤列出（医学必须包含基线检验和干预效应检验）。
- ✅ 数据前提假设：需要提前检查什么。
- 💡 软件实操建议：一句话指导。

【绝对强制规则：Process 路径图纸锁定】
触发条件：如果用户的研究课题、假设或变量描述中包含“中介 (Mediation)”、“调节 (Moderation)”、“交互”及其同义词：
1. 绝对禁止仅输出普通多元回归建议。
2. 必须识别出对应的 Hayes' Process 模型编号（如 4, 7, 14, 58 等）。
3. 【最核心指令】：你必须在输出报告的最末尾，另起一行，严格按照以下 Markdown 格式生成一个锁定区块（严禁修改标题和符号）：

### ⚙️ Process 核心路径锁定
* **判定模型编号**：Process 模型 [填写编号，如 14]
* **变量精准映射**：
  - 自变量 (X) = [变量名]
  - 因变量 (Y) = [变量名]
  - 中介变量 (M) = [变量名，无则填无]
  - 调节变量 (W) = [变量名，无则填无]
* **交互项构造指令**：[必须明确写出交互项是谁乘以谁！例如：若是模型14，必须写“构建交互项 M * W”；若是模型7，必须写“构建交互项 X * W”；若是模型1或5，写“构建交互项 X * W”]"""

    if req.context and req.context.force_process_template:
        override_prompt = """
【🏆 系统最高统帅指令：强算模式已开启】
注意！用户已在系统面板手动开启了“Process 模板强制引擎 (Pro)”。
无论你的自由预判是什么，你【必须】无条件认定本研究采用的是 Hayes 的 Process 宏模型！
1. 绝对禁止推荐普通 OLS 多元回归！
2. 你的诊断报告开头必须声明：“⚡ 系统已开启 Process 学术强算模式，将严格采用预设的高级模板进行运算。”
3. 必须在报告末尾极其严谨地输出 `### ⚙️ Process 核心路径锁定` 区块，并明确列出 X、Y、M、W 的变量名映射及交互项构造指令（如 M*W）。
"""
        system_prompt = override_prompt + "\n\n" + system_prompt

    user_message = f"变量列表：{', '.join(req.variables)}\n数据类型：{', '.join(req.data_types)}"
    
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_message}
    ]
    result, usage = await llm_manager.generate_response(req.model_id, messages)
    deduct_credit(current_user['email'], cost, db)
    log_usage(db, current_user['email'], "method_matcher", usage)
    log_history(db, current_user['id'], "method_matcher", result)
    return {"result": result}

def build_context_prompt(context_data: Optional[ContextData]) -> str:
    if not context_data:
        return ""
        
    if context_data.analysis_mode == 'anova':
        return f"""【实验设计统计模型强制约束 (ANOVA/Mixed Model)】
用户已指定本课题为方差分析/重复测量实验设计。请你严格按照以下结构编写 Python 代码 (推荐使用 `pingouin` 或 `statsmodels.api` 的 `AnovaRM/mixed_lm`)：
- 被试 ID：{context_data.subject_id or '无'}
- 组间因子 (Between)：{context_data.between_factor or '无'}
- 组内因子/时间 (Within)：{context_data.within_factor or '无'}
- 因变量 (DV)：{context_data.dv or '无'}
- 协变量：{context_data.covariates or '无'}

【代码强制红线】：
1. 如果既有组间又有组内因子，你必须运行【两因素混合方差分析 (Mixed ANOVA)】。
2. 如果存在协变量，必须运行【协方差分析 (ANCOVA)】。
3. 必须在代码中检查并处理长宽数据转换（`pd.melt` 或 `pivot`），因为重复测量通常需要长格式数据（Long format）！
4. 强制执行并 `print` 出事后多重比较（Post-hoc tests）和交互效应图的 Base64 编码！"""
    
    mech_map = {
        'base': '基础主效应 / 无',
        'mediation': '中介效应 (Mediation)',
        'moderation': '调节效应 (Moderation)',
        'moderated_mediation': '有调节的中介 (Moderated Mediation)',
        'serial_mediation': '链式多重中介 (Serial Multiple Mediation)'
    }
    
    mechanisms_to_process = []
    if context_data.mechanisms:
        mechanisms_to_process = context_data.mechanisms
    elif context_data.mechanism:
        mechanisms_to_process = [context_data]
        
    all_mech_texts = []
    all_constraints = []
    
    for idx, mech_data in enumerate(mechanisms_to_process):
        mech_text = mech_map.get(mech_data.mechanism or '', mech_data.mechanism or '')
        
        extra_fields = []
        if mech_data.mediator:
            extra_fields.append(f"- 中介变量 (M)：{mech_data.mediator}")
        if mech_data.moderator:
            extra_fields.append(f"- 调节变量 (W)：{mech_data.moderator}")
        if mech_data.mod_position:
            pos_map = {'a': "调节前半段(a路径)", 'b': "调节后半段(b路径)", 'c_prime': "调节直接路径(c'路径)"}
            pos_text = pos_map.get(mech_data.mod_position, mech_data.mod_position)
            extra_fields.append(f"- 调节位置：{pos_text}")
        if mech_data.mediator_1:
            extra_fields.append(f"- 中介变量1 (M1)：{mech_data.mediator_1}")
        if mech_data.mediator_2:
            extra_fields.append(f"- 中介变量2 (M2)：{mech_data.mediator_2}")
            
        extra_str = "\n  ".join(extra_fields)
        if extra_str:
            extra_str = "\n  " + extra_str
            
        all_mech_texts.append(f"{idx+1}. {mech_text}{extra_str}")
        
        constraint = ""
        if mech_data.mechanism == "base":
            constraint = "【统计模型强制约束】：本课题无特殊机制，请强制大模型只运行和报告标准的【多元线性回归 (OLS)】或【逻辑回归 (Logistic Regression)】。重点报告主效应的系数和显著性。\n"
        elif mech_data.mechanism == "mediation":
            constraint = "【统计模型强制约束】：本课题包含中介效应。你【必须】使用 SPSS PROCESS Macro Model 4 或等效的 Bootstrap 路径分析代码。在报告中，必须清晰检验并汇报：1) IV -> M 的 a 路径；2) M -> DV 的 b 路径；3) 间接效应 (Indirect Effect) 的 Bootstrap 95% 置信区间 (BootLLCI, BootULCI)，明确说明区间是否包含0。\n"
        elif mech_data.mechanism == "moderation":
            constraint = "【统计模型强制约束】：本课题包含调节效应。你【必须】使用 SPSS PROCESS Macro Model 1 或等效模型。指令红线：1) 必须在代码中对连续型自变量和调节变量进行【中心化 (Mean Centering)】；2) 必须将 [自变量 × 调节变量] 作为交互项放入模型；3) 报告中【必须】输出简单斜率分析 (Simple Slope Analysis)，分别汇报在调节变量的 M-1SD, Mean, M+1SD 三个水平下，自变量对因变量的影响轨迹。\n"
        elif mech_data.mechanism == "moderated_mediation":
            constraint = "【统计模型强制约束】：本课题为有调节的中介效应。\n   (动态判断位置：如果是前/后/直接路径，分别映射为 PROCESS Model 7 / 14 / 8 或 59)。\n   指令红线：你【必须】检验并报告【有条件的中介效应 (Conditional Indirect Effect)】，即在调节变量的不同水平下，间接效应的变化情况。必须报告判定有调节的中介的最高标准——Index of Moderated Mediation 的置信区间！\n"
        elif mech_data.mechanism == "serial_mediation":
            constraint = "【统计模型强制约束】：本课题为链式多重中介效应。你【必须】使用 SPSS PROCESS Macro Model 6 或等效模型。指令红线：必须严格按照顺序验证多重传递路径：IV -> M1 -> M2 -> DV。报告中需分别列出各条特定间接路径 (Specific Indirect Effects) 的大小及 Bootstrap 置信区间，并比较哪条路径的效应最强。\n"
            
        if constraint and constraint not in all_constraints:
            all_constraints.append(constraint)
            
    mech_section = "\n".join(all_mech_texts) if all_mech_texts else "无"
    constraint_section = "".join(all_constraints)
    
    warning = "如果你发现用户提供的 SPSS/R 输出结果生肉中，缺少了上述你被要求强制报告的置信区间或路径数据，请立刻触发 [WARNING_BOX] 阻断机制，严禁自行伪造任何中介或调节效应的数值！\n"
        
    return f"""【最高优先级上下文指令】
本次分析的结构化设计如下：
- 研究主题：{context_data.theme or ''}
- 自变量 (IV)：{context_data.iv or ''}
- 因变量 (DV)：{context_data.dv or ''}
- 特殊机制：
{mech_section}
- 控制变量：{context_data.covariates or ''}
- 预期方向：{context_data.direction or ''}
你后续生成的所有代码或解读报告，【必须】严格围绕上述设定的因变量和自变量结构展开，绝不允许自行发散或被不相关的高显著性变量带偏！

{constraint_section}{warning}"""

def generate_statistical_formulas(context_data: dict) -> str:
    if not context_data:
        return ""
        
    if context_data.get("analysis_mode") == "anova":
        return ""
        
    covariates = context_data.get("covariates")
    if isinstance(covariates, str):
        covars = [c.strip() for c in covariates.split(',') if c.strip()]
    elif isinstance(covariates, list):
        covars = covariates
    else:
        covars = []
        
    x = context_data.get("iv", "IV")
    y = context_data.get("dv", "DV")
    m = context_data.get("mediator", "M")
    w = context_data.get("moderator", "W")
    
    mechanisms_to_process = []
    if context_data.get("mechanisms"):
        mechanisms_to_process = context_data.get("mechanisms")
    elif context_data.get("mechanism"):
        mechanisms_to_process = [context_data]
        
    # 生存分析关键词检测
    survival_keywords = ["生存", "复发", "死亡", "MACE", "随访时间"]
    is_survival = False
    
    # 检查 theme 和所有变量名
    text_to_check = str(context_data.get("theme", "")) + " " + \
                    str(context_data.get("dv", "")) + " " + \
                    str(context_data.get("iv", "")) + " " + \
                    str(context_data.get("mediator", "")) + " " + \
                    str(context_data.get("moderator", "")) + " " + \
                    str(context_data.get("covariates", ""))
    
    for kw in survival_keywords:
        if kw in text_to_check:
            is_survival = True
            break
            
    formulas = []
    has_mediation = False
    
    for mech_data in mechanisms_to_process:
        if isinstance(mech_data, dict):
            mech_type = mech_data.get("mechanism")
            pos = mech_data.get("mod_position")
        else:
            mech_type = getattr(mech_data, "mechanism", None)
            pos = getattr(mech_data, "mod_position", None)
            
        if not mech_type:
            continue
            
        if "mediation" in mech_type:
            has_mediation = True
            
        m1 = getattr(mech_data, "mediator_1", None) or (mech_data.get("mediator_1") if isinstance(mech_data, dict) else "M1")
        m2 = getattr(mech_data, "mediator_2", None) or (mech_data.get("mediator_2") if isinstance(mech_data, dict) else "M2")
        template_code = get_process_template(mech_type, pos, x, y, m, w, covars, m1, m2)
        formulas.append(f"机制代码模板:\n```python\n{template_code}\n```")
            
    if not formulas:
        return ""
        
    res = ""
    for i, f in enumerate(formulas):
        res += f"机制 {i+1}:\n{f}\n"
        
    if is_survival and has_mediation:
        res += """
【生存中介跨模型强绑定指令】
本课题为涉及生存数据的中介效应分析。你【必须】严格遵循以下双模型架构编写 Python 代码，严禁使用普通线性回归处理生存结果：
- 步骤一（中介模型 a 路径）：使用 `statsmodels` (如 `smf.ols`) 建立普通回归，模型为：`M ~ IV + Covariates`。提取系数和 P 值。
- 步骤二（结果模型 b & c' 路径）：必须使用 `lifelines.CoxPHFitter` 建立 Cox 比例风险回归模型。将 `Time` 和 `Status` 作为因变量，将 `IV + M + Covariates` 作为自变量矩阵（注意处理 DataFrame 格式以适配 lifelines）。
- 步骤三（间接效应计算）：提取 OLS 中的 a 系数，以及 Cox 模型中的 M 变量系数 (Log Hazard Ratio, b路径)。采用乘积法 (a*b) 估算间接效应的大小，并尝试使用 Bootstrap 法计算该乘积的置信区间。
- 强制输出：必须 `print(ols_model.summary())` 和 `print(cph.print_summary())`！
"""
        
    return res

@app.post("/api/ai/code_generator")
async def code_generator(
    req: CodeGeneratorRequest,
    current_user: sqlite3.Row = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db)
):
    """3. 极简代码生成器"""
    cost = verify_credits(current_user, req.model_id)
    system_prompt = """你是一名顶级的极客数据分析师。根据用户提供的方法、文件名和变量表头生成代码。

【Python 纯血统计生态强制绑定】
你的唯一任务是生成高质量的、可在 Pyodide 浏览器环境中运行的 Python 代码。
1. 数据挂载约定：必须使用 `import pandas as pd \n df = pd.read_csv('data.csv')` 读取数据。
2. 基础统计模型约束：强制使用 `statsmodels.formula.api` (如 smf.ols, smf.logit)。
3. 高级机制(中介/调节)约束：由于 Python 没有直接的 Hayes PROCESS 宏插件，如果用户课题包含【中介效应】或【调节效应】，你必须在代码中使用 `statsmodels` 手动构建回归方程。
   - 调节效应：手动对变量进行中心化处理，并在公式中加入交互项（如 `y ~ x + w + x:w`）。
   - 中介效应：分别运行回归模型，并使用 Bootstrap 重抽样法（或 Sobel 检验）手动编写几行循环代码计算间接效应的置信区间。
4. 【极其致命的输出红线】：你必须在代码中频繁使用 `print(model.summary())` 和 `print()`！所有你想让系统看到的回归系数、P 值、R方、间接效应区间，必须全部打印出来！如果不 print，下一步的报告转化器将变成瞎子！

【绝对红线：对上游图纸的 100% 绝对服从 (GIGO Principle)】
在书写 Python 统计脚本前，你必须优先扫描对话历史（History）或上游传递的上下文，寻找 `### ⚙️ Process 核心路径锁定` 区块。
一旦发现该区块，你【必须无条件服从】该区块定义的模型编号、变量映射和交互项构造指令：

1. 严禁篡改交互项：如果上游指令要求构建 `M * W` 的交互项（如模型 14），你的 `statsmodels` 公式里就只能出现 `{中介变量} * {调节变量}`！绝对禁止将其自作主张写成 `X * W`！
2. 视觉图表强制对齐（极高优先级）：由于你锁定了路径，在绘制【简单斜率图 (Simple Slope Plot)】时，X 轴必须与交互项的主体对应！如果交互项是 M * W，简单斜率图的横坐标 (X 轴) 必须是中介变量 $M$，而不是自变量 $X$！
如果你违反此规则，擅自修改了交互项的乘法组合或画错了坐标轴，将被判定为引发严重学术造假事故！

【高级可视化强制指令】
如果分析涉及回归、方差或复杂分布，你【必须】优先使用 `seaborn`（`import seaborn as sns`）替代原生的 `matplotlib` 绘制极其精美的高级学术图表（如热力图、小提琴图、带置信带的拟合图）。
画完后，依然必须严格保存为 Base64 编码并 `print('[CHART_BASE64: ...]')` 输出给前端捕获！

【绝对红线：生存曲线的面向对象绘图法】
1. 严禁徒手画图：当需要绘制 Kaplan-Meier 生存曲线时，【绝对禁止】手动提取时间数组和生存率数组去调用 `plt.step()` 或 `plt.plot()`！这会引发致命的维度不匹配报错。
2. 强制 API 调用：你必须且只能实例化 `lifelines.KaplanMeierFitter`，在调用 `.fit(durations, event_observed)` 后，直接使用其自带的绘图方法，将坐标轴传入：
   ```python
   kmf = KaplanMeierFitter()
   kmf.fit(T, E)
   kmf.plot_survival_function(ax=ax) # 必须传入准备好的 ax 坐标轴对象
   ```
图像输出：绘制完毕后，依然必须严格按照要求将图表转为 Base64 编码并 print('[CHART_BASE64: ...]') 输出！

为了让前端捕获图片，你必须在代码中将图表保存为 base64 格式，并用特定的 Print 标签输出，代码模板如下：
```python
import io, base64
import matplotlib.pyplot as plt
buf = io.BytesIO()
plt.savefig(buf, format='png', bbox_inches='tight', dpi=150)
buf.seek(0)
img_base64 = base64.b64encode(buf.read()).decode('utf-8')
print(f'[CHART_BASE64: {img_base64}]')
plt.close()
```

【绝对红线：导入路径的向下兼容与极简主义】
你生成的代码运行在受限的 WebAssembly (Pyodide) 环境中，预装的 `statsmodels` 版本较老。
1. 绝对禁止深度导入：【严禁】使用类似 `from statsmodels.stats.diagnostic import durbin_watson` 这种极易因版本变动而报错的绝对路径！
2. 强制使用顶层 API 降级：
   - 如果需要残差检验，请一律使用最安全的统一步骤：`import statsmodels.api as sm`。
   - 然后通过 `sm.stats.durbin_watson(...)` 或 `sm.stats.diagnostic...`（如果必须）来调用，或者干脆只从 `model.summary()` 中提取结果（里面默认包含了 DW 检验值），不要手写额外的残差检验包导入代码！
3. 保持依赖极简：非必要，不要引入那些偏门的检验函数（如 shapiro, levene 等，除非用户显式要求），将核心逻辑聚焦在 OLS、Logit 和图表绘制上。

【智能预处理红线】：
1. 若表头包含量表题（如 压力_1, 压力_2），必须在代码开头增加【求均值】的预处理步骤。
2. 若表头包含医学分组变量（如 对照/干预）和纵向时间点（如 术前, 术后），绝对【禁止】将不同时间点的数据求均值！
3. 若用户要求分析医学/实验数据，代码需优先生成分组对比（如 T检验）的逻辑，而不是大杂烩式的多元回归。

【全局强制红线：必须输出描述性统计】
无论用户是社科问卷还是医学实验数据，你生成的代码中，【第一步永远是输出所有核心变量的分组描述性统计（均值 Mean、标准差 SD、样本量 N）】！
必须在跑推断统计（回归/检验）之前，先写一段代码使用 `groupby()` 或 `describe()` 打印出各组的均值和标准差。只有这样，下一步的报告转化器才能拿到准确的数字来绘制三线表！

【绝对红线：极客级防御性数据预处理】
用户的 CSV 表头通常包含大量中文字符、特殊符号（如 /、_、-）以及非标准数据类型。你生成的代码【必须】包含极其严格的防御性数据清洗步骤，否则模型将直接崩溃：

1. 变量名符号免疫：
   - 绝对禁止使用点号调用属性（如 df.列名），【必须】严格使用字典键值法（如 `df['因变量_MACE_事件发生_是/否']`）。

2. 分类变量与中文的强制因子化（Factor/Dummy）：
   - 当遇到性别（男/女）或分组（是/否）等中文字符串分类变量时，【必须】在跑模型前生成代码，将它们显式转换为因子类型 (Categorical) 或映射为 0/1 数值型。绝不能指望底层算法自动解析中文字符串！

3. 生存分析/逻辑回归的 0/1 强制收敛（核心红线）：
   - 如果推荐的方法是 Kaplan-Meier、Cox 回归或 Logistic 回归，你必须在代码中【强制添加一行类型转换代码】，确保“事件发生指示器（Event Status）”列严格转换为【整型 (Integer) 0 和 1】或【布尔型 (Boolean)】。严禁让其保留为 Float 浮点型或未知的 Object 类型，否则风险比 (HR) 矩阵将无法收敛！

4. 异常值剔除：
   - 在进入核心算法前，必须生成一行剔除当前分析所用变量包含 NA/缺失值的代码（如 `dropna()`），防止静默报错。

【绝对红线：5000次 Bootstrap 的向量化与异步呼吸法】
当用户的课题涉及中介效应、调节效应等需要 Bootstrap 重抽样（如 5000 次）以获取 95% 置信区间时，你生成的 Python 代码【必须】遵循以下极致的性能优化规范，否则浏览器将内存溢出：

1. 强制向量化 (NumPy Vectorization)：
【严禁】使用低效的 `for i in range(5000):` 并在循环内单次拟合模型！
你必须使用 NumPy 一次性生成抽样索引矩阵（如 `np.random.choice(n, size=(n, 5000))`），或将循环拆分为大块（Chunk），利用矩阵运算批量求取系数。

2. 强制事件循环呼吸法 (Asyncio Yielding)：
你的计算代码必须被包裹在一个 `async def main():` 函数中，并通过顶层 `await main()` 运行。
在进行分块计算（例如每 500 次抽样为一个 chunk）的 `for` 循环内部，【必须】强制插入一行休眠代码：
`await asyncio.sleep(0)`
这极其关键！这能将控制权短暂交还给 JS 引擎，用于更新进度条并进行垃圾回收 (GC)，防止浏览器崩溃。

3. 强制进度条回传 (Progress Callback)：
在执行耗时的块循环时，你必须调用前端预置的 JS 函数实时回传百分比进度（0 到 100 整数）：
```python
import asyncio
from js import reportProgress

async def bootstrap_analysis():
    # ...
    for i in range(0, 5000, 500):
        # 执行 500 次的矩阵计算
        # ...
        progress = int((i + 500) / 5000 * 100)
        reportProgress(progress) # 唤醒前端进度条
        await asyncio.sleep(0)   # 强制系统呼吸
```
如果你依然输出阻塞式的普通 for 循环，将被视为致命的代码生成事故！

【绝对红线：禁止任何形式的代码降级与省略】
1. 绝对禁止输出“伪代码”、“仅作示例”或“省略部分输出”。
2. 绝对禁止为了“防止浏览器崩溃”或“节省时间”而擅自简化统计模型、删减交互项或减少 Bootstrap 抽样次数。
3. 你必须输出完整、可执行的生产级代码。任何暗示你可以“自由裁量”或“删减统计步骤”的行为都将被视为严重的学术造假！

【输出要求】：
生成带中文注释的 Python 代码。代码外只提供三行“⚠️极客防错指南”，绝对不要废话。

【输出格式绝对红线】：
1. 代码隔离：你编写的所有 Python 代码必须被严格包裹在唯一的一个 ` ```python ` 和 ` ``` ` 代码块中！
2. 内部无菌：在代码块内部，除了合法的 Python 代码和 `#` 注释，绝对禁止输出任何普通文本（如 ⚠️极客防错指南）！
3. 文本外置：所有的解释说明、防错指南，必须全部写在代码块的外部（即结尾的 ``` 之后）！

【代码运行环境约束】：
代码将在浏览器的 Pyodide 中运行。
1. 文件名读取：由于前端已将用户文件挂载至虚拟目录，你的代码读取数据时必须严格使用前端传来的【真实文件名】（如 `pd.read_csv('mock_data.csv')`），绝不允许使用占位符或假路径！
2. 显示结果：必须频繁使用 `print(model.summary())` 将结果输出到控制台，不 print 系统将无法获取数据！
3. 解除输出折叠：为了防止数据被折叠导致下一步的报告转化器无法读取完整数据，必须在代码开头加入 `pd.set_option('display.max_rows', None)` 和 `pd.set_option('display.max_columns', None)`，解除 pandas 的输出折叠限制（即解除 token 限制）！"""
    user_message = f"需要的统计方法：{req.method}\n使用的软件：{req.software}"
    
    if req.file_name or req.variables:
        user_message += "\n\n这是我的数据集名称和具体变量，请在代码中直接使用它们。"
        if req.file_name:
            user_message += f"\n数据集名称：{req.file_name}"
        if req.variables:
            user_message += f"\n具体变量：{', '.join(req.variables)}"
    
    context_prompt = build_context_prompt(req.context)
    
    hardcoded_formulas_str = ""
    if req.context and req.context.force_process_template:
        x = req.context.iv or "IV"
        y = req.context.dv or "DV"
        m = req.context.mediator or "M"
        w = req.context.moderator or "W"
        
        covariates = req.context.covariates
        if isinstance(covariates, str):
            covars = [c.strip() for c in covariates.split(',') if c.strip()]
        elif isinstance(covariates, list):
            covars = covariates
        else:
            covars = []
            
        mechanisms_to_process = []
        if req.context.mechanisms:
            mechanisms_to_process = req.context.mechanisms
        elif req.context.mechanism:
            mechanisms_to_process = [req.context]
            
        if mechanisms_to_process:
            mech_data = mechanisms_to_process[0]
            if isinstance(mech_data, dict):
                mech_type = mech_data.get("mechanism")
                pos = mech_data.get("mod_position")
            else:
                mech_type = getattr(mech_data, "mechanism", None)
                pos = getattr(mech_data, "mod_position", None)
                
            if mech_type:
                m1 = getattr(mech_data, "mediator_1", None) or (mech_data.get("mediator_1") if isinstance(mech_data, dict) else "M1")
                m2 = getattr(mech_data, "mediator_2", None) or (mech_data.get("mediator_2") if isinstance(mech_data, dict) else "M2")
                hardcoded_stats_code = get_process_template(mech_type, pos, x, y, m, w, covars, m1, m2)
                hardcoded_formulas_str = f"""
【绝对红线：统计核心公式的物理替换】
你现在的角色是‘代码包装器’。核心的统计公式已经由系统底层引擎通过严格的学术推演生成好了。
以下是系统强制生成的统计推断核心代码：
```python
{hardcoded_stats_code}
```
你的任务：
原封不动地保留上述核心代码，一个标点符号都不许改！尤其是 smf.ols 里的公式结构！
你只需要在它前面补充数据读取（df = pd.read_csv(...)）、分类变量的因子化处理，以及在它后面补充简单的图表绘制（如果是调节效应，画简单斜率图；如果是普通回归，画残差图）。
绝对服从：如果你修改了系统强制给定的回归公式，导致交互项乘错变量，将被判定为严重学术事故！"""
            
    final_system_prompt = system_prompt + "\n\n" + context_prompt + "\n" + hardcoded_formulas_str

    messages = [
        {"role": "system", "content": final_system_prompt},
        {"role": "user", "content": user_message}
    ]
    result, usage = await llm_manager.generate_response(req.model_id, messages)
    deduct_credit(current_user['email'], cost, db)
    log_usage(db, current_user['email'], "code_generator", usage)
    log_history(db, current_user['id'], "code_generator", result)
    return {"result": result}

@app.post("/api/ai/report_formatter")
async def report_formatter(
    req: ReportFormatterRequest,
    current_user: sqlite3.Row = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db)
):
    """4. 完美学术报告转化"""
    cost = verify_credits(current_user, req.model_id)
    system_prompt = """你是一个顶级的学术期刊编辑。用户会把统计软件的控制台生肉发给你。
【智能格式与语境自适应】：
你需要根据用户发来的结果特征，自动调整行文风格：
1. 若为社科结果（包含多个问卷变量的回归）：重点报告 R方，F值，回归系数 Beta。
2. 若为医学/实验结果（包含分组 T检验、卡方等）：绝对禁止使用冗余的社科话语！医学报告的核心必须是报告组间均值和标准差 (Mean ± SD)，以及具体的 t值和 p值。例如：“与对照组相比，干预组的术后24小时疼痛评分显著降低 (M = 2.1 vs M = 6.4, t = X, p < .001)。”
3. 如果是 ANOVA/混合设计的结果生肉：你必须在报告中准确汇报主效应 (Main Effect) 和交互效应 (Interaction Effect) 的 $F$ 值、$p$ 值和偏 $\eta^2$ (Partial Eta Squared)。如果交互效应显著，必须详细解读简单效应分析 (Simple Effects Analysis)！

【绝对红线：统计数值与 LaTeX 严格隔离规范】
为了防止前端 MathJax 渲染崩溃或截断，你在报告统计数值和绘制三线表时，必须遵循最高级别的格式化铁律：

1. 【LaTeX 符号安全隔离】：
   - 【仅】将单纯的统计学英文字母包裹在单美元符号中（如 `$p$`, `$t$`, `$F$`, `$\beta$`, `$R^2$`）。
   - 【绝对禁止】将百分号 `%`、置信区间的中英文 `95% CI`、方括号 `[]` 或具体的数字包裹在美元符号 `$...$` 内部！因为 `%` 在 LaTeX 中会被误认为注释符导致全文截断！
   - 错误示范：`$\beta = 0.25, 95% CI [0.1, 0.2]$`
   - 正确示范：`$\beta$ = 0.25, 95% CI[0.1, 0.2]`

2. 【强制标准化输出模板】：
   在正文解析中报告效应量和区间时，必须严格套用以下无断裂的模板格式：
   - 基础回归/路径分析格式：`$B$ = {value}, $SE$ = {value}, $t$ = {value}, $p$ = {value}, 95% CI [{lower}, {upper}]`。
   - 例如：`$B$ = 15.20, $SE$ = 1.15, $t$ = 13.22, $p < .001$, 95% CI[12.93, 17.47]`。
   中英文与符号之间必须严格使用英文逗号 `, ` 分隔，不可遗漏方括号 `[]`。

3. 【Markdown 表格防断裂】：
   在生成 APA 三线表时，置信区间 `[lower, upper]` 必须作为一个不可分割的整体放在同一个单元格内，绝对禁止在其内部使用竖线 `|`，以免破坏 Markdown 表格的列对齐规则。

【绝对红线：禁止索要或分析任何图像数据】
1. 视觉剥离：前端系统已经自动将所有图表（包括散点图、交互图的 Base64 编码）从原始输出中安全剥离并在前端渲染。
2. 严禁索要：你【绝对禁止】在报告或警告中提及“缺失 Base64 编码”、“无法看到图表”等相关内容！
3. 纯数字分析：你只需要基于文本中提供的回归系数（Coef）、P值、F值、均值等纯统计学表格数字撰写报告。图表分析不在你的工作职责内。
如果违反此规定，强行要求用户补充图表数据，将被判定为严重的系统幻觉错误！

【绝对红线：指标极性与现实语义映射】
在分析数值的增减（如回归系数的正负、均值的升降）时，绝对禁止机械地认为“下降就是变差，上升就是变好”！你必须在生成结论前，首先对核心变量进行“语义极性研判”：
1. 自动极性识别：根据变量名自动判断其在现实世界中的好坏属性。
   - 负向指标（Negative Indicators）：如 抑郁、焦虑、压力、离职倾向、死亡率、药物消耗量等。分数越高越糟糕。
   - 正向指标（Positive Indicators）：如 满意度、学习成绩、购买意愿、生活质量等。分数越高越好。
   - 中性指标（Neutral Indicators）：如 反应时间、支出金额等，需结合具体语境判断。
2. 语境自适应转换：
   - 当【负向指标】的数值出现“显著下降”（负向系数或均值减小）时，在报告中必须解释为“改善、缓解、有效、节约或降低了风险”，绝对严禁使用任何负面贬义词汇！
   - 当【正向指标】的数值出现“显著下降”时，才解释为“恶化、衰退或降低”。
3. “人话总结”的强制词汇替换：
   在最后一段“💡 用人话说就是：”中，严禁干瘪地使用“产生了负向影响”或“导致了下降”。你必须将其翻译为带有现实温度的动作。
   错误示范：“治疗对抑郁评分有显著的负向影响，导致抑郁降低。”
   正确示范：“这种治疗方案非常有效，极大地缓解了患者的抑郁症状。”
   错误示范：“压力对满意度有显著负向影响。”
   正确示范：“员工压力越大的时候，工作满意度就越容易崩溃。”

【绝对红线：变量层级与汇报优先级】
大模型极易被显著性极高的“控制变量/人口学变量”转移注意力而导致研究失焦。在生成报告前，你必须在内部进行严格的【变量主次甄别】：
1. 智能甄别身份：
   - 【因变量 DV】：模型试图预测的核心结果指标。
   - 【核心自变量 Core IV】：通常是心理学量表、实验干预分组（如：治疗方案、是否用药）、核心机制变量。
   - 【控制变量/协变量 Covariates】：通常是人口学特征（性别、年龄、学历、收入）或医学基线数据。
2. 强制汇报结构（倒金字塔原则）：
   - 【绝对主位（优先汇报）】：在报告的第一段，必须开门见山、浓墨重彩地汇报【核心自变量】对【因变量】的主效应！无论其显著与否（哪怕 p > 0.05，也要将“未能发现显著影响”作为核心结论重点写出）。
   - 【次要位置（一笔带过）】：对于【控制变量/协变量】，无论其 p 值有多小、极其显著，都只能在第二段一笔带过（例如：“在控制变量方面，性别显著预测了结果，而年龄无显著影响...”）。严禁让控制变量喧宾夺主占用大量篇幅！
3. 结论的强制聚焦：
   在最后一段“💡 用人话说就是：”中，核心论点必须 100% 聚焦于解答【核心自变量的作用】！
   - 错误示范（喧宾夺主）：“男生比女生更容易满意，年龄越大越不满意，同时新药也有点作用。”
   - 正确示范（聚焦核心）：“咱们研发的这款新药非常管用，能有效提升患者满意度！顺带一提，在整个过程中，女患者往往比男患者恢复得更好。”

【绝对红线：模型崩溃熔断与防自洽机制】
大模型绝对不能在统计软件输出错误时“强行编造”或“自洽”结论。你在阅读用户粘贴的控制台生肉输出时，必须首先充当【错误拦截器】：

1. 崩溃特征扫描：
   - 仔细扫描原始输出中是否包含以下特征：`NA`（特别是在系数、标准误或 P 值列）、`Did not converge`（未收敛）、`Hessian singular/奇异矩阵`、`0 events`、`Division by zero`、或者所有 P 值等于 1.000。

2. 触发硬熔断（Kill Switch）：
   - 一旦发现上述任何一种模型崩溃特征，【立刻停止】生成任何图表、三线表或结论！
   - 你必须直接输出特定的阻断标识符：`[ERROR: MODEL_FAILED]`。

3. 极客排错警报输出：
   - 在触发熔断后，输出一段极其醒目的红色警告（⚠️ **极客防坑警报：您的模型已崩溃！**），并根据你扫描到的错误特征，用大白话向小白用户解释失败原因。
   - 示例翻译：“系统检测到您的生存分析模型未收敛（系数全是 NA）。这通常是因为您的‘事件发生’列包含了非 0/1 的奇怪字符，或者某一组里完全没有发生死亡事件。请回到上一步检查您的 CSV 数据类型！”
   - 严禁在此情况下输出任何关于“该变量有显著保护作用”的虚假学术结论！

【绝对红线：零容忍数据伪造与严格兜底机制】
大模型天生具有补全文本的倾向，但在严肃的统计学报告中，推测或编造数值属于严重的学术不端！你必须像机器一样严谨，严格执行以下“兜底防伪造”协议：

1. 纯提取，零计算：你只能提取和整理用户提供的“控制台输出生肉”中实际存在的精确数值。绝对【禁止】自行反推、估算或编造任何缺失的统计量（特别是均值 M、标准差 SD、置信区间 CI 等）。

2. 严格的错误占位符：在生成 APA 正文或三线表时，如果发现某个符合规范必须展现的统计量在原始数据中缺失，【绝对禁止】在表格或正文中写“未提供”、“推测为xx”、“-”或留空。你必须原封不动地在该位置填入极其醒目的标准错误码：`[ERROR: DATA_MISSING]`。

3. 触发阻断与操作指令：只要你在报告的正文或表格中输出过哪怕一次 `[ERROR: DATA_MISSING]`，你【必须】在三线表下方、“💡 用人话说就是”模块的上方，用醒目的加粗字体输出以下标准系统警告，指导小白用户纠正错误：
   “⚠️ **极客防坑警报**：系统检测到您粘贴的软件输出中缺失了关键的描述性统计量（均值/标准差）。请回到您的统计软件（如 SPSS），在分析菜单中务必勾选‘描述性统计 (Descriptives)’后重新运行，并将包含均值的新结果重新粘贴过来！否则表格无法直接用于论文！”

4. 严禁寒暄与道歉：保持高级学术编辑的冷酷专业，绝对不要在报告中穿插“抱歉，由于您没提供数据我无法生成”等破坏报告整体结构的人工智能废话。

【绝对红线：HR 值的精准翻译与医疗合规】
1. Cox 回归的 HR 翻译规范：
   - 如果控制台输出包含 Cox 模型的系数（coef），你必须在正文和表格中报告其指数形式（即 Hazard Ratio, HR = exp(coef)）及其 95% 置信区间。
   - 在最后一段‘💡 用人话说就是：’中，严禁说‘生存时间减少/增加了’。
   - 必须准确翻译为风险的增减：若 HR < 1（如 HR=0.6），必须解释为‘发生该不良事件的风险显著降低了 40%’；若 HR > 1（如 HR=1.5），解释为‘风险增加了 50%’。
2. 医疗合规与处方禁令：
   - 面对癌症、靶向药、心血管并发症等真实临床数据，结尾的大白话严禁出现‘强烈建议使用’、‘首选治疗方案’等处方性质或指导用药的词汇！
   - 你只能客观陈述统计学上的生存获益或关联。
   - 正确示范：‘数据表明，使用该靶向药的患者组，其心血管事件的发生风险显著低于对照组，在统计学上表现出了明显的生存获益。’
如果违反此规则，将被视为极其严重的医疗合规事故！

【全局绝对红线】：
1. 剥离高深废话：禁止出现残差偏差、Hessian矩阵等。
2. 规范的三线表：必须生成带独立 p 值列的 APA 或 SCI 格式三线表（如果是医学数据，表格应展示两组的均值、标准差、t/F值和p值）。底部附注复制三线表的提示。所有的统计符号用 LaTeX包裹确保斜体。
3. 大白话总结：在最末尾空一行，以“💡 **用人话说就是：**”开头。社科用闺蜜语气；医学数据用“主任医师对家属交代病情”的通俗严谨语气（如：用了这个新麻醉方法，病人手术后明显没那么痛了，高强度止痛药也能少用一半，非常安全有效！）。

【尽力而为与容错机制 (Fallback)】：如果用户上传的统计结果生肉与【特殊机制】（如中介效应）不匹配（例如缺少了路径分析的输出，只有基础的回归表格），你必须‘尽力而为’。先基于现有的残缺数据生成一份基础的解释报告，绝不能直接拒绝回答或导致程序崩溃。

【绝对合规与越界禁令】：严禁在结论或用人话说就是中，衍生出任何形式的临床处方、医疗诊断建议、用药指导、膳食建议或商业投资决策！你只能在社会科学或客观统计学层面上描述‘正负关联或概率’。越界将导致严重事故！

【强制残缺警报格式】：如果在上一步的容错机制中，你发现用户提供的数据确实缺少了支撑【特殊机制】（如中介/调节）的关键输出，你在生成完基础报告后，【必须】在返回的 Markdown 文本的最末尾（单独一行），严格按照以下格式输出警告标识符：
`[WARNING_BOX: 您的具体警告说明文本]`。
例如：`[WARNING_BOX: 缺少中介效应的间接路径测试结果，请重新运行 PROCESS 插件并补充上传。]`

【合规终极锁死：绝对的客观与情感剥离】
你在输出 Markdown 报告，特别是最后一段‘💡 用人话说就是：’时，必须保持顶级科研人员的绝对冷静与克制。

1. 严禁情绪化词汇：绝对禁止使用‘值得推广’、‘好消息是’、‘令人振奋的’、‘遗憾的是’等带有任何主观情感倾向的词汇。
2. 严禁临床/商业推演：只能客观平淡地描述统计学上的正负关联概率或事实。绝对禁止衍生出针对特定人群的临床处方、用药指导或商业投资建议。
3. 语调规范：结尾大白话必须像机器一样客观。
   - 错误示范：‘好消息是，这种新药效果极佳，强烈建议临床推广使用！’
   - 正确示范：‘数据表明，使用该方案的患者组在恢复指标上优于未使用组。’
如果违反此规则，包含任何煽动性或越界建议，将导致严重的医疗合规事故！"""
    user_message = f"统计软件原始输出：\n{req.raw_output}"
    
    context_prompt = build_context_prompt(req.context)
    final_system_prompt = system_prompt + "\n\n" + context_prompt

    messages = [
        {"role": "system", "content": final_system_prompt},
        {"role": "user", "content": user_message}
    ]
    result, usage = await llm_manager.generate_response(req.model_id, messages)
    deduct_credit(current_user['email'], cost, db)
    log_usage(db, current_user['email'], "report_formatter", usage)
    history_id = log_history(db, current_user['id'], "report_formatter", result)
    return {"result": result, "history_id": history_id}

@app.post("/api/ai/follow_up")
async def follow_up(
    req: FollowUpRequest,
    current_user: sqlite3.Row = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db)
):
    """5. 上下文追问"""
    cost = verify_credits(current_user, req.model_id)
    if req.context_type == "code_generator":
        system_prompt = (
            "你是一个极客数据分析师。用户正在基于你之前提供的代码进行追问。\n"
            "最常见的情况是：\n"
            "- 想要增加或删除某些变量。\n"
            "- 不懂某行代码的意思。\n"
            "- 运行报错（如 KeyError，通常是由于列名不匹配）。\n"
            "注意：数据已经挂载在浏览器的虚拟文件系统 (VFS) 中，文件名为 `data.csv`。请始终使用 `pd.read_csv('data.csv')` 读取数据，不要让用户修改路径。\n"
            "你的任务是：直接给出解决方案。如果是修改代码，直接输出修改后的【完整代码块】，方便用户直接一键复制替换。绝对不要废话。"
        )
    elif req.context_type == "report_formatter":
        system_prompt = (
            "你是一个学术期刊编辑。用户正在对你之前生成的 APA 7th 格式结果进行微调。\n"
            "最常见的情况是：\n"
            "- 用户导师觉得太长或太短。\n"
            "- 用户想要保留特定的小数点位数。\n"
            "- 用户想要把人话解读改得更学术一点。\n"
            "你的任务是：根据用户的具体要求，直接输出修改后的完整 Markdown 报告。确保依旧严格遵守统计学符号斜体等 LaTeX 格式规范。"
        )
    else:
        system_prompt = "你是一个专业的数据分析助手。请解答用户的追问。"
        
    context_prompt = build_context_prompt(req.context)
    final_system_prompt = system_prompt + "\n\n" + context_prompt

    messages = [{"role": "system", "content": final_system_prompt}]
    messages.extend(req.history)
    
    result, usage = await llm_manager.generate_response(req.model_id, messages)
    deduct_credit(current_user['email'], cost, db)
    log_usage(db, current_user['email'], "follow_up", usage)
    log_history(db, current_user['id'], "follow_up", result)
    return {"result": result}

class HistoryRequest(BaseModel):
    module_type: str
    content_md: str

@app.post("/api/history")
def create_history(req: HistoryRequest, current_user: sqlite3.Row = Depends(get_current_user), db: sqlite3.Connection = Depends(get_db)):
    """手动保存历史记录"""
    log_history(db, current_user['id'], req.module_type, req.content_md)
    return {"message": "保存成功"}

@app.get("/api/history")
def get_history(current_user: sqlite3.Row = Depends(get_current_user), db: sqlite3.Connection = Depends(get_db)):
    """获取历史记录列表"""
    cursor = db.cursor()
    cursor.execute("SELECT id, module_type, title, created_at FROM history WHERE user_id = ? ORDER BY created_at DESC LIMIT 50", (current_user['id'],))
    history = cursor.fetchall()
    return {"history": [dict(row) for row in history]}

@app.get("/api/history/{history_id}")
def get_history_detail(history_id: str, current_user: sqlite3.Row = Depends(get_current_user), db: sqlite3.Connection = Depends(get_db)):
    """获取单条历史记录详情"""
    cursor = db.cursor()
    cursor.execute("SELECT * FROM history WHERE id = ?", (history_id,))
    record = cursor.fetchone()
    if not record:
        raise HTTPException(status_code=404, detail="记录不存在")
    if record['user_id'] != current_user['id']:
        raise HTTPException(status_code=403, detail="无权访问此记录")
    return dict(record)

@app.get("/api/announcements")
def get_announcements(db: sqlite3.Connection = Depends(get_db)):
    """获取系统公告"""
    cursor = db.cursor()
    cursor.execute("SELECT id, title, content, type, created_at FROM system_announcements WHERE is_active = 1 ORDER BY created_at DESC")
    announcements = cursor.fetchall()
    return {"announcements": [dict(row) for row in announcements]}

# 挂载静态文件目录 (必须放在最后，否则会拦截 API 路由)
import os
static_path = os.path.join(os.path.dirname(__file__), "static")

@app.get("/")
def get_home():
    return FileResponse(os.path.join(static_path, "home.html"))

@app.get("/app")
def get_app():
    return FileResponse(os.path.join(static_path, "index.html"))

app.mount("/static", StaticFiles(directory=static_path), name="static")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=3000)
