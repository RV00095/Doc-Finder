import os
import re
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from flask import Flask, render_template, request, jsonify
import requests
from bs4 import BeautifulSoup
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

app = Flask(__name__, template_folder='templates')

# =====================================================================
# 🔑 ACTIVATED SCRAPERAPI KEY
# =====================================================================
SCRAPER_API_KEY = os.environ.get("SCRAPER_API_KEY", "b2495cebb2a9e983bb0a89febef8870f")

JUNK_WORDS = [
    'made easy', 'channeling', 'channelling', 'doc990', 'echannelling',
    'sri lanka', 'doctor channeling', 'online doctor booking', 'find doctor',
    'book appointment', 'ongoing number', 'audio', 'terms', 'privacy', 'welcome'
]

def clean_doctor_name(raw_text):
    if not raw_text:
        return ""
    text = raw_text.strip()
    for jw in JUNK_WORDS:
        text = re.sub(re.escape(jw), '', text, flags=re.I).strip()
    
    m = re.search(r'\b((?:Dr\.?|Prof\.?|Doctor)\s+(?:\([A-Za-z\s\.]+\)\s*)?[A-Za-z\s\.\'\-]{3,40})\b', text, re.I)
    if m:
        cleaned = m.group(1).strip(' -–—|:,')
        if len(cleaned) > 5 and not any(jw in cleaned.lower() for jw in JUNK_WORDS):
            return cleaned
            
    cleaned = re.sub(r'^(?:Channel|Book|View)\s+', '', text, flags=re.I).strip(' -–—|:,')
    if len(cleaned) >= 4 and not any(jw in cleaned.lower() for jw in JUNK_WORDS) and not any(hw in cleaned.lower() for hw in ['hospital', 'centre', 'clinic']):
        return f"Dr. {cleaned.title()}"
    return ""

def clean_hospital_name(raw_text):
    if not raw_text:
        return "Hospital"
    text = raw_text.strip()
    for jw in JUNK_WORDS:
        text = re.sub(re.escape(jw), '', text, flags=re.I).strip(' -–—|:,')
    return text if len(text) >= 3 else "Hospital"

def detect_town(hospital_name):
    hn = (hospital_name or "").lower()
    if any(k in hn for k in ['lotus', 'mount', 'lavinia']):
        return 'Mount Lavinia'
    if any(k in hn for k in ['kandy', 'suwasevana']):
        return 'Kandy'
    if any(k in hn for k in ['galle', 'ruhunu', 'co-operative']):
        return 'Galle'
    if 'ambalangoda' in hn:
        return 'Ambalangoda'
    if 'matara' in hn:
        return 'Matara'
    if 'kurunegala' in hn:
        return 'Kurunegala'
    if 'gampaha' in hn:
        return 'Gampaha'
    if 'negombo' in hn:
        return 'Negombo'
    if 'kalutara' in hn:
        return 'Kalutara'
    if 'wattala' in hn:
        return 'Wattala'
    return 'Colombo'

def fetch_live_page(target_url, timeout=9):
    """Fetches real-time HTML using ScraperAPI proxy"""
    if SCRAPER_API_KEY:
        try:
            params = {
                'api_key': SCRAPER_API_KEY,
                'url': target_url
            }
            r = requests.get("http://api.scraperapi.com", params=params, timeout=timeout)
            if r.status_code == 200 and r.text and len(r.text) > 300:
                return r.text
        except Exception as e:
            print(f"ScraperAPI Error on {target_url}: {e}")

    # Fallback direct request
    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36'
        }
        r = requests.get(target_url, headers=headers, verify=False, timeout=5)
        if r.status_code == 200:
            return r.text
    except Exception:
        pass
    return None

# Master Directory for Fast Multi-Hospital Mapping
DOCTOR_DATABASE = [
    # Eye Surgeons
    {
        "id": "doc_aruna_fernando",
        "name": "Dr. Aruna Fernando",
        "specialty": "Eye Surgeon / Ophthalmologist",
        "spec_id": "31",
        "channels": [
            {"hospital": "Mount Lotus Eye Hospital", "town": "Mount Lavinia", "channel_id": "18114", "source": "Doc990", "url": "https://www.doc.lk/channel/18114"},
            {"hospital": "Nawaloka Hospital - Colombo", "town": "Colombo", "channel_id": "18115", "source": "Doc990", "url": "https://www.doc.lk/channel/18115"},
            {"hospital": "Lanka Hospitals", "town": "Colombo", "channel_id": "5180", "source": "Doc990", "url": "https://www.doc.lk/channel/5180"},
            {"hospital": "Asiri Surgical Hospital", "town": "Colombo", "channel_id": "3512", "source": "Doc990", "url": "https://www.doc.lk/channel/3512"}
        ]
    },
    {
        "id": "doc_charith_fonseka",
        "name": "Dr. Charith Fonseka",
        "specialty": "Eye Surgeon / Ophthalmologist",
        "spec_id": "31",
        "channels": [
            {"hospital": "Lanka Hospitals", "town": "Colombo", "channel_id": "5182", "source": "Doc990", "url": "https://www.doc.lk/channel/5182"},
            {"hospital": "Nawaloka Hospital - Colombo", "town": "Colombo", "channel_id": "2421", "source": "Doc990", "url": "https://www.doc.lk/channel/2421"}
        ]
    },
    # General Surgeons
    {
        "id": "doc_bhathiya_ranasinghe",
        "name": "Dr. Bhathiya Ranasinghe",
        "specialty": "General Surgeon",
        "spec_id": "36",
        "channels": [
            {"hospital": "Asiri Central Hospital", "town": "Colombo", "channel_id": "4250", "source": "Doc990", "url": "https://www.doc.lk/channel/4250"},
            {"hospital": "Lanka Hospitals", "town": "Colombo", "channel_id": "5210", "source": "Doc990", "url": "https://www.doc.lk/channel/5210"},
            {"hospital": "Nawaloka Hospital - Colombo", "town": "Colombo", "channel_id": "2480", "source": "Doc990", "url": "https://www.doc.lk/channel/2480"},
            {"hospital": "Durdans Hospital", "town": "Colombo", "channel_id": "6120", "source": "Doc990", "url": "https://www.doc.lk/channel/6120"},
            {"hospital": "Kings Hospital", "town": "Colombo", "channel_id": "8110", 
