#!/usr/bin/env python3
"""Audit or export the mobile appendix of Handy V2. Reads the local checkout only."""
import argparse
from collections import Counter
import hashlib
from functools import lru_cache
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / 'docs' / 'collaboration'
PAGE = DOCS / 'handy-design-v2-controls.md'
GITHUB = 'https://github.com/CroissanTTs/handy/blob/'
SOURCE = re.compile(re.escape(GITHUB) + r'([a-f0-9]{40})/((?:AppleApp/Handy|ipad/Sources/OfficeDisplayCore)/\w+\.swift)#L(\d+)-L(\d+)')
ART = re.compile(r'\(handy-design-v2\.html#([\w-]+)\)')
INTERACTIVE = {'v80', 'v80-busy', 'v80-end', 'v80-live', 'v80-keys'}
DESKTOP = {'mac', 'narrow', 'tabs', 'transfer', 'approve', 'guest', 'wake'}
FIELDS = ['label', 'icon', 'layout', 'availability', 'action', 'evidence']


def check(condition, why):
    if not condition:
        raise ValueError(why)


@lru_cache(maxsize=None)
def line_count(commit, path):
    source = subprocess.check_output(['git', 'show', f'{commit}:{path}'], cwd=ROOT)
    return len(source.splitlines())


def sources(cell):
    refs = []
    for link in cell.split(' · '):
        match = re.fullmatch(r'\[([^]]+)\]\(([^)]+)\)', link)
        check(match, f'Bad evidence link: {link}')
        title, url = match.groups()
        found = SOURCE.fullmatch(url)
        check(found, f'Unexpected source URL: {url}')
        commit, path, start, end = found.groups()
        check(title == f'{Path(path).stem}:{start}–{end}', f'Label mismatch: {title}')
        check(1 <= int(start) <= int(end) <= line_count(commit, path), f'Out of bounds: {title}')
        refs.append(url)
    return refs


def palette(common):
    # Read colors from the referenced implementation, not the current branch tip.
    heading = common.split('## 键盘色值和质感', 1)[1]
    commit, path = next((m[0], m[1]) for m in SOURCE.findall(heading) if m[1].endswith('/KeyboardPreferences.swift'))
    src = subprocess.check_output(['git', 'show', f'{commit}:{path}'], cwd=ROOT).decode()
    colors = []
    for args in re.findall(r'KeyColors\((0x[0-9a-fx, ]+)\)', src):
        values = [c.strip().replace('0x', '#').upper() for c in args.split(',')]
        if len(values) == 1:
            default = re.search(r'_ cap: UInt32 = (0x\w+), _ ink: UInt32 = (0x\w+)', src)
            check(default, 'No default cap or ink')
            values.extend(c.replace('0x', '#').upper() for c in default.groups())
        colors.append(values + ['同主键'] * (5 - len(values)))
    # Source begins with Pro and lists dark before light for classic.
    keys = ['neoSilver', 'blush', 'citrus', 'indigo', 'sky', 'airSilver', 'starlight', 'midnight',
            'graphite', 'classicLight', 'classicDark', 'cream', 'fogBlue', 'pine', 'lavender', 'carbon']
    order = [1, 2, 3, 4, 5, 6, 7, 8, 0, 10, 9, 11, 12, 13, 14, 15]
    table = [r for r in rows(heading) if r[0].startswith(('MacBook ', 'Windows '))]
    check(len(table) == len(order) == len(colors), 'Palette count differs from Apple')
    result = []
    for item, key, i in zip(table, keys, order):
        check(item[1:] == colors[i], f'Palette mismatch: {item[0]}')
        result.append(dict(zip(('name', 'plate', 'cap', 'ink', 'alternate', 'special'), item), id=key))
    return result


def sheets_in(html):
    return json.loads(html.split('id="sheets">', 1)[1].split('</script>', 1)[0])


def read_matrix(body, html):
    sheets = sheets_in(html)
    check(DESKTOP <= set(sheets), 'Missing Mac-only sheets')
    for key in sheets:
        check(re.fullmatch(r'[\w-]+', key), f'Unexpected sheet ID {key}')
        with (DOCS / 'handy-design-v2' / (key + '.png')).open('rb') as file:
            check(file.read(8) == b'\x89PNG\r\n\x1a\n', f'Not a PNG: {key}')
    for key in INTERACTIVE:
        check('href="#' + key + '"' in html, f'Missing interaction {key}')
    check('(' + PAGE.name + ')' in (DOCS / 'handy-design-v2.md').read_text(encoding='utf-8'),
          'Missing V2 link to controls')
    for page in ('handy-77/session-ui.json', 'handy-77/controls.svg'):
        check(('(' + page + ')') in body and (DOCS / page).is_file(), f'Missing {page}')
    for link in re.findall(r'\[[^]]+:\d+–\d+\]\([^)]+\)', body):
        sources(link)
    index, details = body.split('## 操作表\n', 1)
    common = index.split('## 原稿与实现索引', 1)[0]
    layouts = {}
    for cells in rows(common):
        if cells[0] in ('目录、详情', '编辑、文件、弹窗', '过渡、桌面、浮层', '输入、键盘', '兼容'):
            check(len(cells) == 5, 'Four viewport rules required')
            for name in cells[0].split('、'):
                layouts[name] = cells[1:]
    check(len(layouts) == 11 and '浅色' in common and '深色' in common, 'Missing common variants')
    pages = {}
    art_used = set()
    for cells in rows(index):
        if not cells[0].startswith('[M'):
            continue
        check(len(cells) == 5, 'Malformed index row')
        heading, entry, layout, art, evidence = cells
        match = re.fullmatch(r'\[(M\d\d) (.+)\]\(#(m\d\d)\)', heading)
        check(match, f'Bad page anchor: {heading}')
        code, title, anchor = match.groups()
        check(anchor == code.lower() and code == f'M{len(pages)+1:02d}', f'Bad order: {heading}')
        check(layout in layouts, f'No viewport rules: {layout}')
        pictures = ART.findall(art)
        check(bool(pictures) or art == '无独立稿', f'Missing source art for {code}')
        check(not DESKTOP.intersection(pictures), f'Desktop image assigned to {code}')
        art_used.update(pictures)
        pages[code] = dict(id=code, title=title, entry=entry, layout=layout, variants=layouts[layout],
                           originals=pictures, evidence=sources(evidence), controls=[])
    check(art_used == (set(sheets) - DESKTOP) | INTERACTIVE, 'Incomplete or unknown mobile artwork')
    check(set(ART.findall(index)) == set(sheets) | INTERACTIVE, 'Incomplete original index')
    sections = re.split(r'^### (M\d\d)$', details, flags=re.M)
    check(sections[1::2] == list(pages), 'Page sections do not match the index')
    for code, part in zip(sections[1::2], sections[2::2]):
        page = pages[code]
        check(part.lstrip().startswith('**' + page['title'] + '**'), f'Wrong header: {code}')
        for cells in rows(part):
            if cells[0] == '顺序与可见文案':
                continue
            check(len(cells) == len(FIELDS), f'Malformed control in {code}')
            item = dict(zip(FIELDS, cells))
            check(not re.fullmatch(r'[\W_]+', item['icon']), f'Icon needs a meaning in {code}')
            item['evidence'] = sources(item['evidence'])
            page['controls'].append(item)
        check(page['controls'], f'No controls: {code}')
    count = sum(len(item['controls']) for item in pages.values())
    check(f'共 {len(pages)} 组，{count} 条控件' in index, 'Stale coverage count')
    return dict(shared=common, palette=palette(common), pages=list(pages.values()))


def rows(text):
    for line in text.splitlines():
        if not line.startswith('| ') or line.startswith('| ---'):
            continue
        check(line.endswith(' |'), f'Unterminated table: {line[:40]}')
        cells = [value.strip() for value in line[1:-1].split('|')]
        check(all(cells), f'Empty table column: {line[:40]}')
        yield cells


# Each Android audit refers to an immutable Apple design snapshot.
ANDROID_REFERENCES = {
    22: ('8ee7481a8aa0b82ee48b551e505c330fdb4407e2', '9808d8f221327036cebe8c8af464961469b74bb5', 84,
         'a6d48bac09f0b65d0776f44d8242bf6a6304a65d481bca44032fb74bfdac6326'),
    23: ('bbf410b9b5c01ec82c615ef7622596fd33215c9d', '40ff2d4eeb98147866804ef66fa08c2f632c5031', 85,
         '533b17df4261d0054f3be3ac70ee5539502cce313253edf53f9a2600fca8bb09'),
    24: ('3888dd812e5c22db40c4272609cf54ec04d50f5a', '10f87353c65720d10baac71a37a748963b653f8f', 86,
         '287ff96642a760dabea0a217924d50365f91e60d63cc65020dc48faa914bb93b'),
    25: ('af35258e30e2f9422601799b5c04bbd3b1113429', '94a0c6c8c56d08d26e48f4fb9046a147b133342b', 86,
         '287ff96642a760dabea0a217924d50365f91e60d63cc65020dc48faa914bb93b'),
    26: ('5aa03714e04ace635cbad59a791c07be6c03791e', '94a0c6c8c56d08d26e48f4fb9046a147b133342b', 86,
         '287ff96642a760dabea0a217924d50365f91e60d63cc65020dc48faa914bb93b'),
    27: ('da68f392eb52966526745f9a6032f4494b4f4573', '74bde8f506e01db64f75cbdb724748fa1465d479', 86,
         '287ff96642a760dabea0a217924d50365f91e60d63cc65020dc48faa914bb93b'),
    28: ('7fd2efb1d72123797d1de16c8d09129d0eadb9ab', '74bde8f506e01db64f75cbdb724748fa1465d479', 86,
         '287ff96642a760dabea0a217924d50365f91e60d63cc65020dc48faa914bb93b'),
    29: ('7f90ae076db2f7177b2016c8c3fa5b7dbf03ed15', '78b8124b3f7e21aa0b9334ba3ff99212d110ad91', 87,
         'c572050697550024c4f0b12f1b159817ac6eba6c59f9f0a414688f9c9eac0d61'),
    30: ('5ea5277e1c7d3981dcb88f75b6c04cdbbd6d62d0', '579e2a42ed20c9e385811aec2092431b134737ec', 87,
         '9a3c2ae91a1537c72cc3163ee3141e2fbcdd89d5e8d313bed8e249fb11a63746'),
    31: ('0c58822ff230f7abf88cf43321f309b584fca410', 'fc868cbeb76e58c1590709485a71428c83f2935c', 87,
         '79ad8df2b20a212bd5abed608b1fb8bc417ddef02be3b666e81b4273f87dae29'),
    32: ('4bcc2f92815c23789bbe141d51756a4462b2470e', '2e5073f9446e2788639027db27d7e8a7a90e64de', 88,
         '79ad8df2b20a212bd5abed608b1fb8bc417ddef02be3b666e81b4273f87dae29'),
    33: ('6fe5b4951da8de90f3c6a5ec02a5d2ea85b83cca', '2e5073f9446e2788639027db27d7e8a7a90e64de', 88,
         '79ad8df2b20a212bd5abed608b1fb8bc417ddef02be3b666e81b4273f87dae29'),
    34: ('f52dcc6736032d6ce46645b8059945211459983d', 'eadf0cb76399a10af19933495bf5884d049cdc56', 88,
         '79ad8df2b20a212bd5abed608b1fb8bc417ddef02be3b666e81b4273f87dae29'),
    35: ('b2a567828ae8d4a9b1401ffe72991a63e16eda7a', 'aa71602a908ce88a3be6e69f88c39ba4ef5dde9c', 92,
         '1ad535d4f832e93fa46e2fec944cf61d7af868eb772c33ecbaa8d5d3f31371f8'),
    36: ('902266685c4d2f60a4e44bcf4ec3dc3dcb72a10b', '44f96218b5150247130a8b0795f37c6110844ad9', 92,
         '3f2b610515701e73b2bf9826192fbb002a591645aefbcb4dd47e4f547b5a31b6'),
    37: ('d973ce0932cdb8285e71389cba7d80ce987bda21', 'aed89c9d866894ed1c417f7b2a39f641133a416b', 93,
         '341d690a1b01d3b8cec408dc5ba01c09e54b019f29d9df3cd909827b9c33bb5c'),
    38: ('ea9f3bbaf8c92f03147323a41939384de64ab1ff', 'a86d8a77199be465af4174b3de970fe718070c09', 95,
         '83909399650a464139acc5afcfc70cf04cd940574851c719d14d964e129ebb74'),
    39: ('db97c1abe3bd7f334d6f04dde6db010564a5b347', 'c91b3c4736a903626dd5571303121c52ed393490', 98,
         '83909399650a464139acc5afcfc70cf04cd940574851c719d14d964e129ebb74'),
    40: ('103f8d186344376b3f4258682cb0a59c3c24bb1a', 'e167dd5c0fcdcda20709d92e51cf396865ad562b', 100,
         '83909399650a464139acc5afcfc70cf04cd940574851c719d14d964e129ebb74'),
    42: ('4cc7bac9532cf0238fe96694bac2ac0202f9ee5c', '9035715d1d8cef23dfe3f0ae12896649e6faf0d0', 101,
         '83e79bc6b9fd4b5e5b6a95ebcadf7e6ccf31b804630db49cbc627f76c79772a7'),
}


def artwork_changes(before, after, old, new, png):
    """Keep changes to linked originals separate from changes to the numbered rows."""
    def index(groups):
        return {p['id']: p['originals'] for p in groups}

    previous, current = index(before), index(after)
    a = set(old) - DESKTOP
    b = set(new) - DESKTOP
    replaced = a & b & png
    metadata = {key for key in a & b if old[key] != new[key]}
    modified = (a ^ b) | replaced | metadata
    pages = sorted(code for code in previous.keys() | current.keys()
                   if previous.get(code) != current.get(code) or
                   modified.intersection(current.get(code, [])))
    return dict(pages=pages, added=sorted(b - a), removed=sorted(a - b),
                replaced=sorted(replaced), metadata=sorted(metadata))


def original_changes(revision, before, after, original, html):
    folder = (DOCS / 'handy-design-v2').relative_to(ROOT).as_posix()
    paths = subprocess.check_output(['git', '--no-replace-objects', 'diff', '--no-ext-diff',
                                     '--no-textconv', '--no-renames', '--name-only', '-z',
                                     revision, '--', folder], cwd=ROOT)
    png = {Path(path).stem for path in paths.decode().split('\0') if path.endswith('.png')}
    return artwork_changes(before, after, sheets_in(original), sheets_in(html), png)


def android_comparison(pages, rc, html):
    """Check the cited Apple snapshot against the Android audit, not device rendering."""
    peer, revision, build, digest = ANDROID_REFERENCES[rc]
    name = PAGE.relative_to(ROOT).as_posix()

    def blob(commit, path):
        return subprocess.check_output(['git', 'cat-file', 'blob', commit + ':' + path], cwd=ROOT)

    audit = json.loads(blob(peer, 'docs/collaboration/android-v2-controls.json'))
    ref = audit['reference']
    check(audit['android'] == f'0.15.0-rc.{rc}' and ref['revision'] == revision
          and ref['build'] == build and ref['path'] == name, 'Unexpected Android design reference')
    source = blob(revision, name)
    # The audits recorded the hash of a Windows checkout. Compare both byte
    # representations explicitly. Do not strip whitespace or rewrite either file.
    check(hashlib.sha256(source).hexdigest() == digest
          and hashlib.sha256(source.replace(b'\n', b'\r\n')).hexdigest() == ref['sha256'],
          'Android did not use the cited control table')
    # Check the illustration index that accompanied this table. Future V2
    # sheets must not be counted against a previous Android control audit.
    original = blob(revision, 'docs/collaboration/handy-design-v2.html')
    baseline = read_matrix(source.decode('utf-8'), original.decode('utf-8'))['pages']
    index = [{'page': p['id'], 'title': p['title'], 'items': len(p['controls'])} for p in baseline]
    check(audit['pages'] == index, 'Android page index changed')

    def by_row(groups):
        return {(p['id'], i): row for p in groups for i, row in enumerate(p['controls'], 1)}

    old, current = by_row(baseline), by_row(pages)
    rows = audit['controls']
    check([(r['page'], r['row'], r['control']) for r in rows] ==
          [(k[0], k[1], v['label']) for k, v in old.items()], 'Android control order or label changed')
    states = Counter(r['state'] for r in rows)
    # The system Python on macOS can still be 3.9. Before 3.10, Counter
    # equality treats an explicit zero (e.g. pending) as a different key.
    totals = Counter({key: value for key, value in audit['summary'].items() if value != 0})
    check(all(r['evidence'].strip() for r in rows) and states == totals,
          'Missing Android evidence or inconsistent totals')
    if rc >= 25:
        # RC 29 adds zoom controls. RC 30 adds the switcher, compact toolbar and session tabs.
        # Compare exact row sets. RC 27 resolved the four A-062 differences.
        design = (DOCS / 'handy-design-v2.md').read_text(encoding='utf-8')
        section = design.partition('## Android RC 25 与 Apple 86\n')[2].split('\n## ', 1)[0]
        decisions = re.findall(r'\bM\d{2}\.\d+\b', section)
        expected = [f"{r['page']}.{r['row']}" for r in rows if r['state'] == 'platform']
        resolved = ['M09.2', 'M11.3', 'M12.4', 'M14.1'] if rc >= 27 else []
        if rc >= 35:
            resolved.append('M02.2')
        if rc >= 30:
            # Android keeps calibrated motion, decoder metrics and the older host's pause policy.
            decisions.extend(('M26.17', 'M26.19', 'M27.4'))
        check(Counter(decisions) == Counter(expected + resolved),
              f'Missing, duplicate or unexpected RC {rc} platform row')
        if resolved:
            aligned = {f"{r['page']}.{r['row']}" for r in rows if r['state'] == 'aligned'}
            check(set(resolved) <= aligned, 'Android A-062/A-065 alignment incomplete')
            matched, platform = ((138, 37) if rc >= 35 else (137, 38) if rc >= 30
                                 else (122, 35) if rc == 29 else (115, 35))
            check(states == Counter(aligned=matched, platform=platform),
                  'Unexpected Android alignment totals')
            if rc >= 29:
                check({f'M26.{n}' for n in range(6, 13)} <= aligned, 'Missing local zoom alignment')
    changed = [f'{code}.{i}' for code, i in sorted(old.keys() | current.keys())
               if old.get((code, i)) != current.get((code, i))]
    artwork = original_changes(revision, baseline, pages, original.decode('utf-8'), html)
    return dict(android=audit['android'], reference=revision, states=audit['summary'],
                changed=changed, artwork=artwork)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--json', action='store_true', help='emit UTF-8 JSON to stdout only')
    parser.add_argument('--page', help='emit one page, e.g. M16 (implies --json)')
    group = parser.add_mutually_exclusive_group()
    for rc in ANDROID_REFERENCES:
        group.add_argument(f'--android-rc{rc}', action='store_const', dest='android', const=rc,
                           help=f'compare the Android RC {rc} audit with its source and list newer Apple rows')
    args = parser.parse_args()
    html = (DOCS / 'handy-design-v2.html').read_text(encoding='utf-8')
    report = read_matrix(PAGE.read_text(encoding='utf-8'), html)
    if args.android:
        report['comparison'] = android_comparison(report['pages'], args.android, html)
    if args.page:
        report['pages'] = [p for p in report['pages'] if p['id'] == args.page.upper()]
        if not report['pages']:
            parser.error('unknown page')
    if args.json or args.page:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(len(report['pages']), 'pages,', sum(len(p['controls']) for p in report['pages']),
              'controls, all source ranges and originals verified')
        if args.android:
            comparison = report['comparison']
            print(comparison['android'], comparison['states'], 'Changed Apple rows:', ', '.join(comparison['changed']) or 'none')
            art = comparison['artwork']
            print('Changed mobile originals:', ', '.join(art['pages']) or 'none')
            for kind in ('added', 'removed', 'replaced', 'metadata'):
                if art[kind]:
                    print('  ' + kind, ', '.join(art[kind]))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, IndexError, StopIteration, OSError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
