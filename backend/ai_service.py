import os
import json
from pathlib import Path
from typing import Optional, Dict, Any
from dotenv import load_dotenv
from google import genai
from google.genai import types
from PIL import Image

# 載入根目錄的 .env 環境變數
BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(dotenv_path=BASE_DIR / ".env", override=True)

api_key = (os.getenv("GEMINI_API_KEY") or "").strip().strip('"').strip("'")
if not api_key:
    raise ValueError("找不到 GEMINI_API_KEY，請確認專案根目錄的 .env 檔案是否正確設定。")

# 針對 AQ. 開頭的 Vertex AI Express Mode 金鑰，必須設定 vertexai=True
client = genai.Client(api_key=api_key)
MODEL_ID = "gemini-3.5-flash-lite"
def analyze_body_shape(
    image_path: Optional[str],
    gender: str,
    height_cm: Optional[float],
    weight_kg: Optional[float],
    shoulder_hip_ratio: str,
    waist_definition: str,
    concern_areas: str
) -> Dict[str, Any]:
    """
    結合全身照（若有上傳）與身形問卷，透過 Gemini 分析使用者身形並提供穿搭守則。
    回傳格式：{"body_shape": "...", "analysis_report": "..."}
    """
    prompt = f"""
你是一位專業且貼心的個人形象與穿搭顧問。請根據以下使用者的身形問卷資料{"與附上的全身照片" if image_path else ""}，進行客觀、正向且實用的身形分析。

【使用者問卷資料】
- 性別：{gender or "未提供"}
- 身高：{f"{height_cm} cm" if height_cm else "未提供"}
- 體重：{f"{weight_kg} kg" if weight_kg else "未提供"}
- 肩膀與臀部寬度比較：{shoulder_hip_ratio}
- 腰線明顯程度：{waist_definition}
- 在意或想修飾的部位：{concern_areas or "無特別指定"}

【分析任務】
1. 判斷最符合的「身形分類」（請從以下擇一：梨形身材、蘋果形身材、沙漏形身材、H形（直筒形）身材、倒三角形身材）。
2. 撰寫一段約 120～180 字的「身形分析與穿衣揚長避短守則」，語氣溫暖專業，具體指出適合的版型剪裁（例如高腰線、A字裙、V領、落肩等）與應避免的版型。

請嚴格以 JSON 格式回傳，不要包含 Markdown 標記以外的多餘文字：
{{
  "body_shape": "身形分類名稱",
  "analysis_report": "具體的身形比例觀察與穿衣揚長避短建議"
}}
"""

    contents: list[Any] = [prompt]

    # 若有上傳全身照，將圖片加入多模態輸入
    if image_path and Path(image_path).exists():
        img = Image.open(image_path)
        contents.append(img)

    response = client.models.generate_content(
        model=MODEL_ID,
        contents=contents,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.4,
        ),
    )

    try:
        result = json.loads(response.text)
        return {
            "body_shape": result.get("body_shape", "H形（直筒形）身材"),
            "analysis_report": result.get("analysis_report", "建議選擇合身但不過緊的剪裁，善用上下身比例分割來營造俐落感。")
        }
    except json.JSONDecodeError:
        return {
            "body_shape": "標準身形",
            "analysis_report": response.text
        }
def analyze_clothing_image(image_path: str) -> Dict[str, Any]:
    """
    功能 1：使用 Gemini 視覺模型分析單件衣物照片，回傳標準化 JSON 標籤。
    """
    prompt = """
你是一位專業的服裝管理師與時尚資料標註專家。請仔細觀察這張衣物照片，提取這件衣服的核心屬性並輸出為標準 JSON 格式。

【強制標準化分類規則】
1. main_category（主類別，必須嚴格從以下六選一）：
   "上衣"、"下身"、"連身裝"、"外套"、"鞋子"、"配件"
2. sub_category（子類別，具體品項名稱，例如：T恤、襯衫、毛衣、針織衫、帽T、牛仔褲、西裝褲、長裙、短裙、洋裝、西裝外套、風衣、羽絨服、球鞋、皮鞋、靴子、包包、帽子）
3. color_family（標準色系，必須嚴格從以下十選一，以利後續相似度比對）：
   "黑色系"、"白色系"、"灰色系"、"大地奶茶色系"、"紅色系"、"粉色系"、"黃橘色系"、"綠色系"、"藍色系"、"紫色系"
4. fit（版型剪裁，從以下五選一）：
   "貼身"、"修身"、"標準"、"寬鬆"、"Oversize"
5. material（主要材質，例如：純棉、針織、羊毛、丹寧牛仔、雪紡、聚酯纖維、皮革、羽絨）
6. thickness（厚薄度與適用季節，從以下三選一）：
   "薄款(夏季)"、"適中(春秋)"、"厚款(冬季)"
7. style_tags（風格標籤陣列，1～3個，例如：["簡約休閒", "韓系溫柔", "正式商務", "日系工裝", "運動機能", "復古文青"]）
8. occasion_tags（適用場合陣列，1～3個，例如：["日常休閒", "上班通勤", "正式會議", "約會聚餐", "戶外運動"]）
9. description（一句話精準外觀描述，包含顏色、領型/袖長/褲型細節，約 20～35 字，例如："酒紅色高領羅紋針織毛衣，修身剪裁，長袖設計"）

請嚴格輸出合法的 JSON 格式，不要包含其他說明文字：
{
  "main_category": "上衣",
  "sub_category": "毛衣",
  "color_family": "紅色系",
  "fit": "修身",
  "material": "針織",
  "thickness": "厚款(冬季)",
  "style_tags": ["簡約休閒", "韓系溫柔"],
  "occasion_tags": ["日常休閒", "上班通勤"],
  "description": "酒紅色高領羅紋針織毛衣，修身剪裁"
}
"""

    img = Image.open(image_path)

    response = client.models.generate_content(
        model=MODEL_ID,
        contents=[prompt, img],
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.2,  # 低溫度確保分類標籤穩定一致
        ),
    )

    try:
        data = json.loads(response.text)
        return {
            "main_category": data.get("main_category", "上衣"),
            "sub_category": data.get("sub_category", "一般上衣"),
            "color_family": data.get("color_family", "黑色系"),
            "fit": data.get("fit", "標準"),
            "material": data.get("material", "未知材質"),
            "thickness": data.get("thickness", "適中(春秋)"),
            "style_tags": data.get("style_tags", ["簡約休閒"]),
            "occasion_tags": data.get("occasion_tags", ["日常休閒"]),
            "description": data.get("description", "使用者上傳的衣物單品"),
        }
    except json.JSONDecodeError:
        return {
            "main_category": "上衣",
            "sub_category": "未分類單品",
            "color_family": "黑色系",
            "fit": "標準",
            "material": "未知",
            "thickness": "適中(春秋)",
            "style_tags": ["日常"],
            "occasion_tags": ["日常休閒"],
            "description": "AI 辨識格式異常，請手動確認",
        }
# 在 backend/ai_service.py 最下方新增以下程式碼：

def parse_target_item_for_similarity(
    image_path: Optional[str] = None,
    text_description: Optional[str] = None
) -> Dict[str, Any]:
    """
    功能 2（步驟一）：將使用者「想買的衣服照片」或「文字描述（例如：紅色、毛衣、貼身）」
    統一轉換成與數位衣櫃完全一致的標準化 JSON 標籤，供資料庫比對。
    """
    prompt = f"""
你是一位專業的服裝辨識與購物顧問。使用者正考慮購買一件衣服，請根據提供的{"圖片" if image_path else ""}{"與" if (image_path and text_description) else ""}{f"文字描述：「{text_description}」" if text_description else ""}，提取該目標衣物的標準化特徵。

【強制標準化分類規則（必須與衣櫃資料庫完全一致）】
1. main_category（主類別，嚴格六選一）：
   "上衣"、"下身"、"連身裝"、"外套"、"鞋子"、"配件"
2. sub_category（子類別，具體品項名稱，如：T恤、襯衫、毛衣、針織衫、帽T、牛仔褲、西裝褲、長裙、短裙、洋裝、西裝外套、風衣、羽絨服、球鞋、皮鞋、靴子、包包、帽子；若文字未明確指定則填 "未指定"）
3. color_family（標準色系，嚴格十選一）：
   "黑色系"、"白色系"、"灰色系"、"大地奶茶色系"、"紅色系"、"粉色系"、"黃橘色系"、"綠色系"、"藍色系"、"紫色系"（若完全未提及顏色且無圖片則填 "未指定"）
4. fit（版型剪裁，嚴格五選一）：
   "貼身"、"修身"、"標準"、"寬鬆"、"Oversize"（若未提及則填 "未指定"）
5. material（主要材質，如：純棉、針織、羊毛、丹寧牛仔、雪紡、聚酯纖維、皮革、羽絨；若未提及則填 "未指定"）
6. summary（一句話總結使用者想買的這件衣服特徵，約 15～25 字）

請嚴格輸出合法的 JSON 格式，不要包含其他說明文字：
{{
  "main_category": "上衣",
  "sub_category": "毛衣",
  "color_family": "紅色系",
  "fit": "貼身",
  "material": "針織",
  "summary": "紅色系貼身針織毛衣"
}}
"""

    contents: list[Any] = [prompt]
    if image_path and Path(image_path).exists():
        contents.append(Image.open(image_path))

    response = client.models.generate_content(
        model=MODEL_ID,
        contents=contents,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.2,
        ),
    )

    try:
        data = json.loads(response.text)
        return {
            "main_category": data.get("main_category", "上衣"),
            "sub_category": data.get("sub_category", "未指定"),
            "color_family": data.get("color_family", "未指定"),
            "fit": data.get("fit", "未指定"),
            "material": data.get("material", "未指定"),
            "summary": data.get("summary", text_description or "目標購買衣物"),
        }
    except json.JSONDecodeError:
        return {
            "main_category": "上衣",
            "sub_category": "未指定",
            "color_family": "未指定",
            "fit": "未指定",
            "material": "未指定",
            "summary": text_description or "目標購買衣物",
        }


def generate_purchase_advice(
    target_summary: str,
    similar_items: list[Dict[str, Any]],
    alert_level: str
) -> str:
    """
    功能 2（步驟二）：根據比對出來的衣櫃相似單品，生成貼心、理性的購物防呆建議。
    """
    items_text = "\n".join([
        f"- 相似度 {item['similarity_score']}%：{item['color_family']} {item['sub_category']}（版型：{item['fit']}，材質：{item['material']}，已穿過 {item['wear_count']} 次，描述：{item['description']}）"
        for item in similar_items
    ]) if similar_items else "（衣櫃中目前沒有高度相似的單品）"

    prompt = f"""
你是一位幫使用者省錢、避免衝動購物的「衣櫃管家」。
使用者正考慮購買：【{target_summary}】
系統比對現有衣櫃後的預警等級為：【{alert_level}】
衣櫃內現有的相似衣物清單如下：
{items_text}

請用 60～100 字給使用者一段客觀、溫和但實用的購買建議：
- 若為「高度重複（紅燈）」：明確指出衣櫃裡已經有幾乎一樣的款式，提醒舊衣的利用率，建議省下這筆錢。
- 若為「中度相似（黃燈）」：說明雖然細節略有不同，但穿搭功能與視覺效果高度重疊，請使用者確認是否真的需要。
- 若為「衣櫃缺口（綠燈）」：肯定這件單品能補足衣櫃空缺，並簡短說明它可以帶來新的搭配可能性。
"""

    response = client.models.generate_content(
        model=MODEL_ID,
        contents=[prompt],
        config=types.GenerateContentConfig(temperature=0.5),
    )
    return response.text.strip()
def generate_outfit_recommendations(
    user_profile: Dict[str, Any],
    wardrobe_items: list,
    weather_info: str,
    schedule: str,
    anchor_item: Optional[Dict[str, Any]] = None,
    reference_image_path: Optional[str] = None
) -> Dict[str, Any]:
    """
    功能 4 + 功能 5 整合：
    根據個人身形與避雷偏好、即時天氣、今日行程，
    並支援「指定單品（anchor_item）」與「參考穿搭圖（reference_image_path）」，
    從現有衣櫃中組合 2 套最適合的穿搭方案。
    """
    wardrobe_summary = "\n".join([
        f"- [ID:{item['item_id']}] {item['sub_category']}（主類:{item['main_category']}, 顏色:{item['color_family']}, 版型:{item.get('fit', '')}, 厚薄:{item.get('thickness', '')}, 描述:{item.get('description', '')}, 已穿次數:{item.get('wear_count') or 0}）"
        for item in wardrobe_items
    ])

    extra_constraints = []
    if anchor_item:
        extra_constraints.append(
            f"【指定單品任務】使用者今天一定要穿這件單品：[ID:{anchor_item['item_id']}] {anchor_item['sub_category']}（{anchor_item['color_family']}、{anchor_item.get('fit', '')}）。請務必以它為核心，從衣櫃挑選其他適合的單品完成搭配！"
        )
    if reference_image_path and os.path.exists(reference_image_path):
        extra_constraints.append(
            "【參考穿搭圖任務】使用者上傳了一張喜歡的穿搭參考圖（附圖）。請分析這張參考圖的配色比例、單品輪廓與整體氛圍，從使用者的現有衣櫃中找出最接近的單品進行『平替還原搭配』，並在推薦理由中說明如何還原參考圖的風格！"
        )

    extra_prompt = "\n".join(extra_constraints) if extra_constraints else "無特殊指定，請以提升衣櫃閒置單品利用率為優先進行搭配。"

    prompt = f"""
你是一位專業的個人衣櫃管家與時尚造型師。請嚴格遵守使用者的個人身形、避雷規則與當下條件，從「現有衣櫃清單」中挑選出 2 套完整穿搭方案（每套至少包含上衣+下著，或連身裙，並可搭配外套/鞋履）。

【使用者個人檔案】
- 身形判定：{user_profile.get('body_shape', '一般身形')}
- 穿搭守則：{user_profile.get('body_analysis_report', '注重比例平衡')}
- 偏好風格：{user_profile.get('styles', [])}
- 喜歡色系：{user_profile.get('favorite_colors', [])}
- 絕對避雷項（嚴禁出現）：{user_profile.get('avoid_items_or_colors', [])}
- 舒適度備註：{user_profile.get('comfort_notes', '無')}

【當下環境與任務】
- 今日天氣：{weather_info}
- 今日行程/場合：{schedule}
- 進階指定條件：
{extra_prompt}

【現有衣櫃清單】
{wardrobe_summary}

請務必以純 JSON 格式回覆（不要加 ```json 標記），結構如下：
{{
  "recommendations": [
    {{
      "title": "方案名稱（例如：韓系溫柔通勤風 / 參考圖平替復刻搭）",
      "item_ids": [1, 3],
      "reason": "詳細說明為何這樣搭適合今天的天氣、行程與身形修飾（若有使用指定單品或參考圖，請在此說明搭配巧思）",
      "styling_tip": "加分穿法小技巧（例如：紮衣角、捲袖口、配色呼應）"
    }}
  ]
}}
"""
    contents = [prompt]
    if reference_image_path and os.path.exists(reference_image_path):
        img = Image.open(reference_image_path)
        contents.append(img)

    response = client.models.generate_content(
        model=MODEL_ID,
        contents=contents,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.4,
        ),
    )

    try:
        return json.loads(response.text)
    except json.JSONDecodeError:
        text = response.text.strip()
        if text.startswith("```"):
            text = text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
        return json.loads(text)