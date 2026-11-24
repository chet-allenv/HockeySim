"""Initial schema snapshot. Independent of future application model changes."""
from alembic import op
import sqlalchemy as sa

revision = "0001_foundation"
down_revision = None
branch_labels = None
depends_on = None


def col(name, kind=sa.Integer, **kwargs):
    return sa.Column(name, kind, nullable=False, **kwargs)


def fk(name, target, nullable=False, primary_key=False):
    return sa.Column(name, sa.Integer, sa.ForeignKey(target), nullable=nullable, primary_key=primary_key)


def upgrade():
    op.create_table("leagues", col("id", primary_key=True), col("name", sa.String(120)), col("current_season"), col("current_phase", sa.String(24)), col("created_at", sa.DateTime(timezone=True)), col("updated_at", sa.DateTime(timezone=True)), sa.UniqueConstraint("name"), sa.CheckConstraint("current_season >= 1"), sa.CheckConstraint("current_phase IN ('setup','regular_season','playoffs','offseason')"))
    op.create_table("franchises", col("id", primary_key=True), fk("league_id", "leagues.id"), col("name", sa.String(120)), col("abbreviation", sa.String(5)), col("conference", sa.String(60)), col("character_universe", sa.String(120)), col("description", sa.Text), sa.Column("logo_path", sa.String(500)), col("primary_color", sa.String(7)), col("secondary_color", sa.String(7)), col("founding_season"), col("active", sa.Boolean), sa.UniqueConstraint("league_id", "name"), sa.UniqueConstraint("league_id", "abbreviation"), sa.CheckConstraint("founding_season >= 1"))
    op.create_index("ix_franchises_league_id", "franchises", ["league_id"])
    op.create_table("players", col("id", primary_key=True), col("identity_key", sa.String(300)), col("name", sa.String(120)), col("character_universe", sa.String(120)), col("primary_position", sa.String(2)), col("secondary_positions", sa.JSON), col("archetype", sa.String(80)), col("overall_rating"), col("potential_rating"), col("league_experience"), col("career_status", sa.String(16)), sa.Column("portrait_path", sa.String(500)), sa.Column("portrait_source", sa.String(300)), sa.Column("portrait_license", sa.String(300)), col("created_at", sa.DateTime(timezone=True)), sa.UniqueConstraint("identity_key"), sa.CheckConstraint("overall_rating BETWEEN 1 AND 99"), sa.CheckConstraint("potential_rating BETWEEN 1 AND 99"), sa.CheckConstraint("league_experience >= 0"), sa.CheckConstraint("primary_position IN ('C','LW','RW','LD','RD','G')"), sa.CheckConstraint("career_status IN ('active','retired')"))
    for field in ("name", "character_universe", "career_status"):
        op.create_index(f"ix_players_{field}", "players", [field])
    for table, fields in (
        ("player_attributes", ("skating", "shooting", "passing", "defense", "physicality", "hockey_iq", "stamina", "discipline")),
        ("goalie_attributes", ("reflexes", "positioning", "glove", "blocking", "rebound_control", "movement", "hockey_iq", "stamina")),
    ):
        extra = [col("overall_rating"), col("potential_rating")] if table == "player_attributes" else []
        checked = fields + (("overall_rating", "potential_rating") if table == "player_attributes" else ())
        op.create_table(table, col("id", primary_key=True), fk("player_id", "players.id"), col("season"), *[col(field) for field in fields], *extra, sa.UniqueConstraint("player_id", "season"), sa.CheckConstraint("season >= 1"), *[sa.CheckConstraint(f"{field} BETWEEN 1 AND 99") for field in checked])
        op.create_index(f"ix_{table}_player_id", table, ["player_id"])
    op.create_table("roster_memberships", col("id", primary_key=True), fk("player_id", "players.id"), fk("franchise_id", "franchises.id"), col("season"), col("start_date", sa.Date), sa.Column("end_date", sa.Date), col("roster_status", sa.String(16)), col("assigned_position", sa.String(2)), sa.CheckConstraint("season >= 1"), sa.CheckConstraint("end_date IS NULL OR end_date >= start_date"), sa.CheckConstraint("roster_status IN ('active','inactive')"), sa.CheckConstraint("assigned_position IN ('C','LW','RW','LD','RD','G','B1','B2','B3')"))
    for field in ("player_id", "franchise_id"):
        op.create_index(f"ix_roster_memberships_{field}", "roster_memberships", [field])
    op.create_index("uq_current_player", "roster_memberships", ["player_id"], unique=True, sqlite_where=sa.text("end_date IS NULL"))
    op.create_index("uq_current_slot", "roster_memberships", ["franchise_id", "assigned_position"], unique=True, sqlite_where=sa.text("end_date IS NULL AND roster_status = 'active'"))
    op.create_table("general_managers", col("id", primary_key=True), col("identity_key", sa.String(300)), col("character_name", sa.String(120)), col("character_universe", sa.String(120)), fk("current_franchise_id", "franchises.id", nullable=True), fk("former_player_id", "players.id", nullable=True), col("executive_experience"), col("archetype", sa.String(80)), col("job_status", sa.String(16)), sa.UniqueConstraint("identity_key"), sa.CheckConstraint("executive_experience >= 0"), sa.CheckConstraint("job_status IN ('active','unassigned','retired')"), sa.CheckConstraint("(job_status = 'active' AND current_franchise_id IS NOT NULL) OR (job_status != 'active' AND current_franchise_id IS NULL)"))
    op.create_index("uq_active_gm_franchise", "general_managers", ["current_franchise_id"], unique=True, sqlite_where=sa.text("job_status = 'active'"))
    op.create_index("uq_gm_former_player", "general_managers", ["former_player_id"], unique=True, sqlite_where=sa.text("former_player_id IS NOT NULL"))
    gm_fields = ("trading", "drafting", "player_development", "negotiation", "analytics", "leadership", "risk_management")
    op.create_table("gm_attributes", fk("gm_id", "general_managers.id", primary_key=True), *[col(field) for field in gm_fields], *[sa.CheckConstraint(f"{field} BETWEEN 1 AND 99") for field in gm_fields])
    op.create_table("gm_private_profiles", fk("gm_id", "general_managers.id", primary_key=True), col("preferences", sa.JSON))
    op.create_table("simulation_checkpoints", col("id", primary_key=True), fk("league_id", "leagues.id"), col("season"), col("phase", sa.String(24)), col("created_at", sa.DateTime(timezone=True)), col("engine_version", sa.String(40)), col("random_seed"), col("database_backup_path", sa.String(500)), col("validation_status", sa.String(24)), sa.CheckConstraint("season >= 1"))
    op.create_index("ix_simulation_checkpoints_league_id", "simulation_checkpoints", ["league_id"])


def downgrade():
    for table in ("simulation_checkpoints", "gm_private_profiles", "gm_attributes", "general_managers", "roster_memberships", "goalie_attributes", "player_attributes", "players", "franchises", "leagues"):
        op.drop_table(table)
