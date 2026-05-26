#!/usr/bin/env python3
"""
PDF 递归合并工具
依赖: pip install PyMuPDF
用法: python pdf_merger.py [文件夹路径]

模式1 — 合并全部: 将指定文件夹及所有子文件夹的PDF合并为一个文件，输出到上级目录
模式2 — 按子文件夹: 对指定文件夹的每个直接子文件夹分别合并，每个子文件夹生成一个PDF，输出到当前文件夹
"""

import re
import sys
from pathlib import Path
from datetime import datetime
from typing import Optional, List, Tuple, Set

try:
    import fitz  # PyMuPDF
except ImportError:
    print("错误: 缺少依赖库 PyMuPDF")
    print("请在终端运行: pip install PyMuPDF")
    sys.exit(1)


# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------

def natural_key(name: str) -> list:
    """自然排序键: 1, 2, ..., 9, 10, 11, ..., 100, 101"""
    return [int(c) if c.isdigit() else c.lower() for c in re.split(r"(\d+)", str(name))]


def process_folder(
    folder: Path,
    exclude_paths: Set[str],
    log: List[str],
    depth: int = 0,
) -> Optional[Tuple[fitz.Document, list, int]]:
    """
    递归处理文件夹，在内存中合并所有PDF。
    返回 (合并文档, TOC条目列表, 总页数)，若无PDF则返回 None。
    TOC格式: [层级, 标题, 1-based页码]
    """
    indent = "  " * depth

    try:
        items = sorted(folder.iterdir(), key=lambda x: natural_key(x.name))
    except PermissionError:
        msg = f"{indent}[警告] 无权限访问: {folder}"
        log.append(msg)
        print(msg)
        return None

    result_doc = fitz.open()
    toc: list = []
    page_offset = 0

    for item in items:
        # ---------- PDF 文件 ----------
        if item.is_file() and item.suffix.lower() == ".pdf":
            if str(item.resolve()) in exclude_paths:
                continue
            try:
                src = fitz.open(str(item))
                n = len(src)
                toc.append([1, item.stem, page_offset + 1])
                result_doc.insert_pdf(src)
                src.close()
                page_offset += n
                msg = f"{indent}  [{n:>4}页] {item.name}"
                log.append(msg)
                print(msg)
            except Exception as exc:
                msg = f"{indent}  [跳过] {item.name}  原因: {exc}"
                log.append(msg)
                print(msg)

        # ---------- 子文件夹 ----------
        elif item.is_dir():
            print(f"{indent}+ 进入: {item.name}/")
            sub = process_folder(item, exclude_paths, log, depth + 1)
            if sub is not None:
                sub_doc, sub_toc, sub_pages = sub
                toc.append([1, item.name, page_offset + 1])
                for lvl, title, pg in sub_toc:
                    toc.append([lvl + 1, title, pg + page_offset])
                result_doc.insert_pdf(sub_doc)
                sub_doc.close()
                page_offset += sub_pages

    if page_offset == 0:
        result_doc.close()
        return None

    return result_doc, toc, page_offset


def save_merged(merged_doc: fitz.Document, toc: list, output_path: Path) -> None:
    """设置目录并保存PDF"""
    merged_doc.set_toc(toc)
    merged_doc.save(str(output_path), garbage=4, deflate=True)
    merged_doc.close()


def append_run_log(
    log_path: Path,
    mode: str,
    root: Path,
    outputs: List[Tuple[Path, int, int]],  # [(output_path, pages, toc_count), ...]
    elapsed: float,
    log_lines: List[str],
) -> None:
    """将本次运行记录追加到 Markdown 日志文件"""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    header_needed = not log_path.exists() or log_path.stat().st_size == 0

    total_pages = sum(p for _, p, _ in outputs)
    total_toc = sum(t for _, _, t in outputs)

    sections = [
        f"## 运行记录 — {now}",
        "",
        "| 项目 | 值 |",
        "|------|----|",
        f"| 运行模式 | {mode} |",
        f"| 源文件夹 | `{root}` |",
        f"| 合并总页数 | {total_pages} 页 |",
        f"| 目录条目数 | {total_toc} 条 |",
        f"| 耗时 | {elapsed:.1f} 秒 |",
        "",
        "### 输出文件",
        "",
    ]
    for out_path, pages, toc_count in outputs:
        sections.append(f"- `{out_path.name}` — {pages} 页，{toc_count} 条目录")

    sections += [
        "",
        "### 处理文件列表",
        "",
        "```",
    ]
    sections.extend(log_lines)
    sections += ["```", "", "---", ""]

    with open(log_path, "a", encoding="utf-8") as f:
        if header_needed:
            f.write("# PDF 合并工具运行日志\n\n")
        f.write("\n".join(sections) + "\n")

    print(f"日志已追加至: {log_path}")


# ---------------------------------------------------------------------------
# 两种运行模式
# ---------------------------------------------------------------------------

def run_mode1(root: Path) -> None:
    """
    模式1 — 合并全部
    将 root 及其所有子文件夹的PDF合并为一个文件，输出到 root 的上级目录。
    """
    output_path = root.parent / f"{root.name}_merged.pdf"
    log_path = root.parent / f"{root.name}_merge_log.md"

    print(f"\n源文件夹 : {root}")
    print(f"输出PDF  : {output_path}")
    print(f"日志文件 : {log_path}")
    print(f"\n{'─' * 60}")
    print("开始扫描...\n")

    exclude: Set[str] = {str(output_path.resolve())}
    log_lines: List[str] = []
    t_start = datetime.now()

    result = process_folder(root, exclude, log_lines)

    if result is None:
        print("\n[提示] 未找到任何 PDF 文件。")
        return

    merged_doc, toc, total_pages = result

    print(f"\n{'─' * 60}")
    print("正在写入输出文件...")
    save_merged(merged_doc, toc, output_path)

    elapsed = (datetime.now() - t_start).total_seconds()

    print(f"\n{'=' * 60}")
    print("  合并完成!")
    print(f"  输出文件 : {output_path}")
    print(f"  总页数   : {total_pages} 页")
    print(f"  目录条目 : {len(toc)} 条")
    print(f"  耗时     : {elapsed:.1f} 秒")
    print(f"{'=' * 60}\n")

    append_run_log(log_path, "模式1 — 合并全部", root,
                   [(output_path, total_pages, len(toc))], elapsed, log_lines)


def run_mode2(root: Path) -> None:
    """
    模式2 — 按子文件夹分别合并
    对 root 下的每个直接子文件夹分别合并，每个生成一个PDF，全部输出到 root 内。
    """
    subfolders = sorted(
        [f for f in root.iterdir() if f.is_dir()],
        key=lambda x: natural_key(x.name),
    )

    if not subfolders:
        print("\n[提示] 指定文件夹内没有子文件夹。")
        return

    log_path = root / f"{root.name}_merge_log.md"

    print(f"\n源文件夹 : {root}")
    print(f"找到 {len(subfolders)} 个子文件夹:")
    for sf in subfolders:
        print(f"  - {sf.name}")
    print(f"输出位置 : {root}  (每个子文件夹生成一个PDF)")
    print(f"日志文件 : {log_path}")
    print(f"\n{'─' * 60}")

    all_outputs: List[Tuple[Path, int, int]] = []
    all_log_lines: List[str] = []
    t_start = datetime.now()

    for subfolder in subfolders:
        output_path = root / f"{subfolder.name}_merged.pdf"
        print(f"\n{'─' * 60}")
        print(f"处理子文件夹: {subfolder.name}/")
        print(f"输出至      : {output_path.name}")
        print()

        exclude: Set[str] = {str(output_path.resolve())}
        log_lines: List[str] = [f"[{subfolder.name}]"]

        result = process_folder(subfolder, exclude, log_lines, depth=1)

        if result is None:
            msg = f"  [跳过] {subfolder.name} — 未找到PDF文件"
            print(msg)
            log_lines.append(msg)
            all_log_lines.extend(log_lines)
            continue

        merged_doc, toc, pages = result
        save_merged(merged_doc, toc, output_path)

        print(f"\n  完成: {output_path.name}  ({pages} 页，{len(toc)} 条目录)")
        all_outputs.append((output_path, pages, len(toc)))
        all_log_lines.extend(log_lines)
        all_log_lines.append("")

    elapsed = (datetime.now() - t_start).total_seconds()

    print(f"\n{'=' * 60}")
    print(f"  全部完成! 共生成 {len(all_outputs)} 个文件")
    for out_path, pages, toc_count in all_outputs:
        print(f"  {out_path.name}  ({pages} 页)")
    print(f"  总耗时: {elapsed:.1f} 秒")
    print(f"{'=' * 60}\n")

    if all_outputs:
        append_run_log(log_path, "模式2 — 按子文件夹分别合并", root,
                       all_outputs, elapsed, all_log_lines)


# ---------------------------------------------------------------------------
# 主程序入口
# ---------------------------------------------------------------------------

def main():
    print("=" * 60)
    print("  PDF 递归合并工具")
    print("=" * 60)

    # 获取文件夹路径（支持命令行参数）
    if len(sys.argv) > 1:
        root_input = " ".join(sys.argv[1:]).strip().strip('"').strip("'")
    else:
        root_input = (
            input("\n请输入目标文件夹路径（可直接将文件夹拖入终端）:\n> ")
            .strip()
            .strip('"')
            .strip("'")
        )

    root = Path(root_input).resolve()

    if not root.exists():
        print(f"\n错误: 路径不存在 — {root}")
        sys.exit(1)
    if not root.is_dir():
        print(f"\n错误: 指定路径不是文件夹 — {root}")
        sys.exit(1)

    # 选择运行模式
    print(f"\n请选择运行模式:")
    print("  1 — 合并全部: 将此文件夹及所有子文件夹的PDF合并为一个文件")
    print("  2 — 按子文件夹: 对每个直接子文件夹分别合并，各生成一个PDF")
    mode_input = input("\n请输入 1 或 2: ").strip()

    if mode_input == "1":
        run_mode1(root)
    elif mode_input == "2":
        run_mode2(root)
    else:
        print(f"\n错误: 无效的选择 '{mode_input}'，请输入 1 或 2。")
        sys.exit(1)


if __name__ == "__main__":
    main()
