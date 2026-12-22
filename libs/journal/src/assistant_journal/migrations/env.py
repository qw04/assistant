from assistant_database.migrations import run_env
from assistant_journal.models import Base

run_env(Base.metadata)
