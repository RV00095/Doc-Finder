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

SPECIALTY_REJECT = re.compile(
    r'(rheumatolog|immunolog|cardiolog|neurolog|pediatric|paediatric|psychiatr|dermatolog|'
    r'radiolog|urolog|gynecolog|obstetric|surgeon|physician|oncolog|ent\b|eye\b|dental|'
    r'orthopaed|endocrinolog|gastro|nephrolog|hematolog|practitioner|consultant|patholog|'
    r'anaesthet|microbiolog|specialist|specialty|specialization)', re.I
)

TOWN_LIST = [
    "Colombo", "Galle", "Ambalangoda", "Kandy", "Gampaha", "Negombo", 
    "Kurunegala", "Matara", "Kalutara", "Ratnapura", "Panadura", 
    "Anuradhapura", "Badulla", "Batticaloa", "Jaffna", "Kegalle", 
    "Matale", "Nuwara Eliya", "Wattala", "Maharagama", "Nugegoda", 
    "Malabe", "Dehiwala", "Moratuwa", "Kiribathgoda", "Kadawatha", "Ja-Ela"
]

def extract_town(text):
    for town in TOWN_LIST:
        if re.search(rf'\b{re.escape(town)}\b', text, re.I):
            return town.title()
    # Colombo Hospital defaults
    if re.search(r'(nawaloka|asiri|lanka\s*hospital|durdans|ninewells|kdu|delmon|kings)', text, re.I):
        return "Colombo"
    return "Other"

def fetch_doc_lk_specialties():
    try:
        r = requests.get(BASE_URL, headers=HEADERS, timeout=6)
        soup = BeautifulSoup(r.text, 'html.parser')
        select = soup.find('select', {'name': re.compile(r'special', re.I)}) or \
                 soup.find('select', {'id': re.compile(r'special', re.I)})
        
        specialties = []
        if select:
            for opt in select.find_all('option'):
                val = opt.get('value', '').strip()
                txt = opt.get_text(strip=True)
                if val and val != "0" and txt and not re.search(r'select', txt, re.I):
                    specialties.append({'id': val, 'name': txt})
        return sorted(specialties, key=lambda x: x['name'])
    except:
        return []

def parse_channel_page(channel_url, fallback_doc_name="Unknown Doctor"):
    results = []
    doc_name = fallback_doc_name
    default_hospital = "HOSPITAL SESSION"

    try:
        r = requests.get(channel_url, headers=HEADERS, timeout=6)
        if r.status_code != 200:
            return doc_name, results
        
        soup = BeautifulSoup(r.text, 'html.parser')

        # 1. Doctor & Hospital from Title
        title_tag = soup.find('title')
        if title_tag:
            t_txt = title_tag.get_text().strip()
            parts = [p.strip() for p in t_txt.split('-')]
            if len(parts) >= 2:
                d_m = re.sub(r'^Channel\s+', '', parts[0], flags=re.I).strip()
                if d_m: doc_name = d_m
                if len(parts) >= 3:
                    mid = " - ".join(parts[1:-1]).strip()
                    if mid and "Doc990" not in mid:
                        default_hospital = mid.upper()
                else:
                    default_hospital = parts[1].replace('Doc990', '').strip().upper()

        current_hospital = default_hospital
        current_town = extract_town(current_hospital)

        # 2. Extract Sessions line-by-line
        page_text = soup.get_text(separator="\n")
        lines = [line.strip() for line in page_text.split("\n") if line.strip()]

        i = 0
        while i < len(lines):
            line = lines[i]

            # Track Hospital Headers e.g. "NAWALOKA HOSPITAL - COLOMBO 02 SESSIONS"
            if re.search(r'SESSIONS?$', line, re.I) and len(line) < 80:
                potential_hosp = re.sub(r'\s*SESSIONS?$', '', line, flags=re.I).strip()
                if potential_hosp and not SPECIALTY_REJECT.search(potential_hosp) and len(potential_hosp) > 3:
                    current_hospital = potential_hosp.upper()
                    current_town = extract_town(current_hospital)

            # Detect Session Date (e.g. November 13, 2026)
            date_m = re.search(rf'({MONTHS_REGEX}\s+\d{{1,2}},?\s+\d{{4}})', line, re.I)
            if date_m:
                date_str = date_m.group(1).strip()
                
                # Scan window for Time, Active Appointments, and Status
                window = lines[i : min(i + 10, len(lines))]
                window_txt = " ".join(window)

                # Time
                tm = re.search(r'((?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*\s+\d{1,2}:\d{2}\s*(?:AM|PM|am|pm)?)', window_txt, re.I)
                if not tm:
                    tm = re.search(r'(\d{1,2}:\d{2}\s*(?:AM|PM|am|pm))', window_txt, re.I)
                time_str = tm.group(1).strip() if tm else ""

                # Active Appointments Count (Handles "ACTIVE APPOINTMENTS \n 30" & "SESSION FULL 30")
                act_m = re.search(r'ACTIVE\s*APPOINTMENTS?[\s\:\-]+(\d+)', window_txt, re.I)
                count = int(act_m.group(1)) if act_m else 0

                # Status
                status = "ACTIVE"
                if re.search(r'SESSION\s*FULL', window_txt, re.I):
                    status = "SESSION FULL"
                elif re.search(r'HOLIDAY', window_txt, re.I):
                    status = "HOLIDAY"
                elif re.search(r'CANCELLED', window_txt, re.I):
                    status = "CANCELLED"

                full_datetime = f"{date_str} {time_str}".strip()

                results.append({
                    'doctor_name': doc_name,
                    'hospital': current_hospital,
                    'town': current_town,
                    'date_time': full_datetime,
                    'active_appointments': count,
                    'status': status,
                    'source_url': channel_url
                })

            i += 1

        # Deduplicate
        seen = set()
        unique_sessions = []
        for s in results:
            key = (s['doctor_name'], s['hospital'], s['date_time'], s['active_appointments'])
            if key not in seen:
                seen.add(key)
                unique_sessions.append(s)

        return doc_name, unique_sessions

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

    # Clean query: Remove prefixes like Dr. / Prof. that cause Doc.lk search to fail
    clean_query = re.sub(r'^(dr\.|dr|doctor|prof\.|prof)\s+', '', raw_query, flags=re.I).strip()

    search_urls = [
        f"{BASE_URL}/search?doctor={requests.utils.quote(clean_query)}"
    ]
    # Fallback to last name if full name was multiple words
    words = clean_query.split()
    if len(words) > 1:
        search_urls.append(f"{BASE_URL}/search?doctor={requests.utils.quote(words[-1])}")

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
            if len(channel_links) >= 1:
                break
        except:
            continue

    all_sessions = []
    with ThreadPoolExecutor(max_workers=8) as executor:
        futures = [executor.submit(parse_channel_page, url) for url in channel_links[:12]]
        for future in as_completed(futures):
            _, sessions = future.result()
            all_sessions.extend(sessions)

    # Filter to doctor name if we used fallback last name
    if words and len(words) > 1:
        filtered = [s for s in all_sessions if words[-1].lower() in s['doctor_name'].lower()]
        if filtered:
            all_sessions = filtered

    return jsonify({'query': raw_query, 'total_sessions': len(all_sessions), 'sessions': all_sessions})

@app.route('/api/top_doctors')
def top_doctors():
    spec_id = request.args.get('specialty_id', '').strip()
    spec_name = request.args.get('specialty_name', '').strip()
    town_filter = request.args.get('town', 'All').strip()

    if not spec_id and not spec_name: 
        return jsonify({'error': 'Specialty required'}), 400

    search_urls = [
        f"{BASE_URL}/search?specialization={spec_id}",
        f"{BASE_URL}/search?speciality={spec_id}",
        f"{BASE_URL}/search?doctor={requests.utils.quote(spec_name)}"
    ]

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
            if len(channel_links) >= 10: break
        except: continue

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
    return jsonify({'specialty': spec_name, 'town': town_filter, 'doctors_found': len(ranked), 'doctors': ranked})

if __name__ == '__main__': 
    app.run(debug=True, port=5000)
