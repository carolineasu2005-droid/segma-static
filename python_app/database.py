import sqlite3

DB_FILE = "app.db"

def init_db():
    """初始化数据库表结构"""
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    
    # 创建 User 表
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY,
            email TEXT UNIQUE NOT NULL,
            hashed_password TEXT NOT NULL,
            credits INTEGER DEFAULT 0,
            register_ip TEXT,
            device_id TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # 尝试添加新列到已存在的 users 表 (忽略错误如果已存在)
    try:
        cursor.execute("ALTER TABLE users ADD COLUMN register_ip TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        cursor.execute("ALTER TABLE users ADD COLUMN device_id TEXT")
    except sqlite3.OperationalError:
        pass
    
    # 创建索引以加速邮箱查询
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_users_email ON users(email)')
    
    # 创建 CDKey 表
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS cdkeys (
            key TEXT PRIMARY KEY,
            value INTEGER NOT NULL,
            is_used BOOLEAN DEFAULT 0
        )
    ''')
    
    # 创建 ApiLogs 表
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS api_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT,
            module TEXT,
            prompt_tokens INTEGER,
            completion_tokens INTEGER,
            total_tokens INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # 创建 TrialRedeemLog 表
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS trial_redeem_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            device_id TEXT NOT NULL,
            redeemed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # 创建 History 表
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS history (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            module_type TEXT NOT NULL,
            title TEXT NOT NULL,
            content_md TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # 创建 SystemAnnouncements 表
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS system_announcements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            content TEXT NOT NULL,
            type TEXT DEFAULT 'info',
            is_active BOOLEAN DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # 创建 PasswordResetCode 表
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS password_reset_codes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL,
            otp_code TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_password_reset_codes_email ON password_reset_codes(email)')
    
    conn.commit()
    conn.close()

def get_db():
    """FastAPI 依赖：获取数据库连接"""
    # check_same_thread=False 允许在 FastAPI 的异步环境中使用同一个连接
    conn = sqlite3.connect(DB_FILE, check_same_thread=False)
    # 设置 row_factory 使得可以通过列名访问数据 (如 user['credits'])
    conn.row_factory = sqlite3.Row 
    try:
        yield conn
    finally:
        conn.close()
