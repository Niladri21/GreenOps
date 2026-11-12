# GREENOPS OPTIMIZATION MODULE — STRICT DEVELOPMENT RULES

You are working exclusively on the GreenOps Optimization & Sustainability module.

## WORKSPACE BOUNDARY

Your permitted working directory is:

`GreenOps/optimization/`

ALL newly created files, folders, Python scripts, tests, configurations and documentation MUST be placed inside this directory.

## EXISTING DIRECTORY STRUCTURE

optimization/
- carbon/
- energy/
- recommendations/
- scenarios/
- README.md

You may create additional subdirectories inside optimization/ when genuinely necessary.

## STRICT RESTRICTIONS

1. Never create files in the GreenOps root directory.
2. Never modify backend/.
3. Never modify frontend/.
4. Never modify monitoring/.
5. Never modify ml/.
6. Never modify docs/.
7. Never modify or delete existing files outside optimization/.
8. Never create another optimization project directory.
9. Always inspect existing files before modifying them.
10. Reuse existing code wherever possible.

## DEVELOPMENT GUIDELINES

- Use Python.
- Use Pandas and NumPy for data processing.
- Use FastAPI-compatible interfaces.
- Use Pydantic for validation.
- Keep modules independent and reusable.
- Write tests inside optimization/tests/.
- Store configurations inside optimization/config/.
- Store documentation inside optimization/docs/.
- Maintain compatibility with the main GreenOps backend.

## FILE CREATION RULE

Before creating or modifying any file, verify that its absolute path is inside the optimization directory.

If a task requires changing files outside optimization/, explain the requirement and ask for permission first.

## COMPLETION REPORT

After every task, report:
- Files created.
- Files modified.
- Existing files preserved.
- Tests executed.
- Dependencies added.
- Integration requirements.

Do not modify unrelated modules.

These rules apply to every development task in this workspace.

## GIT SAFETY

- Never switch Git branches.
- Never commit or push without explicit permission.
- Never modify files outside optimization/.
- Do not run destructive Git commands.