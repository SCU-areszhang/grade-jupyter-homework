#!/usr/bin/env python3
"""OpenCode Worker/Teacher Jupyter homework orchestrator."""

from __future__ import annotations

import argparse
import gc
import json
import math
import os
import re
from pathlib import Path
from typing import Any


EXERCISE_RE = re.compile(r"\bExercise\b\s*(\d+)?", re.I)
POINT_PATTERNS = [
    re.compile(r"(?:分值|得分|分数|score|marks?|points?|pts?)\s*[:：]?\s*([0-9]+(?:\.[0-9]+)?)", re.I),
    re.compile(r"([0-9]+(?:\.[0-9]+)?)\s*(?:marks?|分|points?|pts?)", re.I),
]
TEXT_TASK_RE = re.compile(
    r"\b(answer|explain|describe|discuss|why|what|interpret|compare|分析|解释|说明|回答|讨论|描述)\b|\?",
    re.I,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".", help="Workspace root containing Task and gradebook_* folders.")
    parser.add_argument("--task-dir", default="Task", help="Task folder name.")
    parser.add_argument("--class-glob", default="gradebook_*", help="Class folder glob.")
    parser.add_argument("--assignment-glob", default="Assignment*.ipynb", help="Student notebook glob.")
    parser.add_argument("--task-notebook-glob", default="INFSCI0510_A*.ipynb", help="Official assignment notebook glob.")
    parser.add_argument("--solution-glob", default="*solution*.ipynb", help="Solution notebook glob.")
    parser.add_argument("--timeout", type=int, default=30, help="Per-code-cell timeout in seconds.")
    parser.add_argument("--phase", choices=["prepare", "report"], default="prepare", help="Workflow phase.")
    parser.add_argument("--worker-input-name", default="worker_input.jsonl", help="Worker input JSONL filename.")
    parser.add_argument("--worker-output-name", default="worker_output.jsonl", help="Worker output JSONL filename.")
    parser.add_argument("--teacher-output-name", default="teacher_output.jsonl", help="Teacher output JSONL filename.")
    parser.add_argument("--report-name", default="grading_report.xlsx", help="Excel report filename per class folder.")
    parser.add_argument("--dry-run", action="store_true", help="Discover and print assignment rubric without student execution.")
    return parser.parse_args()


def require_modules() -> tuple[Any, Any, Any, Any, Any]:
    try:
        import nbformat
        from nbclient import NotebookClient
        from nbclient.exceptions import CellExecutionError, CellTimeoutError
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
    except ImportError as exc:
        missing = exc.name or "notebook grading dependency"
        raise SystemExit(
            f"Missing dependency: {missing}. Install nbformat nbclient jupyter_client openpyxl."
        ) from exc
    return nbformat, NotebookClient, CellExecutionError, CellTimeoutError, (Workbook, Alignment, Font, PatternFill)


def read_notebook(nbformat: Any, path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return nbformat.read(handle, as_version=4)


def normalize_source(source: Any) -> str:
    if isinstance(source, list):
        return "".join(str(part) for part in source)
    return str(source or "")


def clip(text: str, limit: int = 16000) -> str:
    text = str(text or "")
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n...[clipped {len(text) - limit} chars]"


def plain_json(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): plain_json(v) for k, v in value.items()}
    if isinstance(value, list):
        return [plain_json(v) for v in value]
    if isinstance(value, tuple):
        return [plain_json(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def output_to_text(output: dict[str, Any]) -> str:
    output_type = output.get("output_type", "")
    if output_type == "stream":
        text = output.get("text", "")
        return "".join(text) if isinstance(text, list) else str(text)
    if output_type == "error":
        traceback = output.get("traceback") or []
        if traceback:
            return "\n".join(str(line) for line in traceback)
        return f"{output.get('ename', 'Error')}: {output.get('evalue', '')}"
    if output_type in {"execute_result", "display_data"}:
        data = output.get("data", {}) or {}
        for mime in ("text/plain", "text/markdown", "text/html", "application/json"):
            if mime in data:
                payload = data[mime]
                if isinstance(payload, list):
                    return "".join(str(part) for part in payload)
                if isinstance(payload, (dict, list)):
                    return json.dumps(payload, ensure_ascii=False)
                return str(payload)
        if data:
            return "[non-text output: " + ", ".join(sorted(data.keys())) + "]"
    return ""


def outputs_to_text(outputs: list[dict[str, Any]]) -> str:
    parts = [output_to_text(output).strip() for output in outputs]
    return clip("\n".join(part for part in parts if part), 16000)


def simplify_outputs(outputs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    simplified: list[dict[str, Any]] = []
    for output in outputs:
        item: dict[str, Any] = {"output_type": output.get("output_type")}
        if output.get("output_type") == "stream":
            item["name"] = output.get("name")
            item["text"] = clip("".join(output.get("text", "")) if isinstance(output.get("text"), list) else str(output.get("text", "")), 16000)
        elif output.get("output_type") == "error":
            item["ename"] = output.get("ename")
            item["evalue"] = output.get("evalue")
            item["traceback"] = [str(line) for line in output.get("traceback", [])[:8]]
        elif output.get("output_type") in {"execute_result", "display_data"}:
            data = output.get("data", {}) or {}
            kept: dict[str, Any] = {}
            for mime in ("text/plain", "text/markdown", "text/html", "application/json"):
                if mime in data:
                    kept[mime] = clip(json.dumps(data[mime], ensure_ascii=False) if isinstance(data[mime], (dict, list)) else str(data[mime]), 16000)
            if not kept and data:
                kept["_mime_keys"] = sorted(data.keys())
            item["data"] = kept
        simplified.append(plain_json(item))
    return simplified


def notebook_cells(nb: Any, statuses: dict[int, tuple[str, str]] | None = None) -> list[dict[str, Any]]:
    statuses = statuses or {}
    cells: list[dict[str, Any]] = []
    for idx, cell in enumerate(nb.cells):
        cell_type = cell.get("cell_type", "")
        source = normalize_source(cell.get("source", ""))
        record: dict[str, Any] = {
            "cell_index": idx,
            "cell_type": cell_type,
            "source": source,
        }
        if cell_type == "code":
            outputs = [plain_json(output) for output in cell.get("outputs", [])]
            status, error = statuses.get(idx, ("ok", ""))
            record.update(
                {
                    "execution_status": status,
                    "execution_error": error,
                    "execution_output": outputs_to_text(outputs),
                    "outputs": simplify_outputs(outputs),
                }
            )
        cells.append(record)
    return cells


def execute_notebook_cells(nbformat: Any, NotebookClient: Any, CellTimeoutError: Any, path: Path, timeout: int, workdir: Path) -> list[dict[str, Any]]:
    nb = read_notebook(nbformat, path)
    old_cwd = Path.cwd()
    statuses: dict[int, tuple[str, str]] = {}
    client = NotebookClient(
        nb,
        timeout=timeout,
        kernel_name=nb.metadata.get("kernelspec", {}).get("name", "python3"),
        allow_errors=True,
        resources={"metadata": {"path": str(workdir)}},
    )
    try:
        os.chdir(workdir)
        with client.setup_kernel():
            for idx, cell in enumerate(nb.cells):
                if cell.get("cell_type") != "code":
                    continue
                cell["outputs"] = []
                try:
                    client.execute_cell(cell, idx)
                    errors = [output for output in cell.get("outputs", []) if output.get("output_type") == "error"]
                    if errors:
                        err = errors[0]
                        statuses[idx] = ("error", f"{err.get('ename', 'Error')}: {err.get('evalue', '')}")
                    else:
                        statuses[idx] = ("ok", "")
                except CellTimeoutError:
                    statuses[idx] = ("timeout", f"Timed out after {timeout}s")
                except Exception as exc:
                    statuses[idx] = ("error", f"{type(exc).__name__}: {exc}")
    finally:
        os.chdir(old_cwd)
        gc.collect()
    return notebook_cells(nb, statuses)


def discover_solution(task_dir: Path, solution_glob: str) -> Path:
    candidates = sorted(path for path in task_dir.glob(solution_glob) if path.suffix == ".ipynb" and not path.name.startswith("~"))
    if candidates:
        return candidates[0]
    candidates = sorted(path for path in task_dir.glob("*.ipynb") if "solution" in path.name.lower() and not path.name.startswith("~"))
    if candidates:
        return candidates[0]
    raise SystemExit(f"No solution notebook found in {task_dir}")


def discover_assignment(task_dir: Path, glob_pattern: str, solution_path: Path) -> Path:
    candidates = sorted(
        path
        for path in task_dir.glob(glob_pattern)
        if path.suffix == ".ipynb"
        and not path.name.startswith("~")
        and "solution" not in path.name.lower()
        and path.resolve() != solution_path.resolve()
    )
    if len(candidates) == 1:
        return candidates[0]
    fallback = sorted(
        path
        for path in task_dir.glob("*.ipynb")
        if path.resolve() != solution_path.resolve() and "solution" not in path.name.lower() and not path.name.startswith("~")
    )
    if len(fallback) == 1:
        return fallback[0]
    names = ", ".join(path.name for path in candidates or fallback) or "none"
    raise SystemExit(f"Could not identify a unique assignment notebook in {task_dir}. Found: {names}")


def exercise_ranges(cells: list[dict[str, Any]]) -> list[tuple[int, int, int]]:
    starts = [
        idx
        for idx, cell in enumerate(cells)
        if cell.get("cell_type") == "markdown" and EXERCISE_RE.search(cell.get("source", ""))
    ]
    ranges: list[tuple[int, int, int]] = []
    for ordinal, start in enumerate(starts, start=1):
        end = starts[ordinal] if ordinal < len(starts) else len(cells)
        ranges.append((ordinal, start, end))
    return ranges


def clean_line(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"[`*_#>\-]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def title_from_markdown(source: str, fallback: str) -> str:
    for line in source.splitlines():
        title = clean_line(line)
        if title:
            return title[:120]
    return fallback


def point_values(text: str) -> list[float]:
    values: list[float] = []
    seen: set[tuple[int, int]] = set()
    for pattern in POINT_PATTERNS:
        for match in pattern.finditer(text.replace("\n", " ")):
            if match.span() in seen:
                continue
            seen.add(match.span())
            try:
                values.append(float(match.group(1)))
            except ValueError:
                pass
    return values


def first_points(text: str) -> float | None:
    values = point_values(text)
    return values[0] if values else None


def previous_markdown(cells: list[dict[str, Any]], start: int, idx: int) -> str:
    for cursor in range(idx - 1, start - 1, -1):
        cell = cells[cursor]
        if cell.get("cell_type") == "markdown":
            source = cell.get("source", "").strip()
            if source:
                return source
    return ""


def looks_like_text_subtask(source: str) -> bool:
    stripped = clean_line(source)
    if not stripped or EXERCISE_RE.search(stripped):
        return False
    if first_points(source) is not None:
        return True
    return bool(TEXT_TASK_RE.search(stripped)) and len(stripped) <= 2400


def normalize_subtask_points(subtasks: list[dict[str, Any]], exercise_points: float) -> None:
    if not subtasks:
        return
    total = sum(float(item.get("points") or 0.0) for item in subtasks)
    if total <= 0:
        even = exercise_points / len(subtasks) if exercise_points else 0.0
        for item in subtasks:
            item["points"] = round(even, 4)
        return
    if exercise_points and not math.isclose(total, exercise_points, rel_tol=1e-6, abs_tol=1e-6):
        scale = exercise_points / total
        for item in subtasks:
            item["points"] = round(float(item.get("points") or 0.0) * scale, 4)


def build_exercises_from_cells(assignment_cells: list[dict[str, Any]], solution_cells: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    ranges = exercise_ranges(assignment_cells)
    if not ranges:
        raise SystemExit("No Exercise markdown sections found in the official assignment notebook.")
    fallback_points = 100.0 / len(ranges)
    solution_ranges = exercise_ranges(solution_cells or [])
    exercises: list[dict[str, Any]] = []

    for ordinal, start, end in ranges:
        header = assignment_cells[start].get("source", "")
        exercise_points = first_points(header) or fallback_points
        title = title_from_markdown(header, f"Exercise {ordinal}")
        section_cells = assignment_cells[start:end]
        section_context = "\n\n".join(
            cell.get("source", "") for cell in section_cells if cell.get("cell_type") == "markdown"
        )
        subtasks: list[dict[str, Any]] = []
        code_count = 0
        text_count = 0

        for idx in range(start + 1, end):
            cell = assignment_cells[idx]
            source = cell.get("source", "")
            if cell.get("cell_type") == "code":
                code_count += 1
                prompt_source = previous_markdown(assignment_cells, start, idx) or source
                subtasks.append(
                    {
                        "id": f"E{ordinal}-code{code_count}",
                        "exercise_index": ordinal,
                        "kind": "code",
                        "points": first_points(source) or first_points(prompt_source) or 0.0,
                        "prompt": title_from_markdown(prompt_source, f"Exercise {ordinal} code {code_count}"),
                        "assignment_source": source,
                        "context": section_context,
                    }
                )
            elif cell.get("cell_type") == "markdown" and looks_like_text_subtask(source):
                text_count += 1
                subtasks.append(
                    {
                        "id": f"E{ordinal}-text{text_count}",
                        "exercise_index": ordinal,
                        "kind": "text",
                        "points": first_points(source) or 0.0,
                        "prompt": title_from_markdown(source, f"Exercise {ordinal} text {text_count}"),
                        "assignment_source": source,
                        "context": section_context,
                    }
                )

        if not subtasks:
            subtasks.append(
                {
                    "id": f"E{ordinal}-response1",
                    "exercise_index": ordinal,
                    "kind": "mixed",
                    "points": exercise_points,
                    "prompt": title,
                    "assignment_source": section_context,
                    "context": section_context,
                }
            )
        normalize_subtask_points(subtasks, exercise_points)

        solution_code = []
        solution_text = []
        if solution_cells and ordinal <= len(solution_ranges):
            _, s_start, s_end = solution_ranges[ordinal - 1]
            solution_code = [cell for cell in solution_cells[s_start:s_end] if cell.get("cell_type") == "code"]
            solution_text = [
                cell
                for cell in solution_cells[s_start + 1 : s_end]
                if cell.get("cell_type") == "markdown" and not EXERCISE_RE.search(cell.get("source", ""))
            ]
        code_cursor = 0
        text_cursor = 0
        for subtask in subtasks:
            if subtask["kind"] == "code":
                source_cell = solution_code[code_cursor] if code_cursor < len(solution_code) else {}
                code_cursor += 1
            elif subtask["kind"] == "text":
                source_cell = solution_text[text_cursor] if text_cursor < len(solution_text) else {}
                text_cursor += 1
            else:
                source_cell = solution_code[0] if solution_code else (solution_text[0] if solution_text else {})
            subtask["solution_source"] = source_cell.get("source", "")
            subtask["solution_output"] = source_cell.get("execution_output", "")
            subtask["solution_cell_index"] = source_cell.get("cell_index")

        exercises.append(
            {
                "index": ordinal,
                "title": title,
                "start_cell": start,
                "end_cell": end,
                "points": round(float(exercise_points), 4),
                "context": section_context,
                "subtasks": subtasks,
            }
        )
    return exercises


def student_id_from_path(path: Path) -> str:
    match = re.search(r"(?<!\d)(\d{6,})(?!\d)", path.stem)
    return match.group(1) if match else path.stem


def write_jsonl(path: Path, items: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8") as handle:
        for item in items:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    if not path.exists():
        return items
    with path.open("r", encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                items.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise SystemExit(f"Invalid JSONL at {path}:{line_no}: {exc}") from exc
    return items


def subtask_points(exercises: list[dict[str, Any]]) -> dict[str, float]:
    points: dict[str, float] = {}
    for exercise in exercises:
        for subtask in exercise.get("subtasks", []):
            points[str(subtask["id"])] = float(subtask.get("points") or 0.0)
    return points


def summarize_verdicts(teacher_row: dict[str, Any], points_by_id: dict[str, float]) -> tuple[float, str, str, str]:
    total = sum(points_by_id.values()) or 100.0
    earned = 0.0
    deductions: list[str] = []
    weaknesses: list[str] = []
    comments: list[str] = []
    seen: set[str] = set()

    for verdict in teacher_row.get("verdicts", []):
        subtask_id = str(verdict.get("subtask_id", ""))
        if not subtask_id or subtask_id in seen:
            continue
        seen.add(subtask_id)
        ratio = verdict.get("score_ratio", verdict.get("ratio", 0.0))
        try:
            ratio_float = max(0.0, min(1.0, float(ratio)))
        except (TypeError, ValueError):
            ratio_float = 0.0
        earned += points_by_id.get(subtask_id, 0.0) * ratio_float
        if ratio_float < 0.999:
            reason = str(verdict.get("扣分点") or verdict.get("reason_zh") or "未说明扣分原因")
            deductions.append(f"{subtask_id}: {reason}")
            weakness = str(verdict.get("知识薄弱点") or verdict.get("weakness_zh") or "").strip()
            if weakness:
                weaknesses.append(weakness)
        comment = str(verdict.get("作业简评") or "").strip()
        if comment:
            comments.append(comment)

    for missing_id in points_by_id:
        if missing_id not in seen:
            deductions.append(f"{missing_id}: 缺少Teacher评分，按0分处理")
            weaknesses.append("评分缺失")

    score = round(max(0.0, min(100.0, earned / total * 100.0)), 2)
    deduction_text = "；".join(deductions) if deductions else "无明显扣分点"
    weakness_text = "、".join(dict.fromkeys(weaknesses)) if weaknesses else "无明显薄弱点"
    comment_text = " ".join(comments)[:50] if comments else str(teacher_row.get("overall_comment") or "")[:50]
    return score, deduction_text, weakness_text, comment_text


def write_report(path: Path, rows: list[dict[str, Any]], modules: tuple[Any, Any, Any, Any, Any]) -> None:
    Workbook, Alignment, Font, PatternFill = modules[4]
    wb = Workbook()
    ws = wb.active
    ws.title = "成绩"
    headers = ["学号", "得分", "扣分点", "知识薄弱点", "作业简评"]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="D9EAF7")
        cell.alignment = Alignment(horizontal="center", vertical="center")
    for row in sorted(rows, key=lambda item: str(item.get("student_id", ""))):
        ws.append(
            [
                row.get("student_id", ""),
                row.get("score", 0.0),
                row.get("deductions", ""),
                row.get("weaknesses", ""),
                row.get("comment", ""),
            ]
        )
    widths = [18, 10, 80, 36, 32]
    for index, width in enumerate(widths, start=1):
        ws.column_dimensions[chr(64 + index)].width = width
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


def prepare_phase(args: argparse.Namespace, root: Path, task_dir: Path, modules: tuple[Any, Any, Any, Any, Any]) -> int:
    nbformat, NotebookClient, _, CellTimeoutError, _ = modules
    solution_path = discover_solution(task_dir, args.solution_glob)
    assignment_path = discover_assignment(task_dir, args.task_notebook_glob, solution_path)
    print(f"Assignment: {assignment_path}")
    print(f"Solution: {solution_path}")

    assignment_nb = read_notebook(nbformat, assignment_path)
    assignment_cells = notebook_cells(assignment_nb)
    solution_cells = execute_notebook_cells(nbformat, NotebookClient, CellTimeoutError, solution_path, args.timeout, task_dir)
    exercises = build_exercises_from_cells(assignment_cells, solution_cells)
    print(f"Parsed {len(exercises)} exercises and {sum(len(ex.get('subtasks', [])) for ex in exercises)} subtasks.")
    for exercise in exercises:
        print(f"  {exercise['title']}: {exercise['points']:g} points, {len(exercise['subtasks'])} subtasks")
    if args.dry_run:
        return 0

    class_dirs = sorted(path for path in root.glob(args.class_glob) if path.is_dir())
    if not class_dirs:
        raise SystemExit(f"No class folders matched {args.class_glob} under {root}")
    total = 0
    for class_dir in class_dirs:
        notebooks = sorted(
            path
            for path in class_dir.glob(args.assignment_glob)
            if path.is_file() and path.suffix == ".ipynb" and not path.name.startswith("~")
        )
        total += len(notebooks)
        items: list[dict[str, Any]] = []
        print(f"Class {class_dir.name}: {len(notebooks)} notebooks")
        for index, notebook_path in enumerate(notebooks, start=1):
            student_id = student_id_from_path(notebook_path)
            print(f"  [{index}/{len(notebooks)}] executing {notebook_path.name}")
            try:
                student_cells = execute_notebook_cells(
                    nbformat, NotebookClient, CellTimeoutError, notebook_path, args.timeout, task_dir
                )
                execution_error = ""
            except Exception as exc:
                student_cells = notebook_cells(read_notebook(nbformat, notebook_path))
                execution_error = f"{type(exc).__name__}: {exc}"
            items.append(
                {
                    "student_id": student_id,
                    "notebook": notebook_path.name,
                    "class_folder": class_dir.name,
                    "assignment_notebook": assignment_path.name,
                    "solution_notebook": solution_path.name,
                    "execution_error": execution_error,
                    "exercises": exercises,
                    "assignment_cells": assignment_cells,
                    "solution_cells": solution_cells,
                    "student_cells": student_cells,
                }
            )
            gc.collect()
        output_path = class_dir / args.worker_input_name
        write_jsonl(output_path, items)
        print(f"  wrote {output_path} ({len(items)} rows)")
    print(f"Prepared Worker inputs for {total} notebooks across {len(class_dirs)} class folders.")
    return 0


def report_phase(args: argparse.Namespace, root: Path, task_dir: Path, modules: tuple[Any, Any, Any, Any, Any]) -> int:
    nbformat, NotebookClient, _, CellTimeoutError, _ = modules
    solution_path = discover_solution(task_dir, args.solution_glob)
    assignment_path = discover_assignment(task_dir, args.task_notebook_glob, solution_path)
    assignment_cells = notebook_cells(read_notebook(nbformat, assignment_path))
    solution_cells = execute_notebook_cells(nbformat, NotebookClient, CellTimeoutError, solution_path, args.timeout, task_dir)
    exercises = build_exercises_from_cells(assignment_cells, solution_cells)
    points_by_id = subtask_points(exercises)

    class_dirs = sorted(path for path in root.glob(args.class_glob) if path.is_dir())
    if not class_dirs:
        raise SystemExit(f"No class folders matched {args.class_glob} under {root}")
    for class_dir in class_dirs:
        worker_rows = read_jsonl(class_dir / args.worker_input_name)
        teacher_rows = read_jsonl(class_dir / args.teacher_output_name)
        teacher_by_student = {str(row.get("student_id", "")): row for row in teacher_rows}
        report_rows: list[dict[str, Any]] = []
        source_rows = worker_rows or teacher_rows
        for source in source_rows:
            student_id = str(source.get("student_id", ""))
            teacher = teacher_by_student.get(student_id)
            if teacher:
                score, deductions, weaknesses, comment = summarize_verdicts(teacher, points_by_id)
            else:
                score, deductions, weaknesses, comment = (
                    0.0,
                    "缺少Teacher评分，按0分处理",
                    "评分缺失",
                    "缺少评分结果，需复查",
                )
            report_rows.append(
                {
                    "student_id": student_id,
                    "score": score,
                    "deductions": deductions,
                    "weaknesses": weaknesses,
                    "comment": comment,
                }
            )
        report_path = class_dir / args.report_name
        write_report(report_path, report_rows, modules)
        print(f"Class {class_dir.name}: wrote {report_path} ({len(report_rows)} rows)")
        if worker_rows and teacher_rows and len(worker_rows) != len(teacher_rows):
            print(
                f"  WARNING: {args.worker_input_name} has {len(worker_rows)} rows but "
                f"{args.teacher_output_name} has {len(teacher_rows)} rows."
            )
    return 0


def main() -> int:
    args = parse_args()
    root = Path(args.root).expanduser().resolve()
    task_dir = (root / args.task_dir).resolve()
    if not task_dir.is_dir():
        raise SystemExit(f"Task directory not found: {task_dir}")
    modules = require_modules()
    if args.phase == "prepare":
        return prepare_phase(args, root, task_dir, modules)
    return report_phase(args, root, task_dir, modules)


if __name__ == "__main__":
    raise SystemExit(main())

