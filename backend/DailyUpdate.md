# Day 1:

Installed all the required lib and set all the file structure and also added agent.md
Also learned: always activate the venv, URL-encode special characters in the DB password, and keep .env out of git.
Connected with PostgreSQL Local server to work with databases[completed on day 3]

# Day 2:

Started with designing models In total there are 12 model which is need to be designed and 6 got designed and registered today on init [completed]
I know the MERN stack and I’m using AI help to learn FastAPI and PostgreSQL, making sure I understand each step. In MERN I defined models with Mongoose and registered them. Here the same idea uses SQLAlchemy models registered in models/**init**.py, but with a strict schema, foreign keys, and migrations through Alembic.

# Day 3:

Designed all tables as SQLAlchemy models and registered them in models/**init**.py:
:: Problems Faced ::
->psql not recognized - because the path was not specified in the environment variables
fixed it by pasting to the path in path in env variabls
->/api/health showed "database":"down"
password authentication failed: the user didn’t exist and the password had @, which breaks the URL
fixed: Created greenops_user with a simple password, matched in .env
ModuleNotFoundError: app.models.user
fixed: by changing the file name where required
->CREATE DATABASE cannot run inside a transaction block
pgAdmin wraps multiple statements in one transaction
fixed: ran each statement separately
->Ran things without activating the venv
package went to global python
fixed: deleted the venv redownloaded it and re installed the requiremnts.txt
::What I learnt today::
as i am a mern stack developer sql database felt different
->Mongoose to SQLAlchemy: schema becomes a model class; ref/populate becomes ForeignKey + relationship; schemaless becomes strict tables that need migrations.
->Two kinds of models: SQLAlchemy for tables, Pydantic for API validation.
->A “server” registered in pgAdmin is just a saved connection, not a database.
->URL-encode special characters (@ becomes %40) in database URLs, or use a simple password locally.
->Always activate the venv, and never move a project folder with a venv inside it.

# Day 4:

### Problem

Your SQLAlchemy models were only Python descriptions of tables. PostgreSQL knew nothing about them. Until the tables exist, any attempt to save a user or a metric would fail with “relation does not exist”.

### Implementation

->Today i implemented alembic and created all the table in postgres

In MERN terms: Mongoose creates a collection automatically the first time you save a document. PostgreSQL never does that. Someone has to run CREATE TABLE first.
models (Python classes) → Alembic compares them to the DB → migration file → upgrade head → real tables
Command Use

- alembic revision --autogenerate -m "msg" Detect model changes and write a migration
- alembic upgrade head Apply all pending migrations
- alembic downgrade -1 Undo the last migration
- alembic current Show the current version
- alembic history List all migrations
  Now a change in workflow
  ->change a model, generate a migration, review it, upgrade. Never change tables by hand in pgAdmin.
  Errors that can be possible in future
  Error ---------------------------------------------------------Fix
  alembic is not recognized Venv not active, or pip install -r requirements.txt needed
  Can't locate revision / No module named 'app' Run from backend/, not from inside alembic/
  password authentication failed .env URL is wrong. Recheck /api/health
  failed to locate a name A relationship() or back_populates is missing or misspelled in a model
  Migration file is empty Models not imported in env.py or **init**.py

  -> creating real used with password and tokens and calling a protected routes
  In Express terms it’s bcrypt + jsonwebtoken + an auth middleware.

  Completed for todays with all the file creating while making the security files Will continue of day 5

  # Day 5:

  Today basically implemented the apis and all
  done with it now will come after completing vezore the serious fast api backend.
