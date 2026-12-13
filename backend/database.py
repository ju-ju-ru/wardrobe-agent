import sqlite3
import json
from pathlib import Path
from datetime import datetime
from typing import Optional, List, Dict, Any

# 資料庫檔案路徑：wardrobe-agent/backend/wardrobe.db
BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "wardrobe.db"


def get_db_connection() -> sqlite3.Connection:
    """取得 SQLite 資料庫連線，設定 row_factory 讓查詢結果可像字典一樣存取"""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    # 啟用外鍵約束（確保刪除使用者或衣物時維持資料一致性）
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db() -> None:
    """初始化資料庫，建立 Users、Wardrobe、Outfits 三張資料表"""
    conn = get_db_connection()
    cursor = conn.cursor()

    # 1. 使用者檔案與穿搭喜好表 (Users)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS Users (
        user_id TEXT PRIMARY KEY,
        name TEXT NOT NULL DEFAULT '使用者',
        gender TEXT,
        city TEXT DEFAULT '屏東縣',
        body_shape TEXT,                     -- 例如：梨形身材、蘋果形、沙漏形、H形、倒三角形
        body_analysis_report TEXT,           -- AI 針對全身照與問卷產出的身形揚長避短建議
        full_body_image_path TEXT,           -- 全身照儲存路徑
        styles TEXT DEFAULT '[]',            -- JSON 字串：核心穿衣風格陣列
        favorite_colors TEXT DEFAULT '[]',   -- JSON 字串：偏好色系陣列
        avoid_items_or_colors TEXT DEFAULT '[]', -- JSON 字串：避雷單品或顏色陣列
        comfort_notes TEXT DEFAULT '',       -- 穿衣習慣與舒適度備註（如怕冷、不穿高跟鞋）
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    """)

    # 2. 數位衣櫃單品表 (Wardrobe)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS Wardrobe (
        item_id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id TEXT NOT NULL,
        image_path TEXT NOT NULL,            -- 衣物照片相對路徑（如 /uploads/xxx.jpg）
        main_category TEXT NOT NULL,         -- 主類別：上衣、下身、連身裝、外套、鞋子、配件
        sub_category TEXT NOT NULL,          -- 子類別：毛衣、T恤、牛仔褲、西裝外套等
        color_family TEXT NOT NULL,          -- 標準色系：黑色系、白色系、紅色系、大地色系等
        fit TEXT,                            -- 版型：貼身、修身、標準、寬鬆、Oversize
        material TEXT,                       -- 材質：針織、純棉、丹寧、雪紡、羽絨等
        thickness TEXT,                      -- 厚薄度：薄款(夏季)、適中(春秋)、厚款(冬季)
        style_tags TEXT DEFAULT '[]',        -- JSON 字串：風格標籤陣列
        occasion_tags TEXT DEFAULT '[]',     -- JSON 字串：場合標籤（日常、上班、約會、運動）
        description TEXT,                    -- AI 生成的單品外觀詳細描述（供比對參考）
        wear_count INTEGER DEFAULT 0,        -- 穿著次數統計（衡量衣櫃利用率）
        created_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES Users (user_id) ON DELETE CASCADE
    );
    """)

    # 3. 穿搭推薦與歷史紀錄表 (Outfits)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS Outfits (
        outfit_id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id TEXT NOT NULL,
        item_ids TEXT NOT NULL,              -- JSON 字串：包含的衣物 ID 列表，例如 [1, 4, 9]
        recommend_date TEXT NOT NULL,        -- 推薦日期 (YYYY-MM-DD)
        weather_info TEXT,                   -- 當時天氣摘要（如：晴時多雲 24°C）
        occasion TEXT,                       -- 當天行程/場合（如：辦公室開會）
        ai_reason TEXT NOT NULL,             -- AI 推薦此套搭配的理由說明
        is_accepted INTEGER DEFAULT 0,       -- 使用者是否採納穿著 (0: 未選擇, 1: 已採納)
        user_feedback TEXT,                  -- 使用者滿意度或調整備註
        created_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES Users (user_id) ON DELETE CASCADE
    );
    """)

    # 建立常用查詢索引，加速衣櫃篩選與防呆比對
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_wardrobe_user ON Wardrobe (user_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_wardrobe_category ON Wardrobe (user_id, main_category, color_family);")

    conn.commit()
    conn.close()
    print(f"[DB] 資料庫初始化完成：{DB_PATH}")


def create_default_user_if_not_exists(user_id: str = "default_user") -> Dict[str, Any]:
    """建立預設測試使用者（方便單人網頁版開發測試，免先做複雜登入系統）"""
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM Users WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()

    if not row:
        now = datetime.now().isoformat()
        cursor.execute("""
        INSERT INTO Users (
            user_id, name, city, styles, favorite_colors, avoid_items_or_colors, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            user_id,
            "預設使用者",
            "屏東縣",
            json.dumps(["簡約休閒"], ensure_ascii=False),
            json.dumps(["黑白灰", "大地奶茶色"], ensure_ascii=False),
            json.dumps([], ensure_ascii=False),
            now,
            now
        ))
        conn.commit()
        cursor.execute("SELECT * FROM Users WHERE user_id = ?", (user_id,))
        row = cursor.fetchone()

    conn.close()
    return dict(row)


# 直接執行此檔案時，進行資料庫初始化測試
if __name__ == "__main__":
    init_db()
    user = create_default_user_if_not_exists()
    print("[DB] 測試使用者資料：", json.dumps(user, ensure_ascii=False, indent=2))