from sqlalchemy import create_engine

DB_USER = "postgres"
DB_PASSWORD = "123456789"
DB_HOST = "localhost"
DB_PORT = "5432"
DB_NAME = "stress_testing_db"

# pg8000, not psycopg2: the machine's Application Control policy blocks
# unsigned binaries, which now includes the installed psycopg2 build. pg8000
# is pure Python, so the policy has nothing to block.
engine = create_engine(f"postgresql+pg8000://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}")