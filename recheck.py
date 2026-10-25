import os, csv
from curl_cffi import requests

os.chdir(os.path.dirname(os.path.abspath(__file__)))
recheck_codes = ['000', '402', '403', '405', '406', '429', '501', '503']

rows = []
with open('fetch_raw.tsv', 'r') as f:
    reader = csv.DictReader(f, delimiter='\t')
    for row in reader:
        if row['status_code'] in recheck_codes or row['exit_code'] != '0':
            try:
                r = requests.get(row['apply_url'], impersonate='chrome', timeout=22, allow_redirects=True)
                row['status_code'] = str(r.status_code)
                row['final_url'] = r.url
                row['redirect_count'] = str(len(r.history))
                row['body_size'] = str(len(r.content))
                row['exit_code'] = '0'
                import hashlib
                h = hashlib.md5(row['apply_url'].encode()).hexdigest()
                with open(f"body_{h}.html", 'wb') as bf:
                    bf.write(r.content)
            except Exception as e:
                pass
        rows.append(row)

with open('fetch_raw.tsv', 'w', newline='') as f:
    writer = csv.DictWriter(f, fieldnames=['apply_url', 'status_code', 'final_url', 'redirect_count', 'body_size', 'exit_code'], delimiter='\t')
    writer.writeheader()
    writer.writerows(rows)
