"""Formatting of new user-facing files and archive destinations.

The original working filenames and identifiers remain stable across rule changes.
"""
from .util import stem_parts

CHOICES = {
    "filename": ("title_author", "author_title", "title"),
    "separator": ("_", " - ", " ", "·"),
    "obsidian": ("topic_category", "category_topic", "topic", "category", "flat"),
    "zotero": ("topic_category", "category_topic", "topic", "category"),
    "tags": ("both", "topic", "category", "none"),
}


def read(cfg):
    return {field: cfg.get(f"rules.{field}", values[0]) for field, values in CHOICES.items()}


def validate(values):
    if not isinstance(values, dict) or any(
            key not in CHOICES or value not in CHOICES[key] for key, value in values.items()):
        raise ValueError("命名或归档规则无效，请重新选择")


def stem(cfg, title, author):
    rules = read(cfg)
    validate(rules)
    head, tail = stem_parts(title, author)
    head = head or "paper"
    if tail and rules["filename"] != "title":
        pair = [head, tail] if rules["filename"] == "title_author" else [tail, head]
        head = rules["separator"].join(pair)
    # Leave room for extension, duplicate suffixes and backup timestamps.
    return head.encode("utf-8")[:216].decode("utf-8", errors="ignore").rstrip(" .") or "paper"


def parts(cfg, target, category):
    layout = read(cfg)[target]
    if layout not in CHOICES[target]:
        raise ValueError("归档层级无效")
    topic = (cfg.get("zotero.collection_root") if target == "zotero" else None) or cfg.topic
    fields = {"topic": str(topic), "category": category or "其他"}
    return [] if layout == "flat" else [fields[key] for key in layout.split("_")]


def tags(cfg, category):
    choice = read(cfg)["tags"]
    if choice not in CHOICES["tags"]:
        raise ValueError("标签规则无效")
    values = []
    if choice in ("both", "topic"):
        values.append(cfg.topic)
    if choice in ("both", "category"):
        values.append(category)
    return list(dict.fromkeys(values))
