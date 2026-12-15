from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from app.config import DATABASE_URL

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

class Base(DeclarativeBase):
    pass

def ensure_schema_compat():
    """Ajoute les colonnes récentes aux bases SQLite/PostgreSQL existantes.

    Le MVP n'a pas encore de migrations Alembic ; cette compatibilité minimale
    évite de casser une base créée avant l'ajout de Confirmation.resource_ref.
    """
    inspector = inspect(engine)
    if not inspector.has_table("tool_confirmations"):
        return
    columns = {column["name"] for column in inspector.get_columns("tool_confirmations")}
    if "resource_ref" not in columns:
        with engine.begin() as connection:
            connection.execute(
                text("ALTER TABLE tool_confirmations ADD COLUMN resource_ref VARCHAR(64)")
            )


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
