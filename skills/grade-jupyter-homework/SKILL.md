---
name: grade-jupyter-homework
description: "Use when grading a whole Jupyter homework workspace in OpenCode where Task/ contains the official assignment notebook, solution notebook, and resources, and one or more gradebook_*/ folders contain Assignment*.ipynb student submissions. The workflow runs a Python orchestrator, then the primary agent calls exactly two OpenCode subagents: grade-jupyter-worker aligns each student's markdown/code/output blocks to official Exercise subtasks and the Task solution, and grade-jupyter-teacher scores each aligned subtask with Chinese feedback before Excel reports are generated."
---

# Grade Jupyter Homework

Use this skill from the homework workspace root, not from an individual notebook folder.

## OpenCode Layout

OpenCode discovers this skill from `~/.config/opencode/skills/grade-jupyter-homework/SKILL.md`.
OpenCode discovers callable markdown agents separately from `~/.config/opencode/agents/`.
The required callable agents are:

- `@grade-jupyter-worker`
- `@grade-jupyter-teacher`

Do not rely on files inside this skill's `agents/` folder for discovery; those files are reference copies only.

## Workspace Contract

Expected input:

```text
Task/
  INFSCI0510_A*.ipynb
  INFSCI0510_A*_solution.ipynb
gradebook_*/
  Assignment*.ipynb
```

Ignore `.txt` files in `gradebook_*` folders.

Expected generated files per class folder:

```text
worker_input.jsonl
worker_output.jsonl
teacher_output.jsonl
grading_report.xlsx
```

## Required Workflow

1. Inspect the workspace root and confirm `Task/` plus all `gradebook_*` folders.
2. Run the prepare phase once. It executes the official solution and each student notebook, preserves markdown/code cell blocks plus executed outputs, derives official Exercise/subtask structure from the assignment notebook, and writes one JSONL item per student to each class folder.

```bash
conda run -n data python "$HOME/.config/opencode/skills/grade-jupyter-homework/scripts/grade_jupyter_homework.py" --root . --phase prepare
```

3. Call `@grade-jupyter-worker` once for the whole grading run. It reads all `gradebook_*/worker_input.jsonl` files and writes matching `worker_output.jsonl` files.
4. Call `@grade-jupyter-teacher` once for the whole grading run. It reads all `gradebook_*/worker_output.jsonl` files and writes matching `teacher_output.jsonl` files.
5. Run the report phase once. It reads teacher decisions and writes one Excel report per class folder.

```bash
conda run -n data python "$HOME/.config/opencode/skills/grade-jupyter-homework/scripts/grade_jupyter_homework.py" --root . --phase report
```

6. Verify that every class folder has `grading_report.xlsx`, and that the number of JSONL rows in `worker_input.jsonl`, `worker_output.jsonl`, and `teacher_output.jsonl` equals the discovered `Assignment*.ipynb` count.

## Agent Boundaries

The primary agent coordinates the run, starts the helper script, calls the two subagents, and verifies outputs.

`grade-jupyter-worker` only aligns evidence. It must not assign scores or write final feedback.

`grade-jupyter-teacher` only grades already aligned subtasks. It must not re-run notebooks or create new alignment rules unless a Worker alignment is clearly unusable.

Never create per-student, per-Exercise, or per-item subagents. If a JSONL file is large, process chunks inside the same Worker or Teacher subagent session.

## JSONL Protocol

`worker_input.jsonl` has one object per student. Important fields:

```json
{
  "student_id": "123456",
  "notebook": "Assignment1_123456.ipynb",
  "class_folder": "gradebook_A",
  "exercises": [
    {
      "index": 1,
      "title": "Exercise 1",
      "points": 25.0,
      "subtasks": [
        {"id": "E1-code1", "kind": "code", "points": 10.0, "prompt": "...", "solution_source": "...", "solution_output": "..."}
      ]
    }
  ],
  "assignment_cells": [],
  "solution_cells": [],
  "student_cells": []
}
```

`worker_output.jsonl` must have one object per input student:

```json
{
  "student_id": "123456",
  "notebook": "Assignment1_123456.ipynb",
  "class_folder": "gradebook_A",
  "alignment_quality": "high|medium|low",
  "alignments": [
    {
      "subtask_id": "E1-code1",
      "kind": "code",
      "points": 10.0,
      "prompt": "...",
      "solution": {"source": "...", "output": "..."},
      "student": {"execution_status": "ok|error|timeout|missing", "blocks": [], "source": "...", "output": "..."},
      "alignment_note": "..."
    }
  ],
  "unaligned_blocks": []
}
```

`teacher_output.jsonl` must have one object per Worker output student:

```json
{
  "student_id": "123456",
  "notebook": "Assignment1_123456.ipynb",
  "class_folder": "gradebook_A",
  "verdicts": [
    {
      "subtask_id": "E1-code1",
      "verdict": "full|partial|zero|needs_human",
      "score_ratio": 0.75,
      "扣分点": "...",
      "知识薄弱点": "...",
      "作业简评": "..."
    }
  ],
  "needs_human_review": false,
  "overall_comment": "..."
}
```

## Grading Rules

- Exercise totals and subtask points come from the official assignment notebook, not student-edited text.
- The solution notebook supplies teacher-facing expected answers and outputs.
- A wrong-course or wrong-assignment notebook receives 0 unless there is clear evidence it answers the official assignment.
- For code-required subtasks, timeout or runtime error is normally 0 for that subtask unless the official task explicitly asks for written analysis only.
- Accept written answers in markdown, Python comments, string literals, or printed natural-language output when they substantively answer the prompt.
- Compare code/output subtasks by expected result and logic: numeric tolerance, table rows/columns, plotted variables and labels, model behavior, algorithm steps, or decision-tree structure.
- For ID3/decision-tree tasks, compare root node, split nodes, branch values, and leaf labels before judging stdout formatting.
- Use output/string similarity only as a hint. Feedback should name the concept or result that is missing.

## Report Requirements

Create one `.xlsx` report in every class folder with exactly these columns:

```text
学号 得分 扣分点 知识薄弱点 作业简评
```

`扣分点` should name the Exercise/subtask and the missing concept or result.
`知识薄弱点` should use concise professional terms such as `文件路径、数据清洗、信息增益、决策树结构`.
`作业简评` must be Chinese and no more than 50 characters.
