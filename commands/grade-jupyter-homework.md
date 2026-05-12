---
description: Run the Worker/Teacher Jupyter homework grading workflow.
agent: grade-jupyter-homework
---

Use the installed `grade-jupyter-homework` skill at `~/.config/opencode/skills/grade-jupyter-homework/SKILL.md`.

Run from the homework workspace root.

Workflow:

1. Run the prepare phase to execute notebooks and write `worker_input.jsonl`.
2. Use exactly one `grade-jupyter-worker` subagent to write `worker_output.jsonl`.
3. Use exactly one `grade-jupyter-teacher` subagent to write `teacher_output.jsonl`.
4. Run the report phase to write `grading_report.xlsx` in every `gradebook_*` folder.
5. Verify report and JSONL row counts.

Arguments: `$ARGUMENTS`
