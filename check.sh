#!/bin/bash
# Stage 2: open every apply link (follow redirects like a click), record where it LANDS.
cd "$(dirname "$0")"
UA="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"

echo -e "apply_url\tstatus_code\tfinal_url\tredirect_count\tbody_size\texit_code" > fetch_raw.tsv

fetch_one() {
  url="$1"
  hash=$(echo -n "$url" | md5sum | awk '{print $1}')
  out=$(curl -sL -w "%{http_code}\t%{url_effective}\t%{num_redirects}\t%{size_download}" \
        -o "body_$hash.html" -A "$UA" --max-time 22 --max-redirs 10 "$url")
  echo -e "$url\t$out\t$?" >> fetch_raw.tsv.part
}
export UA
export -f fetch_one

tail -n +2 jobs_apply.tsv | cut -f4 | grep -v '^NONE$' | sort -u > urls_to_check.txt
wc -l < urls_to_check.txt | xargs echo "checking apply links:"
: > fetch_raw.tsv.part
xargs -P 8 -I{} bash -c 'fetch_one "$@"' _ {} < urls_to_check.txt
sort urls_to_check.txt > /dev/null  # no-op keeps shellcheck quiet
cat fetch_raw.tsv.part >> fetch_raw.tsv && rm fetch_raw.tsv.part
wc -l fetch_raw.tsv
