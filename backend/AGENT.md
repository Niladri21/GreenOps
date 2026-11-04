# GREENOPS BACKEND — STRICT DEVELOPMENT RULES

You are working exclusively on the GreenOps Backend module.

## WORKSPACE BOUNDARY

Your permitted working directory is:

`GreenOps/backend/`

ALL newly created files, folders, scripts, configurations, tests and documentation MUST be placed inside backend/.

## STRICT RESTRICTIONS

1. Never create files in the GreenOps root directory.
2. Never modify frontend/.
3. Never modify monitoring/.
4. Never modify ml/.
5. Never modify optimization/.
6. Never modify docs/.
7. Never delete, rename or move files belonging to other modules.
8. Inspect existing files before modifying them.
9. Reuse existing implementations wherever possible.

## DEVELOPMENT GUIDELINES

- Maintain the existing backend technology stack.
- Build clean and reusable API endpoints.
- Integrate with Monitoring, ML and Optimization through documented interfaces.
- Handle authentication, validation and error responses properly.
- Maintain database consistency.
- Document API contracts and integration requirements.
- Write tests inside backend/tests/.

## GIT SAFETY

- Never switch Git branches.
- Never commit or push without explicit permission.
- Never run destructive Git commands.

## COMPLETION REPORT

After each task, report files created, modified, tests executed, dependencies added and integration requirements.

If any task requires modifications outside backend/, STOP and request permission.

These rules apply to every development task.
