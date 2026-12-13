#!/usr/bin/env python3
"""将 agent-harness 全局基线与技能原子挂载或拷贝至 Codex、Claude Code 与 AGY，并支持落盘校验。"""
import argparse
import datetime as dt
import json
import os
import re
import shutil
import sys
import uuid
from pathlib import Path

from validate_repo import (
    extract_markdown_links,
    list_skill_entries,
    print_budget_report,
    validate_repo,
)


def repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


# 备份统一置于客户端扫描范围之外的缓存目录，防止备份目录被误识别为重复技能
def backup_root() -> Path:
    cache = Path(os.environ.get('XDG_CACHE_HOME') or (Path.home() / '.cache')).expanduser()
    return cache / 'agent-harness-backups'


def target_roots() -> tuple[Path, Path, Path]:
    home = Path.home()
    codex_dir = Path(os.environ.get('CODEX_HOME') or (home / '.codex')).expanduser()
    claude_dir = Path(os.environ.get('CLAUDE_CONFIG_DIR') or (home / '.claude')).expanduser()
    agy_dir = Path(os.environ.get('AGY_CONFIG_DIR') or (home / '.gemini' / 'config')).expanduser()
    return codex_dir, claude_dir, agy_dir


# 安全解析真实路径；悬空软链、循环软链或不存在路径返回 None 而非抛异常崩溃
def safe_realpath(path: Path) -> Path | None:
    try:
        os.lstat(path)
        if os.path.islink(path):
            os.stat(path)
        return Path(os.path.realpath(path))
    except OSError:
        return None


# 写入前逐级检查父路径：拦截坏父级软链、非目录阻塞节点，以及目标路径与本仓库重叠
def preflight_parent_dir(parent: Path, repo: Path) -> None:
    expanded = Path(os.path.abspath(parent.expanduser()))
    cur = Path(expanded.anchor)
    for part in expanded.parts[1:]:
        cur = cur / part
        try:
            os.lstat(cur)
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise RuntimeError(f'unusable ancestor path {cur}: {exc}') from exc
        if os.path.islink(cur):
            try:
                os.stat(cur)
            except OSError as exc:
                raise RuntimeError(f'broken or cyclic symlink in parent path: {cur} ({exc})') from exc
            if not os.path.isdir(cur):
                raise RuntimeError(f'parent symlink does not point to a directory: {cur}')
        elif not cur.is_dir():
            raise RuntimeError(f'parent path component is not a directory: {cur}')

    repo_real = Path(os.path.realpath(repo))
    probe = expanded
    while not os.path.exists(probe) and probe != probe.parent:
        probe = probe.parent
    probe_real = Path(os.path.realpath(probe)) / expanded.relative_to(probe)
    if probe_real == repo_real or repo_real in probe_real.parents or probe_real in repo_real.parents:
        raise RuntimeError(f'target directory overlaps agent-harness repository: {parent} ({probe_real})')


def preflight_target(dst: Path, repo: Path) -> None:
    preflight_parent_dir(dst.parent, repo)
    repo_real = Path(os.path.realpath(repo))
    if os.path.lexists(dst) and not os.path.islink(dst):
        dst_real = Path(os.path.realpath(dst))
        if dst_real == repo_real or dst_real in repo_real.parents or repo_real in dst_real.parents:
            raise RuntimeError(f'target overlaps agent-harness repository: {dst} ({dst_real})')


# 逐文件精确比对两个目录的完整相对路径集合与字节内容（忽略 __pycache__ 与 *.pyc）
def trees_equal(src_dir: Path, dst_dir: Path) -> bool:
    if os.path.islink(dst_dir) or not dst_dir.is_dir():
        return False

    def collect(base: Path) -> dict[Path, bytes] | None:
        items: dict[Path, bytes] = {}
        for root_str, dirs, files in os.walk(base, followlinks=False):
            dirs[:] = [d for d in dirs if d != '__pycache__']
            rel_root = Path(root_str).relative_to(base)
            if any(os.path.islink(Path(root_str) / d) for d in dirs):
                return None
            for f in files:
                if f.endswith(('.pyc', '.pyo')):
                    continue
                p = Path(root_str) / f
                if os.path.islink(p) or not p.is_file():
                    return None
                items[rel_root / f] = p.read_bytes()
        return items

    src_map = collect(src_dir)
    return src_map is not None and src_map == collect(dst_dir)


def move_to_external_backup(path: Path, session_bkp_dir: Path) -> Path:
    session_bkp_dir.mkdir(parents=True, exist_ok=True)
    safe_label = re.sub(r'[^A-Za-z0-9_.-]+', '_', str(path).strip('/'))
    bkp = session_bkp_dir / f'{safe_label}-{uuid.uuid4().hex[:8]}'
    shutil.move(str(path), str(bkp))
    return bkp


def stage_parent_for(dst: Path) -> Path:
    if dst.parent.name == 'skills' and dst.parent.parent.exists():
        return dst.parent.parent
    return dst.parent


def cleanup_staged(staged: Path) -> None:
    if not os.path.lexists(staged):
        return
    if not os.path.islink(staged) and staged.is_dir():
        shutil.rmtree(staged, ignore_errors=True)
    else:
        try:
            os.unlink(staged)
        except OSError:
            pass


# 先在新位置完成暂存，再原子切换至目标路径；若切换失败自动回滚原对象，避免写满中断导致入口丢失
def atomic_swap(staged: Path, dst: Path, session_bkp_dir: Path, keep_backup: bool) -> Path | None:
    hold: Path | None = None
    if os.path.lexists(dst):
        hold = stage_parent_for(dst) / f'.agent-harness-hold-{uuid.uuid4().hex[:10]}'
        os.rename(dst, hold)
    try:
        os.rename(staged, dst)
    except OSError as exc:
        if hold is not None and not os.path.lexists(dst):
            try:
                os.rename(hold, dst)
            except OSError as rb_exc:
                raise RuntimeError(f'swap failed ({exc}) and rollback failed ({rb_exc}); held at {hold}') from rb_exc
        raise
    if hold is None:
        return None
    if keep_backup:
        return move_to_external_backup(hold, session_bkp_dir)
    cleanup_staged(hold)
    return None


def install_file(src: Path, dst: Path, mode: str, session_bkp_dir: Path) -> str:
    dst.parent.mkdir(parents=True, exist_ok=True)
    src_real = Path(os.path.realpath(src))
    dst_exists = os.path.lexists(dst)
    dst_real = safe_realpath(dst) if dst_exists else None

    if mode == 'symlink' and dst_exists and os.path.islink(dst) and dst_real == src_real:
        return f'ok (symlink exists): {dst} -> {src}'
    if mode == 'copy' and dst_exists and not os.path.islink(dst) and dst.is_file() and dst.read_bytes() == src.read_bytes():
        return f'ok (copy up-to-date): {dst}'

    keep_backup = dst_exists and not (
        (os.path.islink(dst) and dst_real == src_real)
        or (not os.path.islink(dst) and dst.is_file() and dst.read_bytes() == src.read_bytes())
    )
    s_parent = stage_parent_for(dst)
    s_parent.mkdir(parents=True, exist_ok=True)
    staged = s_parent / f'.agent-harness-stage-{uuid.uuid4().hex[:10]}'
    try:
        if mode == 'symlink':
            os.symlink(src, staged)
        else:
            shutil.copy2(src, staged)
        bkp = atomic_swap(staged, dst, session_bkp_dir, keep_backup=keep_backup)
    finally:
        cleanup_staged(staged)

    suffix = f' [backed up previous to {bkp}]' if bkp else ''
    return f'{"linked" if mode == "symlink" else "copied"}: {dst} <- {src}{suffix}'


def install_dir(src: Path, dst: Path, mode: str, session_bkp_dir: Path) -> str:
    dst.parent.mkdir(parents=True, exist_ok=True)
    src_real = Path(os.path.realpath(src))
    dst_exists = os.path.lexists(dst)
    dst_real = safe_realpath(dst) if dst_exists else None

    if mode == 'symlink' and dst_exists and os.path.islink(dst) and dst_real == src_real:
        return f'ok (symlink exists): {dst} -> {src}'
    if mode == 'copy' and dst_exists and not os.path.islink(dst) and dst.is_dir() and trees_equal(src, dst):
        return f'ok (copy up-to-date): {dst}'

    keep_backup = dst_exists and not (
        (os.path.islink(dst) and dst_real == src_real)
        or (not os.path.islink(dst) and dst.is_dir() and trees_equal(src, dst))
    )
    s_parent = stage_parent_for(dst)
    s_parent.mkdir(parents=True, exist_ok=True)
    staged = s_parent / f'.agent-harness-stage-{uuid.uuid4().hex[:10]}'
    try:
        if mode == 'symlink':
            os.symlink(src, staged, target_is_directory=True)
        else:
            shutil.copytree(src, staged, symlinks=False, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        bkp = atomic_swap(staged, dst, session_bkp_dir, keep_backup=keep_backup)
    finally:
        cleanup_staged(staged)

    suffix = f' [backed up previous to {bkp}]' if bkp else ''
    return f'{"linked" if mode == "symlink" else "copied"}: {dst} <- {src}{suffix}'


# 按 AGY 全局 skills.json 规则解析路径：支持绝对路径、~/ 主目录路径及相对配置目录的路径
def resolve_agy_manifest_path(raw_path: str, agy_dir: Path) -> Path:
    if raw_path.startswith('~/'):
        base = Path.home() / raw_path[2:]
    elif raw_path == '~':
        base = Path.home()
    elif os.path.isabs(raw_path):
        base = Path(raw_path)
    else:
        base = agy_dir / raw_path
    return Path(os.path.realpath(base))


def parse_agy_manifest(manifest: Path) -> dict:
    try:
        data = json.loads(manifest.read_text(encoding='utf-8'))
    except ValueError as exc:
        raise RuntimeError(f'{manifest}: invalid JSON ({exc})') from exc
    if not isinstance(data, dict):
        raise RuntimeError(f'{manifest}: top-level JSON value must be an object')
    if 'entries' in data:
        if not isinstance(data['entries'], list):
            raise RuntimeError(f'{manifest}: "entries" must be a list')
        for idx, item in enumerate(data['entries']):
            if not isinstance(item, dict) or not isinstance(item.get('path'), str) or not item['path'].strip():
                raise RuntimeError(f'{manifest}: entries[{idx}] must be an object with a non-empty string "path"')
            for flt in ('include_only', 'exclude'):
                if flt in item and (not isinstance(item[flt], list) or not all(isinstance(x, str) for x in item[flt])):
                    raise RuntimeError(f'{manifest}: entries[{idx}].{flt} must be a list of strings')
    if 'exclude' in data and (not isinstance(data['exclude'], list) or not all(isinstance(x, str) for x in data['exclude'])):
        raise RuntimeError(f'{manifest}: top-level "exclude" must be a list of strings')
    return data


def agy_filtered_skills(data: dict, entry: dict, skills: list[Path]) -> list[str]:
    blocked: list[str] = []
    top_ex = data.get('exclude', [])
    ent_ex = entry.get('exclude', [])
    ent_inc = entry.get('include_only')
    for s in skills:
        s_str = str(Path(os.path.realpath(s)))
        if any((p == s.name if '/' not in p else s_str.endswith(p)) for p in top_ex):
            blocked.append(f'{s.name} (excluded by top-level exclude)')
            continue
        if any((p == s.name if '/' not in p else s_str.endswith(p)) for p in ent_ex):
            blocked.append(f'{s.name} (excluded by entry exclude)')
            continue
        if ent_inc is not None:
            valid_inc = [p.strip('/') for p in ent_inc if not p.startswith('/') and '..' not in p.split('/')]
            if s.name not in valid_inc:
                blocked.append(f'{s.name} (omitted by entry include_only)')
    return blocked


def write_json_atomic(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.parent / f'.{path.name}.tmp-{uuid.uuid4().hex[:10]}'
    try:
        staged.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        os.replace(staged, path)
    finally:
        cleanup_staged(staged)


# 同步 AGY 技能配置，并在 symlink 与 copy 模式互切时清理另一模式的旧残留入口
def sync_agy_skills(root: Path, skills: list[Path], agy_dir: Path, mode: str, session_bkp_dir: Path) -> list[str]:
    msgs: list[str] = []
    skills_real = Path(os.path.realpath(root / 'skills'))
    manifest = agy_dir / 'skills.json'

    if mode == 'symlink':
        for s in skills:
            stale = agy_dir / 'skills' / s.name
            if os.path.lexists(stale):
                is_same = (os.path.islink(stale) and safe_realpath(stale) == Path(os.path.realpath(s))) or (
                    not os.path.islink(stale) and stale.is_dir() and trees_equal(s, stale)
                )
                if is_same:
                    cleanup_staged(stale)
                    msgs.append(f'removed redundant AGY skill snapshot: {stale}')
                else:
                    bkp = move_to_external_backup(stale, session_bkp_dir)
                    msgs.append(f'moved pre-existing AGY skill {stale} -> {bkp}')

        data = parse_agy_manifest(manifest) if manifest.is_file() else {}
        entries = data.setdefault('entries', [])
        matched = next((e for e in entries if resolve_agy_manifest_path(e['path'], agy_dir) == skills_real), None)
        if matched is None:
            matched = {'path': str(skills_real)}
            entries.append(matched)
            write_json_atomic(manifest, data)
            msgs.append(f'registered AGY skills.json: {manifest} -> {skills_real}')
        else:
            msgs.append(f'ok (AGY skills.json entry exists): {manifest} -> {matched["path"]}')
        blocked = agy_filtered_skills(data, matched, skills)
        if blocked:
            raise RuntimeError(f'AGY skills.json filters out skills: {", ".join(blocked)}')
        return msgs

    if manifest.is_file():
        data = parse_agy_manifest(manifest)
        entries = data.get('entries', [])
        kept = [e for e in entries if resolve_agy_manifest_path(e['path'], agy_dir) != skills_real]
        if len(kept) != len(entries):
            data['entries'] = kept
            write_json_atomic(manifest, data)
            msgs.append(f'unregistered repo path from AGY skills.json for copy mode: {manifest}')
    for s in skills:
        msgs.append(install_dir(s, agy_dir / 'skills' / s.name, 'copy', session_bkp_dir))
    return msgs


def preflight_all_targets(root: Path, skills: list[Path], codex_dir: Path, claude_dir: Path, agy_dir: Path, mode: str) -> None:
    targets: list[tuple[str, Path]] = [
        ('Codex baseline', codex_dir / 'AGENTS.md'),
        ('Claude baseline', claude_dir / 'CLAUDE.md'),
        ('AGY baseline', agy_dir / 'AGENTS.md'),
    ]
    for s in skills:
        targets.append((f'Codex skill {s.name}', codex_dir / 'skills' / s.name))
        targets.append((f'Claude skill {s.name}', claude_dir / 'skills' / s.name))
        if mode == 'copy':
            targets.append((f'AGY skill {s.name}', agy_dir / 'skills' / s.name))
    if mode == 'symlink':
        preflight_parent_dir(agy_dir, root)
        manifest = agy_dir / 'skills.json'
        if os.path.lexists(manifest):
            if os.path.islink(manifest) and safe_realpath(manifest) is None:
                raise RuntimeError(f'broken symlink at AGY manifest: {manifest}')
            if not manifest.is_file():
                raise RuntimeError(f'AGY manifest path is not a regular file: {manifest}')
            parse_agy_manifest(manifest)

    seen_locations: dict[Path, str] = {}
    for label, dst in targets:
        preflight_target(dst, root)
        parent_real = Path(os.path.realpath(dst.parent)) if dst.parent.exists() else Path(os.path.abspath(dst.parent))
        loc_key = parent_real / dst.name
        if loc_key in seen_locations:
            raise RuntimeError(f'colliding target paths between {seen_locations[loc_key]} and {label}: {loc_key}')
        seen_locations[loc_key] = label


# 校验三端落盘文件的软链源身份或拷贝目录完整字节一致性，并检查 Codex 覆盖文件与 AGY 过滤项
def check_installed(root: Path, expected_mode: str | None = None) -> tuple[list[str], list[str]]:
    issues: list[str] = []
    warnings: list[str] = []
    baseline = root / 'baseline' / 'AGENTS.md'
    baseline_real = Path(os.path.realpath(baseline))
    baseline_bytes = baseline.read_bytes()
    skills, _ = list_skill_entries(root)
    codex_dir, claude_dir, agy_dir = target_roots()

    default_agy = (Path.home() / '.gemini' / 'config').expanduser()
    if os.environ.get('AGY_CONFIG_DIR') and Path(os.path.abspath(agy_dir)) != Path(os.path.abspath(default_agy)):
        warnings.append(f'AGY_CONFIG_DIR is set to {agy_dir}; AGY CLI natively scans {default_agy}')

    override_md = codex_dir / 'AGENTS.override.md'
    if override_md.is_file() and override_md.stat().st_size > 0:
        issues.append(f'Codex override file exists and shadows AGENTS.md: {override_md}')

    for label, rule_path in (
        ('Codex baseline', codex_dir / 'AGENTS.md'),
        ('Claude baseline', claude_dir / 'CLAUDE.md'),
        ('AGY baseline', agy_dir / 'AGENTS.md'),
    ):
        if not os.path.lexists(rule_path):
            issues.append(f'{label} missing: {rule_path}')
        elif os.path.islink(rule_path):
            if expected_mode == 'copy':
                issues.append(f'{label} is a symlink, expected standalone copy: {rule_path}')
            elif safe_realpath(rule_path) != baseline_real:
                issues.append(f'{label} symlink points elsewhere: {rule_path}')
        elif rule_path.is_file():
            if expected_mode == 'symlink':
                issues.append(f'{label} is a regular file, expected symlink: {rule_path}')
            elif rule_path.read_bytes() != baseline_bytes:
                issues.append(f'{label} file content differs from baseline/AGENTS.md: {rule_path}')
        else:
            issues.append(f'{label} is not a valid file: {rule_path}')

    for label, s_root in (('Codex', codex_dir / 'skills'), ('Claude', claude_dir / 'skills')):
        for s in skills:
            dst = s_root / s.name
            s_real = Path(os.path.realpath(s))
            if not os.path.lexists(dst):
                issues.append(f'{label} skill missing: {dst}')
            elif os.path.islink(dst):
                if expected_mode == 'copy':
                    issues.append(f'{label} skill is a symlink, expected copy: {dst}')
                elif safe_realpath(dst) != s_real:
                    issues.append(f'{label} skill symlink points elsewhere: {dst}')
            elif dst.is_dir():
                if expected_mode == 'symlink':
                    issues.append(f'{label} skill is a copied directory, expected symlink: {dst}')
                elif not trees_equal(s, dst):
                    issues.append(f'{label} copied skill directory is out of sync with repo: {dst}')
            else:
                issues.append(f'{label} skill entry is invalid: {dst}')

    agy_manifest = agy_dir / 'skills.json'
    skills_real = Path(os.path.realpath(root / 'skills'))
    matched_entries: list[dict] = []
    manifest_data: dict = {}
    if os.path.lexists(agy_manifest):
        if not agy_manifest.is_file() or (os.path.islink(agy_manifest) and safe_realpath(agy_manifest) is None):
            issues.append(f'AGY skills.json is not a readable file: {agy_manifest}')
        else:
            try:
                manifest_data = parse_agy_manifest(agy_manifest)
                matched_entries = [
                    e for e in manifest_data.get('entries', [])
                    if resolve_agy_manifest_path(e['path'], agy_dir) == skills_real
                ]
            except RuntimeError as exc:
                issues.append(str(exc))

    present_copies = [s for s in skills if os.path.lexists(agy_dir / 'skills' / s.name)]
    copies_synced = len(present_copies) == len(skills) and all(
        not os.path.islink(agy_dir / 'skills' / s.name) and trees_equal(s, agy_dir / 'skills' / s.name)
        for s in skills
    )

    if matched_entries and present_copies:
        issues.append(f'AGY has both skills.json registration and {len(present_copies)} skill folder(s); re-run install.py')
    elif expected_mode == 'symlink' and not matched_entries:
        issues.append(f'AGY skills.json missing registration for {skills_real}: {agy_manifest}')
    elif expected_mode == 'copy' and not copies_synced:
        issues.append(f'AGY copied skills missing or out of sync under {agy_dir / "skills"}')
    elif expected_mode is None and not (matched_entries or copies_synced):
        issues.append(f'AGY skills neither registered in {agy_manifest} nor synced under {agy_dir / "skills"}')

    for entry in matched_entries:
        blocked = agy_filtered_skills(manifest_data, entry, skills)
        if blocked:
            issues.append(f'AGY skills.json filters out skills: {", ".join(blocked)}')

    return issues, warnings


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=('symlink', 'copy'), default=None,
                        help='installation mode: symlink (default for install) or copy (standalone offline snapshot)')
    parser.add_argument('--check', action='store_true',
                        help='only validate repo links, frontmatter, byte budgets, and current target file layout')
    args = parser.parse_args()

    root = repo_root()
    repo_errors = validate_repo(root)
    if repo_errors:
        print('Repository validation FAILED:', file=sys.stderr)
        for err in repo_errors:
            print(f'  - {err}', file=sys.stderr)
        print_budget_report(root)
        return 1

    print_budget_report(root)
    print('Repository validation: PASS (YAML frontmatter, Markdown links/anchors, self-containment, and byte budgets OK)')

    if args.check:
        issues, warnings = check_installed(root, expected_mode=args.mode)
        for w in warnings:
            print(f'warning: {w}', file=sys.stderr)
        if issues:
            print('\nTarget file layout check: FAILED', file=sys.stderr)
            for issue in issues:
                print(f'  - {issue}', file=sys.stderr)
            return 1
        print('Target file layout check: PASS (Codex, Claude Code, and AGY files verified on disk)')
        return 0

    install_mode = args.mode or 'symlink'
    baseline = root / 'baseline' / 'AGENTS.md'
    skills, _ = list_skill_entries(root)
    codex_dir, claude_dir, agy_dir = target_roots()

    try:
        preflight_all_targets(root, skills, codex_dir, claude_dir, agy_dir, install_mode)
        stamp = dt.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
        session_bkp_dir = backup_root() / f'{stamp}-{uuid.uuid4().hex[:6]}'

        print(f'\n=== Installing ({install_mode} mode) ===')
        for dst in (codex_dir / 'AGENTS.md', claude_dir / 'CLAUDE.md', agy_dir / 'AGENTS.md'):
            print(' ', install_file(baseline, dst, install_mode, session_bkp_dir))

        for s_root in (codex_dir / 'skills', claude_dir / 'skills'):
            for skill_dir in skills:
                print(' ', install_dir(skill_dir, s_root / skill_dir.name, install_mode, session_bkp_dir))

        for msg in sync_agy_skills(root, skills, agy_dir, install_mode, session_bkp_dir):
            print(' ', msg)
    except (OSError, RuntimeError) as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 1

    issues, warnings = check_installed(root, expected_mode=install_mode)
    for w in warnings:
        print(f'warning: {w}', file=sys.stderr)
    if issues:
        for issue in issues:
            print(f'error: {issue}', file=sys.stderr)
        return 1
    print('\nAll three CLIs (Codex, Claude Code, AGY) target files are configured and verified on disk.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
