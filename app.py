from flask import Flask, render_template, request, jsonify
from flask_cors import CORS
import requests
from bs4 import BeautifulSoup
import re
import concurrent.futures
import time

app = Flask(__name__)
CORS(app)

BASE_URL = "http://doc.lk"

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36',
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
    'Accept-Language': 'en-US,en;q=0.9',
    'Cache-Control': 'no-cache, no-store, must-revalidate',
    'Pragma': 'no-cache'
}

SPECIALTIES = [
    {"id": "31", "name": "Eye Surgeon / Ophthalmologist"},
    {"id": "18", "name": "General Physician"},
    {"id": "15", "name": "Cardiologist"},
    {"id": "24", "name": "Dermatologist"},
    {"id": "61", "name": "Paediatrician"},
    {"id": "40", "name": "Gynecologist / Obstetrician"},
    {"id": "58", "name": "Orthopedic Surgeon"},
    {"id": "29", "name": "ENT Surgeon"},
    {"id": "51", "name": "Neurologist"},
    {"id": "69", "name": "Psychiatrist"},
    {"id": "36", "name": "General Surgeon"},
    {"id": "73", "name": "Rheumatologist"},
    {"id": "28", "name": "Endocrinologist / Diabetologist"},
    {"id": "17", "name": "Chest Physician / Pulmonologist"},
    {"id": "34", "name": "Gastroenterologist"},
    {"id": "49", "name": "Nephrologist"},
    {"id": "80", "name": "Urologist"},
    {"id": "54", "name": "Oncologist"},
    {"id": "22", "name": "Dental Surgeon"},
    {"id": "19", "name": "General Practitioner"},
    {"id": "121", "name": "Allergy and Immunology"},
    {"id": "41", "name": "Hematologist"},
    {"id": "52", "name": "Neurosurgeon"},
    {"id": "71", "name": "Radiologist"},
    {"id": "81", "name": "Vascular Surgeon"}
]

TOWN_MAPPINGS = {
    'colombo': 'Colombo',
    'nawaloka': 'Colombo',
    'asiri central': 'Colombo',
    'asiri surgical': 'Colombo',
    'asiri hospital': 'Colombo',
    'asiri medical': 'Colombo',
    'durdans': 'Colombo',
    'lanka hospital': 'Colombo',
    'mount lotus': 'Mount Lavinia',
    'mount lavinia': 'Mount Lavinia',
    'ceymed': 'Colombo',
    'kdu': 'Colombo',
    'royal hospital': 'Colombo',
    'vasan': 'Colombo',
    'ninewells': 'Colombo',
    'western hospital': 'Colombo',
    'kings hospital': 'Colombo',
    'hemas wattala': 'Wattala',
    'wattala': 'Wattala',
    'hemas thalawathugoda': 'Thalawathugoda',
    'thalawathugoda': 'Thalawathugoda',
    'pannipitiya': 'Pannipitiya',
    'asiri galle': 'Galle',
    'winlanka': 'Galle',
    'co-operative': 'Galle',
    'leechman': 'Galle',
    'galle': 'Galle',
    'mediclinic': 'Ambalangoda',
    'ambalangoda': 'Ambalangoda',
    'asiri kandy': 'Kandy',
    'suwasevana': 'Kandy',
    'kandy': 'Kandy',
    'asiri matara': 'Matara',
    'ruhun': 'Matara',
    'matara': 'Matara',
    'kurunegala': 'Kurunegala',
    'negombo': 'Negombo',
    'gampaha': 'Gampaha',
    'kalutara': 'Kalutara',
    'ratnapura': 'Ratnapura',
    'singhe': 'Ratnapura',
    'jaffna': 'Jaffna'
}

def detect_town(text):
    if not text:
        return 'Other'
    lower = text.lower()
    for key, town in TOWN_MAPPINGS.items():
        if key in lower:
            return town
    return 'Colombo'

def extract_active_count(text):
    if not text:
        return 0
    t = " ".join(text.split())
    
    # 1. Matches ACTIVE PATIENTS : 79, ACTIVE APPOINTMENTS: 25, ACTIVE BOOKINGS : 10
    m = re.search(r'ACTIVE\s*(?:PATIENTS?|APPOINTMENTS?|BOOKINGS?|CHANNELS?)\s*[\:\-\s]*\s*(\d+)', t, re.IGNORECASE)
    if m:
        return int(m.group(1))
        
    # 2. Matches SESSION FULL 30 / FULL 25
    m = re.search(r'(?:SESSION\s*FULL|FULL)\s*[\(\:\-\s]*\s*(\d+)', t, re.IGNORECASE)
    if m:
        return int(m.group(1))
        
    # 3. Matches 79 ACTIVE PATIENTS / 25 ACTIVE APPOINTMENTS
    m = re.search(r'(\d+)\s*ACTIVE\s*(?:PATIENTS?|APPOINTMENTS?|BOOKINGS?)', t, re.IGNORECASE)
    if m:
        return int(m.group(1))
        
    # 4. Matches PATIENTS : 79 / APPOINTMENTS : 25
    m = re.search(r'(?:TOTAL|CURRENT|NO\s*OF)?\s*(?:PATIENTS?|APPOINTMENTS?|BOOKINGS?)\s*[\:\-]\s*(\d+)', t, re.IGNORECASE)
    if m:
        return int(m.group(1))
        
    return 0

def clean_doctor_name(raw):
    if not raw:
        return ""
    name = re.sub(r'^(Channel|Dr|Doctor|Prof|Professor)\.?\s*', '', raw.strip(), flags=re.IGNORECASE)
    name = re.sub(r'\s*-\s*Doc990.*$', '', name, flags=re.IGNORECASE)
    return "Dr. " + name.strip().title()

def clean_hospital_name(raw):
    if not raw:
        return "Hospital Channeling Centre"
    h = raw.strip()
    h = re.sub(r'\s*-\s*Doc990.*$', '', h, flags=re.IGNORECASE)
    h = re.sub(r'^(Channel|Dr\.|Prof\.)\s+.*?\s+-\s+', '', h, flags=re.IGNORECASE)
    return h.strip()

def scrape_channel_url(url):
    try:
        ts = int(time.time() * 1000)
        fetch_url = f"{url}?_t={ts}" if "?" not in url else f"{url}&_t={ts}"
        resp = requests.get(fetch_url, headers=HEADERS, timeout=5)
        if resp.status_code != 200:
            return None

        soup = BeautifulSoup(resp.text, 'html.parser')
        
        # Hospital & Doctor Name from Title
        title_tag = soup.find('title')
        title_text = title_tag.get_text().strip() if title_tag else ""
        
        doctor_name = "Unknown Doctor"
        hospital_name = "Doc990 Hospital"
        
        if title_text:
            parts = [p.strip() for p in title_text.split('-') if p.strip()]
            if len(parts) >= 3:
                doctor_name = clean_doctor_name(parts[0])
                hospital_name = clean_hospital_name(parts[1])
            elif len(parts) == 2:
                doctor_name = clean_doctor_name(parts[0])
                if "Doc990" not in parts[1]:
                    hospital_name = clean_hospital_name(parts[1])
            elif len(parts) == 1:
                doctor_name = clean_doctor_name(parts[0])

        town = detect_town(hospital_name + " " + soup.get_text()[:400])

        sessions = []
        raw_text = soup.get_text()
        
        # Find session rows/cards
        session_elements = soup.find_all(['div', 'tr', 'li'], class_=lambda c: c and any(k in str(c).lower() for k in ['session', 'channel', 'schedule', 'box', 'card']))
        
        processed_cards = set()
        for el in session_elements:
            el_text = " ".join(el.get_text().split())
            if len(el_text) < 15 or el_text in processed_cards:
                continue
            
            # Check for booking count in this card
            count = extract_active_count(el_text)
            
            # Date and Time matching
            date_match = re.search(r'(\b\d{4}[-/]\d{1,2}[-/]\d{1,2}\b|\b\d{1,2}[-/]\d{1,2}[-/]\d{2,4}\b|\b(?:Today|Tomorrow|Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*\s*,?\s*\d{1,2}\s+[A-Za-z]+|\b\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*)', el_text, re.IGNORECASE)
            time_match = re.search(r'(\b\d{1,2}(?::\d{2})?\s*(?:AM|PM|am|pm)(?:\s*-\s*\d{1,2}(?::\d{2})?\s*(?:AM|PM|am|pm))?)', el_text)
            
            if date_match or count > 0 or "BOOK" in el_text.upper():
                processed_cards.add(el_text)
                date_str = date_match.group(0) if date_match else "Upcoming Session"
                time_str = time_match.group(0) if time_match else "Schedule on Doc990"
                
                status = "ACTIVE"
                if "SESSION FULL" in el_text.upper():
                    status = "SESSION FULL"
                elif "CANCEL" in el_text.upper():
                    status = "CANCELLED"

                sessions.append({
                    "hospital": hospital_name,
                    "town": town,
                    "date": date_str,
                    "time": time_str,
                    "active_appointments": count,
                    "status": status,
                    "is_high_demand": count >= 10,
                    "booking_url": url
                })

        # Fallback if specific cards not found but overall page has active count
        if not sessions:
            gen_count = extract_active_count(raw_text)
            sessions.append({
                "hospital": hospital_name,
                "town": town,
                "date": "Available on Doc990",
                "time": "Check Live Schedule",
                "active_appointments": gen_count,
                "status": "ACTIVE" if gen_count > 0 else "AVAILABLE",
                "is_high_demand": gen_count >= 10,
                "booking_url": url
            })

        total_active = sum(s['active_appointments'] for s in sessions)

        return {
            "doctor_name": doctor_name,
            "hospital": hospital_name,
            "town": town,
            "sessions": sessions,
            "total_active": total_active,
            "channel_url": url
        }
    except Exception as e:
        return None

def find_doctor_channel_links(query=None, spec_id=None):
    urls = []
    
    # Common Sri Lankan spelling typo fixes
    typo_map = {
        'fenando': 'fernando',
        'fernado': 'fernando',
        'silwa': 'silva',
        'silve': 'silva',
        'rathnayak': 'ratnayake',
        'rathnayake': 'ratnayake',
        'ranasingh': 'ranasinghe',
        'weerasingh': 'weerasinghe',
        'bandar': 'bandara',
        'perer': 'perera'
    }

    search_queries = []
    if query:
        clean = re.sub(r'^(dr|doctor|prof|professor)\.?\s+', '', query.strip(), flags=re.IGNORECASE)
        words = clean.split()
        fixed_words = [typo_map.get(w.lower(), w) for w in words]
        
        search_queries.append(clean)
        fixed_q = " ".join(fixed_words)
        if fixed_q.lower() != clean.lower():
            search_queries.append(fixed_q)
            
        # Add single words fallback (e.g. "Aruna", "Fernando")
        for w in words + fixed_words:
            if len(w) >= 3 and w not in search_queries:
                search_queries.append(w)
    else:
        search_queries = [""]

    headers_fetch = dict(HEADERS)
    
    for q in search_queries[:3]:  # Try up to top 3 variations
        try:
            if spec_id:
                target_url = f"{BASE_URL}/search?doctor={requests.utils.quote(q)}&specialization={spec_id}"
            else:
                target_url = f"{BASE_URL}/search?doctor={requests.utils.quote(q)}"

            resp = requests.get(target_url, headers=headers_fetch, timeout=5)
            if resp.status_code == 200:
                soup = BeautifulSoup(resp.text, 'html.parser')
                for a in soup.find_all('a', href=True):
                    href = a['href']
                    if '/channel/' in href:
                        full = href if href.startswith('http') else BASE_URL + href
                        if full not in urls:
                            urls.append(full)
            if len(urls) >= 12:
                break
        except Exception:
            continue
            
    return urls[:12]

@app.route('/')
def home():
    return render_template('index.html')

@app.route('/specialties')
def get_specialties():
    return jsonify({"specialties": SPECIALTIES})

@app.route('/search', methods=['POST'])
def search():
    data = request.json or {}
    query = data.get('query', '').strip()
    spec_id = data.get('specialization_id', '')
    town_filter = data.get('town', 'All')

    if not query and not spec_id:
        return jsonify({"results": [], "total_found": 0})

    channel_links = find_doctor_channel_links(query=query, spec_id=spec_id)
    if not channel_links:
        return jsonify({"results": [], "total_found": 0, "message": "No matching sessions found on Doc990."})

    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as executor:
        future_map = {executor.submit(scrape_channel_url, url): url for url in channel_links}
        for future in concurrent.futures.as_completed(future_map):
            res = future.result()
            if res:
                # Apply Town Filter if not "All"
                if town_filter and town_filter != 'All':
                    if res['town'].lower() != town_filter.lower():
                        continue
                results.append(res)

    # Sort descending by total live active appointments/patients
    results.sort(key=lambda x: x['total_active'], reverse=True)

    return jsonify({
        "results": results,
        "total_found": len(results)
    })

if __name__ == '__main__':
    app.run(debug=True, port=5000)
