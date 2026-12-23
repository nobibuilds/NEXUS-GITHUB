"""Opt-in network smoke run. Only fixed public terms, no LLM or account access."""
import tempfile
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit


def main():
    from memory import config_manager as cfg
    with tempfile.TemporaryDirectory() as d, patch.multiple(
            cfg, CONFIG_DIR=Path(d), CONFIG_FILE=Path(d)/"cfg.json"):
        from actions import web_search, weather_report
        from core import weather_met
        with patch.object(weather_met, "WEATHER_CACHE", Path(d)/"weather.json"):
            try:
                report = weather_report.facts_for("Oslo")
                assert "Oslo" in report and "MET Norway" in report and "NOW:" in report
                assert "None°C" not in report and "TODAY:" in report
                print("PASS Oslo weather with named source, current and daily fields")
            except Exception as exc:
                print("BLOCKED weather", type(exc).__name__, str(exc)[:150])
        try:
            results = web_search.search_results("Python standard library documentation", max_results=5)
            valid = [r for r in results if r["title"] and urlsplit(r["url"]).scheme in {"http","https"}]
            if not valid:
                print("BLOCKED public search returned no usable links")
            else:
                print("PASS public search returned", len(valid), "titled HTTP(S) results")
        except Exception as exc:
            print("BLOCKED public search", type(exc).__name__, str(exc)[:150])


if __name__ == "__main__":
    main()
