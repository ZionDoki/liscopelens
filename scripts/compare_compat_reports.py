#!/usr/bin/env python3
"""
Compare two compatibility results reports and highlight added or removed conflicts.

The conflict UUIDs in different runs are unstable, so this script relies solely on
the file lists and their associated conflict patterns (license combinations) to
compute differences.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Counter, Dict, Iterable, List, Mapping, MutableMapping, Set, Tuple
from collections import Counter as CollectionCounter

Pattern = Tuple[str, ...]
FilePatterns = Dict[str, Set[Pattern]]
PatternGroup = Tuple[Pattern, ...]  # Multiple patterns that appear together


def _iter_paths(value: object) -> Iterable[str]:
    """Yield string paths from common container types."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, (list, tuple, set)):
        for item in value:
            if isinstance(item, str):
                yield item


def _format_pattern(pattern: Pattern) -> str:
    return " + ".join(pattern) if pattern else "(empty pattern)"


def _group_files_by_patterns(file_patterns: Mapping[str, Set[Pattern]]) -> Dict[PatternGroup, List[str]]:
    """Group files by their pattern combinations."""
    groups: Dict[PatternGroup, List[str]] = {}
    for path, patterns in file_patterns.items():
        pattern_group = tuple(sorted(patterns, key=lambda x: (len(x), x)))
        groups.setdefault(pattern_group, []).append(path)
    return groups


def _analyze_pattern_changes(changed_files: Mapping[str, Mapping[str, Set[Pattern]]]) -> Dict[str, Dict[str, int]]:
    """Analyze pattern change trends across all changed files."""
    added_counter: CollectionCounter[Pattern] = CollectionCounter()
    removed_counter: CollectionCounter[Pattern] = CollectionCounter()

    for file_changes in changed_files.values():
        for pattern in file_changes.get("added", set()):
            added_counter[pattern] += 1
        for pattern in file_changes.get("removed", set()):
            removed_counter[pattern] += 1

    return {
        "most_added_patterns": dict(added_counter.most_common(10)),
        "most_removed_patterns": dict(removed_counter.most_common(10)),
    }


def _get_directory_stats(file_patterns: Mapping[str, Set[Pattern]]) -> Dict[str, int]:
    """Count files by top-level directory."""
    dir_counter: CollectionCounter[str] = CollectionCounter()
    for path in file_patterns.keys():
        # Extract top-level directory (e.g., "//arkcompiler/..." -> "arkcompiler")
        parts = path.strip("/").split("/")
        if parts:
            dir_counter[parts[0]] += 1
    return dict(dir_counter.most_common(20))


def _filter_apache_only_conflicts(file_patterns: FilePatterns) -> FilePatterns:
    """
    Filter out files where all conflict patterns only involve Apache-2.0.
    These are typically not real issues.

    A pattern is considered "Apache-only" if all licenses in it include Apache-2.0.
    For example:
    - "Apache-2.0 + GPL-2.0" -> Apache-only (all licenses include Apache)
    - "GPL-2.0 + LGPL-3.0" -> NOT Apache-only (no Apache involved)
    """
    filtered: FilePatterns = {}

    for path, patterns in file_patterns.items():
        # Check if any pattern is NOT Apache-only
        has_non_apache_conflict = False

        for pattern in patterns:
            # Check if this pattern has any license that's not related to Apache-2.0
            licenses_in_pattern = set(pattern)
            # If there's a conflict that doesn't involve Apache-2.0 at all, keep it
            if not any("Apache" in lic for lic in licenses_in_pattern):
                has_non_apache_conflict = True
                break

        # Only keep files with at least one non-Apache-only conflict
        if has_non_apache_conflict:
            filtered[path] = patterns

    return filtered


def _filter_apache_only_conflicts_changed(changed_files: Dict[str, Dict[str, Set[Pattern]]]) -> Dict[str, Dict[str, Set[Pattern]]]:
    """
    Filter out files from changed_files where all conflict patterns only involve Apache-2.0.
    """
    filtered: Dict[str, Dict[str, Set[Pattern]]] = {}

    for path, changes in changed_files.items():
        # Collect all patterns (both added and removed) to check
        all_patterns = set()
        all_patterns.update(changes.get("added", set()))
        all_patterns.update(changes.get("removed", set()))

        # Check if any pattern is NOT Apache-only
        has_non_apache_conflict = False
        for pattern in all_patterns:
            licenses_in_pattern = set(pattern)
            if not any("Apache" in lic for lic in licenses_in_pattern):
                has_non_apache_conflict = True
                break

        # Only keep files with at least one non-Apache-only conflict
        if has_non_apache_conflict:
            filtered[path] = changes

    return filtered


def load_report(path: Path) -> Mapping:
    """Load a JSON compatibility report."""
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError as exc:
        raise SystemExit(f"Report not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise SystemExit(f"Failed to parse JSON report {path}: {exc}") from exc


def normalize_report(raw_report: Mapping) -> Tuple[FilePatterns, Set[Pattern]]:
    """
    Convert the raw report into a mapping of files -> conflict patterns
    and a set of all conflict patterns in the report.
    """
    file_to_patterns: FilePatterns = {}
    all_patterns: Set[Pattern] = set()

    entries = raw_report.values() if isinstance(raw_report, MutableMapping) else raw_report

    for entry in entries:
        if not isinstance(entry, Mapping):
            continue

        normalized_patterns: List[Pattern] = []
        for pattern in entry.get("conflicts", []):
            if isinstance(pattern, (list, tuple, set)):
                normalized = tuple(sorted(str(lic) for lic in pattern))
                normalized_patterns.append(normalized)
                all_patterns.add(normalized)

        if not normalized_patterns:
            continue

        for key, value in entry.items():
            if key == "conflicts":
                continue
            for path in _iter_paths(value):
                file_to_patterns.setdefault(path, set()).update(normalized_patterns)

    return file_to_patterns, all_patterns


def build_diff(
    old_files: FilePatterns,
    new_files: FilePatterns,
    old_patterns: Set[Pattern],
    new_patterns: Set[Pattern],
) -> Dict[str, object]:
    added_files = {path: new_files[path] for path in set(new_files) - set(old_files)}
    removed_files = {path: old_files[path] for path in set(old_files) - set(new_files)}

    changed_files: Dict[str, Dict[str, Set[Pattern]]] = {}
    unchanged_files: FilePatterns = {}  # 持续存在冲突的文件

    # 计算重合文件（在新旧报告中都存在的文件）
    overlapping_files = set(old_files) & set(new_files)

    for path in overlapping_files:
        added = new_files[path] - old_files[path]
        removed = old_files[path] - new_files[path]
        if added or removed:
            changed_files[path] = {"added": added, "removed": removed}
        else:
            # 冲突没有变化，说明冲突持续存在
            unchanged_files[path] = new_files[path]

    # 计算覆盖率统计
    total_old_files = len(old_files)
    overlapping_count = len(overlapping_files)
    coverage_rate = (overlapping_count / total_old_files * 100) if total_old_files > 0 else 0.0

    # 获取重合文件的详细信息（合并changed和unchanged）
    all_overlapping_files = {}
    all_overlapping_files.update(changed_files)
    for path in unchanged_files:
        all_overlapping_files[path] = {
            "added": set(),
            "removed": set(),
            "current": unchanged_files[path]
        }

    return {
        "added_files": added_files,
        "removed_files": removed_files,
        "changed_files": changed_files,
        "unchanged_files": unchanged_files,  # 未解决的冲突文件
        "added_patterns": new_patterns - old_patterns,
        "removed_patterns": old_patterns - new_patterns,
        # 新增：重合文件统计
        "overlapping_files": all_overlapping_files,
        "overlapping_count": overlapping_count,
        "total_old_files": total_old_files,
        "coverage_rate": coverage_rate,
    }


def render_file_patterns(file_patterns: Mapping[str, Set[Pattern]]) -> List[str]:
    rendered = []
    for path in sorted(file_patterns):
        patterns = ", ".join(
            _format_pattern(p) for p in sorted(file_patterns[path], key=lambda x: (len(x), x))
        )
        rendered.append(f"- {path}: {patterns}")
    return rendered


def render_changed_files(changed: Mapping[str, Mapping[str, Set[Pattern]]]) -> List[str]:
    rendered: List[str] = []
    for path in sorted(changed):
        added = ", ".join(
            _format_pattern(p) for p in sorted(changed[path]["added"], key=lambda x: (len(x), x))
        )
        removed = ", ".join(
            _format_pattern(p) for p in sorted(changed[path]["removed"], key=lambda x: (len(x), x))
        )
        rendered.append(f"- {path}")
        if added:
            rendered.append(f"  + added patterns: {added}")
        if removed:
            rendered.append(f"  - removed patterns: {removed}")
    return rendered


def render_patterns(patterns: Iterable[Pattern]) -> List[str]:
    return [
        f"- {_format_pattern(p)}" for p in sorted(patterns, key=lambda x: (len(x), x))
    ]


def build_markdown_report(diff: Mapping[str, object]) -> str:
    """生成中文版本的许可证兼容性对比报告（省略版）"""
    lines: List[str] = ["# 许可证兼容性对比报告", ""]

    # 应用 Apache-only 过滤
    added_files_filtered = _filter_apache_only_conflicts(diff['added_files'])
    removed_files_filtered = _filter_apache_only_conflicts(diff['removed_files'])
    changed_files_filtered = _filter_apache_only_conflicts_changed(diff['changed_files'])
    unchanged_files_filtered = _filter_apache_only_conflicts(diff['unchanged_files'])

    # 总览
    lines.append("## 📊 总体概况")
    lines.append("")

    # 重合文件和覆盖率统计
    lines.append(f"- **原始报告冲突文件总数**: {diff['total_old_files']} 个")
    lines.append(f"- **重合冲突文件数**: {diff['overlapping_count']} 个 （在两次报告中都出现）")
    lines.append(f"- **冲突覆盖率**: {diff['coverage_rate']:.2f}% （重合文件数 / 原始文件数）")
    lines.append("")

    # 新增冲突文件说明
    added_apache_only = len(diff['added_files']) - len(added_files_filtered)
    if added_apache_only > 0 and len(added_files_filtered) == 0:
        lines.append(f"- **新增冲突文件**: {len(diff['added_files'])} 个 → 均为 Apache-2.0 组合冲突（扫描范围扩增）")
    else:
        lines.append(f"- **新增冲突文件**: {len(diff['added_files'])} 个 → 过滤后 **{len(added_files_filtered)}** 个需要关注")

    # 解决冲突文件说明
    removed_apache_only = len(diff['removed_files']) - len(removed_files_filtered)
    if removed_apache_only > 0:
        lines.append(f"- **解决冲突文件**: {len(diff['removed_files'])} 个 → 其中 **{len(removed_files_filtered)}** 个真实解决（{removed_apache_only} 个为 Apache-2.0 组合）")
    else:
        lines.append(f"- **解决冲突文件**: {len(diff['removed_files'])} 个 → **{len(removed_files_filtered)}** 个真实解决")

    # 冲突变化文件说明
    changed_apache_only = len(diff['changed_files']) - len(changed_files_filtered)
    if changed_apache_only > 0:
        lines.append(f"- **冲突变化文件**: {len(diff['changed_files'])} 个 → **{len(changed_files_filtered)}** 个需要关注（{changed_apache_only} 个仅涉及 Apache-2.0）")
    else:
        lines.append(f"- **冲突变化文件**: {len(diff['changed_files'])} 个 → **{len(changed_files_filtered)}** 个需要关注")

    # 未解决冲突文件说明
    unchanged_apache_only = len(diff['unchanged_files']) - len(unchanged_files_filtered)
    if unchanged_apache_only > 0:
        lines.append(f"- **持续存在冲突文件**: {len(diff['unchanged_files'])} 个 → **{len(unchanged_files_filtered)}** 个需要关注（{unchanged_apache_only} 个仅涉及 Apache-2.0）")
    else:
        lines.append(f"- **持续存在冲突文件**: {len(diff['unchanged_files'])} 个 → **{len(unchanged_files_filtered)}** 个需要关注")

    lines.append(f"- **新出现的冲突类型**: {len(diff['added_patterns'])} 种")
    lines.append(f"- **已解决的冲突类型**: {len(diff['removed_patterns'])} 种")
    lines.append("")
    lines.append("> 💡 **术语说明**:")
    lines.append("> - **冲突类型**: 文件中同时包含的多个不兼容许可证的组合（如 GPL + Apache）")
    lines.append("> - **Apache-2.0 组合冲突**: 所有冲突许可证都包含 Apache-2.0 的情况，通常不是真正的法律问题")
    lines.append("> - **扫描范围扩增**: 扫描工具发现了更多文件组合，但都是 Apache-2.0 相关，说明检测覆盖更全面了")
    lines.append("> - **重合冲突文件**: 在原始报告和新报告中都出现的冲突文件（包括冲突变化和持续存在的文件）")
    lines.append("> - **冲突覆盖率**: 两次报告中重合文件占原始报告文件总数的百分比，用于衡量新报告对原始冲突的覆盖程度")
    lines.append("")

    has_changes = any(
        [
            added_files_filtered,
            removed_files_filtered,
            changed_files_filtered,
            unchanged_files_filtered,
            diff["added_patterns"],
            diff["removed_patterns"],
        ]
    )
    if not has_changes:
        lines.append("✅ 没有发现显著的许可证冲突变化（已过滤 Apache-only 冲突）。")
        return "\n".join(lines) + "\n"

    # 冲突类型变化趋势分析
    if changed_files_filtered:
        lines.append("## 🔄 冲突类型变化趋势")
        lines.append("")
        lines.append("> 分析所有文件的许可证冲突变化，找出最常见的模式")
        lines.append("")
        pattern_analysis = _analyze_pattern_changes(changed_files_filtered)

        if pattern_analysis["most_removed_patterns"]:
            lines.append("### ✅ 被解决最多的冲突类型")
            for pattern, count in list(pattern_analysis["most_removed_patterns"].items())[:5]:
                lines.append(f"- `{_format_pattern(pattern)}` - 从 **{count}** 个文件中移除")

        if pattern_analysis["most_added_patterns"]:
            lines.append("")
            lines.append("### ⚠️ 新增最多的冲突类型")
            for pattern, count in list(pattern_analysis["most_added_patterns"].items())[:5]:
                lines.append(f"- `{_format_pattern(pattern)}` - 添加到 **{count}** 个文件")
        lines.append("")

    # 新增冲突文件分析
    if added_files_filtered:
        lines.append("## ⚠️ 新增的冲突文件")
        lines.append("")
        added_groups = _group_files_by_patterns(added_files_filtered)
        lines.append(f"**共 {len(added_files_filtered)} 个文件出现新的许可证冲突**")
        lines.append("")

        lines.append("### 📂 按目录分布")
        dir_stats = _get_directory_stats(added_files_filtered)
        for directory, count in list(dir_stats.items())[:10]:
            lines.append(f"- `{directory}`: {count} 个文件")
        lines.append("")

        lines.append("### 🏷️ 按冲突类型分组（显示前3组）")
        for i, (pattern_group, files) in enumerate(sorted(added_groups.items(), key=lambda x: -len(x[1]))[:3]):
            lines.append(f"**第 {i+1} 组** - 包含 {len(files)} 个文件，冲突类型为：")
            for pattern in pattern_group:
                lines.append(f"  - `{_format_pattern(pattern)}`")
            lines.append(f"  **代表性文件**（显示前 3 个）：")
            for file_path in sorted(files)[:3]:
                lines.append(f"  - `{file_path}`")
            if len(files) > 3:
                lines.append(f"  - ... 还有 {len(files) - 3} 个文件")
            lines.append("")

    # 解决的冲突文件分析
    if removed_files_filtered:
        lines.append("## ✅ 已解决的冲突文件")
        lines.append("")
        removed_groups = _group_files_by_patterns(removed_files_filtered)
        lines.append(f"**共 {len(removed_files_filtered)} 个文件的许可证冲突被解决**")
        lines.append("")

        lines.append("### 📂 按目录分布")
        dir_stats = _get_directory_stats(removed_files_filtered)
        for directory, count in dir_stats.items():
            lines.append(f"- `{directory}`: {count} 个文件")
        lines.append("")

        lines.append("### 🏷️ 按冲突类型分组")
        for pattern_group, files in sorted(removed_groups.items(), key=lambda x: -len(x[1])):
            lines.append(f"**冲突类型** - 包含 {len(files)} 个文件：")
            for pattern in pattern_group:
                lines.append(f"  - `{_format_pattern(pattern)}`")
            lines.append(f"  **文件列表**：")
            for file_path in sorted(files):
                lines.append(f"  - `{file_path}`")
            lines.append("")

    # 未解决的冲突文件分析
    if unchanged_files_filtered:
        lines.append("## ⚠️ 持续存在的冲突文件")
        lines.append("")
        unchanged_groups = _group_files_by_patterns(unchanged_files_filtered)
        lines.append(f"**共 {len(unchanged_files_filtered)} 个文件的许可证冲突尚未解决**")
        lines.append("")

        lines.append("### 📂 按目录分布")
        dir_stats = _get_directory_stats(unchanged_files_filtered)
        for directory, count in list(dir_stats.items())[:10]:
            lines.append(f"- `{directory}`: {count} 个文件")
        lines.append("")

        lines.append("### 🏷️ 按冲突类型分组（显示前5组）")
        for i, (pattern_group, files) in enumerate(sorted(unchanged_groups.items(), key=lambda x: -len(x[1]))[:5]):
            lines.append(f"**第 {i+1} 组** - 包含 {len(files)} 个文件，冲突类型为：")
            for pattern in pattern_group:
                lines.append(f"  - `{_format_pattern(pattern)}`")
            lines.append(f"  **代表性文件**（显示前 3 个）：")
            for file_path in sorted(files)[:3]:
                lines.append(f"  - `{file_path}`")
            if len(files) > 3:
                lines.append(f"  - ... 还有 {len(files) - 3} 个文件")
            lines.append("")

    # 冲突变化的文件汇总
    if changed_files_filtered:
        lines.append("## 📝 冲突变化详情")
        lines.append("")
        lines.append(f"**共 {len(changed_files_filtered)} 个文件的许可证冲突发生了变化**")
        lines.append("")
        lines.append("显示前 30 个文件的详细变化：")
        lines.append("")
        for path, changes in list(sorted(changed_files_filtered.items()))[:30]:
            lines.append(f"**文件**: `{path}`")
            if changes.get("added"):
                added = ", ".join(_format_pattern(p) for p in sorted(changes["added"], key=lambda x: (len(x), x)))
                lines.append(f"  - ➕ 新增冲突: `{added}`")
            if changes.get("removed"):
                removed = ", ".join(_format_pattern(p) for p in sorted(changes["removed"], key=lambda x: (len(x), x)))
                lines.append(f"  - ➖ 解决冲突: `{removed}`")
            lines.append("")

        if len(changed_files_filtered) > 30:
            lines.append(f"... 还有 {len(changed_files_filtered) - 30} 个文件的冲突发生了变化")
        lines.append("")

    # 添加重合文件详细统计章节
    if diff['overlapping_count'] > 0:
        lines.append("## 📊 重合文件详细统计")
        lines.append("")
        lines.append(f"**在两次报告中都出现的冲突文件共 {diff['overlapping_count']} 个**")
        lines.append("")
        lines.append(f"- 冲突已变化: {len(diff['changed_files'])} 个")
        lines.append(f"- 冲突未变化（持续存在）: {len(diff['unchanged_files'])} 个")
        lines.append("")

        # 分组统计重合文件
        overlapping_files_filtered = _filter_apache_only_conflicts_changed(diff['overlapping_files'])
        if overlapping_files_filtered:
            lines.append(f"**过滤 Apache-only 后的重合文件**: {len(overlapping_files_filtered)} 个")
            lines.append("")

            # 按目录统计
            lines.append("### 📂 重合文件按目录分布（前10）")
            # 构造一个只包含文件路径的字典用于统计
            overlapping_paths = {path: set() for path in overlapping_files_filtered.keys()}
            dir_stats = _get_directory_stats(overlapping_paths)
            for directory, count in list(dir_stats.items())[:10]:
                lines.append(f"- `{directory}`: {count} 个文件")
            lines.append("")
        lines.append("")

    # 新出现的冲突类型
    if diff["added_patterns"]:
        lines.append("## 🆕 新出现的冲突类型")
        lines.append("")
        lines.append("以下许可证组合是之前不存在的新冲突：")
        lines.append("")
        lines.extend(render_patterns(diff["added_patterns"]))
        lines.append("")

    # 已解决的冲突类型
    if diff["removed_patterns"]:
        lines.append("## ✨ 已解决的冲突类型")
        lines.append("")
        lines.append("以下许可证组合的冲突已经全部解决：")
        lines.append("")
        lines.extend(render_patterns(diff["removed_patterns"]))
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Compare two compatibility reports (results.json) and "
            "list added/removed conflict files and license patterns."
        )
    )
    parser.add_argument("old_report", type=Path, help="Path to the baseline results.json")
    parser.add_argument("new_report", type=Path, help="Path to the new results.json")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="Write diff to a markdown file instead of stdout",
    )
    args = parser.parse_args()

    old_raw = load_report(args.old_report)
    new_raw = load_report(args.new_report)

    old_files, old_patterns = normalize_report(old_raw)
    new_files, new_patterns = normalize_report(new_raw)

    diff = build_diff(old_files, new_files, old_patterns, new_patterns)

    report_md = build_markdown_report(diff)

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(report_md, encoding="utf-8")
        print(f"Diff report written to {args.output}")
    else:
        # 修复Windows系统上的编码问题
        import sys
        if sys.platform == "win32":
            import codecs
            sys.stdout = codecs.getwriter("utf-8")(sys.stdout.buffer, errors="replace")
        print(report_md)


if __name__ == "__main__":
    main()
