"""Daily job alerts to four Telegram channels (standard library only)."""
import html, json, os, sys, time, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
CHANNELS = {
    "DATA": ("Data Analytics Jobs", ["data analyst", "power bi", "mis executive"]),
    "DS": ("Data Science and AI Jobs", ["data scientist", "machine learning", "ai engineer"]),
    "LOGISTICS": ("Logistics Jobs", ["logistics", "supply chain", "freight forwarding"]),
    "COMMERCE": ("Accounting and Commerce Jobs", ["accountant", "gst", "finance executive"]),
}
PER_POST = 5


def get_json(url, headers=None):
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def adzuna(term):
    q = urllib.parse.urlencode({
        "app_id": os.environ["ADZUNA_APP_ID"], "app_key": os.environ["ADZUNA_APP_KEY"],
        "what_phrase": term, "results_per_page": 20, "max_days_old": 3, "sort_by": "date"})
    for j in get_json(f"https://api.adzuna.com/v1/api/jobs/in/search/1?{q}").get("results", []):
        yield {"title": j.get("title", ""), "company": j.get("company", {}).get("display_name", ""),
               "place": j.get("location", {}).get("display_name", ""),
               "url": j.get("redirect_url", ""), "source": "Adzuna"}


def jsearch(term):
    """Optional second source: one call per channel per day to stay inside a small free quota."""
    q = urllib.parse.urlencode({"query": f"{term} jobs in India", "country": "in", "date_posted": "3days"})
    data = get_json(f"https://jsearch.p.rapidapi.com/search?{q}",
                    {"X-RapidAPI-Key": os.environ["RAPIDAPI_KEY"], "X-RapidAPI-Host": "jsearch.p.rapidapi.com"})
    for j in data.get("data", []):
        yield {"title": j.get("job_title", ""), "company": j.get("employer_name", ""),
               "place": ", ".join(filter(None, [j.get("job_city"), j.get("job_state")])),
               "url": j.get("job_apply_link", ""), "source": j.get("job_publisher", "")}


def key(j):
    return f'{j["title"]}|{j["company"]}|{j["place"]}'.lower()


def collect(terms, seen):
    found = []
    sources = [(adzuna, t) for t in terms]
    if os.environ.get("RAPIDAPI_KEY"):
        sources.append((jsearch, terms[0]))
    for fn, term in sources:
        try:
            for j in fn(term):
                if j["url"] and key(j) not in seen:
                    seen.add(key(j))
                    found.append(j)
        except Exception as e:  # one failing source must not stop the others
            print(f"{fn.__name__} '{term}' failed: {type(e).__name__} {getattr(e, 'code', '')}")
    # Kerala jobs first
    places = ("kerala", "kozhikode", "calicut", "kochi", "ernakulam", "thrissur", "trivandrum", "thiruvananthapuram")
    found.sort(key=lambda j: not any(p in j["place"].lower() for p in places))
    return found


def message(heading, jobs):
    lines = [f"<b>{heading}</b> | {datetime.now(IST):%d %b %Y}", ""]
    for i, j in enumerate(jobs, 1):
        lines.append(f'{i}. <b>{html.escape(j["title"])}</b>')
        lines.append(html.escape(" | ".join(filter(None, [j["company"], j["place"]]))))
        lines.append(f'<a href="{html.escape(j["url"])}">Apply</a> (via {html.escape(j["source"] or "job site")})')
        lines.append("")
    lines.append("Route Upskill Academy, Calicut | wa.me/917907893192")
    return "\n".join(lines)


def send(chat, text):
    body = urllib.parse.urlencode({"chat_id": chat, "text": text, "parse_mode": "HTML",
                                   "disable_web_page_preview": "true"}).encode()
    urllib.request.urlopen(f'https://api.telegram.org/bot{os.environ["TELEGRAM_TOKEN"]}/sendMessage',
                           data=body, timeout=30).read()


def load(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def main():
    state = load("state.json")  # {"date":..., "queue": {...}, "seen": [...]}
    today = f"{datetime.now(IST):%Y-%m-%d}"
    seen = state.get("seen", [])
    if state.get("date") != today:  # search once a day, on the first run
        known, queue = set(seen), {}
        for code, (_, terms) in CHANNELS.items():
            before = set(known)
            queue[code] = collect(terms, known)[:PER_POST * 2]
            known = before | {key(j) for j in queue[code]}  # only queued jobs count as used
            seen += [key(j) for j in queue[code]]
        # if the search returned nothing (e.g. keys not added yet), search again next run
        state = {"date": today if any(queue.values()) else "", "queue": queue}
    failed = False
    for code, (heading, _) in CHANNELS.items():
        chat = os.environ.get(f"CHANNEL_{code}")
        jobs = state["queue"].get(code, [])
        if not chat or not jobs:
            print(f"{code}: nothing to post")
            continue
        try:
            send(chat, message(heading, jobs[:PER_POST]))
            state["queue"][code] = jobs[PER_POST:]
            print(f"{code}: posted {len(jobs[:PER_POST])}")
        except Exception as e:  # never print the URL: it holds the token
            failed = True
            print(f"{code}: send failed {type(e).__name__} {getattr(e, 'code', '')}")
        time.sleep(2)
    state["seen"] = seen[-3000:]
    with open("state.json", "w") as f:
        json.dump(state, f)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
