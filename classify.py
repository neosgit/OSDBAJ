import os, csv, re, hashlib, requests
from datetime import datetime, date

os.chdir(os.path.dirname(os.path.abspath(__file__)))

js_domains = ['myworkdayjobs.com', 'ultipro.com', 'paycomonline.net', 'dayforcehcm.com', 'successfactors',
              'eightfold.ai', 'oraclecloud.com', 'taleo.net', 'workforcenow.adp.com']
dead_phrases = r"(no longer available|no longer accepting|has been filled|(position|job) has been closed|has expired|job not found|page not found|no longer exists|couldn't find|can't find the page|error 404|not available anymore|this position is no longer|(job|posting) is no longer|the page you (are|were) looking for (does not|cannot|doesn't) exist|no jobs? (were )?found|(job opening|posting) is (no longer|not available)|may have been taken down|is no longer open|we're sorry)"
DEAD_RE = re.compile(dead_phrases, re.I)

# --- "apply by / before" closing-date detection -------------------------------
DATE_TXT = r"([A-Z][a-z]+ \d{1,2},? \d{4}|\d{1,2} [A-Z][a-z]+,? \d{4}|\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4})"
DATE_LABEL = re.compile(
    r"(apply (?:by|before)|applications? (?:close[sd]?|deadline|due)|closing date|deadline(?: to apply)?"
    r"|posting end date|expires? on|open (?:until|through)|last date to apply)\s*[:\-–—]?\s*" + DATE_TXT, re.I)
MONTHS = {m: i for i, m in enumerate(
    ['january','february','march','april','may','june','july','august','september','october','november','december'], 1)}

def parse_date(s):
    s = s.strip().replace(',', '')
    for fmt in ('%B %d %Y', '%d %B %Y', '%Y-%m-%d', '%m/%d/%Y'):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    m = re.match(r'([A-Za-z]+) (\d{1,2}) (\d{4})', s)
    if m and m.group(1).lower() in MONTHS:
        return date(int(m.group(3)), MONTHS[m.group(1).lower()], int(m.group(2)))
    m = re.match(r'(\d{1,2}) ([A-Za-z]+) (\d{4})', s)
    if m and m.group(2).lower() in MONTHS:
        return date(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1)))
    return None

def find_expired_closing_date(text):
    """Returns (date_obj, snippet) if a labelled apply-by date lies in the past, else None."""
    today = date.today()
    for m in DATE_LABEL.finditer(text):
        d = parse_date(m.group(2))
        if d and d < today:
            snippet = re.sub(r'\s+', ' ', m.group(0)).strip()
            return d, snippet
    return None

def check_ats_api(url):
    try:
        if 'greenhouse.io' in url:
            m = re.search(r'greenhouse\.io/([^/]+)/jobs/([^/?]+)', url)
            if m:
                return requests.get(
                    f"https://boards-api.greenhouse.io/v1/boards/{m.group(1)}/jobs/{m.group(2)}",
                    headers={'User-Agent': 'Mozilla/5.0'}, timeout=12).status_code
        elif 'jobs.lever.co' in url:
            m = re.search(r'jobs\.lever\.co/([^/]+)/([^/?]+)', url)
            if m:
                return requests.get(
                    f"https://api.lever.co/v0/postings/{m.group(1)}/{m.group(2)}?mode=json",
                    headers={'User-Agent': 'Mozilla/5.0'}, timeout=12).status_code
    except Exception:
        return None
    return None

def visibleish_text(path):
    try:
        body = open(path, 'r', encoding='utf-8', errors='ignore').read()
    except OSError:
        return ''
    body = re.sub(r'<script[\s\S]*?</script>', ' ', body, flags=re.I)
    body = re.sub(r'<style[\s\S]*?</style>', ' ', body, flags=re.I)
    import html as H
    return H.unescape(re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', body)))

done = set()
latest = {}   # last fetch record wins (recheck improvements)
with open('fetch_raw.tsv', 'r') as fin:
    for row in csv.DictReader(fin, delimiter='\t'):
        if row.get('apply_url'):
            latest[row['apply_url']] = row

with open('report.csv', 'w', newline='') as fout:
    writer = csv.writer(fout)
    writer.writerow(['apply_url', 'final_url', 'verdict', 'status', 'evidence'])
    for url, row in latest.items():
            status, ex = row['status_code'], row['exit_code']
            final_url = row.get('final_url') or url
            if url in done:   # same URL may repeat via multiple posts - verdict once
                continue
            done.add(url)
            verdict, ev = None, ''
            if ex != '0' or status == '000':
                verdict, ev = 'ERROR', 'curl/cffi failed'
            elif status in ['401', '402', '403', '406', '429', '999']:
                verdict, ev = 'BLOCKED', 'bot protection'
            elif status in ['404', '410']:
                verdict, ev = 'STALE', f'HTTP {status}'
            elif status.startswith('5'):
                verdict, ev = 'UNCLEAR', 'Server error'
            if verdict is None:
                api_status = check_ats_api(final_url) or check_ats_api(url)
                if api_status in [404, 410]:
                    verdict, ev = 'STALE', 'ATS API says job not found'
                elif api_status == 200:
                    verdict, ev = 'OK', 'HTTP OK + ATS API confirms'
            if verdict is None:
                h = hashlib.md5(url.encode()).hexdigest()
                text = visibleish_text(f"body_{h}.html")
                exp = find_expired_closing_date(text)
                m = DEAD_RE.search(text)
                if exp:
                    verdict, ev = 'STALE', f'apply-by date already passed: "{exp[1]}"'
                elif m:
                    verdict, ev = 'STALE', 'closed/dead phrase in page text'
                elif any(d in url for d in js_domains):
                    verdict, ev = 'OK_UNVERIFIED', 'JS-only domain'
                else:
                    verdict, ev = 'OK', 'HTTP OK'
            writer.writerow([url, final_url, verdict, status, ev])
print('classified:', len(done))
