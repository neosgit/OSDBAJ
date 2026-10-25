import os, csv, re, asyncio
from datetime import datetime, date
from playwright.async_api import async_playwright

os.chdir(os.path.dirname(os.path.abspath(__file__)))

dead_phrases = r"(no longer available|no longer accepting|has been filled|(position|job) has been closed|has expired|job not found|page not found|no longer exists|couldn't find|can't find the page|error 404|not available anymore|this position is no longer|(job|posting) is no longer|the page you (are|were) looking for (does not|cannot|doesn't) exist|no jobs? (were )?found|(job opening|posting) is (no longer|not available)|may have been taken down|is no longer open|we're sorry)"
DEAD_RE = re.compile(dead_phrases, re.I)
LIVE_HINT = re.compile(r'\bapply\b|\bapplication\b|job (id|number|requisition)|description|responsibilities|qualifications', re.I)

# --- closing-date scan on VISIBLE text (same rules everywhere) ---------------
DATE_TXT = r"([A-Z][a-z]+ \d{1,2},? \d{4}|\d{1,2} [A-Z][a-z]+,? \d{4}|\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4})"
DATE_LABEL = re.compile(
    r"(apply (?:by|before)|applications? (?:close[sd]?|deadline|due)|closing date|deadline(?: to apply)?"
    r"|posting end date|expires? on|open (?:until|through)|last date to apply)\s*[:\-–—]?\s*" + DATE_TXT, re.I)
MONTHS = {m: i for i, m in enumerate(
    ['january','february','march','april','may','june','july','august','september','october','november','december'], 1)}

def parse_date(s):
    s = s.strip().replace(',', '')
    for fmt in ('%B %d %Y', '%d %B %Y', '%Y-%m-%d', '%m/%d/%Y'):
        try: return datetime.strptime(s, fmt).date()
        except ValueError: pass
    m = re.match(r'([A-Za-z]+) (\d{1,2}) (\d{4})', s)
    if m and m.group(1).lower() in MONTHS: return date(int(m.group(3)), MONTHS[m.group(1).lower()], int(m.group(2)))
    m = re.match(r'(\d{1,2}) ([A-Za-z]+) (\d{4})', s)
    if m and m.group(2).lower() in MONTHS: return date(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1)))
    return None

def expired_date(text):
    today = date.today()
    for m in DATE_LABEL.finditer(text):
        d = parse_date(m.group(2))
        if d and d < today:
            return re.sub(r'\s+', ' ', m.group(0)).strip()
    return None

UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0.0.0 Safari/537.36'

async def render_one(browser, sem, url, i, total):
    async with sem:
        page = await browser.new_page(user_agent=UA, viewport={'width': 1366, 'height': 900},
                                      ignore_https_errors=True)
        page.set_default_timeout(20000)
        verdict, evidence, landing = 'UNCERTAIN', 'Timeout/Error', url
        try:
            resp = await page.goto(url, wait_until='domcontentloaded', timeout=45000)
            status = resp.status if resp else 0
            try: await page.wait_for_load_state('networkidle', timeout=20000)
            except Exception: pass
            await page.wait_for_timeout(10000)
            norm, has_apply = await extract(page)
            landing = page.url
            if len(norm.strip()) < 300 and status not in (404, 410):
                try:
                    await page.reload(wait_until='domcontentloaded', timeout=45000)
                    try: await page.wait_for_load_state('networkidle', timeout=15000)
                    except Exception: pass
                    await page.wait_for_timeout(15000)
                    n2, a2 = await extract(page)
                    if len(n2.strip()) > len(norm.strip()):
                        norm, has_apply = n2, a2
                    landing = page.url
                except Exception: pass
            m = DEAD_RE.search(norm)
            exp = expired_date(norm)
            if status in (404, 410):
                verdict, evidence = 'DEAD', f'HTTP {status}'
            elif m and not has_apply:
                verdict, evidence = 'DEAD', 'visible closed-text, no Apply button: ' + norm[max(0, m.start()-40):m.end()+40][:140]
            elif exp and not has_apply:
                verdict, evidence = 'DEAD', f'visible apply-by date in the past ("{exp}") and no Apply button'
            elif m and has_apply:
                verdict, evidence = 'UNCERTAIN', 'closed-looking text BUT Apply button visible'
            elif exp and has_apply:
                verdict, evidence = 'UNCERTAIN', f'apply-by date "{exp}" passed BUT Apply button visible'
            elif len(norm.strip()) < 300:
                verdict, evidence = 'UNCERTAIN', f'thin render ({len(norm.strip())} chars, bot-wall challenge)'
            elif has_apply or LIVE_HINT.search(norm):
                verdict, evidence = 'LIVE', f'rendered OK ({len(norm)} chars, Apply visible={has_apply})'
            else:
                verdict, evidence = 'UNCERTAIN', f'{len(norm)} chars, no clear apply content'
        except Exception as e:
            verdict, evidence = 'UNCERTAIN', f'render failed: {str(e)[:70]}'
        finally:
            await page.close()
        print(f'[{i}/{total}] {verdict:9s} {url[:70]}', flush=True)
        return url, landing, verdict, evidence.replace('\t', ' ').replace('\n', ' ')[:220]

async def extract(page):
    text = await page.evaluate("document.body ? document.body.innerText : ''")
    has_apply = await page.evaluate("""Array.from(document.querySelectorAll('a,button'))
        .filter(e => e.offsetParent !== null && /apply/i.test(e.innerText||'')).length > 0""")
    return re.sub(r'\s+', ' ', text)[:30000], has_apply

async def main():
    with open('report.csv', 'r') as f:
        urls = [r['apply_url'] for r in csv.DictReader(f) if r['verdict'] == 'OK_UNVERIFIED']
    print(f'rendering {len(urls)} JS-only pages (4 at a time)...', flush=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True, args=['--disable-blink-features=AutomationControlled', '--no-sandbox'])
        sem = asyncio.Semaphore(4)
        results = await asyncio.gather(*[render_one(browser, sem, u, i, len(urls))
                                         for i, u in enumerate(urls, 1)])
        await browser.close()
    with open('render_results.tsv', 'w', newline='') as f:
        w = csv.writer(f, delimiter='\t')
        w.writerow(['url', 'landing_url', 'verdict', 'evidence'])
        w.writerows(results)

asyncio.run(main())
