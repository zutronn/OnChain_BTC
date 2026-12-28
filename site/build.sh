#!/bin/sh
# Builds the website folder (dist/). The page reads its data from the repo's "data" branch,
# so this only runs when the page itself changes.
set -e
rm -rf dist && mkdir -p dist
DATA_BASE="${DATA_BASE:-https://raw.githubusercontent.com/zutronn/onchain_btc/data/}"
sed "s#<meta name=\"color-scheme\" content=\"light dark\">#<meta name=\"color-scheme\" content=\"light dark\">\n<meta name=\"data-base\" content=\"${DATA_BASE}\">#" site/index.html > dist/index.html
grep -q 'name="data-base"' dist/index.html
cp site/_headers dist/_headers
# shared "Today's consensus" code: the page loads it; the edge functions import the same file from site/lib
cp site/lib/today-core.js dist/today-core.js
cp site/privacy.html dist/privacy.html
cp site/terms.html dist/terms.html
cp site/backtest.html dist/backtest.html
cp site/exchanges.html dist/exchanges.html
cp site/risk-radar.html dist/risk-radar.html
cp site/robots.txt dist/robots.txt
cp site/sitemap.xml dist/sitemap.xml
