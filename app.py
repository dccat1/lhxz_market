import atexit
import json
import os
import threading  # 新增：用于异步执行
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta

import requests
from flask import Flask, jsonify
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

ITEMS_JSON_PATH = 'items.json'
API_URL = 'https://main.milkyflyidle.com/api/marketTransactions/query'
MAX_WORKERS = 2  # 线程池大小


# ---------- 辅助函数 ----------
def load_items():
    if not os.path.exists(ITEMS_JSON_PATH):
        return []
    with open(ITEMS_JSON_PATH, 'r', encoding='utf-8') as f:
        return json.load(f)


def save_items(items):
    with open(ITEMS_JSON_PATH, 'w', encoding='utf-8') as f:
        json.dump(items, f, ensure_ascii=False, indent=2)


def get_today_timestamps():
    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    tomorrow = today + timedelta(days=1)
    start_time = int(today.timestamp() * 1000)
    end_time = int(tomorrow.timestamp() * 1000)
    return start_time, end_time


def fetch_latest_price(item_id):
    """获取单个物品的最新价格，返回价格或 None（失败/无交易）"""
    start_time, end_time = get_today_timestamps()

    headers = {
        'Accept': 'application/json, text/plain, */*',
        'Accept-Encoding': 'gzip, deflate, br, zstd',
        'Accept-Language': 'zh-CN,zh;q=0.9',
        'Connection': 'keep-alive',
        'Content-Type': 'application/json',
        'DNT': '1',
        'Host': 'main.milkyflyidle.com',
        'Origin': 'https://lh9.online',
        'Referer': 'https://lh9.online/',
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36 QQBrowser/21.0.8129.400',
        'sec-ch-ua': '"Chromium";v="123", "Not:A-Brand";v="8"',
        'sec-ch-ua-mobile': '?0',
        'sec-ch-ua-platform': '"Windows"'
    }

    payload = {
        "current": 1,
        "size": 1,
        "itemId": item_id,
        "startTime": start_time,
        "endTime": end_time
    }

    try:
        response = requests.post(API_URL, json=payload, headers=headers, timeout=10)
        response.raise_for_status()
        data = response.json()
    except Exception as e:
        print(f"[{item_id}] 请求失败: {e}")
        return None

    if data.get('code') != 200:
        print(f"[{item_id}] API错误: {data.get('message')}")
        return None

    total = data.get('data', {}).get('total', 0)
    if total == 0:
        return None  # 今日无交易

    pages = data.get('data', {}).get('pages', 1)

    # 获取最后一页
    payload['current'] = pages
    try:
        response = requests.post(API_URL, json=payload, headers=headers, timeout=10)
        response.raise_for_status()
        data = response.json()
    except Exception as e:
        print(f"[{item_id}] 获取最后一页失败: {e}")
        return None

    records = data.get('data', {}).get('records', [])
    if not records:
        return None

    last_record = records[-1]
    return last_record.get('pricePerUnit')


def update_all_prices():
    """并发更新所有物品的价格，并将结果保存到文件"""
    print(f"[{datetime.now()}] 开始定时更新价格...")
    items = load_items()
    if not items:
        print("物品列表为空，跳过更新")
        return

    updated_count = 0
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        future_to_item = {executor.submit(fetch_latest_price, item['id']): item for item in items}

        for future in as_completed(future_to_item):
            item = future_to_item[future]
            try:
                new_price = future.result(timeout=15)
                if new_price is not None:
                    old_price = item['Price']
                    item['Price'] = new_price
                    updated_count += 1
                    print(f"物品 {item['Name']} (id={item['id']}) 价格已更新: {old_price} -> {new_price}")
                else:
                    print(f"物品 {item['Name']} (id={item['id']}) 无新价格")
            except Exception as e:
                print(f"处理物品 {item['Name']} 时出错: {e}")

    save_items(items)
    print(f"[{datetime.now()}] 价格更新完成，成功更新 {updated_count} 个物品")


# ---------- 路由 ----------
@app.route('/')
def index():
    """返回 API 信息，不提供前端页面"""
    return jsonify({
        "name": "物品价格检测 API",
        "endpoints": {
            "/api/items": "GET - 获取所有物品及价格",
            "/api/update-prices": "POST - 手动触发价格更新（异步执行）"
        }
    })


@app.route('/api/items', methods=['GET'])
def get_items():
    """返回当前物品列表，并动态添加 Category 字段"""
    items = load_items()
    enriched_items = []
    for item in items:
        item_id = str(item['id'])
        if item_id.startswith('10'):
            category = "资源"
        elif item_id.startswith('20') or item_id.startswith('70'):
            category = "钥匙"
        elif item_id.startswith('30'):
            category = "工具装备"
        elif item_id.startswith('40'):
            category = "消耗品"
        elif item_id.startswith('80'):
            category = "技能书"
        else:
            category = "其他"
        enriched_item = {**item, "Category": category}
        enriched_items.append(enriched_item)
    return jsonify(enriched_items)


@app.route('/api/update-prices', methods=['POST'])
def trigger_update():
    """手动触发更新，异步执行以避免超时"""
    def run_update():
        with app.app_context():  # 确保 Flask 应用上下文可用
            update_all_prices()
    thread = threading.Thread(target=run_update)
    thread.daemon = True  # 守护线程，主程序退出时自动结束
    thread.start()
    return jsonify({"message": "更新任务已启动，将在后台执行，请稍后查看 items.json"})


# ---------- 启动 ----------
if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=False)