from flask import Flask, render_template, jsonify, request
from flask_cors import CORS
import requests
from bs4 import BeautifulSoup
import re
from urllib.parse import quote, urlparse

app = Flask(__name__)
CORS(app)

BASE_URL = "http://doc.lk"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/125.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Cache-Control": "no-cache"
}

MONTHS = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December"
]

# Supports both full day names (Wednesday, Saturday) and short (Wed, Sat)
SESSION_RE = re.compile(
    r'\b(' + '|'.join(MONTHS) + r')\s+(\d{1,2}),\s*(\d{4})\s+'
    r'(Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*\s+'
    r'(\d{1,2}):(\d{2})\s*(am|pm)\b', re.I
)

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

def clean(s):
    return re.sub(r'\s+', ' ', str(s or '')).strip()

def detect_town(text):
    if not text:
        return 'Colombo'
    lower = text.lower()
    for key, town in TOWN_MAPPINGS.items():
        if key in lower:
            return town
    return 'Colombo'

def to_http_doc_lk(href):
    parsed = urlparse(href)
    path_q = parsed.path + (("?" + parsed.query) if parsed.query else "")
    if not path_q.startswith("/"):
        path_q = "/" + path_q
    return BASE_URL + path_q

# =============================================
# 1. FAST SEARCH ON DOC.LK (Takes 1 second)
# =============================================
def search_doc_lk_list(doctor_query="", spec_id=""):
    items = []
    seen_urls = set()

    # 1. If user typed Channel ID or Full Channel URL
    cid_match = re.search(r'(?:channel/)?(\d{4,6})', doctor_query.strip())
    if cid_match:
        return [{
            "doctor": "Doctor Channel Session",
            "specialty": "Specialist",
            "hospital": "Doc990 Hospital",
            "channel_url": f"{BASE_URL}/channel/{cid_match.group(1)}"
        }]

    # 2. Clean Name and Auto-fix typos
    clean_q = re.sub(r'^(dr|doctor|prof|professor)\.?\s+', '', doctor_query.strip(), flags=re.I)
    typos = {'fenando': 'fernando', 'fernado': 'fernando', 'silwa': 'silva', 'rathnayak': 'ratnayake', 'perer': 'perera'}
    for wrong, right in typos.items():
        if wrong in clean_q.lower():
            clean_q = re.sub(wrong, right, clean_q, flags=re.I)

    search_url = ""
    if clean_q and spec_id:
        search_url = f"{BASE_URL}/search?doctor={quote(clean_q)}&specialization={spec_id}"
    elif clean_q:
        search_url = f"{BASE_URL}/search?doctor={quote(clean_q)}"
    elif spec_id:
        search_url = f"{BASE_URL}/search?specialization={spec_id}"

    if not search_url:
        return []

    try:
        r = requests.get(search_url, headers=HEADERS, timeout=10)
        if r.status_code != 200:
            return []

        soup = BeautifulSoup(r.text, "html.parser")
        current_hospital = "Hospital (Check Page)"
        latest_doc_name = ""

        for el in soup.find_all(["div", "h2", "h3", "h4", "span", "a", "p", "li"]):
            txt = clean(el.get_text())

            if el.name in ["div", "h2", "h3", "h4", "li"] and len(txt) < 90:
                hm = re.match(r'^([A-Z0-9][A-Z0-9 &\'.,\-()\/]{4,75}?)\s*\(\d+\)$', txt)
                if hm:
                    current_hospital = clean(hm.group(1))

            if el.name != "a" or not el.has_attr("href"):
                continue

            href = el["href"]

            if re.match(r'^(Dr|Prof|Mrs|Mr|Ms|Miss)\b', txt, re.I):
                latest_doc_name = txt

            if not re.search(r'/channel/\d+', href):
                continue

            full_url = to_http_doc_lk(href)
            if full_url in seen_urls:
                continue
            seen_urls.add(full_url)

            doc_name = latest_doc_name
            specialty = "Specialist"

            node = el
            for _ in range(4):
                node = node.parent
                if not node:
                    break
                lines = [clean(line) for line in node.get_text("\n").split("\n") if clean(line)]
                for idx, line in enumerate(lines):
                    if re.match(r'^(Dr|Prof|Mrs|Mr|Ms|Miss)\b', line, re.I):
                        doc_name = line
                        if idx + 1 < len(lines) and not re.search(r'\bChannel\b', lines[idx + 1], re.I):
                            specialty = lines[idx + 1]
                        break
                if doc_name and specialty != "Specialist":
                    break

            items.append({
                "doctor": doc_name or (f"Dr. {clean_q.title()}" if clean_q else "Doctor"),
                "specialty": specialty,
                "hospital": current_hospital,
                "channel_url": full_url
            })

            if len(items) >= 12:
                break
    except Exception:
        pass

    return items

# =============================================
# 2. FETCH ACTIVE PATIENTS / APPOINTMENTS (Takes 1 second)
# =============================================
def fetch_channel_sessions(channel_url, fallback_doc="", fallback_hosp="", fallback_spec=""):
    try:
        r = requests.get(channel_url, headers=HEADERS, timeout=10)
        if r.status_code != 200:
            return None

        soup = BeautifulSoup(r.text, "html.parser")
        doc_name = fallback_doc
        hospital_name = fallback_hosp
        specialty = fallback_spec

        title = clean(soup.title.string if soup.title else "")
        tm = re.match(r'^Channel\s+(.+?)\s+-\s+(.+?)\s+-\s+Doc990\b', title, re.I)
        if tm:
            doc_name = clean(tm.group(1))
            hospital_name = clean(tm.group(2))
        elif title:
            parts = [clean(p) for p in title.split('-') if clean(p)]
            if len(parts) >= 2:
                doc_name = re.sub(r'^Channel\s+', '', parts[0], flags=re.I)
                hospital_name = parts[1]

        for tag in soup(["script", "style", "noscript", "template", "iframe"]):
            tag.decompose()

        text = clean(soup.get_text(separator=" "))
        town = detect_town(hospital_name + " " + text[:300])

        matches = list(SESSION_RE.finditer(text))
        sessions = []

        for j, m in enumerate(matches):
            month_idx = MONTHS.index(m.group(1).capitalize()) + 1
            date_str = f"{m.group(3)}-{month_idx:02d}-{int(m.group(2)):02d}"
            hour = int(m.group(5)) % 12 + (12 if m.group(7).lower() == "pm" else 0)
            time_str = f"{hour:02d}:{m.group(6)} ({m.group(5)}:{m.group(6)} {m.group(7).upper()})"

            chunk_end = matches[j + 1].start() if j + 1 < len(matches) else (m.end() + 250)
            chunk = text[m.end():chunk_end]

            # Extracts BOTH 'Active Patients' (Mount Lotus) and 'Active Appointments'
            counts = list(set(
                int(c.replace(",", ""))
                for c in re.findall(
                    r'\bActive\s+(?:Appointments?|Patients?|Bookings?)\s*[:\-–—]?\s*(\d[\d,]*)\b',
                    chunk, re.I
                )
            ))
            booked = counts[0] if len(counts) == 1 else 0

            # Check for SESSION FULL count if any
            if not booked:
                full_m = re.findall(r'\b(?:Session\s+Full|Full)\s*[\(\:\-]?\s*(\d+)\b', chunk, re.I)
                if full_m:
                    booked = int(full_m[0])

            st = re.search(
                r'\b(Contact\s+Hospital|Not\s+Available|Unavailable|'
                r'Fully\s+Booked|Session\s+Full|Session\s+Cancelled|'
                r'Session\s+Canceled|Cancelled|Canceled|Holiday|'
                r'Closed|Full|Available)\b', chunk, re.I
            )
            status = clean(st.group(0)) if st else ("Active" if booked > 0 else "Available")

            sessions.append({
                "hospital": hospital_name,
                "town": town,
                "date": date_str,
                "day": m.group(4),
                "time": time_str,
                "active_appointments": booked,
                "status": status,
                "is_high_demand": booked >= 10,
                "booking_url": channel_url
            })

        # Deep fallback if date format differed slightly
        if not sessions:
            counts = re.findall(r'\bActive\s+(?:Appointments?|Patients?|Bookings?)\s*[:\-–—]?\s*(\d+)\b', text, re.I)
            if counts:
                for idx, cnt_str in enumerate(counts):
                    c_val = int(cnt_str)
                    sessions.append({
                        "hospital": hospital_name,
                        "town": town,
                        "date": f"Session {idx + 1}",
                        "day": "",
                        "time": "View Schedule on Doc990",
                        "active_appointments": c_val,
                        "status": "Active",
                        "is_high_demand": c_val >= 10,
                        "booking_url": channel_url
                    })

        total_active = sum(s['active_appointments'] for s in sessions)

        return {
            "doctor_name": doc_name,
            "hospital": hospital_name,
            "specialty": specialty,
            "town": town,
            "sessions": sessions,
            "total_active": total_active,
            "channel_url": channel_url
        }
    except Exception:
        return None

# =============================================
# API ROUTES
# =============================================
@app.route("/")
def home():
    return render_template("index.html")

@app.route("/api/search", methods=["POST"])
def api_search():
    data = request.get_json() or {}
    doctor_query = data.get("doctor", "").strip()
    spec_id = data.get("specialization_id", "").strip()

    items = search_doc_lk_list(doctor_query=doctor_query, spec_id=spec_id)
    return jsonify({"items": items, "count": len(items)})

@app.route("/api/channel", methods=["POST"])
def api_channel():
    data = request.get_json() or {}
    url = data.get("url", "")
    if not url:
        return jsonify({"error": "No URL"}), 400

    res = fetch_channel_sessions(
        url,
        fallback_doc=data.get("doctor", ""),
        fallback_hosp=data.get("hospital", ""),
        fallback_spec=data.get("specialty", "")
    )
    return jsonify(res if res else {"error": "Failed", "sessions": [], "total_active": 0})

if __name__ == "__main__":
    app.run(debug=True, port=5000)
