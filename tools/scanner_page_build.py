#!/usr/bin/env python3
"""Build the Scanner page (v2) from Project E's own daily reports. Usage: python3 -I build.py <reports_dir> <meta.json> <v41.md> <template.html> <out.html>
Tolerant of E2's changing report layout: columns are read by name, missing ones are skipped, and how long a flag has lasted is counted here from the archive."""
import glob, json, os, re, sys
src, meta_p, v41_p, tpl_p, out_p = sys.argv[1:6]
PIPE = '\u0001'
def cells(line): return [c.strip().replace(PIPE, '|') for c in line.strip().replace('\\|', PIPE).strip('|').split('|')]
def table(lines, start, stop):
    i = start
    while i < stop and not lines[i].startswith('|'): i += 1
    if i >= stop: return [], []
    head = cells(lines[i]); rows = []; i += 2
    while i < len(lines) and lines[i].startswith('|'):
        c = cells(lines[i]); rows.append(dict(zip(head, c + [''] * (len(head) - len(c))))); i += 1
    return head, rows
def load(p):
    text = open(p, encoding='utf-8', errors='replace').read()
    m = re.search(r'^# .*?(\d{4}-\d{2}-\d{2})', text, re.M)
    if not m: return None
    lines = text.split('\n'); idx = {}
    for i, l in enumerate(lines):
        mm = re.match(r'^## (\d+)\. ', l)
        if mm: idx[int(mm.group(1))] = i
    order = sorted(idx.values()) + [len(lines)]
    end = lambda k: order[order.index(idx[k]) + 1]
    head, flags = table(lines, idx[1], end(1)) if 1 in idx else ([], [])
    return {'day': m.group(1), 'lines': lines, 'idx': idx, 'end': end, 'head': head, 'flags': flags}
SEV = lambda s: 3 if 'CRIT' in s.upper() else 2 if 'NOTABLE' in s.upper() else 1
def key(r):
    t = r.get('Signal', '').split(' — ')[0]
    t = re.sub(r'[-+−]?\$?\d[\d,]*\.?\d*\s*(%|[BMK]\b|bn|h\b|d\b|w/w|/yr)?', '', t)
    return (r.get('Module', '') + '|' + re.sub(r'\s+', ' ', t).strip(' :—-').lower())
days = [d for d in (load(p) for p in sorted(glob.glob(os.path.join(src, '*')))) if d]
days.sort(key=lambda d: d['day']); D = days[-1]
seen = [set(key(r) for r in d['flags']) for d in days]
def persistence(k):
    n30 = sum(1 for s in seen if k in s); n7 = sum(1 for s in seen[-7:] if k in s)
    streak = 0
    for s in reversed(seen):
        if k in s: streak += 1
        else: break
    first = next(d['day'] for d, s in zip(days, seen) if k in s)
    return {'n30': n30, 'n7': n7, 'streak': streak, 'first': first}
def num(s):
    return re.sub(r'\d+\.\d{5,}', lambda m: ('%.4f' % float(m.group(0))).rstrip('0').rstrip('.'), s)
flags = []
for r in D['flags']:
    sig = num(r.get('Signal', '')).replace(' (None)', ''); title, _, detail = sig.partition(' — ')
    mv = r.get('Metric = value', ''); mm = re.match(r'`?([^`=]+)`?\s*=\s*(.+)', mv)
    url = re.search(r'\((https?://[^)]+)\)', r.get('Source', ''))
    f = {'id': r.get('ID', ''), 'sev': SEV(r.get('Sev', '')), 'kind': r.get('Type', ''), 'module': r.get('Module', ''), 'title': title, 'detail': detail,
         'metric': mm.group(1).strip() if mm else mv, 'value': mm.group(2).strip() if mm else '', 'threshold': r.get('Threshold', '').replace('\\', ''),
         'source': url.group(1) if url else '', 'e2_first': r.get('First seen (streak)', ''), 'e2_status': r.get('Status', '')}
    f.update(persistence(key(r))); flags.append(f)
hist = []
for d in days:
    c = {1: 0, 2: 0, 3: 0}
    for r in d['flags']: c[SEV(r.get('Sev', ''))] += 1
    hist.append({'day': d['day'], 'crit': c[3], 'notable': c[2], 'watch': c[1]})
lines, idx = D['lines'], D['idx']
read, verdict, prices = [], '', ''
if 0 in idx:
    _, rows = table(lines, idx[0], D['end'](0))
    for r in rows:
        k = {x.lower(): v for x, v in r.items()}
        read.append({'signal': next((v for x, v in k.items() if x.startswith('signal')), ''), 'why': next((v for x, v in k.items() if x.startswith('why')), ''),
                     'trigger': next((v for x, v in k.items() if x.startswith('trigger')), '')})
    for l in lines[idx[0]:D['end'](0)]:
        if l.startswith('**Regime verdict:**'): verdict = l.split(':**', 1)[1].strip()
        if l.startswith('**Prices'): prices = re.sub(r'\*\*', '', l)
strip = lambda s: re.sub(r'\*\*|`', '', s)
head = next((l for l in lines[:12] if 'Data snapshot' in l), '')
errs = re.search(r'Source errors:\*\*\s*(\d+)', head)
meta = json.load(open(meta_p))
v41 = open(v41_p, encoding='utf-8').read(); j = re.search(r'```json\s*(\{.*?\})\s*```', v41, re.S)
sig = json.loads(j.group(1)) if j else {}
data = {'day': D['day'], 'snapshot': meta.get('snapshot_hkt', ''), 'fact_check': meta.get('fact_check', ''), 'official': meta.get('official'), 'errors': int(errs.group(1)) if errs else None,
        'verdict': strip(verdict), 'prices': strip(prices), 'read': [{k: strip(v) for k, v in r.items()} for r in read], 'flags': flags, 'history': hist,
        'days': len(days), 'from': days[0]['day'], 'e2_cols': D['head'], 'signals': sig.get('signals', []), 'v41_cutoff': sig.get('cutoff_hkt', '')}
blob = json.dumps(data, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')
open(out_p, 'w', encoding='utf-8').write(open(tpl_p, encoding='utf-8').read().replace('__DATA__', blob))
json.dump(data, open(os.path.splitext(out_p)[0] + '.json', 'w'), ensure_ascii=False, indent=1)
import collections
print('day', D['day'], '| flags', len(flags), collections.Counter(f['sev'] for f in flags), '| new today', sum(1 for f in flags if f['streak'] == 1 and f['n30'] == 1), '| 7+ day streak', sum(1 for f in flags if f['streak'] >= 7))
print('read', len(read), '| verdict', verdict[:90], '| signals', [(s['asset'], s['prob']) for s in data['signals']], '| errors', data['errors'], '| fact', data['fact_check'])
for f in flags[:3]: print(' ', f['id'], f['sev'], f['module'], '|', f['title'][:50], '|', f['metric'], '=', f['value'], '|', f['threshold'], '| streak', f['streak'], 'n7', f['n7'], 'n30', f['n30'], f['first'])
print('thresholds sample', [f['threshold'] for f in flags[:6]])
print('llama share', sum(1 for f in flags if 'llama' in f['source']), 'of', len(flags), '| hosts', sorted({re.sub(r'^https?://([^/]+).*', r'\1', f['source']) for f in flags}))
