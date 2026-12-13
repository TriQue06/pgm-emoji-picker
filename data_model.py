"""Offline RGI catalogue and bilingual search model."""
import json
from pathlib import Path
import re
import unicodedata
import xml.etree.ElementTree as ET

from PySide6.QtCore import QAbstractListModel, QModelIndex, Qt

ROOT = Path(__file__).resolve().parent
GROUPS = (
    "Son kullanılanlar", "Yüzler ve beden", "İnsanlar",
    "Hayvanlar ve doğa", "Yiyecek ve içecek", "Seyahat ve yerler", "Etkinlikler",
    "Nesneler", "Simgeler", "Bayraklar",
)
ICONS = ("document-open-recent", "face-smile", "system-users",
         "emblem-favorite", "emoji-food-symbolic", "applications-internet", "applications-games",
         "applications-accessories", "character-set", "flag")
TONES = range(0x1f3fb, 0x1f400)
HAIR_TYPES = "🦰🦱🦳🦲👱"
ALIASES = {
    "gulmek": ("gulmek", "gulme", "kahkaha", "laugh"),
    "laughing": ("gulmek", "gulme", "kahkaha", "laugh"),
}


def folded(value):
    decomposed = unicodedata.normalize("NFKD", value.casefold().replace("ı", "i"))
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def emoji_key(glyph):
    return glyph.replace("\ufe0f", "")


def build(cldr):
    annotations = {}
    for language in ("tr", "en"):
        table = {}
        for folder in ("annotationsDerived", "annotations"):
            for node in ET.parse(cldr / folder / f"{language}.xml").iter("annotation"):
                if not node.text or node.text == "↑↑↑":
                    continue
                entry = table.setdefault(emoji_key(node.attrib["cp"]), ["", ""])
                entry[0 if node.attrib.get("type") == "tts" else 1] = node.text
        annotations[language] = table
    rows = []
    for line in (ROOT / "data/emoji-test.txt").read_text().splitlines():
        if line.startswith("# group: "):
            group = group + 1 if rows else 1
        status = re.match(r"^([0-9A-F ]+);\s+(fully-qualified|component)\s+# \S+ E[0-9.]+ (.+)$", line)
        if not status:
            continue
        glyph = "".join(chr(int(code, 16)) for code in status[1].split())
        key = emoji_key(glyph)
        tr, tr_words = annotations["tr"].get(key, ("", ""))
        en, en_words = annotations["en"].get(key, ("", ""))
        rows.append((glyph, group, tr, en or status[3], tr_words, en_words))
    (ROOT / "data/catalogue.json").write_text(json.dumps(rows, ensure_ascii=False, separators=(",", ":")) + "\n")
    print(f"{len(rows)} RGI; Turkish tts {sum(bool(row[2]) for row in rows)}")


class Catalogue(QAbstractListModel):
    Glyph, Turkish, English = range(Qt.ItemDataRole.UserRole + 1, Qt.ItemDataRole.UserRole + 4)

    def __init__(self, settings):
        super().__init__()
        self.settings = settings
        self.rows = json.loads((ROOT / "data/catalogue.json").read_text())
        self.index_by_glyph = {row[0]: index for index, row in enumerate(self.rows)}
        order = json.loads((ROOT / "data/gboard-order.json").read_text())
        self.bases = [[self.index_by_glyph[family[0]] for family in families] for families in order.values()]
        self.families = [[self.index_by_glyph[glyph] for family in families for glyph in family]
                         for families in order.values()]
        self.names = [tuple(folded(value) for value in row[2:4]) for row in self.rows]
        self.words = [folded(" | ".join(row[2:])) for row in self.rows]
        self.tones = [{ord(char) - TONES.start + 2 for char in row[0] if ord(char) in TONES}
                      for row in self.rows]
        self.hair = [next((style for style, char in enumerate(HAIR_TYPES, 1) if char in row[0]), 0)
                     for row in self.rows]
        self.recent = [glyph for glyph in settings.value("recents", [], list) if glyph in self.index_by_glyph]
        self.visible = []
        self.filter("", 0 if self.recent else 1, 0)

    def filter(self, query, group, tone, hair=0, show_variants=False):
        query = query.strip()
        tokens = folded(query).split()
        terms = [ALIASES.get(token, (token,)) for token in tokens]
        exact = self.index_by_glyph.get(query)
        if exact is not None:
            candidates = [exact]
        elif not tokens and group == 0:
            candidates = [self.index_by_glyph[glyph] for glyph in self.recent]
        elif tokens:
            candidates = range(len(self.rows))
        else:
            tabs = self.families if tone or hair or show_variants else self.bases
            candidates = tabs[group - 1] if 1 <= group <= len(tabs) else ()
        rows = []
        for index in candidates:
            if hair and self.hair[index] != hair:
                continue
            if tone == 1 and self.tones[index]:
                continue
            if tone >= 2 and tone not in self.tones[index]:
                continue
            if exact is not None or all(any(term in self.words[index] for term in options) for options in terms):
                rows.append(index)
        if tokens and exact is None:
            def rank(index):
                best = max(3 if name == term else 2 if name.startswith(term) else 1
                           for name in self.names[index] for term in terms[0])
                return -best, bool(self.tones[index]), index
            rows.sort(key=rank)
        self.beginResetModel()
        self.visible = rows
        self.endResetModel()

    def remember(self, glyph):
        if self.recent and self.recent[0] == glyph:
            return False
        self.recent = [glyph] + [item for item in self.recent if item != glyph][:47]
        self.settings.setValue("recents", self.recent)
        return True

    def glyph_at(self, index):
        return self.rows[self.visible[index]][0] if 0 <= index < len(self.visible) else ""

    def roleNames(self):
        return {self.Glyph: b"glyph", self.Turkish: b"turkish", self.English: b"english"}

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.visible)

    def data(self, index, role):
        if not index.isValid() or not 0 <= index.row() < len(self.visible):
            return None
        glyph, _, tr, en, _, _ = self.rows[self.visible[index.row()]]
        return {self.Glyph: glyph, self.Turkish: tr or en, self.English: en}.get(role)


if __name__ == "__main__":
    import sys
    build(Path(sys.argv[1]))
