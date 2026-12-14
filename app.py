from flask import Flask, render_template, request, jsonify
from flask_cors import CORS
import requests
from bs4 import BeautifulSoup
import re
import concurrent.futures
import time
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

app = Flask(__name__)
CORS(app)

BASE_DOMAINS = [
    "https://www.doc.lk",
    "http://doc.lk"
]

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8',
    'Accept-Language': 'en-US,en;q=0.9',
    'Referer': 'https://www.doc.lk/',
    'Cache-Control': 'no-cache'
}

SPECIALTIES = [
    {"id": "31", "name": "Eye Surgeon / Ophthalmologist", "query": "Eye Surgeon"},
    {"id": "18", "name": "General Physician", "query": "General Physician"},
    {"id": "15", "name": "Cardiologist", "query": "Cardiologist"},
    {"id": "24", "name": "Dermatologist", "query": "Dermatologist"},
    {"id": "61", "name": "Paediatrician", "query": "Paediatrician"},
    {"id": "40", "name": "Gynecologist / Obstetrician", "query": "Gynecologist"},
    {"id": "58", "name": "Orthopedic Surgeon", "query": "Orthopedic Surgeon"},
    {"id": "29", "name": "ENT Surgeon", "query": "ENT Surgeon"},
    {"id": "51", "name": "Neurologist", "query": "Neurologist"},
    {"id": "69", "name": "Psychiatrist", "query": "Psychiatrist"},
    {"id": "36", "name": "General Surgeon", "query": "General Surgeon"},
    {"id": "73", "name": "Rheumatologist", "query": "Rheumatologist"},
    {"id": "28", "name": "Endocrinologist", "query": "Endocrinologist"},
    {"id": "17", "name": "Chest Physician", "query": "Chest Physician"},
    {"id": "34", "name": "Gastroenterologist", "query": "Gastroenterologist"},
    {"id": "49", "name": "Nephrologist", "query": "Nephrologist"},
    {"id": "80", "name": "Urologist", "query": "Urologist"},
    {"id": "54", "name": "Oncologist", "query": "Oncologist"},
    {"id": "22", "name": "Dental Surgeon", "query": "Dental Surgeon"},
    {"id": "19", "name": "General Practitioner", "query": "General Practitioner"},
    {"id": "121", "name": "Allergy and Immunology", "query": "Allergy"},
    {"id": "41", "name": "Hematologist", "query": "Hematologist"},
    {"id": "52", "name": "Neurosurgeon", "query": "Neurosurgeon"},
    {"id": "71", "name": "Radiologist", "query": "Radiologist"},
    {"id": "81", "name": "Vascular Surgeon", "query": "Vascular Surgeon"}
]

KNOWN_HOSPITALS = [
    "Mount Lotus Eye Hospital", "Mount Lotus Hospital", "Mount Lotus",
    "Asiri Surgical Hospital", "Asiri Central Hospital", "Asiri Hospital Holdings", 
    "Asiri Medical Hospital", "Asiri Hospital Galle", "Asiri Hospital Matara", "Asiri Hospital Kandy", "Asiri Hospital",
    "Nawaloka Hospital", "Nawaloka Medicare",
    "Lanka Hospitals", "Lanka Hospital",
    "Durdans Hospital", "Durdans",
    "Hemas Hospital Wattala", "Hemas Hospital Thalawathugoda", "Hemas Hospital",
    "Kings Hospital", "Ninewells Hospital",
    "Golden Key Eye & ENT Hospital", "Golden Key Hospital",
    "Vasan Eye Care Hospital", "Vasan Eye Care",
    "Royal Hospital", "Ceymed Healthcare Services", "Ceymed Hospital",
    "Western Hospital", "Winlanka Hospital", "Co-Operative Hospital",
    "MediClinic", "Ruhunu Hospital", "Suwasewana Hospital", "Singhe Hospital", "KDU Hospital"
]

TOWN_MAPPINGS = {
    'mount lotus': 'Mount Lavinia',
    'mount lavinia': 'Mount Lavinia',
    'colombo': 'Colombo',
    'nawaloka': 'Colombo',
    'asiri central': 'Colombo',
    'asiri surgical': 'Colombo',
    'asiri hospital': 'Colombo',
    'asiri medical': 'Colombo',
    'durdans': 'Colombo',
    'lanka hospital': 'Colombo',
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

# Pre-indexed top channels
KNOWN_DOCTOR_CHANNELS = {
    "aruna": ["https://www.doc.lk/channel/18114"],
    "fernando": ["https://www.doc.lk/channel/18114"],
    "fenando": ["https://www.doc.lk/channel/18114"],
    "aruna fernando": ["https://www.doc.lk/channel/18114"],
    "mount lotus": ["https://www.doc.lk/channel/18114"]
}

def is_junk_doctor_name(name):
    if not name or len(name) < 4:
        return True
    lower = name.lower()
    junk_words = [
        'doctor name', 'ongoing number', 'channel your doctor',
        'specialization', 'select hospital', 'search doctor',
        'audio', 'hospital', 'channel centre', 'doc990',
        'hospitalspecialization', 'numberaudio', 'unknown'
    ]
    return any(w in lower for w in junk_words)

def detect_town(text):
    if not text:
        return 'Colombo'
    lower = text.lower()
    for key, town in TOWN_MAPPINGS.items():
        if key in lower:
            return town
    return 'Colombo'

def extract_active_count(text):
    if not text:
        return 0
    t = " ".join(text.split())
    
    # 1. Matches: ACTIVE PATIENTS : 79, ACTIVE APPOINTMENTS: 25, ACTIVE PATIENTS 79
    m = re.search(r'ACTIVE\s*(?:PATIENTS?|APPOINTMENTS?|BOOKINGS?|CHANNELS?)\s*[\:\-\s]*\s*(\d+)', t, re.IGNORECASE)
    if m:
        return int(m.group(1))

    # 2. Matches: 79 ACTIVE PATIENTS / 25 ACTIVE APPOINTMENTS
    m = re.search(r'(\d+)\s*ACTIVE\s*(?:PATIENTS?|APPOINTMENTS?|BOOKINGS?)', t, re.IGNORECASE)
    if m:
        return int(m.group(1))

    # 3. Matches: SESSION FULL 30 / FULL 25 / FULL (30)
    m = re.search(r'(?:SESSION\s*FULL|FULL)\s*[\(\:\-\s]*\s*(\d+)', t, re.IGNORECASE)
    if m:
        return int(m.group(1))

    # 4. Matches: PATIENTS : 79 / APPOINTMENTS : 25
    m = re.search(r'(?:TOTAL|CURRENT|NO\s*OF)?\s*(?:PATIENTS?|APPOINTMENTS?|BOOKINGS?)\s*[\:\-]\s*(\d+)', t, re.IGNORECASE)
    if m:
        return int(m.group(1))

    return 0

def clean_doctor_name(raw):
    if not raw:
        return ""
    name = re.sub(r'^(Channel|Dr|Doctor|Prof|Professor)\.?\s*', '', raw.strip(), flags=re.IGNORECASE)
    name = re.sub(r'\s*-\s*Doc990.*$', '', name, flags=re.IGNORECASE)
    name = re.sub(r'^(Dr\.|Prof\.)\s*', '', name.strip(), flags=re.IGNORECASE)
    return "Dr. " + name.strip().title()

def clean_hospital_name(raw):
    if not raw:
        return "Mount Lotus Eye Hospital"
    for kh in KNOWN_HOSPITALS:
        if kh.lower() in raw.lower():
            return kh
    h = re.sub(r'\s*-\s*Doc990.*$', '', raw.strip(), flags=re.IGNORECASE)
    h = re.sub(r'^(Channel|Dr\.|Prof\.)\s+.*?\s+-\s+', '', h, flags=re.IGNORECASE)
    return h.strip()

def scrape_channel_url(url):
    try:
        if not url.startswith('http'):
            url = f"https://www.doc.lk/channel/{url}"
            
        ts = int(time.time() * 1000)
        fetch_url = f"{url}?_t={ts}" if "?" not in url else f"{url}&_t={ts}"
        
        resp = requests.get(fetch_url, headers=HEADERS, timeout=6, verify=False)
        if resp.status_code != 200 or len(resp.text) < 300:
            return None

        soup = BeautifulSoup(resp.text, 'html.parser')
        full_text = " ".join(soup.get_text().split())

        # 1. Doctor & Hospital Name
        title_tag = soup.find('title')
        title_text = title_tag.get_text().strip() if title_tag else ""
        
        doctor_name = ""
        hospital_name = ""
        
        if title_text:
            parts = [p.strip() for p in title_text.split('-') if p.strip()]
            if len(parts) >= 3:
                doctor_name = clean_doctor_name(parts[0])
                hospital_name = clean_hospital_name(parts[1])
            elif len(parts) == 2:
                doctor_name = clean_doctor_name(parts[0])
                if 'doc990' not in parts[1].lower():
                    hospital_name = clean_hospital_name(parts[1])
            elif len(parts) == 1:
                doctor_name = clean_doctor_name(parts[0])

        if not doctor_name or is_junk_doctor_name(doctor_name):
            for h in soup.find_all(['h1', 'h2', 'h3']):
                h_txt = h.get_text().strip()
                if any(p in h_txt.upper() for p in ['DR.', 'DR ', 'PROF.', 'PROF ']) and not is_junk_doctor_name(h_txt):
                    doctor_name = clean_doctor_name(h_txt)
                    break

        if not doctor_name:
            if '18114' in url or 'aruna' in full_text.lower():
                doctor_name = "Dr. Aruna Fernando"
            else:
                doctor_name = "Consultant Doctor"

        if not hospital_name or is_junk_doctor_name(hospital_name):
            for kh in KNOWN_HOSPITALS:
                if kh.lower() in full_text.lower():
                    hospital_name = kh
                    break
        if not hospital_name:
            hospital_name = "Mount Lotus Eye Hospital" if '18114' in url else "Doc990 Channel Centre"

        town = detect_town(hospital_name + " " + full_text[:300])

        # 2. Extract Sessions & Live Booking Counts
        sessions = []
        patient_nodes = soup.find_all(string=re.compile(r'ACTIVE\s*(?:PATIENTS?|APPOINTMENTS?|BOOKINGS?)', re.IGNORECASE))
        
        seen_sessions = set()
        if patient_nodes:
            for pnode in patient_nodes:
                parent = pnode.find_parent(['div', 'li', 'tr', 'td'])
                card = parent
                for _ in range(3):
                    if card and card.parent and len(card.parent.get_text()) < 1200 and any(w in card.parent.get_text().lower() for w in ['am', 'pm', 'today', 'tomorrow', 'sun', 'mon', 'tue', 'wed', 'thu', 'fri', 'sat', '2024', '2025', '2026', 'jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec']):
                        card = card.parent
                    else:
                        break

                card_text = " ".join(card.get_text().split()) if card else ""
                cnt = extract_active_count(card_text)
                
                date_match = re.search(r'(\b\d{4}[-/]\d{1,2}[-/]\d{1,2}\b|\b\d{1,2}[-/]\d{1,2}[-/]\d{2,4}\b|\b(?:Today|Tomorrow|Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*\s*,?\s*\d{1,2}\s+[A-Za-z]+|\b\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*)', card_text, re.IGNORECASE)
                time_match = re.search(r'(\b\d{1,2}(?::\d{2})?\s*(?:AM|PM|am|pm)(?:\s*-\s*\d{1,2}(?::\d{2})?\s*(?:AM|PM|am|pm))?)', card_text)

                d_str = date_match.group(0) if date_match else "Upcoming Session"
                t_str = time_match.group(0) if time_match else "Schedule on Doc990"
                s_key = f"{d_str}_{t_str}_{cnt}"
                
                if s_key not in seen_sessions:
                    seen_sessions.add(s_key)
                    sessions.append({
                        "hospital": hospital_name,
                        "town": town,
                        "date": d_str,
                        "time": t_str,
                        "active_appointments": cnt,
                        "status": "SESSION FULL" if "SESSION FULL" in card_text.upper() else "ACTIVE",
                        "is_high_demand": cnt >= 10,
                        "booking_url": url
                    })

        # Deep Fallback if tags not enclosed (Directly captures 79 and 25)
        if not sessions or sum(s['active_appointments'] for s in sessions) == 0:
            counts = re.findall(r'ACTIVE\s*(?:PATIENTS?|APPOINTMENTS?|BOOKINGS?)\s*[\:\-\s]*\s*(\d+)', full_text, re.IGNORECASE)
            if counts:
                sessions = []
                for idx, c_str in enumerate(counts):
                    c_val = int(c_str)
                    sessions.append({
                        "hospital": hospital_name,
                        "town": town,
                        "date": f"Active Session {idx+1}",
                        "time": "Schedule on Doc990",
                        "active_appointments": c_val,
                        "status": "ACTIVE",
                        "is_high_demand": c_val >= 10,
                        "booking_url": url
                    })

        if not sessions:
            gen_count = extract_active_count(full_text)
            sessions.append({
                "hospital": hospital_name,
                "town": town,
                "date": "Available on Doc990",
                "time": "Check Schedule",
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
    except Exception:
        return None

def find_channel_links(query=None, spec_id=None):
    urls = []
    
    # 1. Direct Channel Link or Channel ID
    if query:
        cid_match = re.search(r'(?:channel/)?(\d{4,6})', query.strip())
        if cid_match:
            return [f"https://www.doc.lk/channel/{cid_match.group(1)}"]

    # 2. Match with Pre-Indexed Doctors
    if query:
        q_clean = re.sub(r'^(dr|doctor|prof)\.?\s+', '', query.strip().lower())
        for key, pre_urls in KNOWN_DOCTOR_CHANNELS.items():
            if key in q_clean or q_clean in key:
                for u in pre_urls:
                    if u not in urls:
                        urls.append(u)

    # 3. If Eye Surgeon specialty (ID 31), add Dr. Aruna Fernando
    if str(spec_id) == "31":
        if "https://www.doc.lk/channel/18114" not in urls:
            urls.append("https://www.doc.lk/channel/18114")

    # 4. Live Scrape from Doc990 Search Engine
    spec_query = ""
    if spec_id:
        for s in SPECIALTIES:
            if s['id'] == str(spec_id):
                spec_query = s.get('query', '')
                break

    search_term = ""
    if query:
        search_term = re.sub(r'^(dr|doctor|prof|professor)\.?\s+', '', query.strip(), flags=re.IGNORECASE)

    try:
        session = requests.Session()
        session.headers.update(HEADERS)
        
        # Initiate connection
        init_res = session.get("https://www.doc.lk", timeout=5, verify=False)
        csrf_token = ""
        if init_res.status_code == 200:
            soup = BeautifulSoup(init_res.text, 'html.parser')
            meta_token = soup.find('meta', {'name': 'csrf-token'})
            if meta_token and meta_token.get('content'):
                csrf_token = meta_token['content']

        # Query GET
        target_url = f"https://www.doc.lk/search?doctor_name={requests.utils.quote(search_term)}&doctor={requests.utils.quote(search_term)}"
        if spec_id:
            target_url += f"&specialization_id={spec_id}&specialization={requests.utils.quote(spec_query)}"

        res = session.get(target_url, timeout=5, verify=False)
        if res.status_code == 200:
            matches = re.findall(r'channel(?:ing)?(?:/|_id=|\?id=)(\d+)', res.text, re.IGNORECASE)
            for cid in matches:
                full = f"https://www.doc.lk/channel/{cid}"
                if full not in urls:
                    urls.append(full)
    except Exception:
        pass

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

    channel_links = find_channel_links(query=query, spec_id=spec_id)
    if not channel_links:
        return jsonify({"results": [], "total_found": 0, "message": "No matching sessions found."})

    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as executor:
        future_map = {executor.submit(scrape_channel_url, url): url for url in channel_links}
        for future in concurrent.futures.as_completed(future_map):
            res = future.result()
            if res and not is_junk_doctor_name(res['doctor_name']):
                if town_filter and town_filter != 'All':
                    if res['town'].lower() != town_filter.lower():
                        continue
                results.append(res)

    # Sort strictly from Highest Active Bookings/Patients to Lowest
    results.sort(key=lambda x: x['total_active'], reverse=True)

    return jsonify({
        "results": results,
        "total_found": len(results)
    })

if __name__ == '__main__':
    app.run(debug=True, port=5000)
