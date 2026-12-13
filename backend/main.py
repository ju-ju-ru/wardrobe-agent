import os
import json
import uuid
import shutil
import urllib.request
from pathlib import Path
from datetime import datetime
from typing import List, Optional

from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from database import init_db, get_db_connection, create_default_user_if_not_exists
from ai_service import (
    analyze_body_shape,
    analyze_clothing_image,
    parse_target_item_for_similarity,
    generate_purchase_advice,
    generate_outfit_recommendations,
)

# 路徑設定
BASE_DIR = Path(__file__).resolve().parent.parent
UPLOAD_DIR = BASE_DIR / "uploads"
FRONTEND_DIR = BASE_DIR / "frontend"

UPLOAD_DIR.mkdir(exist_ok=True)
FRONTEND_DIR.mkdir(exist_ok=True)

app = FastAPI(title="衣櫃管家 AI Agent API")

# 允許前端跨域請求
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
# --- 功能 1：數位化衣櫃 API 路由 ---

@app.post("/api/wardrobe/upload")
async def upload_clothing_item(
    user_id: str = Form("default_user"),
    clothing_photo: UploadFile = File(...)
):
    """上傳衣物照片 -> 存檔 -> 呼叫 Gemini 自動分類標籤 -> 寫入 Wardrobe 資料表"""
    create_default_user_if_not_exists(user_id)

    if not clothing_photo.filename:
        raise HTTPException(status_code=400, detail="請選擇要上傳的衣物照片")

    # 1. 儲存圖片至 uploads/ 資料夾
    ext = Path(clothing_photo.filename).suffix or ".jpg"
    unique_filename = f"cloth_{user_id}_{uuid.uuid4().hex[:8]}{ext}"
    saved_file_path = UPLOAD_DIR / unique_filename
    with saved_file_path.open("wb") as buffer:
        shutil.copyfileobj(clothing_photo.file, buffer)

    web_image_url = f"/uploads/{unique_filename}"

    # 2. 呼叫 Gemini 視覺辨識提取標籤
    tags = analyze_clothing_image(str(saved_file_path))

    # 3. 存入 SQLite Wardrobe 資料表
    conn = get_db_connection()
    cursor = conn.cursor()
    now = datetime.now().isoformat()

    cursor.execute("""
    INSERT INTO Wardrobe (
        user_id, image_path, main_category, sub_category, color_family,
        fit, material, thickness, style_tags, occasion_tags, description, created_at
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        user_id,
        web_image_url,
        tags["main_category"],
        tags["sub_category"],
        tags["color_family"],
        tags["fit"],
        tags["material"],
        tags["thickness"],
        json.dumps(tags["style_tags"], ensure_ascii=False),
        json.dumps(tags["occasion_tags"], ensure_ascii=False),
        tags["description"],
        now
    ))

    new_item_id = cursor.lastrowid
    conn.commit()
    conn.close()

    return {
        "status": "success",
        "message": f"辨識完成！已歸類為「{tags['color_family']} / {tags['sub_category']}」",
        "item": {
            "item_id": new_item_id,
            "image_path": web_image_url,
            **tags
        }
    }


@app.get("/api/wardrobe/{user_id}")
def get_wardrobe_items(user_id: str = "default_user", category: Optional[str] = None):
    """取得使用者的數位衣櫃清單（支援依主類別篩選）"""
    conn = get_db_connection()
    cursor = conn.cursor()

    if category and category != "全部":
        cursor.execute(
            "SELECT * FROM Wardrobe WHERE user_id = ? AND main_category = ? ORDER BY created_at DESC",
            (user_id, category)
        )
    else:
        cursor.execute(
            "SELECT * FROM Wardrobe WHERE user_id = ? ORDER BY created_at DESC",
            (user_id,)
        )

    rows = cursor.fetchall()
    conn.close()

    items = []
    for row in rows:
        item = dict(row)
        item["style_tags"] = json.loads(item["style_tags"] or "[]")
        item["occasion_tags"] = json.loads(item["occasion_tags"] or "[]")
        items.append(item)

    return {"status": "success", "count": len(items), "items": items}


@app.delete("/api/wardrobe/item/{item_id}")
def delete_wardrobe_item(item_id: int):
    """刪除指定衣物（含本地圖片清理）"""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT image_path FROM Wardrobe WHERE item_id = ?", (item_id,))
    row = cursor.fetchone()

    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail="找不到該件衣物")

    # 嘗試刪除本地圖片檔案
    img_rel_path = row["image_path"].lstrip("/")
    img_full_path = BASE_DIR / img_rel_path
    if img_full_path.exists():
        img_full_path.unlink()

    cursor.execute("DELETE FROM Wardrobe WHERE item_id = ?", (item_id,))
    conn.commit()
    conn.close()
    return {"status": "success", "message": "已從衣櫃移除該單品"}

# --- 功能 2：圖文雙模態購物防呆預警 API ---

@app.post("/api/wardrobe/check-similarity")
async def check_purchase_similarity(
    user_id: str = Form("default_user"),
    text_description: str = Form(""),
    target_photo: Optional[UploadFile] = File(None)
):
    """
    接收「想買的衣服照片」或「文字描述（如：紅色、毛衣、貼身）」，
    提取標準特徵後與資料庫現有衣櫃計算相似度，並回傳相似衣物清單與 AI 勸退建議。
    """
    has_photo = bool(target_photo and target_photo.filename)
    has_text = bool(text_description and text_description.strip())

    if not has_photo and not has_text:
        raise HTTPException(status_code=400, detail="請上傳想買的衣服照片，或輸入文字描述（例如：紅色、毛衣、貼身）")

    temp_file_path: Optional[Path] = None
    try:
        # 1. 若有上傳照片，暫存後交由 Gemini 解析（分析完即清理暫存檔，不污染衣櫃）
        if has_photo:
            ext = Path(target_photo.filename).suffix or ".jpg"
            temp_file_path = UPLOAD_DIR / f"temp_check_{uuid.uuid4().hex[:8]}{ext}"
            with temp_file_path.open("wb") as buffer:
                shutil.copyfileobj(target_photo.file, buffer)

        target_features = parse_target_item_for_similarity(
            image_path=str(temp_file_path) if temp_file_path else None,
            text_description=text_description.strip() if has_text else None
        )
    finally:
        # 清理臨時比對圖片
        if temp_file_path and temp_file_path.exists():
            temp_file_path.unlink()

    # 2. 從資料庫撈出使用者同主類別的現有衣物進行加權計分
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT * FROM Wardrobe WHERE user_id = ? AND main_category = ?",
        (user_id, target_features["main_category"])
    )
    rows = cursor.fetchall()
    conn.close()

    matched_items = []
    for row in rows:
        item = dict(row)
        score = 20  # 同主類別（如都是「上衣」）基礎分 20 分
        match_reasons = [f"同為{item['main_category']}"]

        # (A) 標準色系比對（權重最高：+40 分）
        if target_features["color_family"] != "未指定" and item["color_family"] == target_features["color_family"]:
            score += 40
            match_reasons.append(f"同色系（{item['color_family']}）")

        # (B) 子類別比對（如都是毛衣、牛仔褲：+20 分）
        if target_features["sub_category"] != "未指定":
            if target_features["sub_category"] in item["sub_category"] or item["sub_category"] in target_features["sub_category"]:
                score += 20
                match_reasons.append(f"同款型（{item['sub_category']}）")

        # (C) 版型比對（貼身/修身相近也算分：+12 分）
        if target_features["fit"] != "未指定" and item["fit"]:
            if item["fit"] == target_features["fit"]:
                score += 12
                match_reasons.append(f"同版型（{item['fit']}）")
            elif {item["fit"], target_features["fit"]}.issubset({"貼身", "修身"}) or {item["fit"], target_features["fit"]}.issubset({"寬鬆", "Oversize"}):
                score += 8
                match_reasons.append(f"相近版型（{item['fit']}）")

        # (D) 材質比對（+8 分）
        if target_features["material"] != "未指定" and item["material"]:
            if target_features["material"] in item["material"] or item["material"] in target_features["material"]:
                score += 8
                match_reasons.append(f"同材質（{item['material']}）")

        # 只保留相似度達 50% 以上的候選衣物
        if score >= 50:
            item["similarity_score"] = min(score, 100)
            item["match_reasons"] = match_reasons
            item["style_tags"] = json.loads(item["style_tags"] or "[]")
            matched_items.append(item)

    # 依相似度由高到低排序，最多取前 4 件
    matched_items.sort(key=lambda x: x["similarity_score"], reverse=True)
    top_matches = matched_items[:4]

    # 3. 判定預警等級並生成 AI 購物建議
    highest_score = top_matches[0]["similarity_score"] if top_matches else 0
    if highest_score >= 75:
        alert_level = "高度重複（建議別買）"
        alert_color = "danger"
    elif highest_score >= 50:
        alert_level = "中度相似（請三思）"
        alert_color = "warning"
    else:
        alert_level = "衣櫃缺口（可安心購入）"
        alert_color = "safe"

    ai_advice = generate_purchase_advice(
        target_summary=target_features["summary"],
        similar_items=top_matches,
        alert_level=alert_level
    )

    return {
        "status": "success",
        "target_features": target_features,
        "alert_level": alert_level,
        "alert_color": alert_color,
        "highest_score": highest_score,
        "ai_advice": ai_advice,
        "similar_items": top_matches
    }
# 掛載靜態檔案目錄：讓前端網頁與上傳圖片都能透過 URL 存取
app.mount("/uploads", StaticFiles(directory=str(UPLOAD_DIR)), name="uploads")


@app.on_event("startup")
def on_startup():
    init_db()
    create_default_user_if_not_exists("default_user")


# --- Pydantic 資料驗證模型 ---
class PreferencesUpdateRequest(BaseModel):
    user_id: str = "default_user"
    name: str
    gender: Optional[str] = ""
    city: str = "屏東縣"
    styles: List[str] = []
    favorite_colors: List[str] = []
    avoid_items_or_colors: List[str] = []
    comfort_notes: str = ""


# --- API 路由 ---
@app.get("/api/profile/{user_id}")
def get_user_profile(user_id: str = "default_user"):
    """取得使用者個人檔案、身形報告與穿搭喜好"""
    create_default_user_if_not_exists(user_id)
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM Users WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    conn.close()

    if not row:
        raise HTTPException(status_code=404, detail="找不到使用者資料")

    user_data = dict(row)
    # 將資料庫內的 JSON 字串還原為 Python 陣列給前端
    user_data["styles"] = json.loads(user_data["styles"] or "[]")
    user_data["favorite_colors"] = json.loads(user_data["favorite_colors"] or "[]")
    user_data["avoid_items_or_colors"] = json.loads(user_data["avoid_items_or_colors"] or "[]")
    return {"status": "success", "data": user_data}


@app.put("/api/profile/preferences")
def update_user_preferences(payload: PreferencesUpdateRequest):
    """建立或修改使用者的基本資料與穿搭喜好設定"""
    create_default_user_if_not_exists(payload.user_id)
    conn = get_db_connection()
    cursor = conn.cursor()
    now = datetime.now().isoformat()

    cursor.execute("""
    UPDATE Users
    SET name = ?,
        gender = ?,
        city = ?,
        styles = ?,
        favorite_colors = ?,
        avoid_items_or_colors = ?,
        comfort_notes = ?,
        updated_at = ?
    WHERE user_id = ?
    """, (
        payload.name,
        payload.gender,
        payload.city,
        json.dumps(payload.styles, ensure_ascii=False),
        json.dumps(payload.favorite_colors, ensure_ascii=False),
        json.dumps(payload.avoid_items_or_colors, ensure_ascii=False),
        payload.comfort_notes,
        now,
        payload.user_id
    ))

    conn.commit()
    conn.close()
    return {"status": "success", "message": "個人資料與穿搭喜好已更新！"}


@app.post("/api/profile/analyze-body")
async def analyze_user_body(
    user_id: str = Form("default_user"),
    gender: str = Form(""),
    height_cm: Optional[float] = Form(None),
    weight_kg: Optional[float] = Form(None),
    shoulder_hip_ratio: str = Form("肩臀差不多寬"),
    waist_definition: str = Form("腰線普通"),
    concern_areas: str = Form(""),
    full_body_photo: Optional[UploadFile] = File(None)
):
    """功能 3：接收全身照與身形問卷，呼叫 Gemini 分析身形並存入資料庫"""
    create_default_user_if_not_exists(user_id)

    saved_file_path: Optional[Path] = None
    web_image_url: Optional[str] = None

    # 1. 若有上傳全身照，儲存至 uploads/ 資料夾
    if full_body_photo and full_body_photo.filename:
        ext = Path(full_body_photo.filename).suffix or ".jpg"
        unique_filename = f"body_{user_id}_{uuid.uuid4().hex[:8]}{ext}"
        saved_file_path = UPLOAD_DIR / unique_filename
        with saved_file_path.open("wb") as buffer:
            shutil.copyfileobj(full_body_photo.file, buffer)
        web_image_url = f"/uploads/{unique_filename}"

    # 2. 呼叫 Gemini AI 進行身形數據化分析
    analysis = analyze_body_shape(
        image_path=str(saved_file_path) if saved_file_path else None,
        gender=gender,
        height_cm=height_cm,
        weight_kg=weight_kg,
        shoulder_hip_ratio=shoulder_hip_ratio,
        waist_definition=waist_definition,
        concern_areas=concern_areas
    )

    # 3. 更新資料庫 Users 表
    conn = get_db_connection()
    cursor = conn.cursor()
    now = datetime.now().isoformat()

    if web_image_url:
        cursor.execute("""
        UPDATE Users
        SET gender = ?, body_shape = ?, body_analysis_report = ?, full_body_image_path = ?, updated_at = ?
        WHERE user_id = ?
        """, (gender, analysis["body_shape"], analysis["analysis_report"], web_image_url, now, user_id))
    else:
        cursor.execute("""
        UPDATE Users
        SET gender = ?, body_shape = ?, body_analysis_report = ?, updated_at = ?
        WHERE user_id = ?
        """, (gender, analysis["body_shape"], analysis["analysis_report"], now, user_id))

    conn.commit()
    conn.close()

    return {
        "status": "success",
        "body_shape": analysis["body_shape"],
        "analysis_report": analysis["analysis_report"],
        "full_body_image_path": web_image_url
    }

import urllib.request
# --- 功能 4 & 5：天氣串接、今日穿搭推薦與指定單品/參考圖搭配 ---

def _ensure_wardrobe_wear_count(conn):
    """確保 Wardrobe 資料表有 wear_count 欄位，並建立 Outfits 歷史紀錄表"""
    cols = [row[1] for row in conn.execute("PRAGMA table_info(Wardrobe)").fetchall()]
    if "wear_count" not in cols:
        conn.execute("ALTER TABLE Wardrobe ADD COLUMN wear_count INTEGER DEFAULT 0")
    conn.execute("""
    CREATE TABLE IF NOT EXISTS Outfits (
        outfit_id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id TEXT NOT NULL,
        title TEXT,
        item_ids TEXT,
        created_at TEXT
    )
    """)
    conn.commit()


@app.get("/api/weather")
def get_current_weather(lat: float = 22.61, lon: float = 120.56):
    """取得即時天氣 API（預設座標為屏東內埔）"""
    try:
        url = (
            f"https://api.open-meteo.com/v1/forecast?"
            f"latitude={lat}&longitude={lon}&current=temperature_2m,relative_humidity_2m,weather_code&timezone=Asia%2FTaipei"
        )
        req = urllib.request.urlopen(url, timeout=5)
        data = json.loads(req.read().decode("utf-8"))
        current = data.get("current", {})
        temp = current.get("temperature_2m", 24)
        humidity = current.get("relative_humidity_2m", 65)
        code = current.get("weather_code", 0)

        if code == 0:
            desc = "晴朗無雲"
        elif code in [1, 2, 3]:
            desc = "晴時多雲"
        elif code in [45, 48]:
            desc = "有霧"
        elif code in [51, 53, 55, 61, 63, 65, 80, 81, 82]:
            desc = "有雨（建議攜帶雨具與防潑水單品）"
        else:
            desc = "陰天微涼"

        summary = f"{desc}，氣溫 {temp}°C，濕度 {humidity}%"
        return {"summary": summary, "temp": temp, "desc": desc}
    except Exception:
        return {"summary": "晴時多雲，氣溫 24°C（離線預設天氣）", "temp": 24, "desc": "晴時多雲"}


@app.post("/api/outfits/recommend")
async def recommend_outfits(
    user_id: str = Form("default_user"),
    schedule: str = Form("日常外出"),
    weather_info: str = Form("晴時多雲 24°C"),
    anchor_item_id: Optional[str] = Form(None),
    reference_photo: Optional[UploadFile] = File(None)
):
    """第 4 + 第 5 項整合：生成今日穿搭推薦（支援指定單品與靈感參考圖）"""
    create_default_user_if_not_exists(user_id)
    conn = get_db_connection()
    _ensure_wardrobe_wear_count(conn)

    user_row = conn.execute("SELECT * FROM Users WHERE user_id = ?", (user_id,)).fetchone()
    wardrobe_rows = conn.execute("SELECT * FROM Wardrobe WHERE user_id = ?", (user_id,)).fetchall()
    conn.close()

    if not wardrobe_rows:
        raise HTTPException(status_code=400, detail="衣櫃目前是空的，請先到「2. 數位化衣櫃」新增至少 2 件衣物！")

    wardrobe_list = [dict(row) for row in wardrobe_rows]
    user_dict = dict(user_row) if user_row else {}
    user_dict["styles"] = json.loads(user_dict.get("styles") or "[]")
    user_dict["favorite_colors"] = json.loads(user_dict.get("favorite_colors") or "[]")
    user_dict["avoid_items_or_colors"] = json.loads(user_dict.get("avoid_items_or_colors") or "[]")

    # 處理第 5 項 A：指定必穿單品（對齊 Wardrobe 主鍵 item_id）
    anchor_item = None
    if anchor_item_id and anchor_item_id.strip().isdigit():
        target_id = int(anchor_item_id.strip())
        anchor_item = next((item for item in wardrobe_list if item["item_id"] == target_id), None)

    # 處理第 5 項 B：靈感參考穿搭圖
    ref_path: Optional[Path] = None
    try:
        if reference_photo and getattr(reference_photo, "filename", ""):
            ext = Path(reference_photo.filename).suffix or ".jpg"
            ref_filename = f"ref_{uuid.uuid4().hex[:8]}{ext}"
            ref_path = UPLOAD_DIR / ref_filename
            with ref_path.open("wb") as buffer:
                shutil.copyfileobj(reference_photo.file, buffer)

        result = generate_outfit_recommendations(
            user_profile=user_dict,
            wardrobe_items=wardrobe_list,
            weather_info=weather_info,
            schedule=schedule,
            anchor_item=anchor_item,
            reference_image_path=str(ref_path) if ref_path else None
        )
    finally:
        # 清理臨時參考圖，避免佔用硬碟空間
        if ref_path and ref_path.exists():
            ref_path.unlink()

    # 將推薦的 item_ids 對應回完整的衣物資料（對齊 item_id）
    item_map = {item["item_id"]: item for item in wardrobe_list}
    for rec in result.get("recommendations", []):
        rec["items"] = [item_map[iid] for iid in rec.get("item_ids", []) if iid in item_map]

    return {"status": "success", **result}


@app.post("/api/outfits/wear")
async def confirm_wear_outfit(payload: dict):
    """第 4 項閉環：確認「今天就穿這套」，將該套單品的 wear_count 自動 +1"""
    user_id = payload.get("user_id", "default_user")
    item_ids = payload.get("item_ids", [])
    title = payload.get("title", "日常穿搭")

    if not item_ids:
        raise HTTPException(status_code=400, detail="缺少衣物編號")

    conn = get_db_connection()
    _ensure_wardrobe_wear_count(conn)

    for iid in item_ids:
        conn.execute(
            "UPDATE Wardrobe SET wear_count = COALESCE(wear_count, 0) + 1 WHERE item_id = ?",
            (iid,)
        )

    conn.execute(
        "INSERT INTO Outfits (user_id, title, item_ids, created_at) VALUES (?, ?, ?, ?)",
        (user_id, title, json.dumps(item_ids), datetime.now().isoformat())
    )
    conn.commit()
    conn.close()
    return {"status": "success", "message": f"已記錄今日穿搭「{title}」，相關單品的穿著次數已自動 +1！"}
# 掛載前端靜態網頁（放在最後，避免蓋過 /api 路由）
app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")