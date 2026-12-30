#!/usr/bin/env python3
"""Summarise coding-agent usage from local logs: Claude Code, Codex, DeepSeek Harness, OpenCode.
Read-only. Python 3.9+, standard library only (DeepSeek logs need Python 3.14+ or the zstd command)."""
from role_audit import audit
import logging, time, uuid
from pathlib import Path
import argparse, collections, datetime as dt, glob, io, json, os, re, sqlite3, statistics as st, subprocess, sys

C = collections.Counter
HERE = os.path.dirname(os.path.abspath(__file__))
PRICES = {k: v for k, v in json.load(open(os.path.join(HERE, 'prices.json'), encoding='utf-8')).items() if k[0] != '_'}
home = lambda env, default: os.environ.get(env) or os.path.expanduser(default)


def when(v):
    if isinstance(v, (int, float)):
        return dt.datetime.fromtimestamp(v / 1000).astimezone()
    return dt.datetime.fromisoformat(v.replace('Z', '+00:00')).astimezone()


def model_name(m):
    return re.sub(r'(\[.*\]|-20\d{6})$', '', (m or '?').split('/')[-1])


class Log:
    """One shape for every tool. Token fields never overlap: new, read, write, write_1h, out."""
    def __init__(self, lo, hi):
        self.lo, self.hi = lo, hi
        self.calls, self.prompts, self.actions, self.stops = {}, {}, {}, {}
        self.titles, self.notes = {}, []

    def ok(self, t):
        return self.lo <= t < self.hi

    def call(self, key, tool, t, s, model, effort, side, new=0, read=0, write=0, write_1h=0, out=0):
        if not self.ok(t) or not new + read + write + write_1h + out:
            return
        old = self.calls.get(key)  # a reply can be logged several times; keep the most complete copy
        if old and old['out'] > out:
            return
        self.calls[key] = dict(tool=tool, t=old['t'] if old else t, s=s, model=model_name(model), effort=effort, side=side,
                               new=max(0, new), read=read, write=write, write_1h=write_1h, out=out)

    def prompt(self, key, tool, t, s, text, mode, unchecked):
        if self.ok(t):
            self.prompts.setdefault(key, dict(tool=tool, t=t, s=s, text=text, mode=mode, unchecked=unchecked))

    def action(self, key, t, s, text=''):
        if self.ok(t):
            self.actions.setdefault(key, (t, s, text if isinstance(text, str) else json.dumps(text, ensure_ascii=False)))

    def stop(self, key, t):
        if self.ok(t):
            self.stops.setdefault(key, t)


def rows(path):
    if path.endswith('.zstd'):
        try:
            from compression import zstd
            f = zstd.open(path, 'rt', encoding='utf-8', errors='replace')
        except ImportError:
            f = io.StringIO(subprocess.run(['zstd', '-dcq', path], capture_output=True, check=True).stdout.decode('utf-8', 'replace'))
    else:
        f = open(path, encoding='utf-8', errors='replace')
    with f:
        for line in f:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if isinstance(d, dict):
                yield d


def files(pattern, lo):
    return [f for f in glob.glob(pattern, recursive=True) if os.path.isfile(f) and os.path.realpath(f) == os.path.abspath(f) and os.path.getmtime(f) >= lo.timestamp()]


def texts(c):
    return c if isinstance(c, str) else '\n'.join(b.get('text') or '' for b in c or [] if isinstance(b, dict))


def claude(g):
    for f in files(os.path.join(home('CLAUDE_CONFIG_DIR', '~/.claude'), 'projects/**/*.jsonl'), g.lo):
        for d in rows(f):
            if d.get('type') == 'custom-title':
                g.titles[d.get('sessionId')] = d.get('customTitle')
            if d.get('type') not in ('user', 'assistant') or not isinstance(d.get('timestamp'), str):
                continue
            t, s, m, side = when(d['timestamp']), d.get('sessionId'), d.get('message') or {}, bool(d.get('isSidechain'))
            c = m.get('content')
            if d['type'] == 'assistant':
                if m.get('model') == '<synthetic>':
                    continue
                u = m.get('usage') or {}
                n = lambda k: u.get(k) or 0
                h = (u.get('cache_creation') or {}).get('ephemeral_1h_input_tokens') or 0
                g.call(m.get('id') or d.get('uuid'), 'claude', t, s, m.get('model'), d.get('effort'), side, n('input_tokens'),
                       n('cache_read_input_tokens'), max(0, n('cache_creation_input_tokens') - h), h, n('output_tokens'))
                for b in c if isinstance(c, list) and not side else []:
                    if b.get('type') == 'tool_use':
                        g.action(b['id'], t, s, b.get('input') or '')
            elif not side:
                txt = texts(c)
                if 'Request interrupted' in txt:
                    g.stop(d.get('uuid'), t)
                    continue
                o = d.get('origin')
                kind = o.get('kind') if isinstance(o, dict) else o
                tool_result = isinstance(c, list) and any(b.get('type') == 'tool_result' for b in c)
                # older versions have no origin: fall back to excluding injected text
                human = kind == 'human' if kind else not (d.get('isMeta') or d.get('isCompactSummary') or txt.lstrip().startswith('<')
                                                          or not txt.strip() or 'version' in d and 'origin' in d)
                if human and not tool_result:
                    mode = d.get('permissionMode')
                    g.prompt(d.get('uuid'), 'claude', t, s, txt, mode, None if mode is None else mode == 'bypassPermissions')


def codex(g):
    base = home('CODEX_HOME', '~/.codex')
    index = os.path.join(base, 'session_index.jsonl')
    if os.path.exists(index):
        for d in rows(index):
            g.titles[d.get('id')] = d.get('thread_name')
    for f in files(os.path.join(base, 'sessions/**/rollout-*.jsonl'), g.lo) + files(os.path.join(base, 'archived_sessions/**/rollout-*.jsonl'), g.lo):
        s, side, ctx, last, counts, exact = None, False, {}, None, [], []
        for i, d in enumerate(rows(f)):
            p, ty = d.get('payload') or {}, d.get('type')
            if not isinstance(p, dict) or not isinstance(d.get('timestamp'), str):
                continue
            t, q = when(d['timestamp']), p.get('type')
            if ty == 'session_meta' and s is None:  # a fork repeats its parent's header later in the file
                s, side = p.get('id'), p.get('thread_source') == 'subagent' or isinstance(p.get('source'), dict)
            elif ty == 'turn_context':
                ctx = p
            elif ty == 'token_usage_record':
                exact.append((p.get('response_id') or (f, i), t, ctx, p.get('usage') or {}))
            elif q == 'token_count' and p.get('info'):
                total = p['info'].get('total_token_usage')
                if total != last:  # the same count is sometimes written twice
                    counts.append(((f, i), t, ctx, p['info'].get('last_token_usage') or {}))
                last = total
            elif q == 'turn_aborted' and p.get('reason') == 'interrupted':
                g.stop(p.get('turn_id') or (f, i), t)
            elif ty == 'response_item' and q in ('function_call', 'custom_tool_call', 'local_shell_call', 'web_search_call') and not side:
                g.action(p.get('call_id') or p.get('id') or (f, i), t, s, p.get('arguments') or p.get('input') or p.get('action') or '')
            elif ty == 'response_item' and q == 'message' and p.get('role') == 'user' and not side:
                kinds = (p.get('internal_chat_message_metadata_passthrough') or {}).get('content_item_kinds')
                txt = texts(p.get('content'))
                human = any(k.startswith('user.') for k in kinds) if kinds else txt.strip() and not txt.lstrip().startswith(('<', '# AGENTS.md'))
                if human:
                    a, box = ctx.get('approval_policy'), (ctx.get('sandbox_policy') or {}).get('type')
                    g.prompt(p.get('id') or (f, i), 'codex', t, s, txt, f'{a}, {box}' if a else None, a == 'never' if a else None)
        sig = lambda u: (u.get('input_tokens'), u.get('output_tokens'))
        known = {sig(u) for *_, u in exact}
        first = min((t for _, t, _, _ in exact), default=None)
        for key, t, x, u in exact + [r for r in counts if first is None or r[1] < first and sig(r[3]) not in known]:
            n = lambda k: u.get(k) or 0
            r, w = n('cached_input_tokens'), n('cache_write_input_tokens')  # both are part of input_tokens
            g.call(key, 'codex', t, s, x.get('model'), x.get('effort'), side, n('input_tokens') - r - w, r, w, 0, n('output_tokens'))


def deepseek(g):
    for f in files(os.path.join(home('DSH_HOME', '~/.dsh'), 'sessions/**/session*.jsonl*'), g.lo):
        if f.endswith('.lock'):
            continue
        s, side, cfg, policy = os.path.basename(os.path.dirname(f)), False, {}, None
        try:
            for i, d in enumerate(rows(f)):
                x, ty = d.get('data') or {}, d.get('type')
                if ty == 'session':
                    s, side = d.get('id') or s, bool(d.get('delegationDepth'))
                if not d.get('time'):
                    continue
                t = when(d['time'])
                if ty == 'request/header':
                    cfg = (x.get('header') or {}).get('config') or cfg
                elif ty == 'approval/policy':
                    policy = x.get('policy')
                elif ty == 'session/title':
                    g.titles[s] = x.get('title')
                elif ty == 'assistant/message':
                    m, u = x.get('message') or {}, x.get('usage') or {}
                    n = lambda k: u.get(k) or 0
                    g.call(m.get('id') or (f, i), 'deepseek', t, s, (m.get('source') or {}).get('model'), cfg.get('reasoningEffort'), side,
                           n('inputTokens'), n('cacheReadTokens'), n('cacheWriteTokens'), 0, n('outputTokens'))
                elif ty == 'tool/call' and not side:
                    g.action((s, d.get('seq')), t, s, x.get('arguments') or x.get('call') or '')
                elif ty == 'user/message' and not side:
                    m = x.get('message') or x
                    if (m.get('source') or {}).get('kind') == 'user':
                        g.prompt(m.get('id') or (f, i), 'deepseek', t, s, texts(m.get('content')), policy, policy == 'never' if policy else None)
                elif ty == 'turn/end':
                    r = x.get('reason') or {}
                    if r.get('kind') == 'aborted' and (r.get('reason') or {}).get('kind') == 'user':
                        g.stop((s, d.get('seq')), t)
        except (OSError, EOFError, subprocess.CalledProcessError, ValueError) as e:
            g.notes.append(f'DeepSeek log not fully read ({type(e).__name__})')


def opencode(g):
    path = os.path.join(home('XDG_DATA_HOME', '~/.local/share'), 'opencode/opencode.db')
    if not os.path.exists(path):
        return
    db = sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True)
    try:
        child = {}
        for i, title, parent in db.execute('select id, title, parent_id from session'):
            g.titles[i], child[i] = title, bool(parent)
        span = (int(g.lo.timestamp() * 1000), int(g.hi.timestamp() * 1000))
        text = collections.defaultdict(list)
        for m, i, s, t, data in db.execute('select message_id, id, session_id, time_created, data from part where time_created >= ? and time_created < ?', span):
            d = json.loads(data)
            if d.get('type') == 'text' and not d.get('synthetic'):
                text[m].append(d.get('text') or '')
            elif d.get('type') == 'tool' and not child.get(s):
                g.action(i, when(t), s, (d.get('state') or {}).get('input') or '')
        for i, s, t, data in db.execute('select id, session_id, time_created, data from message where time_created >= ? and time_created < ?', span):
            d = json.loads(data)
            if d.get('role') == 'user':
                if text[i] and not child.get(s):
                    g.prompt(i, 'opencode', when(t), s, '\n'.join(text[i]), None, None)
                continue
            k = d.get('tokens') or {}
            c = k.get('cache') or {}
            if (d.get('error') or {}).get('name') == 'MessageAbortedError':
                g.stop(i, when(t))
            g.call(i, 'opencode', when(t), s, d.get('modelID'), d.get('variant'), child.get(s, False),
                   k.get('input') or 0, c.get('read') or 0, c.get('write') or 0, 0, k.get('output') or 0)
    except sqlite3.Error as e:
        g.notes.append(f'OpenCode database not fully read: {type(e).__name__}')
    finally:
        db.close()


TOOLS = dict(claude=claude, codex=codex, deepseek=deepseek, opencode=opencode)
total = lambda m: m['new'] + m['read'] + m['write'] + m['write_1h'] + m['out']
context = lambda m: total(m) - m['out']


def cost(m):
    p = PRICES.get(m['model'])
    if not p:
        return 0
    if context(m) > p.get('long_over', 1e12):
        p = p['long']
    u = m['t'].astimezone(dt.timezone.utc)
    if 'peak' in p and u.weekday() < 5 and (1 <= u.hour < 4 or 6 <= u.hour < 10):
        p = p['peak']
    w = p.get('write', p['in'])
    return (m['new'] * p['in'] + m['read'] * p['read'] + m['write'] * w + m['write_1h'] * p.get('write_1h', w) + m['out'] * p['out']) / 1e6


def summarise(g):
    calls = sorted(g.calls.values(), key=lambda m: m['t'])
    prompts = sorted(g.prompts.values(), key=lambda p: p['t'])

    def group(key):
        out = {}
        for m in calls:
            r = out.setdefault(key(m), dict(requests=0, tokens=0, output=0, value=0, models=C()))
            r['requests'] += 1; r['tokens'] += total(m); r['output'] += m['out']; r['value'] += cost(m); r['models'][m['model']] += total(m)
        for r in out.values():
            r['value'] = round(r['value'], 2); r['main_model'] = r.pop('models').most_common(1)[0][0]
        return out
    main, per, acts = (collections.defaultdict(list) for _ in range(3))
    for m in calls:
        if not m['side']:
            main[m['s']].append(m)
    for p in prompts:
        per[p['s']].append(p)
    for t, s, _ in g.actions.values():
        acts[s].append(t)
    for s, ps in per.items():
        for p, nxt in zip(ps, ps[1:] + [None]):
            end = nxt['t'] if nxt else g.hi
            a = next((m for m in main.get(s, []) if p['t'] <= m['t'] < end), None)
            p.update(effort=a and a['effort'], model=a and a['model'], actions=sum(p['t'] <= t < end for t in acts.get(s, [])))
    med = lambda x: round(st.median(x), 1) if x else None
    avg = lambda x: round(st.mean(x), 1) if x else None

    def habits(tool):
        ps = [p for p in prompts if p['tool'] == tool]
        n = C(p['s'] for p in ps)
        a = [p['actions'] for p in ps]
        ss = {m['s'] for m in calls if m['tool'] == tool}
        starts = [context(main[s][0]) for s in ss if s in main]
        return dict(prompts=len(ps), sessions=len(n), prompts_per_session_median=med(list(n.values())), prompts_per_session_mean=avg(list(n.values())),
                    actions_per_prompt_median=med(a), actions_per_prompt_mean=avg(a), first_request_tokens_median=med(starts),
                    prompts_by_effort=C(str(p['effort']) for p in ps), prompts_by_permission=C(str(p['mode']) for p in ps),
                    prompts_without_approval_checks=sum(p['unchecked'] is True for p in ps),
                    returns_to_large_session_after_1h=sum((y['t'] - x['t']).total_seconds() > 3600 and context(y) > 1.5e5
                                                          for s in ss for x, y in zip(main.get(s, []), main.get(s, [])[1:])))
    days = group(lambda m: str(m['t'].date()))
    nd = C(str(p['t'].date()) for p in prompts)
    for d, r in days.items():
        r['prompts'] = nd[d]
    sess = group(lambda m: m['s'])
    tool = {m['s']: m['tool'] for m in calls}
    for s, r in sess.items():
        r.update(tool=tool[s], prompts=len(per.get(s, [])), max_context=max(map(context, main.get(s, [])), default=0))
    tok, val, nday = sum(map(total, calls)), sum(map(cost, calls)), max(1, len(days))
    un = C()
    for m in calls:
        if m['model'] not in PRICES:
            un[m['model']] += total(m)
    out = dict(
        period=[str(g.lo), str(g.hi)], notes=g.notes,
        total=dict(tokens=tok, uncached_input=sum(m['new'] for m in calls), cached_input=sum(m['read'] for m in calls),
                   cache_write=sum(m['write'] + m['write_1h'] for m in calls), output=sum(m['out'] for m in calls),
                   requests=len(calls), prompts=len(prompts), interrupts=len(g.stops), active_days=len(days), value=round(val, 2),
                   tokens_per_active_day=round(tok / nday), value_per_active_day=round(val / nday, 2),
                   tokens_per_calendar_day=round(tok / max(1, round((g.hi - g.lo).total_seconds() / 86400)))),
        unpriced_model_tokens=dict(un.most_common()), by_tool=group(lambda m: m['tool']),
        habits_by_tool={k: habits(k) for k in TOOLS if any(m['tool'] == k for m in calls) or any(p['tool'] == k for p in prompts)},
        by_model=group(lambda m: m['model']), by_effort=group(lambda m: str(m['effort'])),
        monthly=group(lambda m: m['t'].strftime('%Y-%m')), daily=dict(sorted(days.items())),
        sessions=dict(sorted(sess.items(), key=lambda x: (-x[1]['value'], -x[1]['tokens']))))
    for k in ('daily', 'monthly', 'by_tool', 'by_model', 'sessions'):  # every token is in exactly one row of each table
        assert sum(r['tokens'] for r in out[k].values()) == tok, k
    out['sessions'] = {f'session-{i}': row for i, row in enumerate(out['sessions'].values(), 1)}
    return out, prompts


if __name__ == '__main__':
    os.umask(0o077)
    logging.basicConfig(format='%(message)s', level=logging.INFO)
    started, trace, status = time.monotonic(), uuid.uuid4().hex, 500
    try:
        a = argparse.ArgumentParser(description=__doc__)
        today = dt.date.today()
        a.add_argument('--since', help='first day or time; default: 60 days up to --until')
        a.add_argument('--until', default=str(today), help='last day (inclusive) or exact end time')
        a.add_argument('--tool', default='all', help='all, or a comma list of: ' + ', '.join(TOOLS))
        a.add_argument('--json', help='write the numbers here'); a.add_argument('--prompts', help='private: write prompt text here')
        o = a.parse_args()
        o.since = o.since or str(dt.date.fromisoformat(o.until[:10]) - dt.timedelta(days=59))  # 60 days, both ends included
        lo, hi = dt.datetime.fromisoformat(o.since).astimezone(), dt.datetime.fromisoformat(o.until).astimezone()
        if len(o.until) == 10:
            hi += dt.timedelta(days=1)
        if o.json and os.path.exists(o.json):
            sys.exit(f'{o.json} exists; choose another name')
        names = list(TOOLS) if o.tool == 'all' else o.tool.split(',')
        if set(names) - set(TOOLS):
            sys.exit('unknown tool; use: ' + ', '.join(TOOLS))
        g = Log(lo, hi)
        for n in names:
            TOOLS[n](g)
        r, prompts = summarise(g)
        if not r['total']['requests']:
            sys.exit('No usage found for this period and these tools.')
        if o.json:
            with open(o.json, 'x', encoding='utf-8') as f:
                json.dump(r, f, indent=1, ensure_ascii=False)
        if o.prompts:
            with open(os.open(o.prompts, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w', encoding='utf-8') as f:
                for p in prompts:
                    f.write(json.dumps({**p, 't': str(p['t'])}, ensure_ascii=False) + '\n')
        r['sessions'] = dict(list(r['sessions'].items())[:12])
        print(json.dumps(r, indent=1, ensure_ascii=False))

        status = 200
    except SystemExit as exc:
        status = 400 if exc.code else 200
        raise
    finally:
        audit(__file__, status, started, trace)
