from assistant_accounts.models import Base
from assistant_database.migrations import run_env

run_env(Base.metadata)
