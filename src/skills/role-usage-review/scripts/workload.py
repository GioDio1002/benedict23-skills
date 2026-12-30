#!/usr/bin/env python3
"""Put token spend next to finished work: merged changes, work items and closed issues.
Sources: GitLab (glab), GitHub (gh), or a CSV of finished tasks with the columns date,title and optionally link.
Read-only. Only the signed-in person's own work. Titles and links are used for matching and are not written to the JSON."""
from role_audit import audit
import logging, time, uuid
import argparse, collections, csv, datetime as dt, json, os, re, statistics as st, subprocess, sys
import usage

LONG_LIVED = {'staging', 'main', 'master', 'develop', 'development', 'dev', 'production', 'release'}
MR_QUERY = '''query($after:String,$from:Time,$to:Time){currentUser{authoredMergeRequests(state:merged,mergedAfter:$from,mergedBefore:$to,first:100,after:$after){pageInfo{hasNextPage endCursor}
nodes{iid title sourceBranch targetBranch mergedAt description webUrl project{fullPath} diffStatsSummary{additions deletions}}}}}'''


def run(*cmd):
    r = subprocess.run(cmd, timeout=60, capture_output=True, text=True)
    if r.returncode:
        sys.exit(f'{cmd[0]} query failed')
    return json.loads(r.stdout)


def gitlab(host, lo, hi):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]*(?::[0-9]{1,5})?", host):
        sys.exit("Invalid host")
    iso, changes, after = (lambda t: t.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')), [], ''
    while True:
        cmd = ['glab', 'api', '--hostname', host, 'graphql', '-f', 'query=' + MR_QUERY, '-f', 'from=' + iso(lo), '-f', 'to=' + iso(hi)]
        d = run(*cmd, *(['-f', 'after=' + after] if after else []))
        if d.get('errors'):
            sys.exit('GitLab query failed')
        page = d['data']['currentUser']['authoredMergeRequests']
        for m in page['nodes']:
            x = m['diffStatsSummary'] or {}
            changes.append(dict(t=m['mergedAt'], title=m['title'], branch=m['sourceBranch'], target=m['targetBranch'], body=m['description'] or '', url=m['webUrl'],
                                lines=(x.get('additions') or 0) + (x.get('deletions') or 0) or None))  # GitLab reports 0 when it has no figures
        after = page['pageInfo']['endCursor']
        if not page['pageInfo']['hasNextPage']:
            break
    uid, issues = run('glab', 'api', '--hostname', host, 'user')['id'], []
    for n in range(1, 50):
        d = run('glab', 'api', '--hostname', host, f'issues?scope=all&assignee_id={uid}&state=closed&updated_after={iso(lo)}&per_page=100&page={n}')
        issues += [dict(t=i['closed_at'], url=i['web_url']) for i in d if i['closed_at']]
        if len(d) < 100:
            break
    return changes, issues


def github(lo, hi):
    span = f'{lo.date()}..{hi.date()}'
    q = lambda kind, extra: run('gh', 'search', kind, *extra, '--limit', '1000')
    changes = [dict(t=x['closedAt'], title=x['title'], branch='', target='', body=x['body'] or '', url=x['url'], lines=None)
               for x in q('prs', ['--author=@me', '--merged-at', span, '--json', 'title,body,url,closedAt'])]
    return changes, [dict(t=x['closedAt'], url=x['url']) for x in q('issues', ['--assignee=@me', '--closed', span, '--json', 'url,closedAt'])]


def item(c):
    """Linked issue number, else the branch name, so one task split over several repositories counts once."""
    n = re.search(r'#(\d+)', c['branch'] + ' ' + c['title']) or re.search(r'(?:^|[/_-])(\d{3,6})(?=[-_/]|$)', c['branch']) or re.search(r'/(?:issues|work_items)/(\d+)', c['body'])
    return n[1] if n else c['branch'] or c['url'] or c['title']


def per(a, b):
    return round(a / b, 2) if b else None


if __name__ == '__main__':
    os.umask(0o077)
    logging.basicConfig(format='%(message)s', level=logging.INFO)
    started, trace, status = time.monotonic(), uuid.uuid4().hex, 500
    try:
        assert item(dict(branch='fix/1492-phone', title='x', body='', url='')) == '1492' and item(dict(branch='a', title='b (#7)', body='', url='')) == '7'
        a = argparse.ArgumentParser(description=__doc__)
        a.add_argument('--since', help='first day or time; default: 60 days up to --until'); a.add_argument('--until', default=str(dt.date.today()), help='inclusive day, or exact time; default: today'); a.add_argument('--tool', default='all')
        g_ = a.add_mutually_exclusive_group(required=True)
        g_.add_argument('--gitlab', metavar='HOST'); g_.add_argument('--github', action='store_true'); g_.add_argument('--csv', metavar='FILE')
        a.add_argument('--json', required=True)
        o = a.parse_args()
        if os.path.exists(o.json):
            sys.exit(f'{o.json} exists; choose another name')
        o.since = o.since or str(dt.date.fromisoformat(o.until[:10]) - dt.timedelta(days=59))  # 60 days, both ends included
        lo, hi = dt.datetime.fromisoformat(o.since).astimezone(), dt.datetime.fromisoformat(o.until).astimezone()
        if len(o.until) == 10:
            hi += dt.timedelta(days=1)
        if o.csv:
            with open(o.csv, newline='', encoding='utf-8-sig') as f:
                raw = list(csv.DictReader(f))
            if raw and not {'date', 'title'} <= set(raw[0]):
                sys.exit('the CSV needs the columns date and title')
            changes, issues = [dict(t=r['date'].strip(), title=r['title'], branch='', target='', body='', url=(r.get('link') or '').strip(), lines=None) for r in raw], []
        else:
            changes, issues = gitlab(o.gitlab, lo, hi) if o.gitlab else github(lo, hi)
        inside = lambda x: lo <= usage.when(x['t']) < hi if len(x['t']) > 10 else lo.date() <= dt.date.fromisoformat(x['t']) < hi.date()
        changes, issues = [c for c in changes if inside(c)], [i for i in issues if inside(i)]
        promoted = [c for c in changes if c['branch'] in LONG_LIVED]
        changes = [c for c in changes if c['branch'] not in LONG_LIVED]  # moving staging to main is not new work

        g = usage.Log(lo, hi)
        for n in usage.TOOLS if o.tool == 'all' else o.tool.split(','):
            usage.TOOLS[n](g)
        calls = list(g.calls.values())
        if not calls:
            sys.exit('No usage found for this period and these tools.')
        said = collections.defaultdict(str); did = collections.defaultdict(str)
        for p in g.prompts.values():
            said[p['s']] += '\n' + p['text']
        for t, s, text in g.actions.values():
            if re.search(r'git (?:-C \S+ )?(?:push|commit|checkout|switch|worktree)|glab mr|gh pr', text):
                did[s] += '\n' + text
        names = {c['branch'] for c in changes if len(c['branch']) > 7}
        links = [c['url'] for c in changes + issues if c['url']]
        kind = {}
        for s in {m['s'] for m in calls}:
            if any(b in did[s] for b in names) or any(re.search(re.escape(u) + r'(?!\d)', did[s]) for u in links):
                kind[s] = 'shipped'  # the session handled a branch that was merged in this period
            elif any(re.search(re.escape(u) + r'(?!\d)', said[s]) for u in links) or re.search(r'/(?:issues|work_items|merge_requests|pull)/\d+|(?:^|\s)[#!]\d{2,6}\b', said[s]):
                kind[s] = 'tracked'  # the person named an issue or change: review, investigation, follow-up
            else:
                kind[s] = 'other'
        split = {k: dict(sessions=0, tokens=0, value=0) for k in ('shipped', 'tracked', 'other')}
        for k in kind.values():
            split[k]['sessions'] += 1
        weeks = collections.defaultdict(lambda: dict(tokens=0, value=0, changes=0, items=set(), issues=0))
        wk = lambda t: str((t.date() if isinstance(t, dt.datetime) else t) - dt.timedelta(days=t.weekday()))
        day = lambda x: usage.when(x['t']) if len(x['t']) > 10 else dt.date.fromisoformat(x['t'])
        for m in calls:
            n, v = usage.total(m), usage.cost(m)
            for r in (split[kind[m['s']]], weeks[wk(m['t'])]):
                r['tokens'] += n; r['value'] += v
        for c in changes:
            w = weeks[wk(day(c))]; w['changes'] += 1; w['items'].add(item(c))
        for i in issues:
            weeks[wk(day(i))]['issues'] += 1
        tok, val, items = sum(map(usage.total, calls)), sum(map(usage.cost, calls)), {item(c) for c in changes}
        lines = [c['lines'] for c in changes if c['lines'] is not None]
        for r in [*split.values(), *weeks.values()]:
            r['value'] = round(r['value'], 2)
        for r in weeks.values():
            r['items'] = len(r['items'])
        share = lambda n: None if o.csv else round(100 * n / tok, 1)  # a task list has no branches to match sessions with
        out = dict(period=[str(lo), str(hi)], source='gitlab' if o.gitlab else 'github' if o.github else 'csv', tool=o.tool, changes=len(changes), work_items=len(items), issues_closed=len(issues),
                   promotions_left_out=len(promoted), changed_lines_median=st.median(lines) if lines else None, changes_with_known_size=len(lines), tokens=tok, value=round(val, 2), unpriced_models=sorted({m['model'] or '?' for m in calls if m['model'] not in usage.PRICES}),
                   tokens_per_change=round(tok / len(changes)) if changes else None, cost_per_change=per(val, len(changes)), cost_per_item=per(val, len(items)),
                   shipped_pct=share(split['shipped']['tokens']), linked_pct=share(split['shipped']['tokens'] + split['tracked']['tokens']),
                   split=split, weeks=dict(sorted(weeks.items())))
        assert sum(r['tokens'] for r in split.values()) == tok == sum(r['tokens'] for r in weeks.values())
        with open(o.json, 'x', encoding='utf-8') as f:
            json.dump(out, f, indent=1)
        print(json.dumps(out, indent=1))

        status = 200
    except SystemExit as exc:
        status = 400 if exc.code else 200
        raise
    finally:
        audit(__file__, status, started, trace)
