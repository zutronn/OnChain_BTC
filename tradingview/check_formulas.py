"""Check the TradingView Lite formulas: the same maths in Python on Bitstamp daily closes, compared day by day with the site's archive flags."""
import csv, glob, numpy as np, pandas as pd
bs = pd.read_csv('/home/claude/ocz/verify/ext/bitstamp_daily.csv', parse_dates=['day']).set_index('day')
p = bs['close'].astype(float).asfreq('D').ffill(); idx = p.index
may = p / p.rolling(200).mean(); y2 = p / p.rolling(730).mean()
roi = (p / p.shift(365) - 1) * 100
lo = roi.rolling(1461).quantile(0.025); hi = roi.rolling(1461).quantile(0.975)      # Pine needs the full window
age = pd.Series((idx - pd.Timestamp('2009-01-03')).days.astype(float), index=idx)
ahr = (p / np.exp(np.log(p).rolling(200).mean())) * (p / (10 ** (5.84 * np.log10(age) - 17.01)))
w200 = p / p.rolling(1400).mean()
pi = p.rolling(111).mean() / (2 * p.rolling(350).mean())
cross = (pi > 1) & (pi.shift(1) <= 1)
since = pd.Series(np.nan, index=idx); last = None
for i, c in enumerate(cross.values):
    if c: last = i
    since.iloc[i] = 999 if last is None else i - last
K = [2.9, 2.886, 2.872, 2.859, 2.845, 2.8295, 2.815, 2.801, 2.788, 2.775]; Cc = [1400, 1375, 1350, 1320, 1293, 1275, 1250, 1225, 1200, 1175]
n = pd.Series((idx - pd.Timestamp('2012-01-01')).days.astype(float), index=idx)
band = pd.Series(9.0, index=idx)
for i in range(8, -1, -1):
    a = 10 ** (K[i] * np.log(n.clip(lower=0) + Cc[i]) - 19.463); b = 10 ** (K[i + 1] * np.log(n.clip(lower=0) + Cc[i + 1]) - 19.463)
    band[p > np.sqrt(a * b)] = i
mine = {'mayer': (may < 0.8, may > 2.4, may), 'ma2y': (y2 < 1, y2 > 5, y2), 'roi1y': (roi <= lo, roi >= hi, lo), 'rainbow': (band >= 7, band <= 1, band),
        'ahr999': (ahr < 0.45, None, ahr), 'wma200': (w200 < 1, None, w200), 'pi': (None, since < 7, pi)}
arc = pd.concat([pd.read_csv(f, parse_dates=['day']) for f in sorted(glob.glob('/home/claude/ocz/verify/arc/indicators-20*.csv'))])
arc = arc[arc.key.isin(mine)]
print('key       days   under: same / differ   over: same / differ')
tot = [0, 0]
U = pd.Series(0, index=idx); O = pd.Series(0, index=idx); Ua = None
for k, (u, o, ready) in mine.items():
    a = arc[arc.key == k].set_index('day'); days = a.index.intersection(ready.dropna().index); days = days[days >= '2016-01-01']
    out = [k.ljust(9), str(len(days)).rjust(5)]
    for mine_flag, col in ((u, 'undervalued'), (o, 'overheated')):
        if mine_flag is None: out.append('        -'); continue
        d = (mine_flag.reindex(days).astype(int) != a.loc[days, col].astype(int)).sum(); out.append(f'{len(days) - d:6d} / {d:<5d}'); tot[0] += len(days); tot[1] += int(d)
    print('  '.join(out))
print(f'flag-days compared {tot[0]}, different {tot[1]} ({100 * tot[1] / tot[0]:.2f}%)  [2016-01-01 to {arc.day.max().date()}; price source differs: exchange close here, on-chain price in the archive]')
last = idx[-1]
print('latest', last.date(), '| mayer %.3f ma2y %.3f roi %.1f band %d ahr %.3f w200 %.3f pi %.3f' % (may[last], y2[last], roi[last], band[last], ahr[last], w200[last], pi[last]),
      '| U', int(sum(bool(m[0][last]) for m in mine.values() if m[0] is not None)), 'of 6 | O', int(sum(bool(m[1][last]) for m in mine.values() if m[1] is not None)), 'of 5')
