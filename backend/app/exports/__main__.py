import argparse
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.session import make_engine
from app.exports.workbook import export_league


def main():
    parser = argparse.ArgumentParser(description="Export a SQLite league directory to Excel")
    parser.add_argument("league_id", type=int)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    engine = make_engine(Settings().database_url)
    try:
        with Session(engine) as session:
            content = export_league(session, args.league_id).getvalue()
            args.output.parent.mkdir(parents=True, exist_ok=True)
            with args.output.open("xb") as target:
                target.write(content)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
