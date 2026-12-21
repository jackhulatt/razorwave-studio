"""Write a self-contained private report without running a web server."""

import argparse
import base64
import json
from pathlib import Path

from analytics.brief import briefing
from analytics.config import get_settings
from analytics.db import connect

HERE = Path(__file__).parent


def render(data):
    encoded = json.dumps(data, allow_nan=False).replace("<", r"\u003c")
    style = (HERE / "style.css").read_text(encoding="utf8")
    script = "\n".join((HERE / name).read_text(encoding="utf8") for name in ("common.js", "app.js"))
    fonts = HERE.parents[1] / "streamui/web/fonts"
    for name in ("Montserrat", "Inter"):
        font = fonts / f"{name}Variable.ttf"
        if font.exists():
            licence = (fonts / f"OFL-{name}.txt").read_text(encoding="utf8")
            style += f"/* {licence} */"
            style += ("@font-face{font-family:" + name + ";font-weight:100 900;src:url(data:font/ttf;base64,"
                      + base64.b64encode(font.read_bytes()).decode() + ")}")
    return (HERE / "index.html").read_text(encoding="utf8").replace(
        "/*STYLE*/", style).replace("/*SCRIPT*/", script).replace("/*DATA*/", encoded)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="Use only the synthetic database")
    args = parser.parse_args()
    settings = get_settings()
    db = settings.demo_db_path if args.demo else settings.db_path
    if not db.is_file():
        parser.error(f"Missing {db}. For sample data run python -m analytics demo first.")
    with connect(db, read_only=True, lock_timeout_s=5) as con:
        report = render(briefing(con, args.demo))
    path = db.with_name("strategy-demo.html" if args.demo else "strategy.html")
    path.write_text(report, encoding="utf8")
    print(path.resolve())


if __name__ == "__main__":
    main()
