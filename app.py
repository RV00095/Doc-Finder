import re
import requests
from bs4 import BeautifulSoup
from flask import Flask, render_template, request, jsonify
from flask_cors import CORS
from concurrent.futures import ThreadPoolExecutor, as_completed

app = Flask(__name__)
CORS(app)

@app.after_request
def add_header(response):
    response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    response.headers['Pragma'] = 'no-cache'
    return response

BASE_URL = "http://doc.lk"
HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
}

MONTHS_REGEX = r'(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*'

# Built-in Master Specialties List for instant dropdown loading
MASTER_SPECIALTIES = [
    "Allergy and Immunology", "Anesthesiologist", "Cardiologist", "Cardiothoracic Surgeon",
    "Chest Physician / Pulmonologist", "Dental Surgeon", "Dermatologist", "Endocrinologist",
    "ENT Surgeon", "Eye Surgeon", "Gastroenterologist", "General Physician", "General Practitioner",
    "General Surgeon", "Gynecologist and Obstetrician", "Hematologist", "Medical Oncologist",
    "Nephrologist", "Neurologist", "Neurosurgeon", "Oncological Surgeon", "Orthopedic Surgeon",
    "Paediatrician", "Paediatric Surgeon", "Pathologist", "Plastic Surgeon", "Psychiatrist",
    "Radiologist", "Rheumatologist", "Urologist", "Vascular Surgeon"
]

# Town Mapping including suburbs
COLOMBO_SUBURBS = [
    "colombo", "mount lavinia", "dehiwala", "nugegoda", "maharagama", "kottawa", 
    "malabe", "rajagiriya", "battaramulla", "moratuwa", "ratmalana", "pannipitiya", 
    "kole", "kotte", "kdu", "nawaloka", "asiri", "lanka hospital", "durdans", 
    "ninewells", "delmon", "kings hospital", "mount lotus", "ceymed", "royal hospital"
]

def determine_town(hospital_text):
    txt = hospital_text.lower()
    for sub in COLOMBO_SUBURBS:
        if sub in txt:
            return "Colombo"
    if any(g in txt for g in ["galle", "karapitiya", "mahamodara", "ruhunu"]):
        return "Galle"
    if any(a in txt for a in ["ambalangoda", "balapitiya", "elpitiya"]):
        return "Ambalangoda"
    if any(k in txt for k in ["kandy", "peradeniya", "katugastota", "suwasewana"]):
        return "Kandy"
    if any(gam in txt for gam in ["gampaha", "negombo", "ragama", "wattala", "ja-ela", "kadawatha", "kiribathgoda"]):
        return "Gampaha"
    if any(mat in txt for mat in ["matara", "kamburugamuwa"]):
        return "Matara"
    if any(kur in txt for kur in ["kurunegala"]):
        return "Kurunegala"
    if any(kal in txt for kal in ["kalutara", "panadura", "horana"]):
        return "Kalutara"
    if any(rat in txt for rat in ["ratnapura", "singhe"]):
        return "Ratnapura"
    return "Other"

def fetch_doc_lk_specialties():
    specs = [{"id": s, "name": s} for s in MASTER_SPECIALTIES]
    try:
        r = requests.get(BASE_URL, headers=HEADERS, timeout=3)
        soup = BeautifulSoup(r.text, 'html.parser')
        select = soup.find('select', {'name': re.compile(r'special', re.I)}) or \
                 soup.find('select', {'id': re.compile(r'special', re.I)})
        if select:
            live = []
            for opt in select.find_all('option'):
                v = opt.get('value', '').strip()
                t = opt.get_text(strip=True)
                if v and v != "0" and t and not re.search(r'select', t, re.I):
                    live.append({'id': v, 'name': t})
            if len(live) > 10:
                return sorted(live, key=lambda x: x['name'])
    except:
        pass
    return specs

def parse_channel_page(channel_url, fallback_doc_name="Unknown Doctor"):
    results = []
    doc_name = fallback_doc_name
    default_hospital = "HOSPITAL SESSION"

    try:
        r = requests.get(channel_url, headers=HEADERS, timeout=6)
        if r.status_code != 200:
            return doc_name, results

        soup = BeautifulSoup(r.text, 'html.parser')

        # 1. Doctor Name
        for t in soup.find_all(['h1', 'h2', 'h3', 'title']):
            txt = t.get_text(strip=True)
            m = re.search(r'(?:Dr\.|Prof\.|Doctor)\s+([A-Za-z\.\s]+)', txt, re.I)
            if m:
                doc_name = m.group(0).replace("Channel", "").replace("-", "").strip()
                break

        # 2. Find Hospital Header Elements
        # Matches panels like "Mount Lotus Eye and ENT Hospital - Mount Lavinia" or "Nawaloka Hospital"
        hosp_tags = soup.find_all(lambda tag: tag.name in ['h2', 'h3', 'h4', 'h5', 'strong', 'div', 'button'] and 
                                  re.search(r'(hospital|eye\s*and\s*ent|medicare|clinic|nursing|asiri|nawaloka|durdans|lanka|mount\s*lotus|hemas|ninewells|kdu)', tag.get_text(), re.I) and 
                                  len(tag.get_text(strip=True)) < 90 and 
                                  not re.search(r'(active|patient|appointment|session\s*full|consultant|dr\.|prof\.|holiday|cancelled)', tag.get_text(), re.I))

        # 3. Extract Session Lines / Rows
        text_lines = [line.strip() for line in soup.get_text(separator="\n").split("\n") if line.strip()]

        current_hosp = hosp_tags[0].get_text(strip=True) if hosp_tags else default_hospital
        current_hosp = re.sub(r'\s*Sessions?$', '', current_hosp, flags=re.I).strip()

        i = 0
        while i < len(text_lines):
            line = text_lines[i]

            # Detect hospital line
            if re.search(r'(hospital|eye\s*and\s*ent|medicare|clinic|nawaloka|asiri|durdans|mount\s*lotus)', line, re.I) and len(line) < 80 and not re.search(r'(active|patient|appointment|session|dr\.|prof\.)', line, re.I):
                current_hosp = re.sub(r'\s*Sessions?$', '', line, flags=re.I).strip()

            # Detect date (e.g., DECEMBER 19, 2026 or Nov 15, 2026)
            date_m = re.search(rf'({MONTHS_REGEX}\s+\d{{1,2}},?\s+\d{{4}})', line, re.I)
            if date_m:
                date_str = date_m.group(1).strip()
                window = " ".join(text_lines[i: min(i + 12, len(text_lines))])

                # Time
                tm = re.search(r'((?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*\s+\d{1,2}:\d{2}\s*(?:AM|PM)?)', window, re.I)
                if not tm:
                    tm = re.search(r'(\d{1,2}:\d{2}\s*(?:AM|PM))', window, re.I)
                time_str = tm.group(1).strip() if tm else ""

                # CRITICAL FIX: Match BOTH 'ACTIVE PATIENTS' and 'ACTIVE APPOINTMENTS'
                act_m = re.search(r'ACTIVE\s*(?:PATIENTS?|APPOINTMENTS?)[\s\:\-]+(\d+)', window, re.I) or \
                        re.search(r'(?:PATIENTS?|APPOINTMENTS?)[\s\:\-]+(\d+)', window, re.I)
                count = int(act_m.group(1)) if act_m else 0

                # Status
                status = "ACTIVE"
                if re.search(r'SESSION\s*FULL', window, re.I):
                    status = "SESSION FULL"
                elif re.search(r'HOLIDAY', window, re.I):
                    status = "HOLIDAY"
                elif re.search(r'CANCELLED', window, re.I):
                    status = "CANCELLED"
                elif re.search(r'\bBOOK\b', window, re.I):
                    status = "BOOKING OPEN"

                full_dt = f"{date_str} {time_str}".strip()
                town_name = determine_town(current_hosp)

                results.append({
                    'doctor_name': doc_name,
                    'hospital': current_hosp.upper(),
                    'town': town_name,
                    'date_time': full_dt,
                    'active_appointments': count,
                    'status': status,
                    'source_url': channel_url
                })

            i += 1

        # Deduplicate
        seen = set()
        unique = []
        for s in results:
            key = (s['doctor_name'], s['hospital'], s['date_time'], s['active_appointments'])
            if key not in seen:
                seen.add(key)
                unique.append(s)

        return doc_name, unique

    except Exception as e:
        return doc_name, results

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/get_specialties')
def get_specialties():
    return jsonify({'specialties': fetch_doc_lk_specialties()})

@app.route('/api/search')
def search():
    raw_query = request.args.get('query', '').strip()
    if not raw_query:
        return jsonify({'error': 'No doctor name provided'}), 400

    clean_query = re.sub(r'^(dr\.|dr|doctor|prof\.|prof)\s+', '', raw_query, flags=re.I).strip()

    search_queries = [clean_query, clean_query.title()]
    parts = clean_query.split()
    if len(parts) > 1:
        search_queries.append(parts[-1])  # e.g. "Fernando"
        search_queries.append(parts[0])   # e.g. "Aruna"

    channel_links = []
    seen = set()

    for q in search_queries:
        try:
            url = f"{BASE_URL}/search?doctor={requests.utils.quote(q)}"
            r = requests.get(url, headers=HEADERS, timeout=5)
            soup = BeautifulSoup(r.text, 'html.parser')
            for a in soup.find_all('a', href=re.compile(r'/channel/\d+')):
                href = a.get('href')
                full_url = href if href.startswith('http') else BASE_URL + href
                if full_url not in seen:
                    seen.add(full_url)
                    channel_links.append(full_url)
            if len(channel_links) >= 3:
                break
        except:
            continue

    all_sessions = []
    with ThreadPoolExecutor(max_workers=8) as executor:
        futures = [executor.submit(parse_channel_page, url) for url in channel_links[:14]]
        for future in as_completed(futures):
            _, sessions = future.result()
            all_sessions.extend(sessions)

    # Filter to match requested doctor name
    if parts:
        matched = [s for s in all_sessions if any(p.lower() in s['doctor_name'].lower() for p in parts)]
        if matched:
            all_sessions = matched

    return jsonify({'query': raw_query, 'total_sessions': len(all_sessions), 'sessions': all_sessions})

@app.route('/api/top_doctors')
def top_doctors():
    spec_id = request.args.get('specialty_id', '').strip()
    spec_name = request.args.get('specialty_name', '').strip()
    town_filter = request.args.get('town', 'All').strip()

    target = spec_name or spec_id
    if not target:
        return jsonify({'error': 'Specialty required'}), 400

    search_urls = [
        f"{BASE_URL}/search?doctor={requests.utils.quote(target)}",
        f"{BASE_URL}/search?specialization={requests.utils.quote(spec_id)}"
    ]

    channel_links = []
    seen = set()
    for s_url in search_urls:
        try:
            r = requests.get(s_url, headers=HEADERS, timeout=5)
            soup = BeautifulSoup(r.text, 'html.parser')
            for a in soup.find_all('a', href=re.compile(r'/channel/\d+')):
                href = a.get('href')
                full_url = href if href.startswith('http') else BASE_URL + href
                if full_url not in seen:
                    seen.add(full_url)
                    channel_links.append(full_url)
            if len(channel_links) >= 10:
                break
        except:
            continue

    doctor_map = {}
    with ThreadPoolExecutor(max_workers=8) as executor:
        futures = [executor.submit(parse_channel_page, url) for url in channel_links[:15]]
        for future in as_completed(futures):
            doc_name, sessions = future.result()
            if not sessions:
                continue

            # Town Filter
            if town_filter and town_filter.lower() != 'all':
                sessions = [s for s in sessions if town_filter.lower() in s['town'].lower() or town_filter.lower() in s['hospital'].lower()]

            if not sessions:
                continue

            if doc_name not in doctor_map:
                doctor_map[doc_name] = {
                    'doctor_name': doc_name,
                    'total_active_appointments': 0,
                    'sessions': [],
                    'channel_url': sessions[0]['source_url'] if sessions else ''
                }
            for s in sessions:
                doctor_map[doc_name]['sessions'].append(s)
                doctor_map[doc_name]['total_active_appointments'] += s['active_appointments']

    ranked = list(doctor_map.values())
    ranked.sort(key=lambda x: x['total_active_appointments'], reverse=True)
    return jsonify({'specialty': target, 'town': town_filter, 'doctors_found': len(ranked), 'doctors': ranked})

if __name__ == '__main__':
    app.run(debug=True, port=5000)
