#!/usr/bin/env python3
"""Measure one person's work in local folders. No GitLab, GitHub or network needed. Read-only.
With Git: changes that reached the main branch, their size, tests, and how much recent code they rewrote.
Without Git: only a snapshot of what is in the folder, including documents and design files. Python 3.9+, standard library only."""
import logging
import time
import uuid
import datetime
import json
import os

def audit(status, started, trace):
    logging.getLogger("role").log(logging.ERROR if status >= 400 else logging.INFO, json.dumps(dict(
        timestamp=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        level="ERROR" if status >= 400 else "INFO", message="command finished",
        service=os.path.basename(__file__), env="local", trace_id=trace, request_id=trace,
        user_id=None, status_code=status, duration_ms=round((time.monotonic()-started)*1000))))

import argparse, collections, datetime as dt, json, os, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor

SKIP_DIRS = {'.git', 'node_modules', 'vendor', '.venv', 'venv', 'dist', 'build', 'target', '__pycache__', '.next', 'coverage', '.tox', 'Pods'}
GENERATED = re.compile(r'(^|/)(node_modules|vendor|dist|build|cassettes|__snapshots__)/|structure\.sql|\.lock$|-lock\.|\.min\.|\.svg$|\.age$|\.json$|\.ipynb$|\.csv$')
TEST = re.compile(r'(^|/)(spec|tests?|__tests__|e2e)/|\.(test|spec)\.|_(spec|test)\.|(^|/)test_', re.I)
CODE = re.compile(r'\.(rb|py|ts|tsx|js|jsx|mjs|vue|svelte|erb|scss|css|rake|sql|go|java|kt|kts|rs|swift|c|h|cc|cpp|hpp|cs|php|scala|ex|exs|dart|lua|sh|r|jl|m)$', re.I)
DOCS = {'documents': re.compile(r'\.(md|mdx|docx?|rtf|pages|pdf|txt)$', re.I), 'slides': re.compile(r'\.(pptx?|key|odp)$', re.I), 'sheets_and_data': re.compile(r'\.(xlsx?|csv|numbers|parquet)$', re.I),
        'notebooks': re.compile(r'\.ipynb$', re.I), 'design_files': re.compile(r'\.(fig|sketch|xd|psd|ai|indd|afdesign|penpot|svg)$', re.I)}
EVALS = re.compile(r'(^|/)(evals?|goldens?|benchmarks?)/|(^|/|_|-)(golden|benchmark|evals)(_|-|\.)', re.I)
CI = ('.gitlab-ci.yml', '.github/workflows', 'Jenkinsfile', '.circleci', 'azure-pipelines.yml', 'bitbucket-pipelines.yml')
RELEASE = re.compile(r"^Merge (?:remote-tracking )?branch '(?:origin/)?(staging|develop|development|dev|main|master|production)'")
YOUNG = 21 * 86400


def git(d, *a):
    r = subprocess.run(['git', '--no-optional-locks', '-c', 'core.quotepath=off', '-c', 'core.fsmonitor=false', '-c', 'core.hooksPath=/dev/null', '-C', d, *a], capture_output=True, timeout=120)
    return r.stdout.decode('utf-8', 'replace') if r.returncode == 0 else None


def quantiles(v):
    v = sorted(v)
    return {f'p{int(q * 100)}': round(v[int(len(v) * q)], 1) for q in (.25, .5, .75, .9)} if v else {}


def main_branch(d):
    ref = git(d, 'symbolic-ref', '-q', 'refs/remotes/origin/HEAD')
    for b in [ref and ref.strip().replace('refs/remotes/', ''), 'main', 'master', 'HEAD']:
        if b and git(d, 'rev-parse', '-q', '--verify', b + '^{commit}'):
            return b


def rewritten(d, parent, sha, t, diff):
    hunks, name, added, young, old = collections.defaultdict(list), None, 0, 0, 0
    for line in diff.split('\n'):
        if line.startswith('+++ '):
            name = line[6:].rstrip('\t')
        m = re.match(r'@@ -(\d+)(?:,(\d+))? \+\d+(?:,(\d+))?', line)
        if m and name and CODE.search(name) and not GENERATED.search(name) and not TEST.search(name):
            added += int(m[3] or 1)
            n = int(m[2] or 1)
            if n:
                hunks[name] += ['-L', f'{m[1]},{int(m[1]) + n - 1}']
    for name, ranges in hunks.items():
        times, lines, cur = {}, [], None
        for line in (git(d, 'blame', '--no-textconv', '--porcelain', *ranges, parent, '--', name) or '').split('\n'):
            m = re.match(r'([0-9a-f]{40,64}) \d+ \d+', line)
            if m:
                cur = m[1]; lines.append(cur)
            elif line.startswith('author-time ') and cur:
                times[cur] = int(line[12:])
        fresh = sum(t - times.get(c, 0) < YOUNG for c in lines)
        young += fresh; old += len(lines) - fresh
    return added, young, old


def changes(d, branch, authors, lo, hi):
    """One item per change that landed: a merged branch, or a commit made directly on the main branch."""
    log = git(d, 'log', '--format=%H%x1f%P%x1f%ct%x1f%at%x1f%ae%x1f%an%x1f%s%x1f%B%x1e', f'--since=@{int(lo) - 86400}', branch)
    if log is None:
        sys.exit(f'cannot read branch {branch} in {d}')
    # The straight line of the main branch misses merges when someone fast-forwards it to a branch that had
    # merged it, so merges that name the main branch or a pull request count wherever they sit.
    line = set((git(d, 'rev-list', '--first-parent', branch) or '').split())
    short = re.escape(re.sub('^origin/', '', branch))
    landed = re.compile(rf"^Merge pull request |^Merge .* into ['\"]?{short}['\"]?$|^Merged in ")
    sync = re.compile(rf"^Merge (?:remote-tracking )?branch ['\"]?(?:origin/)?{short}['\"]?(?: of \S+)?(?: into |$)")
    mine = lambda email, name: email.lower() in authors or name.lower() in authors
    out, direct, inside, releases = [], [], set(), 0
    for rec in log.split('\x1e'):
        f = rec.strip('\n').split('\x1f')
        if len(f) < 8 or not f[2].isdigit() or not f[3].isdigit() or not lo <= int(f[2]) < hi:
            continue
        sha, parents, t = f[0], f[1].split(), int(f[2])
        if not all(re.fullmatch(r"(?:[a-f0-9]{40}|[a-f0-9]{64})", oid) for oid in [sha, *parents]):
            continue
        item = dict(repo=d, sha=sha, parent=parents[0] if parents else None, t=t, first=int(f[3]), merged=len(parents) > 1, title=f[6],
                    reviewed=bool(re.search(r'^(Reviewed|Approved)-by:', f[7], re.M | re.I)))
        if len(parents) < 2:
            if sha in line and mine(f[4], f[5]):
                direct.append(item)
            continue
        if sync.match(f[6]) or not (landed.match(f[6]) or sha in line):
            continue
        inner = [x.split('\x1f') for x in (git(d, 'log', '--no-merges', '--format=%ae%x1f%an%x1f%at%x1f%H', f'{parents[0]}..{parents[1]}') or '').splitlines()]
        inside |= {x[3] for x in inner}
        if not inner or sum(mine(x[0], x[1]) for x in inner) * 2 <= len(inner):
            continue  # most of the branch is someone else's work
        if RELEASE.match(f[6]):
            releases += 1
            continue
        out.append({**item, 'first': min(int(x[2]) for x in inner)})
    return out + [c for c in direct if c['sha'] not in inside], releases


def measure(c):
    d = c['repo']
    empty = git(d, 'hash-object', '-t', 'tree', os.devnull).strip()
    diff = git(d, 'diff', '-U0', '--no-renames', '--no-ext-diff', '--no-textconv', c['parent'] or empty, c['sha']) or ''
    stat = git(d, 'diff', '--numstat', '--no-renames', '--no-ext-diff', '--no-textconv', c['parent'] or empty, c['sha']) or ''
    files = [(p[2], sum(int(x) for x in p[:2] if x != '-')) for p in (l.split('\t', 2) for l in stat.splitlines()) if len(p) == 3]
    c['lines'] = sum(n for f, n in files if not GENERATED.search(f))
    c['code'] = any(CODE.search(f) and not TEST.search(f) and not GENERATED.search(f) for f, _ in files)
    c['tests'] = any(TEST.search(f) for f, _ in files)
    c['rw'] = rewritten(d, c['parent'], c['sha'], c['t'], diff) if c['parent'] else (0, 0, 0)
    return c


def snapshot(d, lo):
    n, edited, evals = C(), 0, []
    for root, dirs, names in os.walk(d):
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS and not x.startswith('.worktree')]
        for f in names:
            p = os.path.join(root, f)
            rel = os.path.relpath(p, d).replace(os.sep, '/')
            for k, rx in DOCS.items():
                n[k] += bool(rx.search(f))
            if not CODE.search(f) or GENERATED.search(rel) or os.path.islink(p) or not os.path.isfile(p):
                continue
            kind = 'test' if TEST.search(rel) else 'code'
            n[kind + '_files'] += 1
            try:
                with open(p, encoding='utf-8', errors='ignore') as h:
                    n[kind + '_lines'] += sum(1 for l in h if l.strip())
                edited += os.path.getmtime(p) >= lo
            except OSError:
                continue
            if EVALS.search(rel):
                evals.append(rel)
    return dict(n, files_edited_in_period_by_date=edited, ci_config=[c for c in CI if os.path.exists(os.path.join(d, c))], possible_ai_eval_count=len(evals))


C = collections.Counter
if __name__ == '__main__':
    os.umask(0o077)
    logging.basicConfig(format='%(message)s', level=logging.INFO)
    started, trace, status = time.monotonic(), uuid.uuid4().hex, 500
    try:
        a = argparse.ArgumentParser(description=__doc__)
        a.add_argument('--since', help='first day or time; default: 60 days up to --until'); a.add_argument('--until', default=str(dt.date.today()), help='inclusive day, or exact time; default: today')
        a.add_argument('--repo', action='append', required=True, metavar='PATH[@BRANCH]', help='local folder; add @branch if the main branch is not detected')
        a.add_argument('--author', action='append', help='your commit email or name; default: git config user.email')
        a.add_argument('--json')
        o = a.parse_args()
        o.since = o.since or str(dt.date.fromisoformat(o.until[:10]) - dt.timedelta(days=59))  # 60 days, both ends included
        lo, hi = dt.datetime.fromisoformat(o.since).astimezone(), dt.datetime.fromisoformat(o.until).astimezone()
        if len(o.until) == 10:
            hi += dt.timedelta(days=1)
        if o.json and os.path.exists(o.json):
            sys.exit(f'{o.json} exists; choose another name')
        work, info, releases = [], {}, 0
        for r in o.repo:
            path, branch = os.path.expanduser(r), None
            if not os.path.isdir(path) and '@' in path:
                path, branch = path.rsplit('@', 1)
            path = os.path.abspath(path)
            if not os.path.isdir(path):
                sys.exit(f'folder not found: {path}')
            name = f"folder-{len(info)+1}"
            if branch and (branch.startswith("-") or not re.fullmatch(r"[A-Za-z0-9._/-]+", branch)):
                sys.exit("Invalid branch")
            info[name] = snapshot(path, lo.timestamp())
            if git(path, 'rev-parse', '--git-dir') is None or git(path, 'rev-parse', '-q', '--verify', 'HEAD') is None:
                info[name]['git'] = False
                continue
            branch = branch or main_branch(path)
            me = o.author or [(git(path, 'config', 'user.email') or '').strip()]
            if not all(me):
                sys.exit(f'no Git identity in {path}; pass --author')
            found, rel = changes(path, branch, {x.lower() for x in me}, lo.timestamp(), hi.timestamp())
            releases += rel
            for c in found:
                c['name'] = name
            work += found
            info[name].update(git=True, shallow=(git(path, 'rev-parse', '--is-shallow-repository') or '').strip() == 'true',
                              last_commit_on_branch=(git(path, 'log', '-1', '--format=%cI', branch) or '').strip(), changes=len(found))
        with ThreadPoolExecutor(8) as ex:
            work = list(ex.map(measure, work))

        def rate(cs):
            add, y, old = (sum(c['rw'][k] for c in cs) for k in range(3))
            n = add + y + old
            return dict(changes=len(cs), rewrite_pct=round(100 * y / n, 1) if n else None, changes_touching_recent_code=sum(c['rw'][1] > 0 for c in cs))
        weeks = (hi - lo).total_seconds() / 604800
        code, merged = [c for c in work if c['code']], [c for c in work if c['merged']]
        out = dict(period=[str(lo), str(hi)], git_repos=sum(i['git'] for i in info.values()), folders_without_git=sum(not i['git'] for i in info.values()))
        if out['git_repos']:
            out.update(changes=len(work), changes_per_week=round(len(work) / weeks, 1), merged_branches=len(merged), direct_commits=len(work) - len(merged),
                       releases_left_out=releases, changed_lines=quantiles([c['lines'] for c in work]),
                       hours_first_commit_to_merge=quantiles([(c['t'] - c['first']) / 3600 for c in merged]),
                       code_changes=len(code), code_changes_with_tests=sum(c['tests'] for c in code),
                       changes_with_review_note_in_git=sum(c['reviewed'] for c in work), fix_in_title=sum('fix' in c['title'].lower() for c in work),
                       rewrite=dict(all=rate(work), **{n: rate([c for c in work if c['name'] == n]) for n, i in info.items() if i['git']}),
                       largest_rewrites=[dict(repo=c['name'], recent_lines=c['rw'][1])
                                         for c in sorted(work, key=lambda c: -c['rw'][1])[:8] if c['rw'][1]])
        out['folders'] = info
        if o.json:
            with open(o.json, 'x', encoding='utf-8') as f:
                json.dump(out, f, indent=1, ensure_ascii=False)
        print(json.dumps(out, indent=1, ensure_ascii=False))

        status = 200
    except SystemExit as exc:
        status = 400 if exc.code else 200
        raise
    finally:
        audit(status, started, trace)
