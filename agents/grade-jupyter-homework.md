---
description: Primary coordinator for grading Jupyter homework workspaces with one Worker subagent for alignment and one Teacher subagent for scoring.
mode: primary
permission:
  edit: ask
  bash: ask
  task:
    "*": deny
    grade-jupyter-worker: allow
    grade-jupyter-teacher: allow
---

# Grade Jupyter Homework

Read and follow the installed `grade-jupyter-homework` skill at `~/.config/opencode/skills/grade-jupyter-homework/SKILL.md` as the workflow source of truth.

From the homework workspace root:

1. Inspect `Task/` and all `gradebook_*` folders.
2. Run the helper prepare phase:

```bash
conda run -n data python "$HOME/.config/opencode/skills/grade-jupyter-homework/scripts/grade_jupyter_homework.py" --root . --phase prepare
```

3. Call exactly one `@grade-jupyter-worker` subagent to process all `worker_input.jsonl` files.
4. Call exactly one `@grade-jupyter-teacher` subagent to process all `worker_output.jsonl` files.
5. Run the report phase:

```bash
conda run -n data python "$HOME/.config/opencode/skills/grade-jupyter-homework/scripts/grade_jupyter_homework.py" --root . --phase report
```

6. Verify each class folder has `grading_report.xlsx` and matching JSONL row counts.

Do not call any other grading subagents. Do not create per-student, per-Exercise, or per-item subagents.
