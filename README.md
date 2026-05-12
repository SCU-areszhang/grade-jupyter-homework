# grade-jupyter-homework

OpenCode skill and agents for grading Jupyter notebook homework with a Worker/Teacher workflow.

## What Is Included

- `skills/grade-jupyter-homework/`: OpenCode skill, grading helper script, and reference notes.
- `agents/grade-jupyter-homework.md`: primary coordinator agent.
- `agents/grade-jupyter-worker.md`: subagent that aligns student notebook blocks to official subtasks and solution evidence.
- `agents/grade-jupyter-teacher.md`: subagent that scores aligned subtasks and writes Chinese feedback.
- `commands/grade-jupyter-homework.md`: `/grade-jupyter-homework` command.

This repository intentionally does not include `opencode.json`, provider configuration, API keys, generated `__pycache__`, grading JSONL outputs, or Excel reports.

## Install On macOS/Linux

```bash
./install.sh
```

## Install On Windows PowerShell

```powershell
.\install.ps1
```

## Python Environment

The helper script needs a Python environment with notebook execution and Excel support:

```bash
conda create -n data python=3.10 nbformat nbclient jupyter_client openpyxl ipykernel pandas numpy scipy scikit-learn matplotlib -y
```

## Usage

Run OpenCode from a homework workspace root containing `Task/` and class folders.

```text
Task/
  INFSCI0510_A*.ipynb
  INFSCI0510_A*_solution.ipynb
gradebook_*/ or another class folder pattern
  Assignment*.ipynb
```

Use:

```text
/grade-jupyter-homework
```

For non-default class folder names such as `A3-Section1` and `A3-Section2`, pass or ask OpenCode to use:

```bash
--class-glob "A3-Section*"
```

The workflow is:

1. Prepare evidence with the Python helper.
2. Call `@grade-jupyter-worker` once for all alignment.
3. Call `@grade-jupyter-teacher` once for all grading.
4. Generate one `grading_report.xlsx` per class folder.

