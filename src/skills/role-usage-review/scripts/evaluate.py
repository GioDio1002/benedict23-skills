#!/usr/bin/env python3
"""Weigh scores for a role and level, then write a radar chart, "top N%" labels and published comparisons. Standard library only.
"Published" ranks come from a source. "Guess" ranks come from the fixed SCALE below, which is a judgement."""
from role_audit import audit
import logging, time, uuid
import argparse, html, json, math, os, sys

# score -> top N%. Fixed so that results can be compared over time. Not a statistic.
SCALE = [(0, 95), (40, 65), (50, 50), (60, 35), (70, 23), (75, 17), (85, 10), (95, 5), (100, 5)]


def guess(score):
    for (a, x), (b, y) in zip(SCALE, SCALE[1:]):
        if score <= b:
            return max(5, 5 * round((x + (y - x) * (score - a) / (b - a)) / 5))


def band(v, limits, higher=False):
    """limits: borders of the top 10%, 30% and 60% groups"""
    for lim, name in zip(limits, ('Top 10%', 'Top 10-30%', 'Top 30-60%')):
        if v >= lim if higher else v <= lim:
            return name
    return 'Bottom 40%'


def badge(rank, right):
    """Top-right corner of a chart. rank: (total or None, role and level)"""
    if not rank:
        return ''
    total, who = rank
    big = 'No rank' if total is None else f'About top {guess(total)}%'
    small = f'too little evidence, {who}' if total is None else f'at {who} level (guess)'
    return (f'<text x="{right}" y="28" text-anchor="end" font-size="20" font-weight="700" fill="#1f5fae">{big}</text>'
            f'<text x="{right}" y="45" text-anchor="end" font-size="11.5" fill="#555">{html.escape(small)}</text>')


def radar(areas, ref='Typical for this role and level (50)', before=None, rank=None):
    w, h, cx, cy, r = 740, 420, 370, 212, 135
    pt = lambda i, v: (cx + r * v / 100 * math.sin(2 * math.pi * i / len(areas)), cy - r * v / 100 * math.cos(2 * math.pi * i / len(areas)))
    poly = lambda vs: ' '.join('%.1f,%.1f' % pt(i, v) for i, v in enumerate(vs))
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="100%" font-family="Helvetica Neue,Arial,sans-serif" role="img" aria-label="Radar chart of area scores">',
         f'<rect width="{w}" height="{h}" fill="#fff"/>', badge(rank, w - 12)]
    for v in (25, 50, 75, 100):
        line = 'stroke="#666" stroke-width="1.5" stroke-dasharray="5 4"' if v == 50 else 'stroke="#dcdfe3"'
        s.append(f'<polygon points="{poly([v] * len(areas))}" fill="none" {line}/>')
    for i in range(len(areas)):
        x, y = pt(i, 100)
        s.append(f'<line x1="{cx}" y1="{cy}" x2="{x:.1f}" y2="{y:.1f}" stroke="#dcdfe3"/>')
    if before:
        s.append(f'<polygon points="{poly(before)}" fill="none" stroke="#c2570c" stroke-width="2"/>')
    s.append(f'<polygon points="{poly([a[1] for a in areas])}" fill="#2a78d6" fill-opacity=".18" stroke="#2a78d6" stroke-width="2"/>')
    for i, (name, v, rank) in enumerate(areas):
        x, y = pt(i, v)
        s.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="#2a78d6" stroke="#fff" stroke-width="2"/>')
        x, y = pt(i, 114)
        side = math.sin(2 * math.pi * i / len(areas))
        anchor = 'middle' if abs(side) < .1 else 'start' if side > 0 else 'end'
        y += -12 if abs(side) < .1 and y < cy else 0
        s.append(f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" font-size="13" font-weight="700" fill="#191919">{html.escape(name)}</text>'
                 f'<text x="{x:.1f}" y="{y + 16:.1f}" text-anchor="{anchor}" font-size="12" fill="#555">{v:g} · {html.escape(rank)}</text>')
    s.append(f'<line x1="150" y1="{h - 14}" x2="174" y2="{h - 14}" stroke="#2a78d6" stroke-width="3"/><text x="180" y="{h - 10}" font-size="12" fill="#555">You (0-100)</text>'
             f'<line x1="300" y1="{h - 14}" x2="324" y2="{h - 14}" stroke="#666" stroke-width="1.5" stroke-dasharray="5 4"/><text x="330" y="{h - 10}" font-size="12" fill="#555">{html.escape(ref)}</text>'
             + (f'<line x1="20" y1="{h - 14}" x2="44" y2="{h - 14}" stroke="#c2570c" stroke-width="3"/><text x="50" y="{h - 10}" font-size="12" fill="#555">You before</text>' if before else '') + '</svg>')
    return ''.join(s)



STATE = {'good': ('Good', '#d5ecd9', '#1b7a35', '&#10003;'), 'ok': ('OK', '#fbeab8', '#8a5a00', '~'), 'bad': ('Needs work', '#f8d6d2', '#b3261e', '!'), None: ('Not known', '#e6e8eb', '#555', '?')}
state = lambda v: 'good' if v >= 75 else 'ok' if v >= 50 else 'bad'


def glance(headline, groups, before=False, rank=None):
    """Bars on which right and green always mean good. groups: (question, state, answer, rows); row: (name, value text, target text, score, earlier score or None)."""
    x0, zone, y, e = 392, 80, 84, html.escape
    at = lambda v: x0 + zone * (v / 50 if v < 50 else 1 + (v - 50) / 25 if v < 75 else 2 + (v - 75) / 25)
    s = [f'<text x="20" y="36" font-size="21" font-weight="700" fill="#191919">{e(headline)}</text>', badge(rank, 740)]
    for question, st, answer, rows in groups:
        _, pale, dark, icon = STATE[st]
        s.append(f'<rect x="20" y="{y - 24}" width="720" height="36" rx="6" fill="{pale}"/><text x="32" y="{y}" font-size="15" font-weight="700" fill="#191919">{e(question)}</text>'
                 f'<text x="728" y="{y}" text-anchor="end" font-size="15" font-weight="700" fill="{dark}">{icon} {e(answer)}</text>')
        y += 40
        for name, value, target, v, old in rows:
            word, _, dark, icon = STATE[state(v)]
            s.append(f'<text x="32" y="{y}" font-size="13.5" font-weight="700" fill="#191919">{e(name)}</text><text x="32" y="{y + 16}" font-size="11.5" fill="#555">{e(target)}</text>'
                     f'<text x="376" y="{y + 7}" text-anchor="end" font-size="17" font-weight="700" fill="#191919">{e(value)}</text>')
            for i, k in enumerate(('bad', 'ok', 'good')):
                s.append(f'<rect x="{x0 + i * zone}" y="{y - 5}" width="{zone - 2}" height="14" fill="{STATE[k][1]}"/>')
            if old is not None:
                s.append(f'<circle cx="{at(old):.1f}" cy="{y + 2}" r="6" fill="#fff" stroke="#777" stroke-width="2"/>')
            s.append(f'<circle cx="{at(v):.1f}" cy="{y + 2}" r="8" fill="{dark}" stroke="#fff" stroke-width="2"/><text x="648" y="{y + 7}" font-size="13" font-weight="700" fill="{dark}">{icon} {word}</text>')
            y += 42
        y += 18
    s.append(f'<circle cx="40" cy="{y - 4}" r="7" fill="#555"/><text x="53" y="{y}" font-size="12" fill="#555">You now</text>'
             + (f'<circle cx="126" cy="{y - 4}" r="6" fill="#fff" stroke="#777" stroke-width="2"/><text x="138" y="{y}" font-size="12" fill="#555">You before</text>' if before else '')
             + f'<text x="{x0}" y="{y}" font-size="12" fill="#555">Further right is always better</text>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 760 {y + 16}" width="100%" font-family="Helvetica Neue,Arial,sans-serif" role="img" aria-label="{e(headline)}">'
            f'<rect width="760" height="{y + 16}" fill="#fff"/>' + ''.join(s) + '</svg>')


R = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'roles.json'), encoding='utf-8'))


def weights(kind, role, level):
    if kind == 'usage':
        return R['usage']['areas'], dict(R['usage']['weights'])
    f = R['levels'][level]['factors']
    w = {k: v * f.get(k, 1) for k, v in R['disciplines'][role]['weights'].items()}
    return R['areas'], {k: round(100 * v / sum(w.values()), 1) for k, v in w.items()}


def published(o, engineer):
    out = []
    if o.spend is not None:
        out.append(('Daily usage (spend)', f'${o.spend:.0f} per active day', 'Not ranked: no figure for this role' if not engineer else 'Top 10%' if o.spend >= 30 else 'Above average, not top 10%' if o.spend > 13 else 'Average or below',
                    'Claude Code only. Developers average $13 and 90% stay under $30' + ('. High spend is not a skill' if engineer else ', which is not a fair yardstick for this role'), 'Claude Code costs page'))
    if o.actions is not None:
        out.append(('Work handed to AI', f'{o.actions:g} actions per prompt', 'Above average' if o.actions > 11 else 'About average' if o.actions >= 9 else 'Below average',
                    'Claude Code only, all roles together. Average is about 10; no percentile published', 'Anthropic, 2026'))
    if (o.merged, o.rewrite, o.size) != (None,) * 3 and not engineer:
        sys.exit('--merged, --rewrite and --size are engineering benchmarks; leave them out for this role')
    if o.merged is not None:
        out.append(('Output', f'{o.merged:g} merged changes a week', band(o.merged, (2.6, 1.9, 1.3), True), 'Compares company averages for all developers, not people or levels', 'LinearB, Feb-May 2026'))
    if o.rewrite is not None:
        out.append(('Recent code rewritten', f'{o.rewrite:g}%', band(o.rewrite, (3, 5.5, 8)), 'Estimate from Git; compares organizations', 'LinearB 2026'))
    if o.size is not None:
        out.append(('Size of larger changes', f'{o.size:g} lines', band(o.size, (99, 155, 228)), 'Smaller ranks higher; compares organizations', 'LinearB 2026'))
    return out


if __name__ == '__main__':
    os.umask(0o077)
    logging.basicConfig(format='%(message)s', level=logging.INFO)
    started, trace, status = time.monotonic(), uuid.uuid4().hex, 500
    try:
        assert [guess(s) for s in (50, 68, 75, 100)] == [50, 25, 15, 5] and band(7.6, (3, 5, 8)) == 'Top 30-60%'
        a = argparse.ArgumentParser(description=__doc__)
        a.add_argument('--kind', choices=('ability', 'usage'), default='ability')
        a.add_argument('--role', required=True, choices=list(R['disciplines'])); a.add_argument('--level', required=True, choices=list(R['levels']))
        a.add_argument('--title', help='exact job title to print, when it differs from the role')
        a.add_argument('--score', action='append', default=[], metavar='AREA=SCORE:EVIDENCE', help='0-100; evidence is measured, shown or stated. Leave out all scores to list areas and weights')
        a.add_argument('--spend', type=float, help='Claude Code only: US$ per active day at list price')
        a.add_argument('--actions', type=float, help='Claude Code only: mean actions per prompt')
        a.add_argument('--merged', type=float, help='engineers: merged changes per week, not plain commits')
        a.add_argument('--rewrite', type=float, help='engineers: %% of changed code under 21 days old'); a.add_argument('--size', type=float, help='engineers: 75th percentile change size, lines')
        a.add_argument('--out', help='writes OUT.html (report section), OUT.svg and OUT.json')
        o = a.parse_args()
        disc, lev = R['disciplines'][o.role], R['levels'][o.level]
        who = o.title or f"{lev['title']} {disc['title'] if disc['title'][:2] == 'AI' else disc['title'][0].lower() + disc['title'][1:]}"
        names, w = weights(o.kind, o.role, o.level)
        tags = {'all', o.level, o.role} | ({'engineer'} if disc['engineer'] else set())
        context = [c for c in R['context'] if tags & set(c['for'])]
        if not o.score:
            print(f"{who}\nExpected: {lev['expect']}\nCraft means: {disc['craft']}\nDelivery means: {disc['delivery']}\n\nArea (key): weight")
            print('\n'.join(f'  {names[k]} ({k}): {v:g}%' for k, v in w.items()))
            print('\nPublished context for this role:' + ''.join(f"\n  - {c['text']}. {c['note']}. {c['source']}" for c in context))
            sys.exit()
        got, why, stated = {}, {}, []
        for x in o.score:
            try:
                k, rest = x.split('=', 1); v, e = rest.split(':', 1); v = float(v)
            except ValueError:
                sys.exit(f'{x}: write AREA=SCORE:EVIDENCE, for example craft=62:measured')
            if k not in w or e not in ('measured', 'shown', 'stated') or not 0 <= v <= 100 or k in got or k in stated:
                sys.exit(f"{x}: use each area once ({', '.join(w)}), a score of 0-100, and measured, shown or stated")
            if e == 'stated':
                stated.append(k)  # a claim without anything to look at is not scored
            else:
                got[k], why[k] = v, e
        if len(got) < 3:
            sys.exit('at least 3 areas need evidence for a chart')
        cover = sum(w[k] for k in got) / sum(w.values()) * 100
        total = sum(w[k] * got[k] for k in got) / sum(w[k] for k in got) if cover >= 60 else None
        missing = [names[k] for k in w if k not in got]
        pub = published(o, disc['engineer'])
        if total is None:
            head = 'No total score or overall rank'
            sub = f'Only {cover:.0f}% of what matters for this role could be checked; 60% is needed.'
        else:
            head = f"{total:.0f} out of 100{' (partial)' if missing else ''}, about top {guess(total)}% (guess)"
            sub = f'Compared with a typical {who} who regularly uses AI tools. {cover:.0f}% of the weight for this role could be checked.'
        if o.kind == 'usage':
            svg = glance('How you use AI', [('Overall', None if total is None else state(total), 'Not enough evidence' if total is None else f'{total:.0f} out of 100',
                         [(names[k], f'{got[k]:g}', f'about top {guess(got[k])}% (guess)', got[k], None) for k in w if k in got])], rank=(total, who))
        else:
            svg = radar([(names[k], got[k], f'about top {guess(got[k])}%') for k in w if k in got], rank=(total, who))
        esc = html.escape
        row = lambda *c: '<tr>' + ''.join(f'<td>{x}</td>' for x in c) + '</tr>'
        body = (f'<h2 class="pb">Where you rank</h2><p class="lead"><b>{esc(head)}</b>. {esc(sub)}</p><p class="note">Ranks marked "about" are an AI\'s guess from a fixed scale, not statistics: nobody publishes a ranking of individual people.</p>'
                f'<div style="width:150mm;margin:0 auto">{svg}</div><table class="dense"><tr><th>Area</th><th class="n">Weight</th><th class="n">Score</th><th>Rank (guess)</th><th>Evidence</th></tr>'
                + ''.join(f'<tr><td>{esc(names[k])}</td><td class="n">{w[k]:g}%</td><td class="n">{format(got[k], "g") if k in got else "-"}</td><td>{f"about top {guess(got[k])}%" if k in got else "not measured"}</td>'
                          f'<td>{ {"measured": "Measured in logs or files", "shown": "Seen in work supplied"}[why[k]] if k in got else "Your statement only, not scored" if k in stated else "None"}</td></tr>' for k in w) + '</table>'
                + ('<h3>Measured against published figures</h3><table class="dense"><tr><th>Measure</th><th>You</th><th>Rank</th><th>Read with care</th></tr>' + ''.join(row(esc(n), esc(y), f'<b>{esc(r)}</b>', esc(f'{t} ({s})')) for n, y, r, t, s in pub) + '</table>' if pub else '')
                + ('<div style="break-inside:avoid"><h3>What is published about this role</h3><table class="dense"><tr><th>Figure</th><th>Read with care</th></tr>' + ''.join(row(f'{esc(c["text"])} ({esc(c["source"])})', esc(c['note'])) for c in context) + '</table></div>' if context else ''))
        if o.out:
            data = dict(kind=o.kind, role=o.role, level=o.level, title=who, total=total and round(total, 1), partial=bool(missing), coverage=round(cover, 1), scores=got, evidence=why, not_measured=missing, weights=w, roles_version=R['_checked'])
            if any(os.path.exists(o.out + e) for e in ('.html', '.svg', '.json')):
                sys.exit(f'{o.out}.* exists; choose another name')
            for ext, text in (('.html', body), ('.svg', svg), ('.json', json.dumps(data, indent=1, ensure_ascii=False))):
                with open(o.out + ext, 'x', encoding='utf-8') as f:
                    f.write(text)
        print(f'{who}\n{head}\n{sub}\n')
        for k in w:
            print(f'  {names[k]} ({w[k]:g}%): ' + (f'{got[k]:g}, about top {guess(got[k])}% (guess), {why[k]}' if k in got else 'not measured'))
        for n, y, r, t, s in pub:
            print(f'  Published: {n}: {y} -> {r}. {t} [{s}]')

        status = 200
    except SystemExit as exc:
        status = 400 if exc.code else 200
        raise
    finally:
        audit(__file__, status, started, trace)
