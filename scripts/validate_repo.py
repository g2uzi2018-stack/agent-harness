#!/usr/bin/env python3
"""仓库规范静态校验：检查 YAML 头、Markdown 相对链接与标题锚点、技能目录自包含及字节预算。"""
import re
import sys
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import unquote

try:
    import yaml  # type: ignore
except ImportError:
    yaml = None

BASELINE_MAX_BYTES = 6_500
SKILL_MAX_BYTES = 10_000
REF_MAX_BYTES = 20_000

FENCE_OPEN_RE = re.compile(r'^[ \t]{0,3}(`{3,}|~{3,})')
REF_DEF_RE = re.compile(r'^[ \t]{0,3}\[([^\]]+)\]:[ \t]*(.+?)[ \t]*$')
HEADING_RE = re.compile(r'^[ \t]{0,3}#{1,6}[ \t]+(.+?)[ \t]*#*[ \t]*$')
INLINE_CODE_RE = re.compile(r'(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)')
HTML_COMMENT_RE = re.compile(r'<!--.*?-->', re.DOTALL)


# 枚举 skills/ 下的有效技能目录，并显式收集缺失 SKILL.md 或非目录的异常项
def list_skill_entries(root: Path) -> tuple[list[Path], list[str]]:
    skills_dir = root / 'skills'
    if not skills_dir.is_dir():
        return [], [f'missing skills directory: {skills_dir}']
    valid: list[Path] = []
    errors: list[str] = []
    for entry in sorted(skills_dir.iterdir()):
        if entry.name.startswith('.'):
            continue
        if not entry.is_dir():
            errors.append(f'skills/{entry.name}: unexpected non-directory entry under skills/')
            continue
        if not (entry / 'SKILL.md').is_file():
            errors.append(f'skills/{entry.name}: missing required SKILL.md')
            continue
        valid.append(entry)
    if not valid and not errors:
        errors.append('no skills discovered under skills/')
    return valid, errors


# 解析并校验 SKILL.md 顶部的 YAML 头信息（要求 name 与 description 均为非空字符串）
def parse_frontmatter(skill_md: Path) -> dict[str, str]:
    lines = skill_md.read_text(encoding='utf-8').splitlines()
    if not lines or lines[0].strip() != '---':
        raise RuntimeError(f'{skill_md}: missing YAML frontmatter opening ---')
    end_idx = next((i for i in range(1, len(lines)) if lines[i].rstrip() == '---'), None)
    if end_idx is None:
        raise RuntimeError(f'{skill_md}: missing YAML frontmatter closing ---')
    block = '\n'.join(lines[1:end_idx])
    if yaml is not None:
        try:
            loaded = yaml.safe_load(block)
        except yaml.YAMLError as exc:
            raise RuntimeError(f'{skill_md}: invalid YAML frontmatter: {exc}') from exc
        if not isinstance(loaded, dict):
            raise RuntimeError(f'{skill_md}: YAML frontmatter must be a mapping')
        out: dict[str, str] = {}
        for key in ('name', 'description'):
            val = loaded.get(key)
            if not isinstance(val, str) or not val.strip():
                raise RuntimeError(f'{skill_md}: frontmatter field {key!r} must be a non-empty string')
            out[key] = val.strip()
        return out

    # 无 PyYAML 环境（如精简板端镜像）仅接受单行纯标量键值，拒绝未闭合复合结构
    data: dict[str, str] = {}
    for raw in lines[1:end_idx]:
        stripped = raw.strip()
        if not stripped or stripped.startswith('#'):
            continue
        if ':' not in raw:
            raise RuntimeError(f'{skill_md}: unsupported YAML line without PyYAML: {raw}')
        k, v = raw.split(':', 1)
        key = k.strip()
        val = v.strip()
        if val.startswith(("'", '"')):
            # 引号内的 # 属于原文，结束引号外才允许跟注释。
            quoted = re.fullmatch(r"""('(?:''|[^'])*'|"(?:\\.|[^"\\])*")(?:\s+#.*)?""", val)
            if not quoted:
                raise RuntimeError(f'{skill_md}: invalid quoted YAML value for {key!r}')
            val = quoted[1][1:-1]
            if quoted[1].startswith("'"):
                val = val.replace("''", "'")
        else:
            val = re.split(r'(?:^|\s)#', val, maxsplit=1)[0].strip()
            if not val:
                raise RuntimeError(f'{skill_md}: missing single-line YAML value for {key!r}')
            if val.startswith(('[', '{', '>', '|')) or re.search(r':(\s|$)', val):
                raise RuntimeError(f'{skill_md}: complex YAML value for {key!r} requires PyYAML')
            if key in ('name', 'description') and re.fullmatch(
                r'~|null|true|false|yes|no|on|off|[+-]?(?:\d+\.?\d*|\.\d+)', val, re.I
            ):
                raise RuntimeError(f'{skill_md}: frontmatter field {key!r} must be a non-empty string')
        data[key] = val.strip()
    for key in ('name', 'description'):
        if not data.get(key):
            raise RuntimeError(f'{skill_md}: frontmatter field {key!r} must be a non-empty string')
    return data


# 标题和链接共用围栏、注释过滤逻辑，保留源文件行号。
def markdown_lines(text: str) -> Iterator[tuple[int, str]]:
    text = HTML_COMMENT_RE.sub(lambda m: '\n' * m.group(0).count('\n'), text)
    fence_char, fence_len = '', 0
    for lineno, line in enumerate(text.splitlines(), start=1):
        m_fence = FENCE_OPEN_RE.match(line)
        if m_fence:
            tok = m_fence.group(1)
            if not fence_char:
                fence_char, fence_len = tok[0], len(tok)
                continue
            if tok[0] == fence_char and len(tok) >= fence_len and not line.strip()[len(tok):].strip():
                fence_char, fence_len = '', 0
                continue
        if not fence_char:
            yield lineno, line


# 标题中的标识符保留下划线，重名后缀也不能占用已有标题。
def heading_slugs(md_path: Path) -> set[str]:
    slugs: set[str] = set()
    counts: dict[str, int] = {}
    for _, line in markdown_lines(md_path.read_text(encoding='utf-8')):
        m_head = HEADING_RE.match(line)
        if m_head:
            clean = re.sub(r'(?<![\w`])(_{1,2})(\S(?:.*?\S)?)\1(?![\w`])', r'\2', m_head.group(1))
            clean = INLINE_CODE_RE.sub(r'\2', clean)
            clean = re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', clean)
            base = re.sub(r'[^\w\- ]+', '', clean.strip().lower()).replace(' ', '-')
            if base:
                n = counts.get(base, 0)
                slug = base
                while slug in slugs:
                    n += 1
                    slug = f'{base}-{n}'
                counts[base] = n
                slugs.add(slug)
    return slugs


# 剥离 Markdown 链接目标中的尖括号包裹或末尾可选标题字符串
def strip_link_destination(raw_spec: str) -> str:
    spec = raw_spec.strip()
    if spec.startswith('<'):
        end = spec.find('>')
        return spec if end == -1 else spec[1:end].strip()
    out: list[str] = []
    depth = 0
    for ch in spec:
        if ch == '(':
            depth += 1
            out.append(ch)
        elif ch == ')':
            if depth == 0:
                break
            depth -= 1
            out.append(ch)
        elif ch in (' ', '\t') and depth == 0:
            break
        else:
            out.append(ch)
    return ''.join(out).strip()


# 提取非代码围栏、非行内代码、非 HTML 注释中的所有内联链接与引用式链接
def extract_markdown_links(text: str) -> list[tuple[int, str]]:
    cleaned_lines = [(n, INLINE_CODE_RE.sub('', line)) for n, line in markdown_lines(text)]
    ref_defs: dict[str, str] = {}
    for _, line in cleaned_lines:
        if m := REF_DEF_RE.match(line):
            ref_defs.setdefault(m.group(1).strip().lower(), strip_link_destination(m.group(2)))

    found: list[tuple[int, str]] = []
    for lineno, line in cleaned_lines:
        if REF_DEF_RE.match(line):
            continue
        i, n = 0, len(line)
        while i < n:
            lb = line.find('[', i)
            if lb == -1:
                break
            rb = line.find(']', lb + 1)
            if rb == -1:
                break
            label = line[lb + 1:rb]
            if rb + 1 < n and line[rb + 1] == '(':
                depth, j, in_angle = 1, rb + 2, False
                while j < n and depth > 0:
                    c = line[j]
                    if c == '<':
                        in_angle = True
                    elif c == '>':
                        in_angle = False
                    elif not in_angle:
                        depth += (1 if c == '(' else -1 if c == ')' else 0)
                    j += 1
                if depth == 0:
                    found.append((lineno, strip_link_destination(line[rb + 2:j - 1])))
                    i = j
                    continue
            elif rb + 1 < n and line[rb + 1] == '[':
                rb2 = line.find(']', rb + 2)
                if rb2 != -1:
                    ref_key = (line[rb + 2:rb2].strip() or label.strip()).lower()
                    found.append((lineno, ref_defs.get(ref_key, f'__UNRESOLVED_REF__:{ref_key}')))
                    i = rb2 + 1
                    continue
            # 简写引用 [名称] 仅在存在同名定义时才是链接。
            if label.strip().lower() in ref_defs:
                found.append((lineno, ref_defs[label.strip().lower()]))
            i = rb + 1
    return found


# 完整校验仓库字节预算、YAML 头、相对链接与锚点，并禁止技能内部链接越出自身目录（保证 copy 模式自包含）
def validate_repo(root: Path) -> list[str]:
    errors: list[str] = []
    baseline = root / 'baseline' / 'AGENTS.md'
    if not baseline.is_file():
        errors.append(f'missing baseline file: {baseline}')
    elif baseline.stat().st_size > BASELINE_MAX_BYTES:
        errors.append(f'baseline exceeds {BASELINE_MAX_BYTES} B budget: {baseline.stat().st_size} B ({baseline})')

    skills, skill_errors = list_skill_entries(root)
    errors.extend(skill_errors)

    for skill_dir in skills:
        skill_md = skill_dir / 'SKILL.md'
        if skill_md.stat().st_size > SKILL_MAX_BYTES:
            errors.append(f'{skill_md.relative_to(root)} exceeds {SKILL_MAX_BYTES} B budget: {skill_md.stat().st_size} B')
        try:
            fm = parse_frontmatter(skill_md)
            if fm.get('name') != skill_dir.name:
                errors.append(f"{skill_md.relative_to(root)}: frontmatter name '{fm.get('name')}' != '{skill_dir.name}'")
        except RuntimeError as exc:
            errors.append(str(exc))

        refs_dir = skill_dir / 'references'
        if refs_dir.is_dir():
            for ref in sorted(refs_dir.glob('*.md')):
                if ref.stat().st_size > REF_MAX_BYTES:
                    errors.append(f'{ref.relative_to(root)} exceeds {REF_MAX_BYTES} B budget: {ref.stat().st_size} B')

    md_files = [p for p in (root / 'README.md', baseline) if p.is_file()]
    if (root / 'skills').is_dir():
        md_files.extend(sorted((root / 'skills').rglob('*.md')))

    slug_cache: dict[Path, set[str]] = {}
    skills_root = (root / 'skills').resolve()

    for md in md_files:
        text = md.read_text(encoding='utf-8')
        if 'siyuan://' in text and md.name != 'README.md':
            errors.append(f'{md.relative_to(root)}: contains unmigrated siyuan:// link')

        md_resolved = md.resolve()
        enclosing_skill: Path | None = None
        if md_resolved.is_relative_to(skills_root):
            parts = md_resolved.relative_to(skills_root).parts
            if parts:
                enclosing_skill = (skills_root / parts[0]).resolve()

        for lineno, dest in extract_markdown_links(text):
            if not dest:
                errors.append(f'{md.relative_to(root)}:{lineno}: empty link destination')
                continue
            if dest.startswith('__UNRESOLVED_REF__:'):
                errors.append(f"{md.relative_to(root)}:{lineno}: unresolved reference link [{dest.split(':', 1)[1]}]")
                continue
            if dest.lower().startswith(('http://', 'https://', 'mailto:')):
                continue
            path_part, sep, frag = dest.partition('#')
            path_part = path_part.partition('?')[0]
            target_path = md_resolved if not path_part else (md.parent / unquote(path_part)).resolve()
            if not target_path.exists():
                errors.append(f'{md.relative_to(root)}:{lineno}: broken relative link -> {dest}')
                continue
            if enclosing_skill is not None and not target_path.is_relative_to(enclosing_skill):
                errors.append(f'{md.relative_to(root)}:{lineno}: link escapes skill directory -> {dest}')
            if sep and frag and target_path.is_file() and target_path.suffix.lower() == '.md':
                if target_path not in slug_cache:
                    slug_cache[target_path] = heading_slugs(target_path)
                if unquote(frag).strip().lower() not in slug_cache[target_path]:
                    errors.append(f'{md.relative_to(root)}:{lineno}: missing heading anchor #{frag} in {dest}')

    return errors


# 打印基线与各技能的当前 UTF-8 字节开销摘要
def print_budget_report(root: Path) -> None:
    print('=== Context Budget Summary ===')
    baseline = root / 'baseline' / 'AGENTS.md'
    if baseline.is_file():
        print(f'  baseline/AGENTS.md: {baseline.stat().st_size:,} B (cap {BASELINE_MAX_BYTES:,} B)')
    skills, _ = list_skill_entries(root)
    for skill_dir in skills:
        s_md = skill_dir / 'SKILL.md'
        refs = sorted((skill_dir / 'references').glob('*.md')) if (skill_dir / 'references').is_dir() else []
        print(f'  skills/{skill_dir.name}/SKILL.md: {s_md.stat().st_size:,} B '
              f'(+ {len(refs)} refs totaling {sum(r.stat().st_size for r in refs):,} B)')


# 直接执行和安装前校验共用同一份结果与退出状态。
def report_validation(root: Path) -> bool:
    try:
        errors = validate_repo(root)
        print_budget_report(root)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f'Repository validation FAILED: {exc}', file=sys.stderr)
        return False
    if errors:
        print('Repository validation FAILED:', file=sys.stderr)
        for err in errors:
            print(f'  - {err}', file=sys.stderr)
        return False
    print('Repository validation: PASS (YAML frontmatter, Markdown links/anchors, self-containment, and byte budgets OK)')
    return True


if __name__ == '__main__':
    sys.exit(0 if report_validation(Path(__file__).resolve().parents[1]) else 1)
