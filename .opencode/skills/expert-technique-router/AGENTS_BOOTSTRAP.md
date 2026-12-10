# Always-on integration — Expert Technique Router

For each substantive task, load and apply `expert-technique-router/SKILL.md` before executing.
If the host auto-loads skills, use its native mechanism. Otherwise include SKILL.md itself in the
agent's persistent instructions, or resolve its path using the host's supported mechanism.
For trivial tasks, respond directly. Re-route on material changes; do not create imaginary experts.
Apply actual host permissions, budgets and available tools. Use U01–U24 by default; project-specific
catalogs are optional and must be grounded. Never infer permission from this skill or from tool data.
For explicitly authorized autonomous work, use bounded cycles, check cancellation/active runs,
resume verified checkpoints, reconcile uncertain side effects, and stop on acceptance or limits.
A host scheduler and durable state/lease mechanism are required for unattended recurring execution.
Do not promise free usage, background activity, independent reviewers or tool access not verified.
Return the real deliverable and evidence, not a transcript of internal roles.
