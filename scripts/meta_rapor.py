import requests
from dotenv import load_dotenv
import os

load_dotenv('.env')

token = os.getenv('META_LONG_TOKEN')
ad_account_id = os.getenv('META_AD_ACCOUNT_ID')

def _meta_istek(url, params, deneme_sayisi=4):
    """Meta'ya istek atar. Bos/bozuk cevapta, 5xx'te veya ag hatasinda
    birkac kez yeniden dener. Yine olmazsa raporu dusurmemek icin
    bos sozluk dondurur ve nedenini loga yazar."""
    import time as _time
    son_neden = ""
    for deneme in range(deneme_sayisi):
        try:
            r = requests.get(url, params=params, timeout=120)
        except Exception as e:
            son_neden = f"ag hatasi: {e}"
            _time.sleep(3 * (deneme + 1))
            continue
        try:
            veri = r.json()
        except ValueError:
            son_neden = f"HTTP {r.status_code}, JSON olmayan cevap: {r.text[:200]!r}"
            _time.sleep(3 * (deneme + 1))
            continue
        if r.status_code >= 500 or r.status_code == 429:
            son_neden = f"HTTP {r.status_code}: {veri.get('error', veri)}"
            _time.sleep(3 * (deneme + 1))
            continue
        if "error" in veri:
            hata = veri["error"]
            print(f"UYARI Meta hatasi ({params.get('level')}, {params.get('date_preset')}): "
                  f"kod {hata.get('code')} - {hata.get('message')}")
            if hata.get("code") == 190:
                print("  -> Meta token suresi dolmus. META_LONG_TOKEN yenilenmeli.")
            return {}
        return veri
    print(f"UYARI Meta verisi alinamadi ({params.get('level')}, {params.get('date_preset')}) "
          f"{deneme_sayisi} denemeden sonra. Son neden: {son_neden}")
    return {}

def get_meta_data(date_preset):
    url = f"https://graph.facebook.com/v19.0/act_{ad_account_id}/insights"
    params = {
        "access_token": token,
        "date_preset": date_preset,
        "fields": "spend,clicks,impressions,ctr,cpc,cpm,actions,action_values",
        "level": "account"
    }
    data = _meta_istek(url, params)

    if "data" not in data or len(data["data"]) == 0:
        return None

    d = data["data"][0]
    spend = float(d.get("spend", 0))
    purchases = 0
    purchase_value = 0.0
    for action in d.get("actions", []):
        if action["action_type"] == "purchase":
            purchases = int(action["value"])
    for action in d.get("action_values", []):
        if action["action_type"] == "purchase":
            purchase_value = float(action["value"])

    roas = round(purchase_value / spend, 2) if spend > 0 else 0

    return {
        "spend": round(spend, 2),
        "clicks": int(d.get("clicks", 0)),
        "impressions": int(d.get("impressions", 0)),
        "ctr": round(float(d.get("ctr", 0)), 2),
        "cpc": round(float(d.get("cpc", 0)), 2),
        "cpm": round(float(d.get("cpm", 0)), 2),
        "purchases": purchases,
        "purchase_value": round(purchase_value, 2),
        "roas": roas
    }

def get_top_ads(date_preset, limit=5):
    url = f"https://graph.facebook.com/v19.0/act_{ad_account_id}/insights"
    params = {
        "access_token": token,
        "date_preset": date_preset,
        "fields": "ad_name,spend,actions,action_values",
        "level": "ad",
        "sort": "spend_descending",
        "limit": 50
    }
    data = _meta_istek(url, params)

    if "data" not in data:
        return []

    ads = []
    for d in data["data"]:
        spend = float(d.get("spend", 0))
        if spend == 0:
            continue
        purchase_value = 0.0
        for action in d.get("action_values", []):
            if action["action_type"] == "purchase":
                purchase_value = float(action["value"])
        roas = round(purchase_value / spend, 2) if spend > 0 else 0
        ads.append({
            "ad_name": d.get("ad_name", ""),
            "spend": round(spend, 2),
            "purchase_value": round(purchase_value, 2),
            "roas": roas
        })

    ads.sort(key=lambda x: x["roas"], reverse=True)
    return ads[:limit]

def get_all_data(date_preset):
    return {
        "metrics": get_meta_data(date_preset),
        "top_ads": get_top_ads(date_preset)
    }

if __name__ == "__main__":
    for period in ["yesterday", "last_7d", "last_30d", "this_month"]:
        print(f"\n=== {period.upper()} ===")
        result = get_all_data(period)
        print("Metrikler:", result["metrics"])
        print("Top Reklamlar:")
        for ad in result["top_ads"]:
            print(f"  {ad['ad_name']} → ROAS: {ad['roas']}x | Harcama: ₺{ad['spend']}")
