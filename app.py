from flask import Flask, render_template, request, jsonify
from flask_cors import CORS
import requests
from bs4 import BeautifulSoup
import re
import concurrent.futures
import time

app = Flask(__name__)
CORS(app)

DOC_DOMAINS = [
    "https://www.doc.lk",
    "https://doc990.lk",
    "http://doc.lk"
]

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8',
    'Accept-Language': 'en-US,en;q=0.9',
    'Referer': 'https://www.doc.lk/',
    'Cache-Control': 'no-cache',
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

    # 2. Matches: 79 ACTIVE PATIENTS, 25 ACTIVE APPOINTMENTS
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
        return "Hospital Channel Centre"
    for kh in KNOWN_HOSPITALS:
        if kh.lower() in raw.lower():
            return kh
    h = re.sub(r'\s*-\s*Doc990.*$', '', raw.strip(), flags=re.IGNORECASE)
    h = re.sub(r'^(Channel|Dr\.|Prof\.)\s+.*?\s+-\s+', '', h, flags=re.IGNORECASE)
    return h.strip()

def parse_search_results_html(html_text, base_url):
    soup = BeautifulSoup(html_text, 'html.parser')
    doctors_map = {}

    # Target all cards / rows / lists in doc.lk search page
    all_elements = soup.find_all(['div', 'li', 'article', 'tr'])
    valid_cards = []

    for el in all_elements:
        txt = " ".join(el.get_text().split())
        # Check if element represents a session item
        if any(k in txt.upper() for k in ['ACTIVE PATIENT', 'ACTIVE APPOINTMENT', 'SESSION FULL', 'BOOK NOW', 'BOOK', 'CHANNEL', 'PATIENTS']) and 25 < len(txt) < 1800:
            # Pick innermost card to avoid duplicate wraps
            children = [c for c in el.find_all(['div', 'li', 'article'], recursive=False)
                        if any(k in c.get_text().upper() for k in ['ACTIVE PATIENT', 'ACTIVE APPOINTMENT', 'SESSION FULL', 'BOOK NOW'])]
            if not children:
                valid_cards.append((el, txt))

    for el, card_text in valid_cards:
        # Extract active patient/appointment count
        count = extract_active_count(card_text)

        # Detect Hospital
        hospital = None
        for kh in KNOWN_HOSPITALS:
            if kh.lower() in card_text.lower():
                hospital = kh
                break
        if not hospital:
            h_match = re.search(r'([A-Za-z\s]+(?:Hospital|Healthcare|Medical\s*Centre|Clinic|Medicare))', card_text, re.IGNORECASE)
            hospital = clean_hospital_name(h_match.group(1)) if h_match else "Doc990 Channel Centre"

        town = detect_town(hospital + " " + card_text)

        # Detect Doctor Name
        doc_name = None
        doc_match = re.search(r'(?:Dr|Doctor|Prof|Professor)\.?\s*(?:\([A-Za-z\s]+\)\s*)?([A-Za-z\s\.\-]{3,35})', card_text, re.IGNORECASE)
        if doc_match:
            doc_name = clean_doctor_name(doc_match.group(0))
        else:
            # Try heading tags
            for heading in el.find_all(['h2', 'h3', 'h4', 'h5', 'strong', 'b']):
                h_txt = heading.get_text().strip()
                if any(p in h_txt.upper() for p in ['DR', 'PROF', 'DOCTOR']) and len(h_txt) < 40:
                    doc_name = clean_doctor_name(h_txt)
                    break

        if not doc_name:
            continue

        # Detect Date & Time
        date_match = re.search(r'(\b\d{4}[-/]\d{1,2}[-/]\d{1,2}\b|\b\d{1,2}[-/]\d{1,2}[-/]\d{2,4}\b|\b(?:Today|Tomorrow|Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*\s*,?\s*\d{1,2}\s+[A-Za-z]+|\b(?:Today|Tomorrow)\b|\b\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*)', card_text, re.IGNORECASE)
        time_match = re.search(r'(\b\d{1,2}(?::\d{2})?\s*(?:AM|PM|am|pm)(?:\s*-\s*\d{1,2}(?::\d{2})?\s*(?:AM|PM|am|pm))?)', card_text)

        date_str = date_match.group(0) if date_match else "Upcoming Schedule"
        time_str = time_match.group(0) if time_match else "See on Doc990"

        # Booking Link
        link_tag = el.find('a', href=True)
        booking_url = base_url
        if link_tag and link_tag['href']:
            href = link_tag['href']
            booking_url = href if href.startswith('http') else base_url.rstrip('/') + '/' + href.lstrip('/')

        status = "ACTIVE"
        if "SESSION FULL" in card_text.upper():
            status = "SESSION FULL"
        elif "CANCEL" in card_text.upper():
            status = "CANCELLED"

        session_obj = {
            "hospital": hospital,
            "town": town,
            "date": date_str,
            "time": time_str,
            "active_appointments": count,
            "status": status,
            "is_high_demand": count >= 10,
            "booking_url": booking_url
        }

        # Group by Doctor
        doc_key = doc_name.lower()
        if doc_key not in doctors_map:
            doctors_map[doc_key] = {
                "doctor_name": doc_name,
                "hospital": hospital,
                "town": town,
                "sessions": [],
                "total_active": 0,
                "channel_url": booking_url
            }

        # Avoid exact duplicate sessions in same card
        is_dup = any(s['hospital'] == hospital and s['time'] == time_str and s['date'] == date_str for s in doctors_map[doc_key]['sessions'])
        if not is_dup:
            doctors_map[doc_key]['sessions'].append(session_obj)
            doctors_map[doc_key]['total_active'] += count

    return list(doctors_map.values())

def execute_doc_search(query=None, spec_id=None):
    session = requests.Session()
    session.headers.update(HEADERS)

    # Autocorrect common Sri Lankan name typos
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

    search_terms = []
    if query:
        clean = re.sub(r'^(dr|doctor|prof|professor)\.?\s+', '', query.strip(), flags=re.IGNORECASE)
        words = clean.split()
        fixed_words = [typo_map.get(w.lower(), w) for w in words]
        corrected_clean = " ".join(fixed_words)
        
        search_terms.append(corrected_clean)
        if clean.lower() != corrected_clean.lower():
            search_terms.append(clean)
        for w in fixed_words:
            if len(w) >= 3 and w not in search_terms:
                search_terms.append(w)
    else:
        search_terms = [""]

    results = []

    for base_url in DOC_DOMAINS:
        for term in search_terms[:2]:
            try:
                # 1. Try GET search request
                params = {}
                if term:
                    params['doctor_name'] = term
                    params['doctor'] = term
                if spec_id:
                    params['specialization'] = spec_id
                    params['specialization_id'] = spec_id

                resp = session.get(f"{base_url}/search", params=params, timeout=5)
                if resp.status_code == 200 and len(resp.text) > 1000:
                    parsed = parse_search_results_html(resp.text, base_url)
                    if parsed:
                        results.extend(parsed)
                        break

                # 2. Try POST search request if GET returned nothing
                post_data = {
                    'doctor_name': term,
                    'doctor': term,
                    'specialization': spec_id if spec_id else '',
                    'specialization_id': spec_id if spec_id else '',
                    'hospital': '',
                    'date': ''
                }
                resp_post = session.post(f"{base_url}/search", data=post_data, timeout=5)
                if resp_post.status_code == 200 and len(resp_post.text) > 1000:
                    parsed = parse_search_results_html(resp_post.text, base_url)
                    if parsed:
                        results.extend(parsed)
                        break

            except Exception:
                continue

        if results:
            break

    # Deduplicate doctors
    final_dict = {}
    for doc in results:
        k = doc['doctor_name'].lower()
        if k not in final_dict:
            final_dict[k] = doc
        else:
            final_dict[k]['sessions'].extend(doc['sessions'])
            final_dict[k]['total_active'] = sum(s['active_appointments'] for s in final_dict[k]['sessions'])

    return list(final_dict.values())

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

    results = execute_doc_search(query=query, spec_id=spec_id)

    # Filter by Town if requested
    if town_filter and town_filter != 'All':
        filtered = []
        for r in results:
            # Check if doctor has sessions in this town
            town_sessions = [s for s in r['sessions'] if s['town'].lower() == town_filter.lower()]
            if town_sessions:
                r['sessions'] = town_sessions
                r['total_active'] = sum(s['active_appointments'] for s in town_sessions)
                r['town'] = town_filter
                filtered.append(r)
        results = filtered

    # Sort strictly from Highest Active Bookings to Lowest
    results.sort(key=lambda x: x['total_active'], reverse=True)

    return jsonify({
        "results": results,
        "total_found": len(results)
    })

if __name__ == '__main__':
    app.run(debug=True, port=5000)
