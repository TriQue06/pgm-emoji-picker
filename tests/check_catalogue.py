#!/usr/bin/python3
import sys
import tempfile
from pathlib import Path
import statistics
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QCoreApplication, QSettings
from data_model import Catalogue, ROOT

app = QCoreApplication([])
with tempfile.TemporaryDirectory() as directory:
    settings = QSettings(str(Path(directory) / "recents.ini"), QSettings.Format.IniFormat)
    model = Catalogue(settings)
    source = {
        "".join(chr(int(value, 16)) for value in line.split(";")[0].split())
        for line in (ROOT / "data/emoji-test.txt").read_text().splitlines()
        if ";" in line and not line.startswith("#")
        and line.split(";")[1].split("#")[0].strip() in {"fully-qualified", "component"}
    }
    assert len(source) == 3972 and source == set(model.index_by_glyph)
    assert all(all(row[2:]) for row in model.rows)

    def matches(query, group=1, tone=0, hair=0, show_variants=False):
        model.filter(query, group, tone, hair, show_variants)
        return [model.glyph_at(index) for index in range(model.rowCount())]

    laughs = matches("gülmek")
    assert laughs == matches("gulmek") == matches("laughing")
    assert {"😂", "🤣", "😆"} <= set(laughs)
    for emoji in ("🇹🇷", "🧑🏽‍🚀", "🫱🏻‍🫲🏿", "1️⃣", "🫫", "🏿"):
        assert matches(emoji) == [emoji]
    assert "🇹🇷" in matches("turkiye")
    assert "🧑🏽‍🚀" in matches("astronot", tone=4)
    assert matches("")[:11] == ["😀", "😃", "😄", "😁", "😆", "😅", "😂", "🤣", "😭", "🥹", "🥺"]
    assert "👍" in matches("") and "👍🏽" not in matches("")
    assert matches("", group=2)[:3] == ["🙇", "🙋", "💁"]
    assert "🪷" in matches("", group=3) and "🪷" not in matches("", group=4)
    assert "📷" in matches("", group=6) and "📷" not in matches("", group=7)
    assert "🇹🇷" in matches("", group=9)
    assert "👍🏽" in matches("", show_variants=True)
    assert "👩🏽‍🦰" in matches("", group=2, tone=4, hair=1)
    assert "🧑🏽‍🚀" not in matches("astronot", tone=1)
    model.remember("🇹🇷")
    model.remember("😂")
    model.remember("🇹🇷")
    assert Catalogue(settings).recent == ["🇹🇷", "😂"]
    model.remember("🧑🏽‍🚀")
    assert matches("", group=0, tone=4) == ["🧑🏽‍🚀"]
    assert matches("🧑🏽‍🚀", tone=1) == []
    durations = []
    for query in ("gu", "gul", "gulm", "gulme", "gülmek", "laughing", "turkiye", "astronot") * 15:
        start = time.perf_counter_ns()
        matches(query)
        durations.append((time.perf_counter_ns() - start) / 1e6)
    print(f"3972 RGI, CLDR TR/EN, arama, kategoriler, ten rengi ve geçmiş OK. "
          f"Arama medyan {statistics.median(durations):.2f} ms, en yavaş {max(durations):.2f} ms.")
