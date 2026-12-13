const USER_ID = "default_user";

// 1. 分頁切換邏輯
document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-content").forEach((c) => c.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById(btn.dataset.tab).classList.add("active");
  });
});

// 2. 全身照即時預覽
document.getElementById("full_body_photo").addEventListener("change", (e) => {
  const file = e.target.files[0];
  const preview = document.getElementById("body-photo-preview");
  if (file) {
    preview.innerHTML = `<img src="${URL.createObjectURL(file)}" alt="全身照預覽" />`;
  } else {
    preview.innerHTML = "";
  }
});

// 工具函式：取得某個 chip-group 勾選的所有值
function getCheckedValues(containerId) {
  return Array.from(document.querySelectorAll(`#${containerId} input:checked`)).map((el) => el.value);
}

// 工具函式：根據陣列自動勾選對應的 checkbox（讀取資料時使用）
function setCheckedValues(containerId, values = []) {
  document.querySelectorAll(`#${containerId} input`).forEach((el) => {
    el.checked = values.includes(el.value);
  });
}

// 3. 頁面載入時，從後端讀取已儲存的個人檔案與喜好設定
async function loadUserProfile() {
  try {
    const res = await fetch(`/api/profile/${USER_ID}`);
    const json = await res.json();
    if (json.status === "success") {
      const data = json.data;
      document.getElementById("pref_name").value = data.name || "預設使用者";
      if (data.gender) document.getElementById("body_gender").value = data.gender;
      if (data.city) document.getElementById("pref_city").value = data.city;
      document.getElementById("comfort_notes").value = data.comfort_notes || "";

      setCheckedValues("styles-chips", data.styles);
      setCheckedValues("colors-chips", data.favorite_colors);
      setCheckedValues("avoid-chips", data.avoid_items_or_colors);

      // 若先前已做過身形分析，直接顯示在畫面上
      if (data.body_shape && data.body_analysis_report) {
        document.getElementById("result-body-shape").textContent = `判定身形：${data.body_shape}`;
        document.getElementById("result-body-report").textContent = data.body_analysis_report;
        document.getElementById("body-result-box").classList.remove("hidden");
      }
      if (data.full_body_image_path) {
        document.getElementById("body-photo-preview").innerHTML =
          `<img src="${data.full_body_image_path}" alt="已儲存的全身照" />`;
      }
    }
  } catch (err) {
    console.error("讀取個人資料失敗:", err);
  }
}

// 4. 送出 AI 身形數據化分析
document.getElementById("body-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const btn = document.getElementById("analyze-body-btn");
  btn.disabled = true;
  btn.textContent = "⏳ AI 正在分析您的身形比例...";

  const formData = new FormData();
  formData.append("user_id", USER_ID);
  formData.append("gender", document.getElementById("body_gender").value);
  const height = document.getElementById("height_cm").value;
  const weight = document.getElementById("weight_kg").value;
  if (height) formData.append("height_cm", height);
  if (weight) formData.append("weight_kg", weight);
  formData.append("shoulder_hip_ratio", document.getElementById("shoulder_hip_ratio").value);
  formData.append("waist_definition", document.getElementById("waist_definition").value);
  formData.append("concern_areas", document.getElementById("concern_areas").value);

  const photoFile = document.getElementById("full_body_photo").files[0];
  if (photoFile) {
    formData.append("full_body_photo", photoFile);
  }

  try {
    const res = await fetch("/api/profile/analyze-body", {
      method: "POST",
      body: formData,
    });
    const data = await res.json();
    if (data.status === "success") {
      document.getElementById("result-body-shape").textContent = `判定身形：${data.body_shape}`;
      document.getElementById("result-body-report").textContent = data.analysis_report;
      document.getElementById("body-result-box").classList.remove("hidden");
    } else {
      alert("分析失敗：" + (data.detail || "未知錯誤"));
    }
  } catch (err) {
    alert("連線後端發生錯誤，請確認伺服器是否啟動。");
  } finally {
    btn.disabled = false;
    btn.textContent = "✨ 重新進行 AI 身形分析";
  }
});

// 5. 儲存或修改穿搭喜好設定
document.getElementById("preferences-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const msgEl = document.getElementById("pref-save-msg");
  msgEl.textContent = "儲存中...";

  const payload = {
    user_id: USER_ID,
    name: document.getElementById("pref_name").value,
    gender: document.getElementById("body_gender").value,
    city: document.getElementById("pref_city").value,
    styles: getCheckedValues("styles-chips"),
    favorite_colors: getCheckedValues("colors-chips"),
    avoid_items_or_colors: getCheckedValues("avoid-chips"),
    comfort_notes: document.getElementById("comfort_notes").value,
  };

  try {
    const res = await fetch("/api/profile/preferences", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (data.status === "success") {
      msgEl.textContent = "✅ " + data.message;
      setTimeout(() => (msgEl.textContent = ""), 3000);
    }
  } catch (err) {
    msgEl.textContent = "❌ 儲存失敗，請檢查伺服器連線";
  }
});

// 初始化載入資料
loadUserProfile();
// --- Step 3: 數位化衣櫃互動邏輯 ---
let currentWardrobeCategory = "全部";

// 載入數位衣櫃清單
async function loadWardrobe(category = "全部") {
  currentWardrobeCategory = category;
  const grid = document.getElementById("wardrobe-grid");
  grid.innerHTML = "<p>載入衣櫃中...</p>";

  try {
    const url = `/api/wardrobe/${USER_ID}?category=${encodeURIComponent(category)}`;
    const res = await fetch(url);
    const data = await res.json();

    document.getElementById("wardrobe-count").textContent = data.count;

    if (data.items.length === 0) {
      grid.innerHTML = `<p style="color:#6b7280; grid-column: 1/-1;">目前此分類還沒有衣服，快從上方拍照上傳第一件單品吧！</p>`;
      return;
    }

    grid.innerHTML = data.items
      .map(
        (item) => `
      <div class="cloth-card">
        <img src="${item.image_path}" alt="${item.sub_category}" />
        <div class="cloth-info">
          <div>
            <div class="cloth-title">${item.sub_category}</div>
            <div class="tag-list">
              <span class="mini-tag">${item.main_category}</span>
              <span class="mini-tag">${item.color_family}</span>
              <span class="mini-tag">${item.fit}</span>
              <span class="mini-tag">${item.thickness}</span>
            </div>
            <p class="cloth-desc">${item.description}</p>
          </div>
          <button class="delete-btn" onclick="deleteClothItem(${item.item_id})">🗑️ 移除單品</button>
        </div>
      </div>
    `
      )
      .join("");
  } catch (err) {
    grid.innerHTML = "<p>載入衣櫃失敗，請確認伺服器連線。</p>";
  }
}

// 類別篩選按鈕事件
document.querySelectorAll(".filter-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".filter-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    loadWardrobe(btn.dataset.cat);
  });
});

// 上傳衣物並交由 Gemini 自動分類
document.getElementById("wardrobe-upload-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const fileInput = document.getElementById("clothing_photo");
  const file = fileInput.files[0];
  if (!file) return;

  const btn = document.getElementById("upload-cloth-btn");
  const statusEl = document.getElementById("cloth-upload-status");
  btn.disabled = true;
  btn.textContent = "⏳ AI 正在辨識衣物特徵...";
  statusEl.textContent = "";

  const formData = new FormData();
  formData.append("user_id", USER_ID);
  formData.append("clothing_photo", file);

  try {
    const res = await fetch("/api/wardrobe/upload", {
      method: "POST",
      body: formData,
    });
    const data = await res.json();
    if (data.status === "success") {
      statusEl.textContent = "✅ " + data.message;
      fileInput.value = "";
      loadWardrobe(currentWardrobeCategory); // 重新整理衣櫃牆
    } else {
      alert("上傳失敗：" + (data.detail || "未知錯誤"));
    }
  } catch (err) {
    alert("上傳發生錯誤，請檢查網路或伺服器狀態。");
  } finally {
    btn.disabled = false;
    btn.textContent = "🤖 AI 辨識並放入衣櫃";
  }
});

// 刪除衣物
async function deleteClothItem(itemId) {
  if (!confirm("確定要將這件衣服從數位衣櫃中移除嗎？")) return;
  try {
    const res = await fetch(`/api/wardrobe/item/${itemId}`, { method: "DELETE" });
    const data = await res.json();
    if (data.status === "success") {
      loadWardrobe(currentWardrobeCategory);
    }
  } catch (err) {
    alert("刪除失敗");
  }
}

// 頁面初始化時順便載入衣櫃資料
loadWardrobe();
// --- Step 4: 購物防呆預警互動邏輯 ---

// 想買的衣服照片即時預覽
document.getElementById("target_photo").addEventListener("change", (e) => {
  const file = e.target.files[0];
  const preview = document.getElementById("target-photo-preview");
  if (file) {
    preview.innerHTML = `<img src="${URL.createObjectURL(file)}" alt="目標商品預覽" />`;
  } else {
    preview.innerHTML = "";
  }
});

// 送出圖文雙模態相似度檢查
document.getElementById("similarity-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const textDesc = document.getElementById("target_text_desc").value.trim();
  const photoFile = document.getElementById("target_photo").files[0];

  if (!textDesc && !photoFile) {
    alert("請輸入文字描述（例如：紅色、毛衣、貼身）或上傳一張衣服照片！");
    return;
  }

  const btn = document.getElementById("check-sim-btn");
  btn.disabled = true;
  btn.textContent = "⏳ AI 正在翻找您的衣櫃進行比對...";

  const formData = new FormData();
  formData.append("user_id", USER_ID);
  formData.append("text_description", textDesc);
  if (photoFile) {
    formData.append("target_photo", photoFile);
  }

  try {
    const res = await fetch("/api/wardrobe/check-similarity", {
      method: "POST",
      body: formData,
    });
    const data = await res.json();

    if (data.status === "success") {
      const resultArea = document.getElementById("similarity-result-area");
      const banner = document.getElementById("alert-banner");
      resultArea.classList.remove("hidden");

      // 設定紅/黃/綠燈號樣式
      banner.className = `alert-banner ${data.alert_color}`;
      document.getElementById("alert-badge").textContent =
        `${data.alert_level}（最高相似度 ${data.highest_score}%）`;
      document.getElementById("target-parsed-summary").textContent =
        `AI 辨識目標：${data.target_features.summary}（${data.target_features.main_category} / ${data.target_features.color_family} / ${data.target_features.fit}）`;
      document.getElementById("ai-purchase-advice").textContent = data.ai_advice;

      // 渲染衣櫃裡相似的衣服卡片
      const grid = document.getElementById("similar-items-grid");
      document.getElementById("similar-count").textContent = data.similar_items.length;

      if (data.similar_items.length === 0) {
        grid.innerHTML = `<p style="color:#059669; grid-column:1/-1;">🎉 你的衣櫃裡目前沒有這類款式，可以放心列入購物清單！</p>`;
      } else {
        grid.innerHTML = data.similar_items
          .map(
            (item) => `
          <div class="cloth-card">
            <div class="sim-score-bar">相似度 ${item.similarity_score}%</div>
            <img src="${item.image_path}" alt="${item.sub_category}" />
            <div class="cloth-info">
              <div>
                <div class="cloth-title">${item.sub_category}</div>
                <div class="tag-list">
                  ${item.match_reasons.map((r) => `<span class="mini-tag">${r}</span>`).join("")}
                </div>
                <p class="cloth-desc">${item.description}</p>
              </div>
            </div>
          </div>
        `
          )
          .join("");
      }
    } else {
      alert("比對失敗：" + (data.detail || "未知錯誤"));
    }
  } catch (err) {
    alert("連線後端失敗，請確認伺服器是否正在執行。");
  } finally {
    btn.disabled = false;
    btn.textContent = "🔍 立即檢查衣櫃有沒有類似款";
  }
});
// --- Step 5: 今日天氣穿搭推薦 & 指定單品/參考圖搭配 ---
let currentWeatherSummary = "晴時多雲，氣溫 24°C";

// 1. 載入即時天氣
async function loadWeather() {
  const display = document.getElementById("weather-display");
  if (!display) return;
  display.textContent = "更新中...";
  try {
    const res = await fetch("/api/weather");
    const data = await res.json();
    currentWeatherSummary = data.summary;
    display.textContent = currentWeatherSummary;
  } catch (err) {
    display.textContent = currentWeatherSummary;
  }
}

// 2. 載入衣櫃單品到「指定必穿單品」下拉選單
async function populateAnchorSelect() {
  const anchorSelect = document.getElementById("anchor-item-select");
  if (!anchorSelect) return;
  try {
    const res = await fetch(`/api/wardrobe/${USER_ID}?category=${encodeURIComponent("全部")}`);
    const data = await res.json();
    anchorSelect.innerHTML = '<option value="">不指定（由 AI 自由發揮並優先消耗閒置衣物）</option>';
    (data.items || []).forEach((item) => {
      const opt = document.createElement("option");
      opt.value = item.item_id;
      opt.textContent = `[${item.main_category}] ${item.sub_category}（${item.color_family}）`;
      anchorSelect.appendChild(opt);
    });
  } catch (err) {
    console.error("載入指定單品選單失敗:", err);
  }
}

// 3. 送出第 4 + 第 5 項穿搭推薦請求
async function generateOutfits(event) {
  event.preventDefault();
  const btn = document.getElementById("btn-generate-outfit");
  const resultsDiv = document.getElementById("outfit-results");

  const schedule = document.getElementById("schedule-input").value.trim() || "日常外出";
  const anchorId = document.getElementById("anchor-item-select")?.value || "";
  const refFile = document.getElementById("reference-photo-input")?.files[0];

  const formData = new FormData();
  formData.append("user_id", USER_ID);
  formData.append("schedule", schedule);
  formData.append("weather_info", currentWeatherSummary);
  if (anchorId) formData.append("anchor_item_id", anchorId);
  if (refFile) formData.append("reference_photo", refFile);

  btn.disabled = true;
  btn.textContent = "⏳ AI 造型師正在翻找你的衣櫃並搭配中...";
  resultsDiv.innerHTML = "";

  try {
    const res = await fetch("/api/outfits/recommend", {
      method: "POST",
      body: formData,
    });
    const data = await res.json();

    if (!res.ok) {
      alert(data.detail || "生成穿搭失敗");
      return;
    }

    const recs = data.recommendations || [];
    if (recs.length === 0) {
      resultsDiv.innerHTML = "<p>無法組合出合適的穿搭，請確認衣櫃裡是否有足夠的上衣與下著！</p>";
      return;
    }

    resultsDiv.innerHTML = recs
      .map((rec, idx) => {
        const itemsHtml = (rec.items || [])
          .map(
            (item) => `
            <div style="border: 1px solid #ddd; border-radius: 8px; padding: 8px; width: 130px; text-align: center; background: #fff;">
              <img src="${item.image_path}" alt="${item.sub_category}" style="width: 100%; height: 110px; object-fit: cover; border-radius: 6px;">
              <div style="font-weight: bold; font-size: 0.9rem; margin-top: 6px;">${item.sub_category}</div>
              <div style="font-size: 0.8rem; color: #666;">${item.color_family} · 已穿 ${item.wear_count || 0} 次</div>
            </div>
          `
          )
          .join("");

        const idsJson = JSON.stringify(rec.item_ids || []);

        return `
          <div style="border: 1px solid #d0d7de; border-radius: 12px; padding: 16px; margin-bottom: 18px; background: #fafbfc;">
            <h3 style="margin-top: 0; color: #1f2328;">✨ 方案 ${idx + 1}：${rec.title}</h3>
            <div style="display: flex; gap: 12px; flex-wrap: wrap; margin: 12px 0;">
              ${itemsHtml}
            </div>
            <p style="margin: 8px 0;"><strong>💡 搭配解析：</strong>${rec.reason}</p>
            <p style="margin: 8px 0; color: #0969da;"><strong>👗 穿法小技巧：</strong>${rec.styling_tip || "注意上下身比例平衡"}</p>
            <button type="button" onclick='confirmWear(${idsJson}, "${rec.title.replace(/"/g, "&quot;")}")' style="margin-top: 8px; background: #2da44e; color: white; border: none; padding: 8px 16px; border-radius: 6px; cursor: pointer;">
              ✅ 今天就穿這套（記錄穿衣次數 +1）
            </button>
          </div>
        `;
      })
      .join("");
  } catch (err) {
    console.error(err);
    alert("連線發生錯誤，請檢查後端伺服器狀態。");
  } finally {
    btn.disabled = false;
    btn.textContent = "🪄 立即為我搭配今日穿搭方案";
  }
}

// 4. 確認穿著並更新衣櫃穿衣次數
async function confirmWear(itemIds, title) {
  try {
    const res = await fetch("/api/outfits/wear", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ user_id: USER_ID, item_ids: itemIds, title: title }),
    });
    const data = await res.json();
    alert(data.message || "已更新穿搭紀錄！");
    loadWardrobe(currentWardrobeCategory);
    populateAnchorSelect();
  } catch (err) {
    alert("更新穿搭次數失敗");
  }
}

// 初始化載入天氣與指定單品下拉選單
loadWeather();
populateAnchorSelect();