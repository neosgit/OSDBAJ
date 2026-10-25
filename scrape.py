import os, re, csv, subprocess, tempfile, time
from concurrent.futures import ThreadPoolExecutor
from curl_cffi import requests

os.chdir(os.path.dirname(os.path.abspath(__file__)))
SITE = os.environ.get("SITE", "https://opensourcedbajobs.com")

print("Fetching sitemaps...")
session = requests.Session(impersonate="chrome")

def is_wall(html):
    return "One moment, please" in html or "being verified" in html

def solve_wall(url, html):
    """Run the anti-bot challenge page in jsdom, capture the form-submit URL,
    request it with the same cookie jar -> the jar now holds the pass-cookie."""
    with tempfile.NamedTemporaryFile('w', suffix='.html', delete=False) as tmp:
        tmp.write(html)
        tmp_path = tmp.name
    try:
        r = subprocess.run(['node', 'solve.js', tmp_path, url],
                           capture_output=True, text=True, timeout=30)
        sub = r.stdout.strip()
        if sub and sub.startswith('http'):
            session.get(sub, timeout=30, headers={'Referer': url}, allow_redirects=True)
            time.sleep(1)
            return True
    except Exception as e:
        print(f"  wall solve failed: {e}")
    finally:
        os.unlink(tmp_path)
    return False

def get(url, tries=4):
    """Fetch with automatic anti-bot wall solving; returns HTML (real content)."""
    for t in range(tries):
        try:
            r = session.get(url, timeout=30)
            html = r.text
            if is_wall(html):
                if t == 0:
                    print("  anti-bot wall detected - solving pass-cookie challenge...")
                if solve_wall(url, html):
                    continue          # jar warmed -> refetch real page
                time.sleep(3)
                continue
            return html
        except Exception:
            time.sleep(3)
    return ''

# --- 1. sitemap index -> every job post URL
xml = get(f"{SITE}/wp-sitemap.xml")
job_sitemaps = [u for u in re.findall(r'<loc>(.*?)</loc>', xml) if 'wp-sitemap-posts-job_listing' in u]
if not job_sitemaps:   # fallback guess
    job_sitemaps = [f"{SITE}/wp-sitemap-posts-job_listing-1.xml"]

job_page_urls = []
for sm in job_sitemaps:
    sm_xml = get(sm)
    job_page_urls += [u for u in re.findall(r'<loc>(.*?)</loc>', sm_xml) if '/job/' in u]

job_page_urls = sorted(set(job_page_urls))
print(f"{len(job_page_urls)} job posts found online. Opening each to read the Apply Now button...")

# --- 2. read each post (parallel; threads share the warmed cookie jar)
def read_post(url):
    html = get(url)
    if not html:
        return [url, "SCRAPE_ERROR", "(unreadable)", "NONE"]
    m = re.search(r'<title>(.*?)</title>', html, re.I)
    title = (m.group(1).split(' - ')[0].split(' &#8211; ')[0] if m else "Unknown Title").strip()
    btn = (re.search(r'class="[^"]*btn-apply[^"]*"[^>]*href="([^"]+)"', html, re.I)
           or re.search(r'href="([^"]+)"[^>]*class="[^"]*btn-apply[^"]*"', html, re.I))
    if btn:
        apply_url = btn.group(1).replace('&amp;', '&').replace('&#038;', '&')
        jtype = "external" if "job-external" in html else "internal"
        return [url, jtype, title, apply_url]
    return [url, "NO_APPLY_FOUND", title, "NONE"]

jobs = []
with ThreadPoolExecutor(max_workers=6) as ex:
    for i, row in enumerate(ex.map(read_post, job_page_urls), 1):
        jobs.append(row)
        if i % 50 == 0 or i == len(job_page_urls):
            print(f"  {i}/{len(job_page_urls)} posts read", flush=True)

jobs.sort(key=lambda x: x[0])
with open("jobs_apply.tsv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f, delimiter='\t')
    w.writerow(["job_url", "type", "title", "apply_url"])
    w.writerows(jobs)
print(f"Scraped {len(jobs)} posts; {sum(1 for j in jobs if j[3] != 'NONE')} apply links extracted.")
