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

def fetch_doc_lk_specialties():
    try:
        r = requests.get(BASE_URL, headers=HEADERS, timeout=5)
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
    hosp_name = "HOSPITAL SESSION"

    try:
        # Fast 4-second timeout per page to avoid Vercel 10s crash
        r = requests.get(channel_url, headers=HEADERS, timeout=4)
        if r.status_code != 200:
            return doc_name, results
        
        soup = BeautifulSoup(r.text, 'html.parser')

        # 1. 100% Guaranteed Extraction from Title
        # Title Pattern: "Channel Dr. BHATHIYA RANASINGHE - NAWALOKA HOSPITAL - COLOMBO 02 - Doc990"
        title_tag = soup.find('title')
        if title_tag:
            t_txt = title_tag.get_text().strip()
            parts = [p.strip() for p in t_txt.split('-')]
            
            if len(parts) >= 2:
                # First part is Doctor
                d_match = re.sub(r'^Channel\s+', '', parts[0], flags=re.I).strip()
                if d_match:
                    doc_name = d_match

                # Middle parts represent the Hospital Name
                if len(parts) >= 3:
                    middle = " - ".join(parts[1:-1]).strip()
                    if middle and not re.search(r'Doc990', middle, re.I):
                        hosp_name = middle.upper()
                else:
                    hosp_name = parts[1].replace('Doc990', '').strip().upper()

        # 2. Extract Sessions & Booking Counts (Including SESSION FULL 30)
        page_text = soup.get_text(separator="\n")
        lines = [line.strip() for line in page_text.split("\n") if line.strip()]

        for i, line in enumerate(lines):
            # Find lines containing month and year
            if re.search(MONTHS_REGEX, line, re.I) and re.search(r'\d{4}', line):
                dt_str = line
                count = 0
                
                # Check next 8 lines for ACTIVE APPOINTMENTS count
                for j in range(i + 1, min(i + 9, len(lines))):
                    next_l = lines[j]
                    act_m = re.search(r'ACTIVE\s*APPOINTMENTS?\s*:?\s*(\d+)', next_l, re.I)
                    if act_m:
                        count = int(act_m.group(1))
                        break
                    # If count is on the following line after "ACTIVE APPOINTMENTS"
                    if "ACTIVE APPOINTMENTS" in next_l.upper():
                        if j + 1 < len(lines) and lines[j + 1].isdigit():
                            count = int(lines[j + 1])
                            break

                results.append({
                    'doctor_name': doc_name,
                    'hospital': hosp_name,
                    'date_time': dt_str,
                    'active_appointments': count,
                    'source_url': channel_url
                })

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
    query = request.args.get('query', '').strip()
    if not query: 
        return jsonify({'error': 'No doctor name provided'}), 400

    search_url = f"{BASE_URL}/search?doctor={requests.utils.quote(query)}"
    try:
        r = requests.get(search_url, headers=HEADERS, timeout=5)
        soup = BeautifulSoup(r.text, 'html.parser')

        channel_links = []
        for a in soup.find_all('a', href=re.compile(r'/channel/\d+')):
            href = a.get('href')
            full_url = href if href.startswith('http') else BASE_URL + href
            if full_url not in channel_links: 
                channel_links.append(full_url)

        all_sessions = []
        # Safe 8 workers & 12 links to execute well within Vercel's 10-second limit
        with ThreadPoolExecutor(max_workers=8) as executor:
            futures = [executor.submit(parse_channel_page, url) for url in channel_links[:12]]
            for future in as_completed(futures):
                _, sessions = future.result()
                all_sessions.extend(sessions)

        return jsonify({'query': query, 'total_sessions': len(all_sessions), 'sessions': all_sessions})
    except Exception as e: 
        return jsonify({'error': str(e)}), 500

@app.route('/api/top_doctors')
def top_doctors():
    spec_id = request.args.get('specialty_id', '').strip()
    spec_name = request.args.get('specialty_name', '').strip()
    if not spec_id and not spec_name: 
        return jsonify({'error': 'Specialty required'}), 400

    # Fast direct URL
    search_url = f"{BASE_URL}/search?specialization={spec_id}" if spec_id else f"{BASE_URL}/search?doctor={requests.utils.quote(spec_name)}"

    channel_links = []
    seen = set()
    try:
        r = requests.get(search_url, headers=HEADERS, timeout=5)
        soup = BeautifulSoup(r.text, 'html.parser')
        for a in soup.find_all('a', href=re.compile(r'/channel/\d+')):
            href = a.get('href')
            full_url = href if href.startswith('http') else BASE_URL + href
            if full_url not in seen:
                seen.add(full_url)
                channel_links.append(full_url)
    except: 
        pass

    # Fallback to name search if specialty ID returned nothing
    if not channel_links and spec_name:
        try:
            r = requests.get(f"{BASE_URL}/search?doctor={requests.utils.quote(spec_name)}", headers=HEADERS, timeout=4)
            soup = BeautifulSoup(r.text, 'html.parser')
            for a in soup.find_all('a', href=re.compile(r'/channel/\d+')):
                href = a.get('href')
                full_url = href if href.startswith('http') else BASE_URL + href
                if full_url not in seen:
                    seen.add(full_url)
                    channel_links.append(full_url)
        except:
            pass

    doctor_map = {}
    with ThreadPoolExecutor(max_workers=8) as executor:
        futures = [executor.submit(parse_channel_page, url) for url in channel_links[:12]]
        for future in as_completed(futures):
            doc_name, sessions = future.result()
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

    ranked_doctors = list(doctor_map.values())
    ranked_doctors.sort(key=lambda x: x['total_active_appointments'], reverse=True)
    return jsonify({'specialty': spec_name or spec_id, 'doctors_found': len(ranked_doctors), 'doctors': ranked_doctors})

if __name__ == '__main__': 
    app.run(debug=True, port=5000)
