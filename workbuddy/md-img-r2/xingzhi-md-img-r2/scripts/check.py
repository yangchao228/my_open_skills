"""Offline Markdown image review, adapted from md-img-r2 and its preview prototype."""
import argparse
from bisect import bisect_right
from collections import defaultdict
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from urllib.parse import unquote

FENCE = re.compile(r'^(?: {0,3}> ?)* {0,3}(?:(?:[-+*]|\d{1,9}[.)])[ \t]+)?(`{3,}|~{3,})')
CLOSE_FENCE = re.compile(r'^(?: {0,3}> ?)*[ \t]*(`{3,}|~{3,})[ \t]*[\r\n]*$')
INDENTED = re.compile(r'^(?: {0,3}> ?)*(?: {4}|\t)')
# Match the first literal, including its contents, before looking for the next.
# For example, an HTML tag inside a backtick span must not hide later prose.
LITERAL = re.compile(
    r'<!--.*?(?:-->|\Z)|<(?P<tag>pre|code|script|style|textarea)\b[^>]*>.*?(?:</(?P=tag)\s*>|\Z)'
    r'|(?<!`)(?P<ticks>`+)(?!`)(?:(?!\r?\n[ \t]*\r?\n).)*?(?<!`)(?P=ticks)(?!`)',
    re.I | re.S)
INLINE = re.compile(r'(?<!\\)!\[(?:\\.|[^\]\\\n])*\]\(')
REFERENCE = re.compile(r'(?<!\\)(!?)\[([^\[\]\n]*)\]\[([^\[\]\n]*)\]')
DEFINITION = re.compile(r'^ {0,3}\[([^\]\n]+)\]:[ \t]*(.*)$', re.M)
IMG = re.compile(r"""<img\b(?:[^>"']|"[^"]*"|'[^']*')*>""", re.I)
ATTR = re.compile(r"""\s+([^\s=/>]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""")
TITLE = re.compile(r"""\s+(?:"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|\([^()]*\))\s*$""")
MAGIC = {'.png': b'\x89PNG\r\n\x1a\n', '.gif': (b'GIF87a', b'GIF89a'),
         '.jpg': b'\xff\xd8\xff', '.jpeg': b'\xff\xd8\xff'}
MAX_MD = 2 * 1024 * 1024

def hide_code(text):
    """Keep positions and line breaks stable in the original UTF-8 text."""
    def blank(x):
        return re.sub(r'[^\r\n]', ' ', x)
    lines, fence = [], ''
    for line in text.splitlines(True):
        match = (CLOSE_FENCE if fence else FENCE).match(line)
        # A backtick in the info string rules out an opening backtick fence.
        if not fence and match and match[1][0] == '`' and '`' in line[match.end():]:
            match = None
        if fence:
            if match and match[1].startswith(fence):
                fence = ''
        elif match:
            fence = match[1]
        elif not INDENTED.match(line):
            lines.append(line)
            continue
        lines.append(blank(line))
    return LITERAL.sub(lambda m: blank(m[0]), ''.join(lines))

def destination(part, start, issue):
    left = start + len(part) - len(part.lstrip())
    value = TITLE.sub('', part.strip()).strip()
    if value.startswith('<') and value.endswith('>'):
        left += 1
        value = value[1:-1]
    elif any(c.isspace() for c in value):
        issue(left, '图片地址含空格，请用 <...> 包裹路径或把空格编码为 %20')
        return None
    return left, left + len(value)

def closing(text, start):
    depth, quote, escape = 1, '', False
    for pos in range(start, len(text)):
        ch = text[pos]
        if ch in '\r\n':
            break
        if escape:
            escape = False
        elif ch == '\\':
            escape = True
        elif quote:
            if ch == quote:
                quote = ''
        elif ch == '<' and not text[start:pos].strip():
            quote = '>'
        elif ch in ('"', "'") and pos > start and text[pos-1].isspace():
            quote = ch
        elif ch == '(':
            depth += 1
        elif ch == ')':
            depth -= 1
            if not depth:
                return pos
    return None

def label(raw):
    return ' '.join(raw.split()).casefold()

def collect(text, issue):
    clean = hide_code(text)
    spans, used, shared, definitions = [], defaultdict(list), set(), defaultdict(list)
    for m in IMG.finditer(clean):
        src = [a for a in ATTR.finditer(m[0]) if a[1].lower() == 'src']
        if len(src) != 1:
            issue(m.start(), 'img 标签需有唯一的 src 地址')
            continue
        a = src[0]
        i = next(i for i in (2, 3, 4) if a[i] is not None)
        spans.append((m.start()+a.start(i), m.start()+a.end(i), []))
    clean = IMG.sub(lambda m: re.sub(r'[^\n]', ' ', m[0]), clean)
    cursor = 0
    for m in INLINE.finditer(clean):
        if m.start() < cursor:
            continue
        end = closing(clean, m.end())
        if end is None:
            issue(m.start(), '图片语法未闭合或跨行，请手动核对')
            cursor = clean.find('\n', m.end())
            if cursor < 0:
                break
        else:
            target = destination(clean[m.end():end], m.end(), issue)
            if target is not None:
                spans.append((*target, []))
            cursor = end + 1
    for m in REFERENCE.finditer(clean):
        key = label(m[3] or m[2])
        if m[1]:
            used[key].append(m.start())
        else:
            shared.add(key)
    for m in DEFINITION.finditer(clean):
        definitions[label(m[1])].append(m)
    shortcuts = set(label(m[1]) for m in re.finditer(r'(?<![!\]])\[([^\]\n]+)\](?![\[:(])', clean))
    for match in re.finditer(r'(?<!\\)!\[([^\]\n]+)\](?![\[(])', clean):
        key = label(match[1])
        if key in definitions:
            used[key].append(match.start())
    for key, uses in used.items():
        if not definitions[key]:
            for pos in uses:
                issue(pos, '引用式图片缺少定义，请补充对应的标签和地址')
        elif len(definitions[key]) > 1:
            for m in definitions[key]:
                issue(m.start(), '引用式图片定义重复，请为该标签只保留一处定义')
        elif key in shared or key in shortcuts:
            issue(min(uses), '图片与普通链接共用定义，请先拆分标签')
        else:
            m = definitions[key][0]
            target = destination(m[2], m.start(2), issue)
            if target is not None:
                spans.append((*target, uses))
    return sorted(spans)

def image(root, raw):
    if not raw.strip():
        raise ValueError('空图片地址')
    if raw.lower().startswith(('http://','https://','//','data:')):
        return None
    value = unquote(raw)
    if any(ch in value for ch in ('?', '#', ':', '\\', '\x00')):
        raise ValueError('特殊地址需人工核对')
    part = Path(value)
    if part.is_absolute() or '..' in part.parts:
        raise ValueError('超出文章目录')
    p = root
    for piece in part.parts:
        p = p / piece
        if p.is_symlink():
            raise ValueError('软链接需改为文章目录内的图片')
    if not p.is_file() or not p.resolve().is_relative_to(root):
        raise ValueError('缺少图片')
    ext = p.suffix.lower()
    if ext not in {*MAGIC, '.webp', '.avif'}:
        raise ValueError('非支持的图片格式')
    with p.open('rb') as f:
        head = f.read(16)
    if ext == '.webp':
        valid = head.startswith(b'RIFF') and head[8:12] == b'WEBP'
    elif ext == '.avif':
        valid = head[4:12] in (b'ftypavif', b'ftypavis')
    else:
        valid = head.startswith(MAGIC[ext])
    if not valid:
        raise ValueError('文件头与图片类型不符')
    return p

def scan(doc):
    if doc.is_symlink() or doc.suffix.lower() not in ('.md', '.markdown') or not doc.is_file():
        raise ValueError('请指定真实的本地 Markdown 文件')
    if doc.stat().st_size > MAX_MD:
        raise ValueError('文章超过 2 MiB，请拆分后再检查')
    text = doc.read_bytes().decode('utf-8')
    clean = text.removeprefix('\ufeff')
    # Keep offsets identical to the original while recognizing old Mac line endings.
    view = re.sub(r'\r(?!\n)', '\n', clean)
    starts = [m.end() for m in re.finditer('\n', view)]
    line = lambda n: 1 + bisect_right(starts, n)
    groups, issues, skipped = {}, [], []
    def issue(pos, reason):
        issues.append({'行':line(pos), '原因':reason})
    last = 0
    root = doc.parent.resolve()
    for start, end, uses in collect(view, issue):
        if start < last:
            issue(start, '语法范围重叠，需人工核对')
            continue
        last = end
        try:
            path = image(root, clean[start:end])
        except ValueError as exc:
            issue(start, str(exc))
            continue
        if path is None:
            skipped.append(line(start))
        else:
            groups.setdefault(path, []).append((start, end, uses))
    rows = []
    for i, refs in enumerate(groups.values(), 1):
        row = {'序号':i, '行':[line(a) for a, _, _ in refs]}
        if any(uses for _, _, uses in refs):
            row['使用行'] = sorted(line(pos) for a, _, uses in refs for pos in (uses or [a]))
            row['逐处对应'] = [
                {'使用行': sorted(line(pos) for pos in uses) if uses else [line(a)],
                 '地址行': line(a), '类型': '引用定义' if uses else '直接地址'}
                for a, _, uses in refs
            ]
        rows.append(row)
    report = {'模式':'只读检查','本地图片数':len(rows),'引用位置':rows,
              '跳过外链和内嵌图':len(skipped),'跳过行':skipped,
              '待处理':sorted(issues,key=lambda x:x['行'])}
    return text, clean, groups, report

def mapping(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError('映射表含重复键，请每张图只填一次')
    return data

URL = re.compile(r'https://(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,63}/(?:[a-zA-Z0-9._~/-]|%[0-9a-fA-F]{2})+')

def links(source, groups, root):
    count = len(groups)
    if not count:
        raise ValueError('没有可替换的本地图片，无需另存')
    if isinstance(source, list):
        data = {str(i): value for i,value in enumerate(source, 1)}
    else:
        if source.is_symlink() or not source.is_file() or source.suffix.lower() != '.json' or source.stat().st_size > MAX_MD:
            raise ValueError('请选择本地 JSON 映射表')
        data = json.loads(source.read_bytes().decode('utf-8-sig'), object_pairs_hook=mapping)
    if not isinstance(data, dict):
        raise ValueError('请提供由序号或图片相对路径对应直链的 JSON 对象')
    if set(data) != {str(i) for i in range(1,count+1)}:
        if any(key.isdecimal() for key in data):
            raise ValueError('链接序号与本地图片不匹配，请勿混用序号和路径')
        # Compare only lexical paths. Never resolve or open a map-supplied path.
        expected = {p.relative_to(root): str(i) for i, p in enumerate(groups, 1)}
        normalized = {}
        for key, url in data.items():
            index = expected.get(Path(unquote(key)))
            if index is None:
                raise ValueError('映射表含未识别的路径，请只使用本文图片的相对路径')
            if index in normalized:
                raise ValueError('相对路径重复，请每张图只填一次')
            normalized[index] = url
        if len(normalized) != count:
            raise ValueError('映射表缺少图片路径，请为每张本地图片提供一条直链')
        data = normalized
    for url in data.values():
        if not isinstance(url,str) or not URL.fullmatch(url) or '..' in unquote(url).split('/'):
            raise ValueError('请使用不带凭据、查询参数或片段的完整 HTTPS 图片直链，特殊字符请编码')
    return data

def digest(path):
    h = sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(65536), b''):
            h.update(block)
    return h.hexdigest()

def review(doc, table=None, confirm=None):
    original, text, groups, report = scan(doc)
    if confirm is not None and table is None:
        raise ValueError('另存需要先预览链接映射')
    if report['待处理'] or table is None:
        return report
    values = links(table, groups, doc.parent.resolve())
    out = doc.with_name(doc.stem + '.linked.md')
    if out.is_symlink() or out.exists():
        raise ValueError('同名新稿已存在，未覆盖。请先手动移走或改名')
    changes = []
    targets = {}
    version = [str(doc.resolve()), sha256(original.encode()).hexdigest(), values]
    for row, (path, positions) in zip(report['引用位置'], groups.items()):
        fingerprint = digest(path)
        version.append(fingerprint)
        url = values[str(row['序号'])]
        if targets.setdefault(url, fingerprint) != fingerprint:
            raise ValueError('不同图片对应了同一目标直链，请核对图片和链接后再预览')
        row['目标'] = url
        changes.extend((a,b,url) for a,b,_ in positions)
    ticket = sha256(json.dumps(version, sort_keys=True).encode()).hexdigest()[:16]
    report.update({'模式':'替换预览','替换处数':len(changes),'新稿':out.name,'确认码':ticket})
    if confirm is None:
        return report
    if confirm != ticket:
        raise ValueError('确认码与本次预览不符。请重新预览并确认')
    pieces, cursor = [original[:len(original)-len(text)]], 0
    for start,end,url in sorted(changes):
        pieces.extend((text[cursor:start], url))
        cursor = end
    pieces.append(text[cursor:])
    data = ''.join(pieces).encode('utf-8')
    if doc.is_symlink() or doc.read_bytes() != original.encode():
        raise ValueError('原稿已变动，请重新预览')
    # Exclusive creation, including for dangling symlinks. Never open the source for writing.
    with os.fdopen(os.open(out, os.O_WRONLY|os.O_CREAT|os.O_EXCL, 0o600), 'wb') as f:
        f.write(data)
    if out.read_bytes() != data:
        raise OSError('verification failed')
    report.pop('确认码')
    report.update({'模式':'已另存','新稿':out.name, '已核对新稿':True})
    return report

def main():
    parser = argparse.ArgumentParser(description='行之 · Markdown 图片助手')
    parser.add_argument('article', type=Path)
    sources = parser.add_mutually_exclusive_group()
    sources.add_argument('--map', type=Path)
    sources.add_argument('--urls', nargs='+')
    parser.add_argument('--confirm')
    a = parser.parse_args()
    try:
        result = review(a.article, a.map or a.urls, a.confirm)
    except (OSError, UnicodeError, RuntimeError, json.JSONDecodeError):
        result = {'错误':'文件操作或内容解析失败。请核对目录权限、UTF-8 编码、JSON 格式及目标文件状态'}
    except ValueError as exc:
        result = {'错误':str(exc)}
    print(json.dumps(result, ensure_ascii=False))
    return 2 if result.get('错误') or result.get('待处理') else 0

if __name__ == '__main__':
    raise SystemExit(main())
