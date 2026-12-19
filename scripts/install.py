#!/usr/bin/env python3
"""将 agent-harness 全局基线与技能挂载或拷贝至 Codex、Claude Code 与 AGY，并支持落盘校验。"""
import argparse
import datetime as dt
import json
import os
import re
import shutil
import sys
import uuid
from collections.abc import Iterator
from pathlib import Path

from validate_repo import list_skill_entries, report_validation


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
    # 保留软链后面的 ..，按文件系统实际遍历顺序解析。
    expanded = parent.expanduser().absolute()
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
    probe_real = Path(os.path.realpath(expanded))
    if probe_real == repo_real or repo_real in probe_real.parents or probe_real in repo_real.parents:
        raise RuntimeError(f'target directory overlaps agent-harness repository: {parent} ({probe_real})')


def preflight_target(dst: Path, repo: Path) -> None:
    preflight_parent_dir(dst.parent, repo)
    repo_real = Path(os.path.realpath(repo))
    if os.path.lexists(dst) and not os.path.islink(dst):
        dst_real = Path(os.path.realpath(dst))
        if dst_real == repo_real or dst_real in repo_real.parents or repo_real in dst_real.parents:
            raise RuntimeError(f'target overlaps agent-harness repository: {dst} ({dst_real})')


# 逐文件比对路径与内容，空目录也属于快照。遍历失败不能当成内容一致。
def trees_equal(src_dir: Path, dst_dir: Path) -> bool:
    if os.path.islink(dst_dir) or not dst_dir.is_dir():
        return False

    def walk_error(exc: OSError) -> None:
        raise exc

    # copytree 会把源链接展开成实体。目标中仍有链接则不是独立快照。
    def collect(base: Path, followlinks: bool) -> dict[Path, bytes | None] | None:
        items: dict[Path, bytes | None] = {}
        for root_str, dirs, files in os.walk(base, onerror=walk_error, followlinks=followlinks):
            dirs[:] = [d for d in dirs if d != '__pycache__']
            rel_root = Path(root_str).relative_to(base)
            items[rel_root] = None
            if not followlinks and any(os.path.islink(Path(root_str) / d) for d in dirs):
                return None
            for f in files:
                if f.endswith(('.pyc', '.pyo')):
                    continue
                p = Path(root_str) / f
                if (not followlinks and p.is_symlink()) or not p.is_file():
                    return None
                items[rel_root / f] = p.read_bytes()
        return items

    src_map = collect(src_dir, followlinks=True)
    return src_map is not None and src_map == collect(dst_dir, followlinks=False)


def move_to_external_backup(path: Path, session_bkp_dir: Path) -> Path:
    session_bkp_dir.mkdir(parents=True, exist_ok=True)
    safe_label = re.sub(r'[^A-Za-z0-9_.-]+', '_', str(path).strip('/'))
    bkp = session_bkp_dir / f'{safe_label}-{uuid.uuid4().hex[:8]}'
    shutil.move(str(path), str(bkp))
    return bkp


def stage_parent_for(dst: Path) -> Path:
    # skills 独立挂载时，跨文件系统无法用 rename 切换。
    if dst.parent.name == 'skills' and dst.parent.stat().st_dev == dst.parent.parent.stat().st_dev:
        return dst.parent.parent
    return dst.parent


def cleanup_staged(staged: Path) -> None:
    if not os.path.lexists(staged):
        return
    if not os.path.islink(staged) and staged.is_dir():
        shutil.rmtree(staged)
    else:
        staged.unlink()


# 先按原路径备份再切换。备份失败时原入口仍在，切换失败时从备份或暂存处还原。
def atomic_swap(staged: Path, dst: Path, session_bkp_dir: Path, keep_backup: bool) -> Path | None:
    hold: Path | None = None
    if os.path.lexists(dst):
        if keep_backup:
            hold = move_to_external_backup(dst, session_bkp_dir)
        else:
            hold = stage_parent_for(dst) / f'.agent-harness-hold-{uuid.uuid4().hex[:10]}'
            os.rename(dst, hold)
    try:
        os.rename(staged, dst)
    except OSError as exc:
        if hold is not None and not os.path.lexists(dst):
            try:
                shutil.move(str(hold), str(dst))
            except OSError as rb_exc:
                raise RuntimeError(f'swap failed ({exc}) and rollback failed ({rb_exc}); held at {hold}') from rb_exc
        raise
    if hold is not None and not keep_backup:
        cleanup_staged(hold)
    return hold if keep_backup else None


# 基线文件和技能目录共用同一套模式切换、备份与回滚逻辑。
def install_entry(src: Path, dst: Path, mode: str, session_bkp_dir: Path) -> str:
    dst.parent.mkdir(parents=True, exist_ok=True)
    is_dir = src.is_dir()
    dst_exists = os.path.lexists(dst)
    same_link = dst.is_symlink() and safe_realpath(dst) == src.resolve()
    same_copy = dst_exists and not dst.is_symlink() and (
        trees_equal(src, dst) if is_dir else dst.is_file() and dst.read_bytes() == src.read_bytes()
    )
    if mode == 'symlink' and same_link:
        return f'ok (symlink exists): {dst} -> {src}'
    if mode == 'copy' and same_copy:
        return f'ok (copy up-to-date): {dst}'

    keep_backup = dst_exists and not (same_link or same_copy)
    staged = stage_parent_for(dst) / f'.agent-harness-stage-{uuid.uuid4().hex[:10]}'
    try:
        if mode == 'symlink':
            os.symlink(src, staged, target_is_directory=is_dir)
        elif is_dir:
            shutil.copytree(src, staged, ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '*.pyo'))
        else:
            shutil.copy2(src, staged)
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
    if not os.path.lexists(manifest):
        return {}
    if not manifest.is_file():
        raise RuntimeError(f'AGY manifest path is not a regular file: {manifest}')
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


def matching_entries(data: dict, agy_dir: Path, skills_real: Path) -> list[dict]:
    return [e for e in data.get('entries', []) if resolve_agy_manifest_path(e['path'], agy_dir) == skills_real]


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


def write_json_atomic(path: Path, data: dict, session_bkp_dir: Path) -> Path | None:
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.parent / f'.{path.name}.tmp-{uuid.uuid4().hex[:10]}'
    try:
        if path.is_file():
            staged.touch(mode=0o600, exist_ok=False)
        staged.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        if path.is_file():
            staged.chmod(path.stat().st_mode & 0o777)
        if path.is_symlink():
            # 只替换配置入口，保留原链接供恢复，不改写链接指向的外部文件。
            return atomic_swap(staged, path, session_bkp_dir, keep_backup=True)
        os.replace(staged, path)
        return None
    finally:
        cleanup_staged(staged)


# 同步 AGY 技能配置，并在 symlink 与 copy 模式互切时清理另一模式的旧残留入口
def sync_agy_skills(root: Path, skills: list[Path], agy_dir: Path, mode: str, session_bkp_dir: Path) -> Iterator[str]:
    skills_real = Path(os.path.realpath(root / 'skills'))
    manifest = agy_dir / 'skills.json'
    data = parse_agy_manifest(manifest)
    matched = matching_entries(data, agy_dir, skills_real)

    if mode == 'symlink':
        # 新增注册也受顶层 exclude 限制。先确认注册可用并写入，再撤下旧快照。
        for entry in matched or [{}]:
            blocked = agy_filtered_skills(data, entry, skills)
            if blocked:
                raise RuntimeError(f'AGY skills.json filters out skills: {", ".join(blocked)}')
        if not matched:
            data.setdefault('entries', []).append({'path': str(skills_real)})
            bkp = write_json_atomic(manifest, data, session_bkp_dir)
            if bkp:
                yield f'backed up AGY manifest link: {manifest} -> {bkp}'
            yield f'registered AGY skills.json: {manifest} -> {skills_real}'
        else:
            yield f'ok (AGY skills.json entry exists): {manifest} -> {matched[0]["path"]}'

        for s in skills:
            stale = agy_dir / 'skills' / s.name
            if os.path.lexists(stale):
                is_same = (os.path.islink(stale) and safe_realpath(stale) == Path(os.path.realpath(s))) or (
                    not os.path.islink(stale) and stale.is_dir() and trees_equal(s, stale)
                )
                if is_same:
                    cleanup_staged(stale)
                    yield f'removed redundant AGY skill snapshot: {stale}'
                else:
                    bkp = move_to_external_backup(stale, session_bkp_dir)
                    yield f'moved pre-existing AGY skill {stale} -> {bkp}'

        return

    # 全部副本就位后再注销源码目录，拷贝失败时仍有原注册可用。
    for s in skills:
        yield install_entry(s, agy_dir / 'skills' / s.name, 'copy', session_bkp_dir)
    if matched:
        data['entries'] = [e for e in data['entries'] if e not in matched]
        bkp = write_json_atomic(manifest, data, session_bkp_dir)
        if bkp:
            yield f'backed up AGY manifest link: {manifest} -> {bkp}'
        yield f'unregistered repo path from AGY skills.json for copy mode: {manifest}'


def preflight_all_targets(root: Path, skills: list[Path], codex_dir: Path, claude_dir: Path, agy_dir: Path) -> None:
    targets: list[tuple[str, Path]] = [
        ('Codex baseline', codex_dir / 'AGENTS.md'),
        ('Claude baseline', claude_dir / 'CLAUDE.md'),
        ('AGY baseline', agy_dir / 'AGENTS.md'),
        ('AGY manifest', agy_dir / 'skills.json'),
    ]
    for s in skills:
        targets.append((f'Codex skill {s.name}', codex_dir / 'skills' / s.name))
        targets.append((f'Claude skill {s.name}', claude_dir / 'skills' / s.name))
        # symlink 模式也会移走或清理这些路径，必须和 copy 模式一起核对。
        targets.append((f'AGY skill {s.name}', agy_dir / 'skills' / s.name))

    # 源目录也可能通过软链指向客户端的真实目录，切换时同样不能移走源文件。
    seen_locations = {s.resolve(): f'skill source {s.name}' for s in skills}
    seen_locations[(root / 'baseline' / 'AGENTS.md').resolve()] = 'baseline source'
    for label, dst in targets:
        preflight_target(dst, root)
        parent_real = Path(os.path.realpath(dst.parent))
        loc_key = parent_real / dst.name
        # 一个目标包含另一个时，切换父目录会连带移走子目标。
        for other, other_label in seen_locations.items():
            if loc_key.is_relative_to(other) or other.is_relative_to(loc_key):
                raise RuntimeError(f'colliding target paths between {other_label} ({other}) and {label} ({loc_key})')
        seen_locations[loc_key] = label


# 校验三端落盘文件的软链源身份或拷贝目录完整字节一致性，并检查 Codex 覆盖文件与 AGY 过滤项
def check_installed(root: Path, expected_mode: str | None = None) -> tuple[list[str], list[str]]:
    issues: list[str] = []
    warnings: list[str] = []
    baseline = root / 'baseline' / 'AGENTS.md'
    baseline_real = Path(os.path.realpath(baseline))
    baseline_bytes = baseline.read_bytes()
    skills, skill_errors = list_skill_entries(root)
    issues.extend(skill_errors)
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
    try:
        manifest_data = parse_agy_manifest(agy_manifest)
        matched_entries = matching_entries(manifest_data, agy_dir, skills_real)
    except (OSError, RuntimeError, ValueError) as exc:
        issues.append(str(exc))
        return issues, warnings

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
    if not report_validation(root):
        return 1

    mode = args.mode
    try:
        if not args.check:
            mode = mode or 'symlink'
            skills, _ = list_skill_entries(root)
            codex_dir, claude_dir, agy_dir = target_roots()
            preflight_all_targets(root, skills, codex_dir, claude_dir, agy_dir)
            stamp = dt.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
            session_bkp_dir = backup_root() / f'{stamp}-{uuid.uuid4().hex[:6]}'

            print(f'\n=== Installing ({mode} mode) ===')
            # 先处理 AGY 清单，避免无效配置导致其他客户端已被改写。
            for msg in sync_agy_skills(root, skills, agy_dir, mode, session_bkp_dir):
                print(' ', msg)
            for dst in (codex_dir / 'AGENTS.md', claude_dir / 'CLAUDE.md', agy_dir / 'AGENTS.md'):
                print(' ', install_entry(root / 'baseline' / 'AGENTS.md', dst, mode, session_bkp_dir))
            for s_root in (codex_dir / 'skills', claude_dir / 'skills'):
                for skill_dir in skills:
                    print(' ', install_entry(skill_dir, s_root / skill_dir.name, mode, session_bkp_dir))

        issues, warnings = check_installed(root, expected_mode=mode)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 1

    for w in warnings:
        print(f'warning: {w}', file=sys.stderr)
    if issues:
        print('\nTarget file layout check: FAILED', file=sys.stderr)
        for issue in issues:
            print(f'error: {issue}', file=sys.stderr)
        return 1
    print('Target file layout check: PASS (Codex, Claude Code, and AGY files verified on disk)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
