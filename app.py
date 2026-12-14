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
}

MONTHS = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December"
]

SESSION_RE = re.compile(
    r'\b(' + '|'.join(MONTHS) + r')\s+(\d{1,2}),\s*(\d{4})\s+'
    r'(Mon|Tue|Wed|Thu|Fri|Sat|Sun)\s+'
    r'(\d{1,2}):(\d{2})\s*(am|pm)\b', re.I
)


def clean(s):
    return re.sub(r'\s+', ' ', str(s or '')).strip()


def to_http_doc_lk(href):
    """Force URL to use http://doc.lk so DNS/SSL never fails"""
    parsed = urlparse(href)
    path_q = parsed.path + (("?" + parsed.query) if parsed.query else "")
    if not path_q.startswith("/"):
        path_q = "/" + path_q
    return BASE_URL + path_q


# =============================================
# 1. SEARCH DOCTORS ON DOC.LK
# =============================================
def search_doc_lk_list(doctor_query):
    """Search page eken doctor + hospital + channel URL list eka gannawa"""
    search_url = f"{BASE_URL}/search?doctor={quote(doctor_query)}"
    r = requests.get(search_url, headers=HEADERS, timeout=20)
    r.raise_for_status()

    soup = BeautifulSoup(r.text, "html.parser")
    items = []
    seen_urls = set()

    # Track current hospital header and doctor name while walking DOM
    current_hospital = "Hospital (Check Page)"
    latest_doc_name = ""

    for el in soup.find_all(["div", "h2", "h3", "h4", "span", "a", "p", "li"]):
        txt = clean(el.get_text())

        # Hospital group header pattern: e.g. "ASIRI CENTRAL HOSPITAL (5)"
        if el.name in ["div", "h2", "h3", "h4", "li"] and len(txt) < 90:
            hm = re.match(r'^([A-Z0-9][A-Z0-9 &\'.,\-()\/]{4,75}?)\s*\(\d+\)$', txt)
            if hm:
                current_hospital = clean(hm.group(1))

        if el.name != "a" or not el.has_attr("href"):
            continue

        href = el["href"]

        # Check if this <a> is a Doctor Name link
        if re.match(r'^(Dr|Prof|Mrs|Mr|Ms|Miss)\b', txt, re.I):
            latest_doc_name = txt

        # Check if this <a> is a Channel button (/channel/123...)
        if not re.search(r'/channel/\d+', href):
            continue

        full_url = to_http_doc_lk(href)
        if full_url in seen_urls:
            continue
        seen_urls.add(full_url)

        # Extract doctor name & specialty from parent container
        doc_name = latest_doc_name
        specialty = "Not Specified"

        node = el
        for _ in range(4):
            node = node.parent
            if not node:
                break
            lines = [clean(line) for line in node.get_text("\n").split("\n") if clean(line)]
            # Look for line starting with Dr / Prof
            for idx, line in enumerate(lines):
                if re.match(r'^(Dr|Prof|Mrs|Mr|Ms|Miss)\b', line, re.I):
                    doc_name = line
                    # Next line (if not "Channel") is usually the specialty!
                    if idx + 1 < len(lines) and not re.search(r'\bChannel\b', lines[idx + 1], re.I):
                        specialty = lines[idx + 1]
                    break
            if doc_name and specialty != "Not Specified":
                break

        items.append({
            "doctor": doc_name or f"Doctor ({doctor_query})",
            "specialty": specialty,
            "hospital": current_hospital,
            "channel_url": full_url
        })

    return items


# =============================================
# 2. FETCH SESSIONS FOR ONE CHANNEL URL
# =============================================
def fetch_channel_sessions(channel_url, fallback_doc="", fallback_hosp="", fallback_spec=""):
    """Doctor ge channel page ekata gihin sessions saha Active Appointments gannawa"""
    r = requests.get(channel_url, headers=HEADERS, timeout=20)
    r.raise_for_status()

    soup = BeautifulSoup(r.text, "html.parser")
    doc_name = fallback_doc
    hospital_name = fallback_hosp
    specialty = fallback_spec

    # 1. Title eken exact Doctor Name saha Hospital Name gannawa
    title = clean(soup.title.string if soup.title else "")
    tm = re.match(r'^Channel\s+(.+?)\s+-\s+(.+?)\s+-\s+Doc990\b', title, re.I)
    if tm:
        doc_name = clean(tm.group(1))
        hospital_name = clean(tm.group(2))

    for tag in soup(["script", "style", "noscript", "template", "iframe"]):
        tag.decompose()

    text = clean(soup.get_text(separator=" "))

    # 2. Locate "{Hospital} Sessions" section
    session_header = None
    for candidate in [hospital_name, fallback_hosp]:
        if not candidate:
            continue
        m = re.search(re.escape(candidate) + r'\s+Sessions\b', text, re.I)
        if m:
            session_header = m
            hospital_name = candidate
            break

    if not session_header:
        session_header = re.search(r'\bSessions\b', text, re.I)

    if not session_header:
        return {
            "doctor": doc_name,
            "hospital": hospital_name,
            "specialty": specialty,
            "sessions": []
        }

    section = text[session_header.end():]
    end_m = re.search(r'\bOther\s+Hospital\s+Sessions\b', section, re.I)
    if end_m:
        section = section[:end_m.start()]

    matches = list(SESSION_RE.finditer(section))
    sessions = []

    for j, m in enumerate(matches):
        month_idx = MONTHS.index(m.group(1).capitalize()) + 1
        date_str = f"{m.group(3)}-{month_idx:02d}-{int(m.group(2)):02d}"
        hour = int(m.group(5)) % 12 + (12 if m.group(7).lower() == "pm" else 0)
        time_str = f"{hour:02d}:{m.group(6)} ({m.group(5)}:{m.group(6)} {m.group(7).upper()})"

        chunk_end = matches[j + 1].start() if j + 1 < len(matches) else len(section)
        chunk = section[m.end():chunk_end]

        # Extract Active Appointments (Booked count)
        counts = list(set(
            int(c.replace(",", ""))
            for c in re.findall(
                r'\bActive\s+Appointments?\s*[:\-–—]?\s*(\d[\d,]*)\b',
                chunk, re.I
            )
        ))
        booked = counts[0] if len(counts) == 1 else 0

        # Extract Status
        st = re.search(
            r'\b(Contact\s+Hospital|Not\s+Available|Unavailable|'
            r'Fully\s+Booked|Session\s+Full|Session\s+Cancelled|'
            r'Session\s+Canceled|Cancelled|Canceled|Holiday|'
            r'Closed|Full|Available)\b', chunk, re.I
        )
        status = clean(st.group(0)) if st else "Available"

        sessions.append({
            "date": date_str,
            "day": m.group(4),
            "time": time_str,
            "booked": booked,
            "status": status,
            "url": channel_url
        })

    return {
        "doctor": doc_name,
        "hospital": hospital_name,
        "specialty": specialty,
        "sessions": sessions
    }


# =============================================
# ROUTES
# =============================================
@app.route("/")
def home():
    return render_template("index.html")


@app.route("/api/search", methods=["POST"])
def api_search():
    data = request.get_json() or {}
    doctor_query = data.get("doctor", "").strip()

    if len(doctor_query) < 2:
        return jsonify({"error": "Doctor ge nama aduma akuru 2k wath danna"}), 400

    try:
        items = search_doc_lk_list(doctor_query)
        return jsonify({"items": items, "count": len(items)})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/channel", methods=["POST"])
def api_channel():
    data = request.get_json() or {}
    url = data.get("url", "")
    if not url:
        return jsonify({"error": "No URL"}), 400

    try:
        res = fetch_channel_sessions(
            url,
            fallback_doc=data.get("doctor", ""),
            fallback_hosp=data.get("hospital", ""),
            fallback_spec=data.get("specialty", "")
        )
        return jsonify(res)
    except Exception as e:
        return jsonify({"error": str(e), "sessions": []}), 200


if __name__ == "__main__":
    print("🚀 Server starting at http://localhost:5000")
    app.run(debug=True, port=5000)
