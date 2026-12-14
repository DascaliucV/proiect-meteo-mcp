import json
import os
import time
from pathlib import Path
import httpx
from dotenv import load_dotenv
from fastmcp import FastMCP

load_dotenv()

CACHE_TTL_SECONDS = int(os.getenv("CACHE_TTL_SECONDS", 3600))
CACHE_FILE = Path("cache.json")

mcp = FastMCP("Meteo Analysis MCP Server")

def _load_cache():
    if not CACHE_FILE.exists():
        return {}
    try:
        with open(CACHE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}

def _save_cache(cache_data):
    try:
        with open(CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(cache_data, f, ensure_ascii=False, indent=2)
    except Exception:
        pass

def get_from_cache(key: str):
    cache_data = _load_cache()
    if key in cache_data:
        entry = cache_data[key]
        timestamp = entry.get("timestamp", 0)
        if time.time() - timestamp < CACHE_TTL_SECONDS:
            return entry.get("data"), "HIT"
    return None, "MISS"

def save_to_cache(key: str, data):
    cache_data = _load_cache()
    cache_data[key] = {
        "timestamp": time.time(),
        "data": data
    }
    _save_cache(cache_data)

@mcp.tool(annotations={"readOnlyHint": True})
def geocode(oras: str) -> dict:
    """Caută un oraș pe Open-Meteo Geocoding API și returnează detaliile geografice."""
    cache_key = f"geocode_{oras.strip().lower()}"
    cached_data, cache_status = get_from_cache(cache_key)
    if cached_data is not None:
        if isinstance(cached_data, dict):
            cached_data["cache_status"] = "HIT"
        return cached_data

    url = "https://geocoding-api.open-meteo.com/v1/search"
    params = {"name": oras, "count": 5, "language": "ro", "format": "json"}
    
    try:
        response = httpx.get(url, params=params, timeout=10.0)
        if response.status_code != 200:
            result = {
                "status": "ERROR",
                "message": f"Eroare HTTP {response.status_code}",
                "cache_status": "MISS"
            }
            return result
        
        data = response.json()
        results = data.get("results", [])
        
        if not results:
            result = {
                "status": "NOT_FOUND",
                "message": f"Orașul '{oras}' nu a fost găsit.",
                "cache_status": "MISS"
            }
            save_to_cache(cache_key, result)
            return result
        
        if len(results) > 1:
            result = {
                "status": "AMBIGUOUS",
                "message": f"S-au găsit {len(results)} rezultate pentru '{oras}'. Ambiguu.",
                "results": [
                    {
                        "name": r.get("name"),
                        "country": r.get("country"),
                        "region": r.get("admin1"),
                        "lat": r.get("latitude"),
                        "lon": r.get("longitude"),
                        "source": "Open-Meteo Geocoding API"
                    }
                    for r in results
                ],
                "cache_status": "MISS"
            }
            save_to_cache(cache_key, result)
            return result
        
        r = results[0]
        result = {
            "name": r.get("name"),
            "country": r.get("country"),
            "region": r.get("admin1"),
            "lat": r.get("latitude"),
            "lon": r.get("longitude"),
            "source": "Open-Meteo Geocoding API",
            "cache_status": "MISS"
        }
        save_to_cache(cache_key, result)
        return result

    except Exception as e:
        return {
            "status": "ERROR",
            "message": str(e),
            "cache_status": "MISS"
        }

@mcp.tool(annotations={"readOnlyHint": True})
def get_forecast(lat: float, lon: float, zile: int = 7) -> dict:
    """Obține prognoza meteo (1-16 zile) de la Open-Meteo."""
    if not (1 <= zile <= 16):
        raise ValueError("Parametrul 'zile' trebuie să fie între 1 și 16.")
    
    cache_key = f"forecast_{lat}_{lon}_{zile}"
    cached_data, cache_status = get_from_cache(cache_key)
    if cached_data is not None:
        if isinstance(cached_data, dict):
            cached_data["cache_status"] = "HIT"
        return cached_data

    url = "https://api.open-meteo.com/v1/forecast"
    params = {
        "latitude": lat,
        "longitude": lon,
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum,windspeed_10m_max",
        "forecast_days": zile,
        "timezone": "auto"
    }

    try:
        response = httpx.get(url, params=params, timeout=10.0)
        if response.status_code != 200:
            return {"eroare": response.text, "status_code": response.status_code}
        
        data = response.json()
        data["cache_status"] = "MISS"
        save_to_cache(cache_key, data)
        return data
    except Exception as e:
        return {"eroare": str(e)}

@mcp.tool(annotations={"readOnlyHint": True})
def get_history(lat: float, lon: float, data_start: str, data_end: str) -> dict:
    """Interoghează datele istorice meteo zilnice de la Open-Meteo Archive API."""
    cache_key = f"history_{lat}_{lon}_{data_start}_{data_end}"
    cached_data, cache_status = get_from_cache(cache_key)
    if cached_data is not None:
        if isinstance(cached_data, dict):
            cached_data["cache_status"] = "HIT"
        return cached_data

    url = "https://archive-api.open-meteo.com/v1/archive"
    params = {
        "latitude": lat,
        "longitude": lon,
        "start_date": data_start,
        "end_date": data_end,
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum,windspeed_10m_max",
        "timezone": "auto"
    }

    try:
        response = httpx.get(url, params=params, timeout=15.0)
        if response.status_code != 200:
            return {"eroare": response.text, "status_code": response.status_code}
        
        data = response.json()
        data["cache_status"] = "MISS"
        save_to_cache(cache_key, data)
        return data
    except Exception as e:
        return {"eroare": str(e)}

@mcp.tool(annotations={"readOnlyHint": True})
def summarize_series(valori: list[float]) -> dict:
    """Calculează determinist minimul, maximul, media și totalul pentru o listă de valori."""
    if not valori:
        return {
            "min": 0.0,
            "max": 0.0,
            "medie": 0.0,
            "total": 0.0
        }
    
    min_val = round(min(valori), 2)
    max_val = round(max(valori), 2)
    total_val = round(sum(valori), 2)
    avg_val = round(sum(valori) / len(valori), 2)
    
    return {
        "min": min_val,
        "max": max_val,
        "medie": avg_val,
        "total": total_val
    }

if __name__ == "__main__":
    mcp.run()
