"""Business profile, tracking codes, driver details, website requests and a ticket for every order."""

import secrets

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

LETTERS = "23456789BCDFGHJKMNPQRSTVWXYZ"
SIZES = {"weight_kg": sa.Numeric(10, 3), "length_cm": sa.Numeric(8, 1), "width_cm": sa.Numeric(8, 1),
         "height_cm": sa.Numeric(8, 1)}


def upgrade() -> None:
    op.create_table(
        "business_profile",
        sa.Column("singleton", sa.Boolean(), nullable=False),
        sa.Column("company_name", sa.String(200), nullable=False),
        sa.Column("address", sa.Text(), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("phone", sa.String(40), nullable=False),
        sa.Column("registration_number", sa.String(200), nullable=False),
        sa.Column("vat_number", sa.String(200), nullable=False),
        sa.Column("bank_details", sa.Text(), nullable=False),
        sa.Column("quote_terms", sa.Text(), nullable=False),
        sa.Column("quote_valid_days", sa.Integer(), nullable=False),
        sa.Column("delivery_days", sa.Integer(), nullable=True),
        sa.Column("markup_pct", sa.Numeric(9, 2), nullable=False),
        sa.Column("freight_price", sa.Numeric(14, 2), nullable=False),
        sa.Column("invoice_when", sa.String(40), nullable=False),
        sa.Column("invoice_due_days", sa.Integer(), nullable=False),
        sa.Column("send_invoices", sa.Boolean(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_business_profile")),
        sa.UniqueConstraint("singleton", name=op.f("uq_business_profile_singleton")),
    )
    op.create_index(op.f("ix_business_profile_created_at"), "business_profile", ["created_at"])
    op.add_column("rfqs", sa.Column("content_hash", sa.String(64), nullable=True))

    op.add_column("orders", sa.Column("tracking_code", sa.String(40), nullable=True))
    connection = op.get_bind()
    for (order_id,) in connection.execute(sa.text("SELECT id FROM orders")).all():
        code = "".join(secrets.choice(LETTERS) for _ in range(10))
        connection.execute(sa.text("UPDATE orders SET tracking_code = :c WHERE id = :i"),
                           {"c": f"TRK-{code[:5]}-{code[5:]}", "i": order_id})
    op.alter_column("orders", "tracking_code", nullable=False)
    op.create_unique_constraint(op.f("uq_orders_tracking_code"), "orders", ["tracking_code"])

    for name in ("received_by", "driver_name"):
        op.add_column("shipments", sa.Column(name, sa.String(200), nullable=False, server_default=""))
    op.add_column("shipments", sa.Column("driver_phone", sa.String(20), nullable=True))
    op.add_column("shipments", sa.Column("driver_link_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(op.f("fk_shipments_driver_link_id_access_links"), "shipments", "access_links",
                          ["driver_link_id"], ["id"])
    for name, kind in SIZES.items():
        op.alter_column("packages", name, existing_type=kind, nullable=True)


def downgrade() -> None:
    for name, kind in SIZES.items():
        op.execute(f"UPDATE packages SET {name} = 0 WHERE {name} IS NULL")  # noqa: S608 - fixed column names
        op.alter_column("packages", name, existing_type=kind, nullable=False)
    op.drop_constraint(op.f("fk_shipments_driver_link_id_access_links"), "shipments", type_="foreignkey")
    for name in ("driver_link_id", "driver_phone", "driver_name", "received_by"):
        op.drop_column("shipments", name)
    op.drop_constraint(op.f("uq_orders_tracking_code"), "orders", type_="unique")
    op.drop_column("orders", "tracking_code")
    op.drop_column("rfqs", "content_hash")
    op.drop_table("business_profile")
    op.execute("UPDATE tickets SET status = 'resolved' WHERE status = 'following'")
