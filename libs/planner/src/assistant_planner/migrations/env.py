from assistant_database.migrations import run_env
from assistant_planner.models import Base

run_env(Base.metadata)
