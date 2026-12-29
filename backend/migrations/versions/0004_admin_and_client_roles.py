"""Only two roles: admin (staff) and client (customer)."""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

OWNED = ("jobs", "staff_alerts", "tasks", "exception_cases")


def upgrade() -> None:
    op.execute("UPDATE memberships SET role = 'client' WHERE role IN ('customer_admin', 'customer_user')")
    op.execute("UPDATE memberships SET role = 'admin' WHERE role <> 'client'")
    for table in OWNED:
        op.execute(f"UPDATE {table} SET owner_role = 'admin'")  # noqa: S608 - fixed table names


def downgrade() -> None:
    # The old, narrower roles cannot be recovered; map to the closest ones.
    op.execute("UPDATE memberships SET role = 'customer_admin' WHERE role = 'client'")
    op.execute("UPDATE memberships SET role = 'sysadmin' WHERE role = 'admin'")
    for table in OWNED:
        op.execute(f"UPDATE {table} SET owner_role = 'sysadmin'")  # noqa: S608 - fixed table names
