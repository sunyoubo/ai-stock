"""Initialize database and seed data."""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.database import engine, SessionLocal
from app.models.base import Base
from scripts.seed_data import seed_roles_and_admin
from app.core.schema_migrations import migrate_ipo_fields, migrate_high_risk_fields, migrate_company_analysis_fields, migrate_prediction_fields


def init_db():
    print("Creating database tables...")
    Base.metadata.create_all(bind=engine)
    from app.core.schema_migrations import migrate_scheduled_task_controls
    migrate_scheduled_task_controls(engine)
    migrate_ipo_fields(engine)
    migrate_high_risk_fields(engine)
    migrate_company_analysis_fields(engine)
    migrate_prediction_fields(engine)
    print("Tables created.")

    db = SessionLocal()
    try:
        seed_roles_and_admin(db)
        print("Seed data inserted.")
    finally:
        db.close()

    print("Database initialization completed!")


if __name__ == "__main__":
    init_db()
