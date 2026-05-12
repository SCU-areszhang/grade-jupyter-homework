# Grading Notes

Use these notes only when the Worker or Teacher needs clarification.

- The official assignment notebook defines Exercise boundaries, prompts, and points.
- The solution notebook gives the expected teacher-facing content after execution.
- Worker alignment is evidence routing, not grading.
- Teacher grading is judgment, not re-alignment.
- JSONL outputs must be append-free final files: one valid JSON object per line, one line per student.
- Keep feedback conceptual. Prefer `Exercise 3: 决策树缺少 Rain->Wind 分支` over `输出相似度低`.
- Treat markdown, code comments, string literals, and printed natural language as possible written-answer evidence.
- For decision trees, grade root/internal split nodes/branch values/leaf labels before stdout formatting.
- For code cells with runtime errors or timeouts, assign zero for code-required subtasks unless the aligned student evidence contains a separate correct written answer for a written subtask.

