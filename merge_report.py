import os, csv, json, re, hashlib, html
from datetime import date
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode
from collections import defaultdict

os.chdir(os.path.dirname(os.path.abspath(__file__)))
TODAY = date.today().isoformat()

# ---------------------------------------------------------------- duplicates
TRACKING_PARAMS = {
    'utm_source','utm_medium','utm_campaign','utm_term','utm_content','utm_id','utm_name',
    'gh_src','src','source','_ccid','noia','bid','ref','refid','referer','fbclid','gclid',
    'mc_cid','mc_eid','trk','trackingid','ssg','ssosc','hsatracking','pk_campaign','pk_kwd',
    'tm_job','tm_event','tm_company','tm_source','mode','iis','iisn','mobile','width','height',
    'bga','needsredirect','jan1offset','jun1offset','_ga','_gl','dclid','msclkid',
}

def canon(u):
    """Canonical form of a URL for duplicate comparison: lowercased host without
    www, path without trailing slash, tracking/utm query params removed, rest sorted."""
    try:
        p = urlsplit(u.strip())
        host = p.netloc.lower()
        if host.startswith('www.'):
            host = host[4:]
        path = re.sub(r'/+', '/', p.path).rstrip('/') or '/'
        q = urlencode(sorted((k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
                             if k.lower() not in TRACKING_PARAMS))
        return urlunsplit((p.scheme.lower() or 'https', host, path, q, ''))
    except Exception:
        return u

# ---------------------------------------------------------------- load inputs
jobs = list(csv.DictReader(open('jobs_apply.tsv'), delimiter='\t')) \
    if os.path.exists('jobs_apply.tsv') else []

def load_tsv(path):
    return {r['url']: r for r in csv.DictReader(open(path), delimiter='\t')} \
        if os.path.exists(path) else {}

t1 = load_tsv('render_results.tsv')      # OK_UNVERIFIED tier
t2 = load_tsv('render_flagged.tsv')      # STALE/BLOCKED/ERROR/UNCLEAR tier
base = {r['apply_url']: r for r in csv.DictReader(open('report.csv'))} \
    if os.path.exists('report.csv') else {}

# ---------------------------------------------------------------- final verdict per post
# Status vocabulary: ONLINE (still hiring) / CLOSED (explicitly stopped) /
# DEAD (page gone) / MANUAL_REVIEW (could not be verified - not a dead verdict)
def final_for(j):
    apply_url = j['apply_url']
    if apply_url == 'NONE' or j['type'] in ('NO_APPLY_FOUND', 'SCRAPE_ERROR'):
        return ('MANUAL_REVIEW', 'No "Apply Now" button found on the post (post fetch issue or button missing)',
                apply_url)
    init = base.get(apply_url, {'verdict': 'ERROR', 'status': 'N/A', 'evidence': 'no fetch record',
                                'final_url': apply_url})
    v, status = init['verdict'], init.get('status', '')
    landing = init.get('final_url') or apply_url

    if v == 'OK':
        return ('ONLINE', 'HTTP OK' + ('; ATS API confirms live' if 'ATS' in init.get('evidence', '') else ''), landing)
    if v == 'OK_UNVERIFIED':
        r = t1.get(apply_url)
        landing = (r or {}).get('landing_url') or landing
        rv = (r or {}).get('verdict')
        if rv == 'LIVE':
            return ('ONLINE', 'Confirmed live in full browser render: ' + (r or {}).get('evidence', ''), landing)
        if rv == 'DEAD':
            ev = (r or {}).get('evidence', '')
            return ('DEAD' if ev.startswith('HTTP') else 'CLOSED',
                    'Confirmed in full browser render: ' + ev, landing)
        return ('MANUAL_REVIEW', 'Browser render uncertain, click to check: ' + (r or {}).get('evidence', 'no render'), landing)
    # flagged tiers
    if status in ('404', '410'):
        return ('DEAD', f'HTTP {status} - hard evidence, page gone', landing)
    r = t2.get(apply_url)
    landing = (r or {}).get('landing_url') or landing
    rv = (r or {}).get('verdict')
    if rv == 'DEAD':
        ev = (r or {}).get('evidence', '')
        return ('DEAD' if ev.startswith('HTTP') else 'CLOSED',
                'Confirmed in full browser render: ' + ev, landing)
    if rv == 'LIVE':
        return ('ONLINE', f'Automated check said "{v}" but a real browser shows a live page: '
                + (r or {}).get('evidence', ''), landing)
    return ('MANUAL_REVIEW', f'Could not verify (HTTP said: {v} {status}; browser: {(r or {}).get("verdict", "none")}). '
            f'{(r or {}).get("evidence", init.get("evidence", ""))}', landing)

rows = []
for j in jobs:
    status, evidence, landing = final_for(j)
    rows.append({'job_url': j['job_url'], 'title': html.unescape(j['title']),
                 'apply_url': j['apply_url'], 'landing_url': landing,
                 'status': status, 'duplicate_tag': '', 'evidence': evidence})

# ---------------------------------------------------------------- smart duplicates (tag: DUPLICATE_XXX)
# Group by canonical apply URL *and* canonical landing URL (two posts whose links
# differ in text/UTM but land on the same page are grouped together).
parent = list(range(len(rows)))
def find(i):
    while parent[i] != i:
        parent[i] = parent[parent[i]]; i = parent[i]
    return i
def union(i, k):
    a, b = find(i), find(k)
    if a != b: parent[a] = b

seen_key = {}
apply_canon = {}
landing_canon = {}
for i, r in enumerate(rows):
    if r['apply_url'] == 'NONE':
        continue
    ca = canon(r['apply_url'])
    cl = canon(r['landing_url'])
    apply_canon[i], landing_canon[i] = ca, cl
    if ca in seen_key:
        union(i, seen_key[ca])
    else:
        seen_key[ca] = i
# A redirect is a duplicate-channel only when it lands EXACTLY on another
# post's canonical apply link (tracker/shortlink case). Landings that just
# collapse query params or end on generic error/search pages never group.
first_by_canon = {}
for i in apply_canon:
    first_by_canon.setdefault(apply_canon[i], i)
for i in landing_canon:
    if landing_canon[i] != apply_canon.get(i):
        j = first_by_canon.get(landing_canon[i])
        if j is not None and j != i:
            union(i, j)

groups = defaultdict(list)
for i in range(len(rows)):
    if rows[i]['apply_url'] != 'NONE':
        groups[find(i)].append(i)

ALPHA = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ'
def code_for(group_key, taken):
    d = hashlib.md5(group_key.encode()).hexdigest()
    n = int(d, 16)
    s = ''
    while len(s) < 6:
        s = ALPHA[n % 36] + s; n //= 36
    for off in range(4):
        c = s[off:off+3]
        if c not in taken:
            return c
    return None

dupe_groups = {}
taken = set()
for g in sorted(groups.values(), key=lambda g: min(rows[i]['job_url'] for i in g)):
    if len(g) < 2:
        continue
    key = min('CA:' + canon(rows[i]['apply_url']) for i in g)
    code = code_for(key, taken) or f'X{len(taken):02d}'[:3]
    taken.add(code)
    tag = f'DUPLICATE_{code}'
    dupe_groups[tag] = [rows[i] for i in g]
    for i in g:
        rows[i]['duplicate_tag'] = tag

# ---------------------------------------------------------------- diff vs baseline
old = {}
if os.path.exists('report_final.csv'):
    try:
        for r in csv.DictReader(open('report_final.csv')):
            old[r['job_url']] = r.get('title') or r.get('job_title', '')
    except Exception:
        old = {}
cur = {r['job_url']: r['title'] for r in rows}
added = {k: v for k, v in cur.items() if k not in old}
removed = {k: v for k, v in old.items() if k not in cur}

# ---------------------------------------------------------------- write CSV (neat, sortable)
order = {'DEAD': 0, 'CLOSED': 1, 'MANUAL_REVIEW': 2, 'ONLINE': 3}
rows.sort(key=lambda r: (order.get(r['status'], 9), r['duplicate_tag'], r['job_url']))
with open('report_final.csv', 'w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=['job_url', 'title', 'apply_url', 'landing_url',
                                      'status', 'duplicate_tag', 'evidence'])
    w.writeheader(); w.writerows(rows)

cnt = defaultdict(int)
for r in rows:
    cnt[r['status']] += 1
summary = {'date': TODAY, 'total': len(rows),
           'online': cnt['ONLINE'], 'closed': cnt['CLOSED'], 'dead': cnt['DEAD'],
           'needs_review': cnt['MANUAL_REVIEW'],
           'duplicate_urls': len(dupe_groups),
           'duplicate_posts': sum(len(v) for v in dupe_groups.values()),
           'added': len(added), 'removed': len(removed)}
json.dump(summary, open('summary.json', 'w'), indent=2)

problem_rows = [r for r in rows if r['status'] in ('DEAD', 'CLOSED')]

# ---------------------------------------------------------------- report.md (the GitHub Issue email)
L = []
L.append(f"## Link Check Report — {TODAY}\n")
L.append("| Result | Count |")
L.append("|---|---|")
L.append(f"| 🟢 Jobs online (still hiring) | **{cnt['ONLINE']}** |")
L.append(f"| 🟠 Hiring stopped (closed posting) | **{cnt['CLOSED']}** |")
L.append(f"| 🔴 Dead links (page gone) | **{cnt['DEAD']}** |")
L.append(f"| 🟣 Duplicate link groups | **{len(dupe_groups)}** (on {sum(len(v) for v in dupe_groups.values())} posts) |")
L.append(f"| 🟡 Needs a manual look | **{cnt['MANUAL_REVIEW']}** |")
L.append(f"| **Total posts checked** | **{len(rows)}** |\n")

L.append("### 🟠➕🔴 Closed or dead — act on these in WordPress\n")
if problem_rows:
    for r in problem_rows:
        L.append(f"- [**{r['status']}**] **{r['title']}**")
        L.append(f"  - Post: {r['job_url']}")
        L.append(f"  - Apply link: `{r['apply_url']}`")
        L.append(f"  - Why: {r['evidence']}")
else:
    L.append("None! 🎉")

L.append("\n### 🟣 Duplicate apply links (same destination, tagged so you can sort the CSV)\n")
L.append("Two+ posts share a destination even when the link text/UTM differs. "
         "Sort `report_final.csv` by the `duplicate_tag` column to see who shares what.\n")
if dupe_groups:
    for tag, rs in sorted(dupe_groups.items()):
        L.append(f"- **{tag}** → `{canon(rs[0]['landing_url'])}`")
        for r in rs:
            L.append(f"  - {r['title']} — {r['job_url']}")
else:
    L.append("None.")

L.append("\n### 🟡 Needs a manual look — bot-blocked or unclear, NOT confirmed dead\n")
L.append("Click each once; remove only if truly closed.\n")
for r in rows:
    if r['status'] == 'MANUAL_REVIEW':
        L.append(f"- **{r['title']}**")
        L.append(f"  - Post: {r['job_url']}")
        L.append(f"  - Apply link: `{r['apply_url']}`")
        L.append(f"  - Why: {r['evidence']}")

L.append(f"\n### 🟢 Everything else\nAll {cnt['ONLINE']} other apply links verified live.\n")
if old:
    L.append("### 📈 Site changes since last run\n")
    L.append(f"**Added ({len(added)}):**" + ('' if added else ' none'))
    for k, v in sorted(added.items()):
        L.append(f"- {v} — {k}")
    L.append(f"**Removed ({len(removed)}):**" + ('' if removed else ' none'))
    for k, v in sorted(removed.items()):
        L.append(f"- {v} — {k}")
L.append("\n📄 Full interactive report: download `apply-link-report` from this run's Artifacts "
         "(Actions tab → today's run → scroll down). Or open `report_final.csv`.")
open('report.md', 'w').write('\n'.join(L) + '\n')

# ---------------------------------------------------------------- report.html (interactive, offline-capable)
def esc(s):
    return html.escape(str(s), quote=True)

status_cls = {'ONLINE': 'online', 'CLOSED': 'closed', 'DEAD': 'dead', 'MANUAL_REVIEW': 'review'}
trs = []
for r in rows:
    cls = status_cls.get(r['status'], '')
    trs.append(
        f"<tr class='{cls}' data-tag='{esc(r['duplicate_tag'])}'>"
        f"<td><span class='pill {cls}'>{r['status'].replace('_',' ')}</span></td>"
        f"<td class='ttl'>{esc(r['title'])}</td>"
        f"<td><a href='{esc(r['job_url'])}' target='_blank' rel='noopener'>post ↗</a></td>"
        f"<td class='url'><a href='{esc(r['apply_url'])}' target='_blank' rel='noopener'>{esc(r['apply_url'][:80])}</a></td>"
        f"<td class='url'><a href='{esc(r['landing_url'])}' target='_blank' rel='noopener'>{esc(r['landing_url'][:80])}</a></td>"
        f"<td class='tag'>{esc(r['duplicate_tag'])}</td>"
        f"<td class='evd' title='{esc(r['evidence'])}'>{esc(r['evidence'][:160])}</td></tr>")

card = lambda n, label, cls: f"<div class='card {cls}'><div class='num'>{n}</div><div class='lbl'>{label}</div></div>"
html_doc = f"""<!DOCTYPE html>
<html lang='en'><head><meta charset='utf-8'>
<meta name='viewport' content='width=device-width, initial-scale=1'>
<title>Apply-Link Health Check — {TODAY}</title>
<style>
  :root {{ --bg:#0f1420; --panel:#1a2132; --text:#e6e9f2; --mut:#9aa3b8; --ok:#2ecc71; --clo:#f39c12;
           --ded:#e74c3c; --rev:#f1c40f; --dup:#9b59b6; }}
  * {{ box-sizing: border-box; }}
  body {{ margin:0; font:15px/1.5 system-ui,Segoe UI,Arial,sans-serif; background:var(--bg); color:var(--text); }}
  header {{ padding:28px 24px 8px; }}
  h1 {{ margin:0 0 2px; font-size:22px; }}
  .sub {{ color:var(--mut); font-size:13px; }}
  .cards {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(140px,1fr)); gap:12px; padding:18px 24px; }}
  .card {{ background:var(--panel); border-radius:12px; padding:14px 16px; border:1px solid #ffffff14; cursor:pointer; }}
  .card .num {{ font-size:28px; font-weight:700; }}
  .card .lbl {{ color:var(--mut); font-size:12px; text-transform:uppercase; letter-spacing:.06em; }}
  .card.online .num {{ color:var(--ok); }} .card.closed .num {{ color:var(--clo); }}
  .card.dead .num {{ color:var(--ded); }} .card.dupe .num {{ color:var(--dup); }} .card.review .num {{ color:var(--rev); }}
  .toolbar {{ padding:0 24px 8px; display:flex; gap:10px; flex-wrap:wrap; align-items:center; }}
  input#q {{ flex:1; min-width:220px; padding:9px 12px; border-radius:8px; border:1px solid #ffffff22; background:#0d1220; color:var(--text); }}
  .chip {{ padding:6px 11px; border-radius:999px; border:1px solid #ffffff22; background:#0d1220; color:var(--mut); cursor:pointer; font-size:12px; }}
  .chip.on {{ color:#fff; border-color:#ffffff66; }}
  main {{ padding:0 24px 40px; overflow-x:auto; }}
  table {{ border-collapse:collapse; width:100%; background:var(--panel); border-radius:12px; overflow:hidden; }}
  th,td {{ text-align:left; padding:9px 10px; border-bottom:1px solid #ffffff0d; font-size:13px; vertical-align:top; }}
  th {{ color:var(--mut); font-size:11px; text-transform:uppercase; letter-spacing:.05em; cursor:pointer; user-select:none; white-space:nowrap; }}
  tr.dead td {{ background:#e74c3c12; }} tr.closed td {{ background:#f39c1212; }} tr.review td {{ background:#f1c40f0c; }}
  .pill {{ padding:2px 8px; border-radius:999px; font-size:11px; font-weight:700; white-space:nowrap; }}
  .pill.online {{ background:#2ecc7122; color:var(--ok); }} .pill.closed {{ background:#f39c1222; color:var(--clo); }}
  .pill.dead {{ background:#e74c3c22; color:var(--ded); }} .pill.review {{ background:#f1c40f22; color:var(--rev); }}
  .url a {{ color:#7fb3ff; text-decoration:none; word-break:break-all; }} .url {{ max-width:260px; }}
  .tag {{ color:var(--dup); font-weight:700; font-size:12px; }}
  .ttl {{ font-weight:600; }} .evd {{ color:var(--mut); max-width:340px; }}
  footer {{ color:var(--mut); font-size:12px; padding:0 24px 30px; }}
</style></head><body>
<header>
  <h1>🩺 Apply-Link Health Check</h1>
  <div class='sub'>{TODAY} · opensourcedbajobs.com · {len(rows)} posts · added today: {len(added)} · removed: {len(removed)}</div>
</header>
<div class='cards'>
  {card(cnt['ONLINE'], 'Online · still hiring', 'online')}
  {card(cnt['CLOSED'], 'Closed · stopped hiring', 'closed')}
  {card(cnt['DEAD'], 'Dead · page gone', 'dead')}
  {card(len(dupe_groups), f'Duplicate groups ({sum(len(v) for v in dupe_groups.values())} posts)', 'dupe')}
  {card(cnt['MANUAL_REVIEW'], 'Manual review', 'review')}
</div>
<div class='toolbar'>
  <input id='q' placeholder='Filter: title, URL, DUPLICATE_ABC, evidence…'>
  <button class='chip' data-s=''>All</button>
  <button class='chip' data-s='CLOSED'>Closed</button>
  <button class='chip' data-s='DEAD'>Dead</button>
  <button class='chip' data-s='DUPLICATE_'>Duplicates</button>
  <button class='chip' data-s='MANUAL_REVIEW'>Manual review</button>
  <button class='chip on' data-s='ONLINE'>Show online</button>
</div>
<main><table id='t'>
<thead><tr><th>Status</th><th>Job title</th><th>WP post</th><th>Apply link</th><th>Lands on</th><th>Duplicate tag</th><th>Evidence</th></tr></thead>
<tbody>{''.join(trs)}</tbody>
</table></main>
<footer>Statuses: ONLINE = hiring · CLOSED = employer stopped hiring (message or passed apply-by date) ·
DEAD = page gone (404/410) · MANUAL REVIEW = checker blocked — click the link yourself. Nothing here was changed in WordPress.</footer>
<script>
const rows = [...document.querySelectorAll('#t tbody tr')];
let statusFilter = '';                 // start on 'All'
let chips = document.querySelectorAll('.chip');
chips.forEach(c => c.classList.toggle('on', c.dataset.s === ''));
function applyFilters() {{
  const q = document.getElementById('q').value.toLowerCase();
  rows.forEach(r => {{
    const txt = r.innerText.toLowerCase();
    const st = r.querySelector('.pill').innerText.replace(' ', '_').toUpperCase();
    const tag = r.dataset.tag;
    let ok = q === '' || txt.includes(q) || tag.toLowerCase().includes(q);
    if (statusFilter === 'ONLINE') ok = ok && st === 'ONLINE';
    else if (statusFilter === 'DUPLICATE_') ok = ok && tag.startsWith('DUPLICATE_');
    else if (statusFilter) ok = ok && st === statusFilter;
    r.style.display = ok ? '' : 'none';
  }});
}}
chips.forEach(c => c.addEventListener('click', () => {{
  statusFilter = c.dataset.s;
  chips.forEach(x => x.classList.toggle('on', x === c));
  applyFilters();
}}));
document.getElementById('q').addEventListener('input', applyFilters);
document.querySelectorAll('th').forEach((th, idx) => th.addEventListener('click', () => {{
  const tbody = document.querySelector('#t tbody');
  const arr = [...tbody.querySelectorAll('tr')];
  const asc = th.dataset.asc !== '1'; th.dataset.asc = asc ? '1' : '0';
  arr.sort((a, b) => a.children[idx].innerText.localeCompare(b.children[idx].innerText) * (asc ? 1 : -1));
  arr.forEach(r => tbody.appendChild(r));
}}));
applyFilters();
</script></body></html>"""
open('report.html', 'w').write(html_doc)
print(json.dumps(summary, indent=2))
