import requests
from dotenv import load_dotenv
import os
from datetime import datetime, timedelta, timezone
import re
from collections import defaultdict

load_dotenv('.env')

token = os.getenv('SHOPIFY_ACCESS_TOKEN')
shop = os.getenv('SHOPIFY_STORE')
headers = {"X-Shopify-Access-Token": token}

TZ_OFFSET = int(os.environ.get("TZ_OFFSET", "3"))
TR = timezone(timedelta(hours=TZ_OFFSET))

def _get(url, **kwargs):
    """Gecici ag hatalarinda birkac kez yeniden dener."""
    import time as _time
    son_hata = None
    for deneme in range(4):
        try:
            r = requests.get(url, timeout=kwargs.pop('timeout', 120), **kwargs)
            if r.status_code == 429:
                _time.sleep(2 + deneme * 2)
                continue
            return r
        except Exception as e:
            son_hata = e
            _time.sleep(1.5 * (deneme + 1))
    raise son_hata



def get_date_range(period):
    today = (datetime.utcnow() + timedelta(hours=TZ_OFFSET)).date()
    if period == "yesterday":
        start = today - timedelta(days=1)
        end = today - timedelta(days=1)
    elif period == "last_7d":
        start = today - timedelta(days=7)
        end = today - timedelta(days=1)
    elif period == "last_30d":
        start = today - timedelta(days=30)
        end = today - timedelta(days=1)
    elif period == "this_month":
        start = today.replace(day=1)
        end = today - timedelta(days=1)
    start_utc = (datetime.strptime(str(start), '%Y-%m-%d') - timedelta(hours=TZ_OFFSET)).strftime('%Y-%m-%dT%H:%M:%SZ')
    end_utc = (datetime.strptime(str(end), '%Y-%m-%d') + timedelta(hours=24-TZ_OFFSET) - timedelta(seconds=1)).strftime('%Y-%m-%dT%H:%M:%SZ')
    return start_utc, end_utc

def get_next_url(link_header):
    if not link_header:
        return None
    parts = link_header.split(',')
    for part in parts:
        if 'rel="next"' in part:
            match = re.search(r'<([^>]+)>', part)
            if match:
                return match.group(1)
    return None

def get_shopify_data(period):
    start_utc, end_utc = get_date_range(period)

    url = f"https://{shop}/admin/api/2024-01/orders.json"
    params = {
        "status": "any",
        "created_at_min": start_utc,
        "created_at_max": end_utc,
        "limit": 250,
        "fields": "subtotal_price,total_discounts,total_price,financial_status,line_items,created_at"
    }

    all_orders = []
    while True:
        response = _get(url, headers=headers, params=params)
        data = response.json()
        orders = data.get('orders', [])
        all_orders.extend(orders)
        next_url = get_next_url(response.headers.get('Link', ''))
        if not next_url:
            break
        url = next_url
        params = {}

    subtotal_sum = 0
    discount_sum = 0
    total_orders = 0
    product_sales = {}
    hourly = defaultdict(lambda: {"count": 0, "revenue": 0.0})

    for order in all_orders:
        total_orders += 1
        sub = float(order.get('subtotal_price', 0))
        disc = float(order.get('total_discounts', 0))
        subtotal_sum += sub
        discount_sum += disc
        order_brut = sub - disc
        hour = datetime.strptime(order['created_at'], '%Y-%m-%dT%H:%M:%S%z').astimezone(TR).hour
        hourly[hour]["count"] += 1
        hourly[hour]["revenue"] += order_brut
        for item in order.get('line_items', []):
            name = item.get('title', '')
            qty = int(item.get('quantity', 0))
            price = float(item.get('price', 0)) * qty
            product_sales[name] = product_sales.get(name, 0) + price

    # Brüt satış = subtotal - indirim (panel formülüyle birebir)
    brut_satis = subtotal_sum - discount_sum

    aov = round(brut_satis / total_orders, 2) if total_orders > 0 else 0
    top_products = sorted(product_sales.items(), key=lambda x: x[1], reverse=True)[:20]

    hourly_data = []
    for h in range(24):
        hourly_data.append({
            "hour": f"{h:02d}:00",
            "count": hourly[h]["count"],
            "revenue": round(hourly[h]["revenue"], 2)
        })

    checkout_url = f"https://{shop}/admin/api/2024-07/checkouts.json"
    checkout_params = {
        "created_at_min": start_utc,
        "created_at_max": end_utc,
        "limit": 250
    }
    all_checkouts = []
    while True:
        checkout_response = _get(checkout_url, headers=headers, params=checkout_params)
        try:
            checkouts = checkout_response.json().get('checkouts', [])
        except ValueError:
            # sepet verisi gelmezse rapor dusmesin; sadece bu sayi eksik kalir
            print(f"UYARI Shopify checkout cevabi okunamadi (HTTP {checkout_response.status_code}) - atlandi")
            break
        all_checkouts.extend(checkouts)
        next_url = get_next_url(checkout_response.headers.get('Link', ''))
        if not next_url:
            break
        checkout_url = next_url
        checkout_params = {}

    checkout_count = len(all_checkouts)
    add_to_cart = checkout_count + total_orders

    return {
        "total_sales": round(brut_satis, 2),
        "total_orders": total_orders,
        "aov": aov,
        "top_products": top_products,
        "add_to_cart": add_to_cart,
        "checkout_count": checkout_count,
        "hourly_data": hourly_data,
        "sessions": 0
    }

if __name__ == "__main__":
    for period in ["yesterday"]:
        print(f"\n=== {period.upper()} ===")
        result = get_shopify_data(period)
        print(f"Brut Satis: ₺{result['total_sales']}")
        print(f"Siparis: {result['total_orders']}")
        print(f"AOV: ₺{result['aov']}")
