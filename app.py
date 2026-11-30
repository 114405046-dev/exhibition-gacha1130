import os
import re
from flask import Flask, render_template, request, jsonify
import pandas as pd

app = Flask(__name__)

# 自動尋找專案目錄下的 CSV 檔案
CSV_CANDIDATES = [
    "程式期末：展覽_完整填寫版 (2).csv",
    "程式期末：展覽_完整填寫版.csv",
]
csv_path = next((f for f in CSV_CANDIDATES if os.path.exists(f)), CSV_CANDIDATES[0])
df = pd.read_csv(csv_path).fillna("")

IMAGES_DIR = os.path.join(app.static_folder or "static", "images")
IMG_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".gif")


def find_image_by_stem(stem):
    """在 static/images 資料夾中尋找不分大小寫與副檔名的圖片"""
    if not os.path.isdir(IMAGES_DIR):
        return f"{stem}.jpg"
    stem_lower = stem.lower()
    for fname in os.listdir(IMAGES_DIR):
        base, ext = os.path.splitext(fname)
        if base.lower() == stem_lower and ext.lower() in IMG_EXTS:
            return fname
    return f"{stem}.jpg"


def find_numbered_images(prefix):
    """抓取所有符合 prefix01, prefix02... 的多張輪播圖"""
    if not os.path.isdir(IMAGES_DIR):
        return []
    pattern = re.compile(rf"^{re.escape(prefix)}(\d+)$", re.IGNORECASE)
    matched = []
    for fname in os.listdir(IMAGES_DIR):
        base, ext = os.path.splitext(fname)
        if ext.lower() in IMG_EXTS:
            m = pattern.match(base)
            if m:
                matched.append((int(m.group(1)), fname))
    matched.sort(key=lambda x: x[0])
    return [fname for _, fname in matched]


def format_ex_code(raw_val, fallback_idx):
    """將展覽標號統一轉為兩位數字串（例如 1 或 ex01 -> '01'）"""
    digits = re.sub(r"\D", "", str(raw_val))
    if digits:
        return digits.zfill(2)
    return str(fallback_idx).zfill(2)


def enrich_exhibitions(dataframe):
    records = []
    for idx, row in dataframe.iterrows():
        item = row.to_dict()
        code = format_ex_code(item.get("展覽標號", ""), idx + 1)
        item["ex_code"] = code

        # 對應 [展覽排序_main] 檔案 (ex01_main)
        item["main_img"] = find_image_by_stem(f"ex{code}_main")

        # 對應 [展覽排序_work] 檔案 (ex01_work01, ex01_work02...)
        item["work_imgs"] = find_numbered_images(f"ex{code}_work")

        # 對應 shop01, shop02... (shop後綴的010203即是對照展覽排序編號)
        shop_list = []
        # 1. 若 CSV 內仍有填寫小店圖片檔案名稱，優先納入
        csv_shop = str(item.get("小店圖片檔案名稱", "")).strip()
        if csv_shop:
            for part in csv_shop.split(","):
                p = part.strip()
                if p:
                    stem = os.path.splitext(p)[0]
                    shop_list.append(find_image_by_stem(stem))
        # 2. 自動對照 shop{code} (例如 shop01) 或 shop{code}_01
        if not shop_list:
            exact_shop = find_image_by_stem(f"shop{code}")
            if os.path.exists(os.path.join(IMAGES_DIR, exact_shop)):
                shop_list.append(exact_shop)
            else:
                multi_shops = find_numbered_images(f"shop{code}_")
                shop_list = multi_shops if multi_shops else [f"shop{code}.jpg"]

        item["shop_imgs"] = shop_list
        records.append(item)
    return records


ALL_RECORDS = enrich_exhibitions(df)


@app.route("/")
def home():
    return render_template("index.html", exhibitions=ALL_RECORDS)


@app.route("/draw", methods=["POST"])
def draw():
    data = request.get_json() or {}
    selected_tags = set(data.get("tags", []))

    # 按「我選不出來！」從全庫隨機抽 1 檔
    if not selected_tags:
        picked = pd.Series(ALL_RECORDS).sample(1).iloc[0]
        return jsonify({"picked": picked, "selected_tags": []})

    # 篩選至少符合 1 個使用者選擇的主題標籤
    matched = []
    for item in ALL_RECORDS:
        ex_tags = {t.strip() for t in str(item.get("主題標籤", "")).split(",") if t.strip()}
        score = len(selected_tags & ex_tags)
        if score > 0:
            matched.append((score, item))

    if not matched:
        picked = pd.Series(ALL_RECORDS).sample(1).iloc[0]
        return jsonify({"picked": picked, "selected_tags": list(selected_tags)})

    # 優先從符合度最高的展覽中隨機抽出
    max_score = max(m[0] for m in matched)
    top_candidates = [m[1] for m in matched if m[0] == max_score]
    picked = pd.Series(top_candidates).sample(1).iloc[0]

    return jsonify({
        "picked": picked,
        "selected_tags": list(selected_tags)
    })


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)