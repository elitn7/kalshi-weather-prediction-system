"""Persist ensemble cache to disk to survive bot restarts."""
import json
import os
from pathlib import Path
from typing import Optional, Any
import pickle

CACHE_FILE = Path("weather_cache.pkl")

def save_cache(cache_dict: dict) -> None:
    """Save ensemble cache to disk."""
    try:
        with open(CACHE_FILE, "wb") as f:
            pickle.dump(cache_dict, f)
    except Exception as e:
        print(f"Failed to save cache: {e}")

def load_cache() -> dict:
    """Load ensemble cache from disk if it exists."""
    if not CACHE_FILE.exists():
        return {}
    try:
        with open(CACHE_FILE, "rb") as f:
            return pickle.load(f)
    except Exception as e:
        print(f"Failed to load cache: {e}")
        return {}

def init_persistent_cache(weather_module) -> None:
    """Initialize weather module's cache from disk."""
    try:
        cached = load_cache()
        if cached:
            weather_module._ensemble_cache = cached
            print(f"Loaded {len(cached)} cached weather stations from disk")
    except Exception as e:
        print(f"Could not initialize persistent cache: {e}")

def persist_cache_periodically(weather_module) -> None:
    """Should be called periodically to save current cache state."""
    try:
        save_cache(weather_module._ensemble_cache)
    except Exception as e:
        print(f"Error persisting cache: {e}")
