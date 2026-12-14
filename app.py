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

MONTHS_REGEX = r'(?:January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)'

# Accurate Doc990 Numeric Specialization IDs
BUILTIN_SPECIALTIES = [
    {'id': '121', 'name': 'Allergy And Immunology'},
    {'id': '15', 'name': 'Cardiologist'},
    {'id': '16', 'name': 'Cardiothoracic Surgeon'},
    {'id': '17', 'name': 'Chest Physician / Pulmonologist'},
    {'id': '22', 'name': 'Dental Surgeon'},
    {'id': '24', 'name': 'Dermatologist'},
    {'id': '28', 'name': 'Endocrinologist'},
    {'id': '29', 'name': 'ENT Surgeon'},
    {'id': '31', 'name': 'Eye Surgeon'},
    {'id': '34', 'name': 'Gastroenterologist'},
    {'id': '18', 'name': 'General Physician'},
    {'id': '19', 'name': 'General Practitioner'},
    {'id': '36', 'name': 'General Surgeon'},
    {'id': '40', 'name': 'Gynecologist And Obstetrician'},
    {'id': '41', 'name': 'Hematologist'},
    {'id': '49', 'name': 'Nephrologist'},
    {'id': '51', 'name': 'Neurologist'},
    {'id': '52', 'name': 'Neurosurgeon'},
    {'id': '54', 'name': 'Oncologist'},
    {'id': '58', 'name': 'Orthopedic Surgeon'},
    {'id': '61', 'name': 'Paediatrician'},
    {'id': '62', 'name': 'Paediatric Surgeon'},
    {'id': '69', 'name': 'Psychiatrist'},
    {'id': '71', 'name': 'Radiologist'},
    {'id': '73', 'name': 'Rheumatologist'},
    {'id': '80', 'name': 'Urologist'},
    {'id': '81', 'name': 'Vascular Surgeon'}
]

COLOMBO_AREAS = [
    "colombo", "mount lavinia", "dehiwala", "nugegoda", "maharagama", "kottawa", 
    "malabe", "rajagiriya", "battaramulla", "moratuwa", "ratmalana", "pannipitiya", 
    "kole", "kotte", "kdu", "nawaloka", "asiri", "lanka hospital", "durdans", 
    "ninewells", "delmon", "kings hospital", "mount lotus", "ceymed", "royal hospital"
]

def determine_town(hospital_text):
    txt = hospital_text.lower()
    for sub in COLOMBO_AREAS:
        if sub in txt: return "Colombo"
    if any(g in txt for g in ["galle", "karapitiya", "mahamodara", "ruhunu"]): return "Galle"
    if any(a in txt for a in ["ambalangoda", "balapitiya", "elpitiya"]): return "Ambalangoda"
    if any(k in txt for k in ["kandy", "peradeniya", "katugastota", "suwasewana"]): return "Kandy"
    if any(gam in txt for gam in ["gampaha", "negombo", "ragama", "wattala", "ja-ela", "kadawatha", "kiribathgoda"]): return "Gampaha"
    if any(mat in txt for mat in ["matara", "kamburugamuwa"]): return "Matara"
    if any(kur in txt for kur in ["kurunegala"]): return "Kurunegala"
    if any(kal in txt for kal in ["kalutara", "panadura", "horana"]): return "Kalutara"
    if any(rat in txt for rat in ["ratnapura", "singhe"]): return "Ratnapura"
    return "Other"

def parse_channel_page(channel_url, fallback_doc_name="Unknown Doctor"):
    results = []
    doc_name = fallback_doc_name
    hospital_name = "HOSPITAL SESSION"

    try:
        r = requests.get(channel_url, headers=HEADERS, timeout=6)
        if r.status_code != 200:
            return doc_name, results

        soup = BeautifulSoup(r.text, 'html.parser')

        # 1. Doctor & Hospital from Page Title
        title_tag = soup.find('title')
        if title_tag:
            t_txt = title_tag.get_text().strip()
            parts = [p.strip() for p in t_txt.split('-')]
            if len(parts) >= 2:
                doc_name = re.sub(r'^Channel\s+', '', parts[0], flags=re.I).strip()
                if len(parts) >= 3:
                    mid = " - ".join(parts[1:-1]).strip()
                    if mid and "Doc990" not in mid:
                        hospital_name = mid
                else:
                    hospital_name = parts[1].replace('Doc990', '').strip()

        # If not in title, check page headings
        if doc_name == "Unknown Doctor":
            for h in soup.find_all(['h1', 'h2', 'h3']):
                txt = h.get_text(strip=True)
                if re.search(r'(?:Dr\.|Prof\.|Doctor)', txt, re.I):
                    doc_name = txt
                    break

        if hospital_name == "HOSPITAL SESSION":
            for tag in soup.find_all(lambda t: t.name in ['h2', 'h3', 'h4', 'strong'] and re.search(r'(hospital|eye\s*and\s*ent|clinic|medicare|mount\s*lotus|asiri|nawaloka)', t.get_text(), re.I)):
                hospital_name = tag.get_text(strip=True)
                break

        hospital_name = re.sub(r'\s*Sessions?$', '', hospital_name, flags=re.I).strip()

        # 2. Universal Stream Parsing (Handles BOTH Active Patients & Active Appointments)
        full_text = " ".join(soup.stripped_strings)

        # Match all dates
        date_pattern = rf'\b({MONTHS_REGEX}\s+\d{{1,2}},?\s+\d{{4}})\b'
        date_matches = list(re.finditer(date_pattern, full_text, re.I))

        for idx, d_match in enumerate(date_matches):
            start_pos = d_match.start()
            end_pos = date_matches[idx + 1].start() if idx + 1 < len(date_matches) else min(len(full_text), start_pos + 250)
            snippet = full_text[start_pos:end_pos]

            date_str = d_match.group(1).strip()

            # Time extraction
            time_m = re.search(r'((?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*\s+\d{1,2}:\d{2}\s*(?:AM|PM)?)', snippet, re.I) or \
                     re.search(r'(\d{1,2}:\d{2}\s*(?:AM|PM))', snippet, re.I)
            time_str = time_m.group(1).strip() if time_m else ""

            # Count extraction: Supports ACTIVE PATIENTS 79 & ACTIVE APPOINTMENTS 30
            act_m = re.search(r'ACTIVE\s*(?:PATIENTS?|APPOINTMENTS?)[\s\:\-]+(\d+)', snippet, re.I) or \
                    re.search(r'(?:PATIENTS?|APPOINTMENTS?)[\s\:\-]+(\d+)', snippet, re.I)
            count = int(act_m.group(1)) if act_m else 0

            # Status extraction
            status = "ACTIVE"
            if re.search(r'SESSION\s*FULL', snippet, re.I):
                status = "SESSION FULL"
            elif re.search(r'HOLIDAY', snippet, re.I):
                status = "HOLIDAY"
            elif re.search(r'CANCELLED', snippet, re.I):
                status = "CANCELLED"
            elif re.search(r'\bBOOK\b', snippet, re.I):
                status = "BOOKING OPEN"

            full_datetime = f"{date_str} {time_str}".strip()
            town = determine_town(hospital_name)

            results.append({
                'doctor_name': doc_name,
                'hospital': hospital_name.upper(),
                'town': town,
                'date_time': full_datetime,
                'active_appointments': count,
                'status': status,
                'source_url': channel_url
            })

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
    specs = []
    try:
        r = requests.get(f"{BASE_URL}/search", headers=HEADERS, timeout=4)
        soup = BeautifulSoup(r.text, 'html.parser')
        select = soup.find('select', {'name': re.compile(r'special', re.I)}) or \
                 soup.find('select', {'id': re.compile(r'special', re.I)})
        if select:
            for opt in select.find_all('option'):
                v = opt.get('value', '').strip()
                t = opt.get_text(strip=True)
                if v and v != "0" and t and not re.search(r'select', t, re.I):
                    specs.append({'id': v, 'name': t.title()})
    except:
        pass

    if not specs:
        specs = BUILTIN_SPECIALTIES

    return jsonify({'specialties': sorted(specs, key=lambda x: x['name'])})

@app.route('/api/search')
def search():
    raw_query = request.args.get('query', '').strip()
    if not raw_query:
        return jsonify({'error': 'No doctor name provided'}), 400

    clean_query = re.sub(r'^(dr\.|dr|doctor|prof\.|prof)\s+', '', raw_query, flags=re.I).strip()
    parts = clean_query.split()

    search_urls = [
        f"{BASE_URL}/search?doctor={requests.utils.quote(clean_query)}"
    ]
    if len(parts) > 1:
        search_urls.append(f"{BASE_URL}/search?doctor={requests.utils.quote(parts[0])}")
        search_urls.append(f"{BASE_URL}/search?doctor={requests.utils.quote(parts[-1])}")

    channel_links = []
    seen = set()

    for s_url in search_urls:
        try:
            r = requests.get(s_url, headers=HEADERS, timeout=6)
            soup = BeautifulSoup(r.text, 'html.parser')
            for a in soup.find_all('a', href=re.compile(r'/channel/\d+')):
                href = a.get('href')
                full_url = href if href.startswith('http') else BASE_URL + href
                if full_url not in seen:
                    seen.add(full_url)
                    channel_links.append(full_url)
            if len(channel_links) >= 1 and s_url == search_urls[0]:
                break
            if len(channel_links) >= 10:
                break
        except:
            continue

    all_sessions = []
    with ThreadPoolExecutor(max_workers=8) as executor:
        futures = [executor.submit(parse_channel_page, url) for url in channel_links[:12]]
        for future in as_completed(futures):
            doc_name, sessions = future.result()
            if parts:
                if any(p.lower() in doc_name.lower() for p in parts):
                    all_sessions.extend(sessions)
            else:
                all_sessions.extend(sessions)

    return jsonify({'query': raw_query, 'total_sessions': len(all_sessions), 'sessions': all_sessions})

@app.route('/api/top_doctors')
def top_doctors():
    spec_id = request.args.get('specialty_id', '').strip()
    spec_name = request.args.get('specialty_name', '').strip()
    town_filter = request.args.get('town', 'All').strip()

    search_urls = []
    if spec_id.isdigit():
        search_urls.append(f"{BASE_URL}/search?specialization={spec_id}")
    if spec_name:
        search_urls.append(f"{BASE_URL}/search?doctor={requests.utils.quote(spec_name)}")

    channel_links = []
    seen = set()

    for s_url in search_urls:
        try:
            r = requests.get(s_url, headers=HEADERS, timeout=6)
            soup = BeautifulSoup(r.text, 'html.parser')
            for a in soup.find_all('a', href=re.compile(r'/channel/\d+')):
                href = a.get('href')
                full_url = href if href.startswith('http') else BASE_URL + href
                if full_url not in seen:
                    seen.add(full_url)
                    channel_links.append(full_url)
            if len(channel_links) >= 12:
                break
        except:
            continue

    doctor_map = {}
    with ThreadPoolExecutor(max_workers=8) as executor:
        futures = [executor.submit(parse_channel_page, url) for url in channel_links[:14]]
        for future in as_completed(futures):
            doc_name, sessions = future.result()
            if not sessions: continue

            # Apply Town Filter
            if town_filter and town_filter.lower() != 'all':
                sessions = [s for s in sessions if town_filter.lower() in s['town'].lower() or town_filter.lower() in s['hospital'].lower()]

            if not sessions: continue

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
    return jsonify({'specialty': spec_name or spec_id, 'town': town_filter, 'doctors_found': len(ranked), 'doctors': ranked})

if __name__ == '__main__':
    app.run(debug=True, port=5000)
