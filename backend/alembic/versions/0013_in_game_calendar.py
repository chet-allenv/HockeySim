"""Add a persistent in-game league date and date activity records."""
from alembic import op
import sqlalchemy as sa


revision = "0013_in_game_calendar"
down_revision = "0012_injury_reserve"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("leagues", sa.Column("current_date", sa.Date(), nullable=False, server_default=sa.text("'2000-09-01'")))
    op.add_column("commissioner_activity", sa.Column("event_date", sa.Date(), nullable=True))

    # Rebase existing scheduled games from the old host-year calendar to the
    # in-game September-through-March season window.
    op.execute("""
        UPDATE season_games AS g
        SET scheduled_date = (
            SELECT date(
                printf('%04d-09-01', 1999 + s.season),
                printf('+%d days', CASE
                    WHEN rounds.total_rounds <= 1 THEN 0
                    ELSE CAST((julianday(printf('%04d-03-31', 2000 + s.season))
                               - julianday(printf('%04d-09-01', 1999 + s.season)))
                              * (g.schedule_round - 1) / (rounds.total_rounds - 1) AS INTEGER)
                END)
            )
            FROM league_seasons s,
                 (SELECT season_id, MAX(schedule_round) AS total_rounds
                  FROM season_games WHERE competition='regular' GROUP BY season_id) rounds
            WHERE s.id = g.season_id AND rounds.season_id = g.season_id
        )
        WHERE g.competition='regular'
    """)
    op.execute("""
        UPDATE season_games AS g
        SET scheduled_date = date(
            printf('%04d-03-31', 2000 + s.season),
            printf('+%d days', 3 + ((g.game_number - 1) * 2))
        )
        FROM league_seasons s
        WHERE s.id = g.season_id AND g.competition='playoffs'
    """)

    # The historical game log is the strongest available source for an
    # existing league's in-game date. Older seasons receive a September 1
    # anchor because their exact activity dates were not recorded.
    op.execute("""
        UPDATE leagues SET current_date = COALESCE(
            (SELECT MAX(g.scheduled_date)
             FROM season_games g JOIN league_seasons s ON s.id = g.season_id
             WHERE s.league_id = leagues.id AND s.season = leagues.current_season
               AND g.played_at IS NOT NULL AND g.scheduled_date IS NOT NULL),
            date(printf('%04d-09-01', 1999 + leagues.current_season))
        )
    """)
    op.execute("""
        UPDATE commissioner_activity
        SET event_date = date(printf('%04d-09-01', 1999 + season))
        WHERE season IS NOT NULL
    """)

    # Existing roster intervals used the host computer's date. Normalize them
    # to the season calendar, which is the finest chronology old records hold.
    op.execute("""
        UPDATE roster_memberships
        SET start_date = date(printf('%04d-09-01', 1999 + season))
    """)
    op.execute("""
        UPDATE roster_memberships
        SET end_date = date(printf('%04d-08-31', 2000 + season))
        WHERE end_date IS NOT NULL
    """)

def downgrade():
    op.drop_column("commissioner_activity", "event_date")
    op.drop_column("leagues", "current_date")
