#!/usr/bin/env python3
"""One at-a-glance chart and comparison tables, calculated from the JSON files that usage.py and workload.py write.
It answers two questions: is the spend good value for the finished work, and are tokens used sparingly? The habit measures are ratios that do not depend on how much someone uses AI, so they are fair across roles.
The scale points are the author's judgement, not published limits. Standard library only."""
from role_audit import audit
import logging, time, uuid
import argparse, datetime as dt, html, json, os, sys
from evaluate import R, STATE, glance, state

PRICES = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'prices.json'), encoding='utf-8'))
# name: (value that scores 95, 75, 50, 25, 5), how to print it, what it means
MEASURES = {
    'Context per request': ((30e3, 60e3, 100e3, 200e3, 400e3), lambda v: f'{v / 1e3:.0f}k', 'Context sent with an average request'),
    'Context at the start': ((15e3, 30e3, 50e3, 100e3, 200e3), lambda v: f'{v / 1e3:.0f}k', 'Context loaded before work begins'),
    'Input reused from cache': ((98, 95, 90, 75, 50), lambda v: f'{v:.1f}%', 'Input served from cache, which costs far less'),
    'Cost on premium models': ((20, 50, 75, 95, 100), lambda v: f'{v:.0f}%', 'Share of cost on premium models ($20 or more per 1M output tokens)'),
    'Late returns to big sessions': ((0, 1, 3, 6, 10), lambda v: f'{v:.1f}'.replace('.0', ''), 'Returns to a large session after an hour, per 10 sessions'),
}

# Published anchors, Jellyfish: average AI cost per merged change about $18 (Nov 2026); median developer 7-7.5M tokens per change,
# top decile of token users about 69M (Q1 2026). The other points, and the two shares, are judgement.
WORK = {
    'Cost per merged change': ('cost_per_change', (4.5, 9, 18, 40, 89), lambda v: f'${v:.2f}', 'All AI spend divided by merged changes', True),
    'Tokens per merged change': ('tokens_per_change', (2e6, 4e6, 7.5e6, 25e6, 69e6), lambda v: f'{v / 1e6:.1f}M', 'All tokens divided by merged changes', True),
    'Tokens tied to real work': ('linked_pct', (95, 85, 65, 40, 20), lambda v: f'{v:.0f}%', 'Tokens in sessions tied to a merged change, an issue or a review', False),
    'Tokens that led to a merge': ('shipped_pct', (90, 75, 50, 30, 10), lambda v: f'{v:.0f}%', 'Tokens in sessions whose branch was merged in this period', False),
}


def scale(v, points):
    pts = list(zip(points, (95, 75, 50, 25, 5)))
    if points[0] > points[-1]:
        v, pts = -v, [(-p, s) for p, s in pts]
    if v <= pts[0][0]:
        return 95
    for (a, x), (b, y) in zip(pts, pts[1:]):
        if v <= b:
            return round(x + (y - x) * (v - a) / (b - a))
    return 5


def target(m):
    points, show = m
    return ('Lower is better. Good: ' + show(points[1]) + ' or less') if points[0] < points[-1] else ('Higher is better. Good: ' + show(points[1]) + ' or more')


def measure(d):
    t, h = d['total'], d['habits_by_tool'].values()
    inp = t['tokens'] - t['output']
    n = sum(x['sessions'] for x in h)
    starts = [(x['first_request_tokens_median'], x['sessions']) for x in h if x['first_request_tokens_median'] and x['sessions']]
    out = {'Context per request': inp / t['requests'], 'Input reused from cache': 100 * t['cached_input'] / inp if inp else None}
    if starts:
        out['Context at the start'] = sum(a * b for a, b in starts) / sum(b for _, b in starts)
    if t['value'] > 0:
        out['Cost on premium models'] = 100 * sum(m['value'] for k, m in d['by_model'].items() if PRICES.get(k, {}).get('out', 0) >= 20) / t['value']
    if n:
        out['Late returns to big sessions'] = 10 * sum(x['returns_to_large_session_after_1h'] for x in h) / n
    return {k: out[k] for k in MEASURES if out.get(k) is not None}


if __name__ == '__main__':
    os.umask(0o077)
    logging.basicConfig(format='%(message)s', level=logging.INFO)
    started, trace, status = time.monotonic(), uuid.uuid4().hex, 500
    try:
        assert [scale(v, (30e3, 60e3, 100e3, 200e3, 400e3)) for v in (1, 6e4, 15e4, 9e5)] == [95, 75, 38, 5] and scale(90, (98, 95, 90, 75, 50)) == 50
        a = argparse.ArgumentParser(description=__doc__)
        a.add_argument('usage', help='JSON from usage.py'); a.add_argument('--before', help='JSON for an earlier period of the same length')
        a.add_argument('--work', help='JSON from workload.py for the same period and tools'); a.add_argument('--work-before', help='the same for the earlier period')
        a.add_argument('--role', required=True, choices=list(R['disciplines'])); a.add_argument('--title', help='job title to print')
        a.add_argument('--rank', help='JSON from evaluate.py --kind usage for the same role; puts "about top N%%" in the top right corner')
        a.add_argument('--out', required=True, help='writes OUT.html and OUT.svg')
        o = a.parse_args()
        d = json.load(open(o.usage, encoding='utf-8')); b = json.load(open(o.before, encoding='utf-8')) if o.before else None
        if any(x and 'habits_by_tool' not in x for x in (d, b)):
            sys.exit('this JSON was made by an older usage.py; run usage.py again for that period')
        if any(os.path.exists(o.out + e) for e in ('.html', '.svg')):
            sys.exit(f'{o.out}.* exists; choose another name')
        now, old = measure(d), measure(b) if b else {}
        if len(now) < 3:
            sys.exit('not enough usage data for a chart')
        pts = {k: scale(v, MEASURES[k][0]) for k, v in now.items()}
        engineer, role = R['disciplines'][o.role]['engineer'], o.title or R['disciplines'][o.role]['title']
        t, tb = d['total'], b and b['total']
        days = lambda x: max(1, x['active_days'])
        span = lambda x: max(1, (dt.datetime.fromisoformat(x['period'][1]) - dt.datetime.fromisoformat(x['period'][0])).total_seconds() / 86400)
        t['span'] = span(d)
        if b:
            tb['span'] = span(b)
        per = lambda x, n: x / n if n else 0
        claude_only = set(d['by_tool']) == {'claude'}
        rows = [(n, f(t), f(tb) if tb else '-', *pub) for n, f, pub in (
            ('Tokens per active day', lambda x: f"{x['tokens'] / days(x) / 1e6:.1f}M", ('None found', 'None found')),
            ('Tokens per prompt', lambda x: f"{per(x['tokens'], x['prompts']) / 1e6:.1f}M", ('None found', 'None found')),
            ('Cost per prompt', lambda x: f"${per(x['value'], x['prompts']):.2f}", ('None found', 'None found')),
            ('Cost per active day', lambda x: f"${x['value'] / days(x):.0f}", ('Not comparable: several tools' if engineer else 'None found', '-') if not claude_only else ('Developers: $13 average, 90% under $30' if engineer else 'None found', '-' if engineer else 'Developers: $13 average, 90% under $30. Not a fair yardstick here')),
            ('Cost per month (30 days)', lambda x: f"${x['value'] / x['span'] * 30:,.0f}", ('Developers: $52 median, $691 at the 90th percentile (Jellyfish, Q1 2026)' if engineer else 'None found', 'Whole companies: $16 per employee at the median; the top 10% of companies start at $361 (Ramp, Oct 2026)')))]
        esc = html.escape
        table = lambda items: ('<table class="dense"><tr><th>Measure</th><th class="n">You</th><th class="n">Before</th><th>Result</th><th>What it means</th></tr>'
                               + ''.join(f'<tr><td>{n}</td><td class="n">{y}</td><td class="n">{z}</td><td>{r}</td><td>{t}</td></tr>' for n, y, z, r, t in items) + '</table>')
        word = lambda v: STATE[state(v)][0]
        row = lambda k, v, prev, m: (k, m[1](v), target(m), scale(v, m[0]), None if prev is None else scale(prev, m[0]))
        saving = [row(k, v, old.get(k), MEASURES[k][:2]) for k, v in now.items()]
        habits = [(k, MEASURES[k][1](v), MEASURES[k][1](old[k]) if k in old else '-', word(pts[k]), MEASURES[k][2]) for k, v in now.items()]
        amounts = ('<div style="break-inside:avoid"><h3>How much you use, next to your own role</h3><table class="dense"><tr><th>Measure</th><th class="n">You</th><th class="n">Before</th><th>Published, same role</th><th>Published, other roles</th></tr>'
                   + ''.join(f'<tr><td>{n}</td><td class="n">{y}</td><td class="n">{z}</td><td>{esc(p)}</td><td>{esc(q)}</td></tr>' for n, y, z, p, q in rows) + '</table></div>'
                   '<p class="note">Amounts are never scored. Writing code with agents uses far more tokens than design or planning, so more or less is not better or worse. The company figure divides by all staff, so it is not what one person typically spends.</p>')
        value, use_rows, says, work_html, lines = None, [], 'Finished work was not checked, so this cannot say whether the spend is good value.', '', []
        if o.work:
            w = json.load(open(o.work, encoding='utf-8')); wb = json.load(open(o.work_before, encoding='utf-8')) if o.work_before else {}
            for x, u in ((w, d), (wb, b)):
                if x and (not u or [z[:16] for z in x['period']] != [z[:16] for z in u['period']] or abs(x['tokens'] / u['total']['tokens'] - 1) > .03):
                    sys.exit('the workload and usage files must cover the same period and the same tools')
            use = {k: m for k, m in WORK.items() if w[m[0]] is not None and (engineer or not m[4])}  # cost anchors are for merged code changes only
            wp = {k: scale(w[m[0]], m[1]) for k, m in use.items()}
            for k, m in use.items():
                r = row(k, w[m[0]], wb.get(m[0]), m[1:3])
                (saving.insert(0, r) if k == 'Tokens per merged change' else use_rows.append(r))
            cost, linked = w['cost_per_change'], w['linked_pct']
            if not w['changes']:
                says = 'No finished work was found, so this cannot say whether the spend is reasonable.'
            elif not engineer:
                says = f"${cost:.2f} per finished task. No published figure exists for this role, so compare it only with your own earlier period."
            elif linked is not None and linked < 65:
                says = f'${cost:.2f} per merged change, but only {linked:.0f}% of tokens can be tied to work items. Look at the rest before judging.'
            elif cost <= 18:
                says = f'The spend looks reasonable for the work delivered: ${cost:.2f} per merged change against a published average of about $18.'
            else:
                says = f'${cost:.2f} per merged change is above the published average of about $18. Check whether the work was unusually hard before calling it too much.'
            if engineer and w['changes']:  # $18 is the published average, $40 is about twice that
                value = 'good' if cost <= 18 and linked is not None and linked >= 65 else 'ok' if cost <= 40 else 'bad'
            money = lambda v: '-' if v is None else f'${v:,.2f}'
            counts = [('Merged changes', 'changes', str), ('Work items (changes for one task count once)', 'work_items', str), ('Assigned issues closed', 'issues_closed', str), ('Cost per work item', 'cost_per_item', money)]
            noun = 'Finished tasks' if w['source'] == 'csv' else None
            if noun:
                counts[0] = (noun, 'changes', str); counts.pop(2)
            work_html = ('<h3>Spend against finished work</h3>'
                     + table([(k, m[2](w[m[0]]), m[2](wb[m[0]]) if wb.get(m[0]) is not None else '-', word(wp[k]), m[3]) for k, m in use.items()]
                             + [(n, f(w[k]), f(wb[k]) if k in wb else '-', '-', 'Shown, not judged') for n, k, f in counts]) +
                     '<div style="break-inside:avoid"><h3>Week by week</h3><table class="dense"><tr><th>Week from</th><th class="n">Tokens</th><th class="n">Cost</th><th class="n">Finished</th><th class="n">Work items</th><th class="n">Issues closed</th><th class="n">Cost per finished change</th></tr>'
                     + ''.join(f"<tr><td>{k}</td><td class=\"n\">{x['tokens'] / 1e6:.0f}M</td><td class=\"n\">${x['value']:.0f}</td><td class=\"n\">{x['changes']}</td><td class=\"n\">{x['items']}</td><td class=\"n\">{x['issues']}</td><td class=\"n\">{money(x['value'] / x['changes'] if x['changes'] else None)}</td></tr>" for k, x in w['weeks'].items()) + '</table></div>'
                     '<p class="note">This shows cost against finished work, not how valuable, hard or good the work was. Changes differ in size, and splitting work into more changes lowers the cost per change, so read it with the cost per work item. Work that never merges, such as research and reviews, still costs tokens.'
                     + (' Published: Jellyfish, average AI cost per merged change, Nov 2026; tokens per change, Q1 2026.' if engineer else '') + '</p>')
            lines = ['', 'Workload: ' + says] + [f'  {k}: {m[2](w[m[0]])}' + (f' (before {m[2](wb[m[0]])})' if wb.get(m[0]) is not None else '') + f' -> {word(wp[k])}' for k, m in use.items()] + [f'  {n}: {f(w[k])}' + (f' (before {f(wb[k])})' if k in wb else '') for n, k, f in counts]
            if w['unpriced_models']:
                lines.append('  Cost is partial, no price for: ' + ', '.join(w['unpriced_models']))
        # tokens saved: the plain average of the rows in that group
        thrift = state(sum(r[3] for r in saving) / len(saving))
        headline = {'good': 'Good value for the work', 'ok': 'Fair value for the work', 'bad': 'Costly for the work', None: 'Value not known'}[value] + {'good': ', and light on tokens', 'ok': ', could be lighter on tokens', 'bad': ', but heavy on tokens' if value in ('good', 'ok') else ', and heavy on tokens'}[thrift]
        good = lambda r: f' ({sum(x[3] >= 75 for x in r)} of {len(r)} good)'
        rank = None
        if o.rank:
            r = json.load(open(o.rank, encoding='utf-8'))
            if r.get('kind') != 'usage' or r['role'] != o.role:
                sys.exit('--rank needs the JSON of evaluate.py --kind usage for the same role')
            rank = (r['total'], r['title'])
        svg = glance(headline, [('Is the spend good value for the work?', value, {'good': 'Yes', 'ok': 'Partly', 'bad': 'No', None: 'Cannot tell'}[value] + (good(use_rows) if value else ''), use_rows if value else []),
                                ('Are tokens used sparingly?', thrift, {'good': 'Yes', 'ok': 'Partly', 'bad': 'Not yet'}[thrift] + good(saving), saving)], bool(b), rank)
        body = (f'<h2 class="pb">Token use at a glance</h2><div style="width:165mm;margin:0 auto">{svg}</div><p class="note">Compared for: {esc(role)}. {esc(says)} Green, yellow and red limits are judgement, except that yellow starts at the published figure for cost and tokens per merged change.' + (' The rank in the corner is a guess and covers all seven usage areas, not only this chart.' if rank else '') + '</p>'
                f'<h2 class="pb">The numbers behind it</h2>{work_html}<div style="break-inside:avoid"><h3>How tokens are used</h3>{table(habits)}</div>{amounts}')
        for ext, text in (('.html', body), ('.svg', svg)):
            with open(o.out + ext, 'x', encoding='utf-8') as f:
                f.write(text)
        print(f'{role}\n{headline}\n')
        for k, v in now.items():
            print(f'  {k}: {MEASURES[k][1](v)}' + (f' (before {MEASURES[k][1](old[k])})' if k in old else '') + f' -> {word(pts[k])}')
        for r in rows:
            print('  ' + ' | '.join(r))
        if d.get('unpriced_model_tokens'):
            print('  Cost is partial, no price for: ' + ', '.join(d['unpriced_model_tokens']))
        print('\n'.join(lines))

        status = 200
    except SystemExit as exc:
        status = 400 if exc.code else 200
        raise
    finally:
        audit(__file__, status, started, trace)
