# Engineering Skills

[中文版本](README.zh-CN.md)

Reusable engineering and Agent workflow design.

## Loop Builder

Design a reusable AI agent workflow from a recurring task, with bounded
iteration, measurable acceptance criteria, an explicit budget, and stop
conditions. Loop Builder helps you decide whether a prompt, checklist,
human-in-the-loop workflow, full loop package, specialized agent, or reusable
skill is the smallest useful artifact.

### When to use it

- Turn weekly project review, content review, or another recurring task into a
  reusable workflow with clear inputs, feedback, and acceptance criteria.
- Fix a process that keeps repeating without measurable improvement: define
  bounded iteration, time or cost limits, and when to stop.
- Design a verification loop for UI visual matching or CI repair, with evidence
  gates and human approval for risky actions.

### What you get

A task and workflow logic card: goal, non-goals, evidence requirements, allowed
actions, feedback signal, iteration limit, stop conditions, and human approval
points. When the workflow is confirmed, generate only the selected artifact.

Loop Builder designs the workflow; it is not a scheduler, autonomous execution
engine, or guarantee of successful execution. Use your existing agent runtime
to run an approved workflow. If necessary evidence is missing, stop and ask
for it rather than inventing a result.

### Example: weekly project review (illustrative input)

"I review project progress every Friday, identify anomalies, propose one
improvement, verify the result, and decide whether to iterate. Design a
reusable workflow with measurable acceptance criteria, an iteration limit,
a time or cost budget, and explicit stop conditions. Do not execute the
project tasks yet."

Review the workflow logic first. A completed workflow must define what
evidence proves progress and when no further iteration is worthwhile.

### Source and trial

- [Official English package](loop-builder/SKILL.md)
- [ClawHub release](https://clawhub.ai/yangchao228/skills/loop-builder)
- [Minimal input example](loop-builder/examples/minimal-input.md)

## Future Candidates

- `wechat-miniprogram-ui-acceptance`
- `playwright`
- `figma`
- `figma-implement-design`
- `mcp-builder`
- `frontend-design`
- `webapp-testing`
