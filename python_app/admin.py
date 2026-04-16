import os
from fastapi import Request
from sqladmin import Admin, ModelView
from sqladmin.authentication import AuthenticationBackend
from sqlalchemy import create_engine
from admin_models import User, CDKey, ApiLog, TrialRedeemLog, History, SystemAnnouncement, PasswordResetCode
from dotenv import load_dotenv

load_dotenv()

# Retrieve admin credentials from environment variables
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "your_super_secret_password")
ADMIN_SECRET_KEY = os.getenv("ADMIN_SECRET_KEY", "a_random_string_for_session")

class AdminAuth(AuthenticationBackend):
    async def login(self, request: Request) -> bool:
        form = await request.form()
        username, password = form.get("username"), form.get("password")

        if username == ADMIN_USERNAME and password == ADMIN_PASSWORD:
            request.session.update({"admin_logged_in": True})
            return True
        return False

    async def logout(self, request: Request) -> bool:
        request.session.clear()
        return True

    async def authenticate(self, request: Request) -> bool:
        if not request.session.get("admin_logged_in"):
            return False
        return True

class UserAdmin(ModelView, model=User):
    name = "用户"
    name_plural = "用户管理"
    icon = "fa-solid fa-users"
    category = "核心业务"
    column_list = [User.id, User.email, User.credits, User.register_ip, User.device_id, User.created_at]
    column_searchable_list = [User.email, User.id, User.register_ip, User.device_id]
    column_sortable_list = [User.credits, User.created_at]
    column_default_sort = [(User.created_at, True)]
    column_labels = {
        User.id: "用户ID",
        User.email: "邮箱",
        User.credits: "积分余额",
        User.register_ip: "注册IP",
        User.device_id: "设备ID",
        User.created_at: "注册时间",
        User.hashed_password: "密码哈希"
    }
    can_create = True
    can_edit = True
    can_delete = True
    can_view_details = True
    page_size = 50

class CDKeyAdmin(ModelView, model=CDKey):
    name = "兑换码"
    name_plural = "兑换码管理"
    icon = "fa-solid fa-key"
    category = "核心业务"
    column_list = [CDKey.key, CDKey.value, CDKey.is_used]
    column_searchable_list = [CDKey.key]
    column_sortable_list = [CDKey.value, CDKey.is_used]
    column_default_sort = [(CDKey.is_used, False)]
    column_labels = {
        CDKey.key: "卡密",
        CDKey.value: "面值(积分)",
        CDKey.is_used: "是否已使用"
    }
    
    # 【关键防错】：在新建和编辑表单中，彻底排除主键字段 (key)
    form_columns = [CDKey.value, CDKey.is_used]
    
    # 支持在列表页一键导出为 CSV 供闲鱼发货
    column_export_list = [CDKey.key, CDKey.value]
    
    can_create = True
    can_edit = True
    can_delete = True
    can_view_details = True
    page_size = 50

class ApiLogAdmin(ModelView, model=ApiLog):
    name = "API 调用日志"
    name_plural = "API 日志"
    icon = "fa-solid fa-terminal"
    category = "系统监控"
    column_list = [ApiLog.id, ApiLog.email, ApiLog.module, ApiLog.prompt_tokens, ApiLog.completion_tokens, ApiLog.total_tokens, ApiLog.created_at]
    column_searchable_list = [ApiLog.email, ApiLog.module]
    column_sortable_list = [ApiLog.total_tokens, ApiLog.created_at]
    column_default_sort = [(ApiLog.created_at, True)]
    column_labels = {
        ApiLog.id: "日志ID",
        ApiLog.email: "调用者邮箱",
        ApiLog.module: "功能模块",
        ApiLog.prompt_tokens: "提示词消耗",
        ApiLog.completion_tokens: "补全消耗",
        ApiLog.total_tokens: "总消耗",
        ApiLog.created_at: "调用时间"
    }
    can_create = False
    can_edit = False
    can_delete = True
    can_view_details = True
    page_size = 50

class TrialRedeemLogAdmin(ModelView, model=TrialRedeemLog):
    name = "试用领取记录"
    name_plural = "试用领取记录"
    icon = "fa-solid fa-gift"
    category = "系统监控"
    column_list = [TrialRedeemLog.id, TrialRedeemLog.user_id, TrialRedeemLog.device_id, TrialRedeemLog.redeemed_at]
    column_searchable_list = [TrialRedeemLog.user_id, TrialRedeemLog.device_id]
    column_sortable_list = [TrialRedeemLog.redeemed_at]
    column_default_sort = [(TrialRedeemLog.redeemed_at, True)]
    column_labels = {
        TrialRedeemLog.id: "记录ID",
        TrialRedeemLog.user_id: "用户ID",
        TrialRedeemLog.device_id: "设备ID",
        TrialRedeemLog.redeemed_at: "领取时间"
    }
    can_create = False
    can_edit = False
    can_delete = True
    can_view_details = True
    page_size = 50

class HistoryAdmin(ModelView, model=History):
    name = "生成历史"
    name_plural = "生成历史"
    icon = "fa-solid fa-clock-rotate-left"
    category = "系统监控"
    column_list = [History.id, History.user_id, History.module_type, History.title, History.created_at]
    column_searchable_list = [History.user_id, History.title, History.module_type]
    column_sortable_list = [History.created_at]
    column_default_sort = [(History.created_at, True)]
    column_labels = {
        History.id: "记录ID",
        History.user_id: "用户ID",
        History.module_type: "模块类型",
        History.title: "标题",
        History.content_md: "Markdown 内容",
        History.created_at: "生成时间"
    }
    can_create = False
    can_edit = False
    can_delete = True
    can_view_details = True
    page_size = 50

class SystemAnnouncementAdmin(ModelView, model=SystemAnnouncement):
    name = "系统公告"
    name_plural = "系统公告"
    icon = "fa-solid fa-bullhorn"
    category = "核心业务"
    column_list = [SystemAnnouncement.id, SystemAnnouncement.title, SystemAnnouncement.type, SystemAnnouncement.is_active, SystemAnnouncement.created_at]
    column_searchable_list = [SystemAnnouncement.title, SystemAnnouncement.content]
    column_sortable_list = [SystemAnnouncement.created_at, SystemAnnouncement.is_active]
    column_default_sort = [(SystemAnnouncement.created_at, True)]
    column_labels = {
        SystemAnnouncement.id: "公告ID",
        SystemAnnouncement.title: "标题",
        SystemAnnouncement.content: "内容",
        SystemAnnouncement.type: "类型",
        SystemAnnouncement.is_active: "是否展示",
        SystemAnnouncement.created_at: "创建时间"
    }
    form_columns = [SystemAnnouncement.title, SystemAnnouncement.content, SystemAnnouncement.type, SystemAnnouncement.is_active]
    can_create = True
    can_edit = True
    can_delete = True
    can_view_details = True
    page_size = 50

class PasswordResetCodeAdmin(ModelView, model=PasswordResetCode):
    name = "密码重置验证码"
    name_plural = "密码重置验证码"
    icon = "fa-solid fa-key"
    category = "系统监控"
    column_list = [PasswordResetCode.id, PasswordResetCode.email, PasswordResetCode.otp_code, PasswordResetCode.created_at]
    column_searchable_list = [PasswordResetCode.email]
    column_sortable_list = [PasswordResetCode.created_at]
    column_default_sort = [(PasswordResetCode.created_at, True)]
    column_labels = {
        PasswordResetCode.id: "ID",
        PasswordResetCode.email: "邮箱",
        PasswordResetCode.otp_code: "验证码",
        PasswordResetCode.created_at: "创建时间"
    }
    can_create = False
    can_edit = False
    can_delete = True
    can_view_details = True
    page_size = 50

def setup_admin(app):
    engine = create_engine("sqlite:///app.db", connect_args={"check_same_thread": False})
    authentication_backend = AdminAuth(secret_key=ADMIN_SECRET_KEY)
    
    # Initialize SQLAdmin with geek-level commercial customization
    admin = Admin(
        app=app, 
        engine=engine, 
        authentication_backend=authentication_backend,
        title="SaaS 极客控制台",
        base_url="/admin",
        # You can add a custom logo or theme here if needed
    )
    
    admin.add_view(UserAdmin)
    admin.add_view(CDKeyAdmin)
    admin.add_view(ApiLogAdmin)
    admin.add_view(TrialRedeemLogAdmin)
    admin.add_view(HistoryAdmin)
    admin.add_view(SystemAnnouncementAdmin)
    admin.add_view(PasswordResetCodeAdmin)
