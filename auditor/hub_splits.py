"""Which files of a dataset repository make up a split, as Hugging Face's `datasets` library finds them.

When the dataset viewer cannot sample a config's split, the Hugging Face tool samples the split's own files
(hub.py). They are found as `datasets` finds them for `load_dataset(repo, config, split=...)`:

    by the card     the `configs` of the README's YAML header: each config's `data_files` (and `data_dir`)
    by the layout   with no `configs`, only config "default", whose splits follow from the file names:
                    first data/<split>-00000-of-00003*.*, then a split's keyword in a folder's name
                    ("train/", "val_set/"), then in a file's name ("train.jsonl", "x-test-0.csv"), and
                    else every file is "train"

This follows `datasets.data_files` (its default patterns and keywords) closely, not exactly: what it would
load is read from its rules, not by running it.
"""
import fnmatch
import re
from functools import lru_cache
from pathlib import PurePosixPath

import yaml

KEYWORDS = {"train": ("train", "training"), "validation": ("validation", "valid", "dev", "val"),
            "test": ("test", "testing", "eval", "evaluation")}
SEP = "-._ 0-9"
SHARDED = re.compile(r"data/(\w+(?:\.\w+)*)-[0-9]{5}-of-[0-9]{5}[^/]*\.[^/]*")
# Kinds of file `datasets` loads as data; the others (README.md, .gitattributes, scripts) are not part of a split
DATA = {".parquet", ".arrow", ".csv", ".tsv", ".json", ".jsonl", ".ndjson", ".txt", ".zip", ".tar", ".tgz", ".gz",
        ".bz2", ".xz", ".zst", ".zstd", ".feather", ".avro", ".lance", ".xml", ".hdf5", ".h5", ".npz", ".sql",
        ".png", ".jpg", ".jpeg", ".gif", ".webp", ".wav", ".mp3", ".flac", ".ogg", ".mp4", ".pdf"}


MOST_PATTERNS = 200  # of one config, in all its splits
MOST_PATTERN = 300  # characters of one pattern


class NotFound(Exception):
    """Why the split's files cannot be told, in words for the auditor."""


def card_configs(readme):
    """The `configs` of a dataset card's YAML header, or None if it has none (or they cannot be read)."""
    found = re.match(r"---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(\r?\n|$)", readme, re.DOTALL)
    if not found:
        return None
    try:
        header = yaml.safe_load(found[1])
    except yaml.YAMLError:
        return None
    configs = header.get("configs") if isinstance(header, dict) else None
    return [config for config in configs if isinstance(config, dict)] if isinstance(configs, list) else None


def split_files(paths, config, split, configs):
    """(the paths of the split's data files, how they were found). Raises NotFound."""
    if configs:
        return _by_card(paths, config, split, configs)
    if config not in (None, "default"):
        raise NotFound(f"its card defines no configs, so its only config is \"default\", not {config!r}")
    splits, how = _by_layout([path for path in paths if _data(path)])
    return _the_split(splits, split, how), how


def _by_card(paths, config, split, configs):
    configs = [entry for entry in configs if isinstance(entry.get("config_name", "default"), str)]
    names = [entry.get("config_name", "default") for entry in configs]
    if config is None:
        defaults = [entry for entry in configs if entry.get("default") is True]
        chosen = configs[0] if len(configs) == 1 else defaults[0] if defaults else next(
            (entry for entry in configs if entry.get("config_name", "default") == "default"), None)
    else:
        chosen = next((entry for entry in configs if entry.get("config_name", "default") == config), None)
    if chosen is None:
        raise NotFound(f"its card's configs are {', '.join(names[:50])}" +
                       (f", not {config!r}" if config is not None else "; say which"))
    name = chosen.get("config_name", "default")
    folder = chosen.get("data_dir") or ""
    if not isinstance(folder, str):
        raise NotFound(f"its card's config {name} has a data_dir that is not a path")
    folder = folder.strip("/")
    inside = [path for path in paths if not folder or path.startswith(folder + "/")]
    files = chosen.get("data_files")
    if files is None:
        relative = {path[len(folder) + 1:] if folder else path: path for path in inside if _data(path)}
        splits, how = _by_layout(list(relative))
        splits = {key: [relative[path] for path in value] for key, value in splits.items()}
        return _the_split(splits, split, how), f"config {name} of the card, in {folder or 'the repository'}: {how}"
    patterns = _patterns(files)
    if sum(map(len, patterns.values())) > MOST_PATTERNS or any(
            len(pattern) > MOST_PATTERN for value in patterns.values() for pattern in value):
        raise NotFound(f"its card's config {name} has more data_files patterns, or longer ones, than this tool reads")
    splits = {key: [path for path in inside if any(_matches(folder, pattern, path) for pattern in value)]
              for key, value in patterns.items()}
    how = f"config {name} of the card: " + "; ".join(f"{key} = {', '.join(value)}" for key, value in patterns.items())
    return _the_split(splits, split, how), how


def _patterns(files):
    """{split: [patterns]} from a config's data_files, in any of the forms a card may give them."""
    if isinstance(files, str):
        return {"train": [files]}
    if isinstance(files, dict):
        return {key: _strings(value) for key, value in files.items() if isinstance(key, str)}
    if isinstance(files, list) and all(isinstance(item, str) for item in files):
        return {"train": list(files)}
    if isinstance(files, list):
        return {item.get("split", "train"): _strings(item.get("path")) for item in files
                if isinstance(item, dict) and isinstance(item.get("split", "train"), str)}
    raise NotFound("its card's data_files cannot be read")


def _strings(value):
    """The patterns given, if they are text: a card's YAML can hold anything, nested and repeated by aliases."""
    if isinstance(value, str):
        return [value]
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []


def _by_layout(paths):
    """({split: paths}, how), by the first of `datasets`' default patterns that finds any file."""
    sharded = {}
    for path in paths:
        if found := SHARDED.fullmatch(path):
            sharded.setdefault(found[1], []).append(path)
    if sharded:
        return sharded, "by Hugging Face's file names for splits, data/<split>-00000-of-00001*"
    for kind, test in [("in a folder's name", _in_folder), ("in a file's name", _in_name)]:
        splits = {split: [path for path in paths if any(test(path, keyword) for keyword in keywords)]
                  for split, keywords in KEYWORDS.items()}
        splits = {split: found for split, found in splits.items() if found}
        if splits:
            return splits, f"by Hugging Face's rules for split names, as a keyword {kind}"
    return {"train": list(paths)}, "by Hugging Face's rules: no file name names a split, so every file is train"


def _in_folder(path, keyword):
    return any(re.fullmatch(rf"(.*[{SEP}])?{keyword}([{SEP}].*)?", part) for part in PurePosixPath(path).parts[:-1])


def _in_name(path, keyword):
    return bool(re.fullmatch(rf"(.*[{SEP}])?{keyword}[{SEP}].*", PurePosixPath(path).name))


def _the_split(splits, split, how):
    if splits.get(split):
        return sorted(splits[split])
    canonical = next((name for name, keywords in KEYWORDS.items() if split in keywords and splits.get(name)), None)
    if canonical and "rules for split names" in how:
        return sorted(splits[canonical])
    named = ", ".join(sorted(name for name, found in splits.items() if found)) or "none"
    raise NotFound(f"no files of split {split!r} were found ({how}); its splits are: {named}")


def _data(path):
    parts = PurePosixPath(path).parts
    if any(part.startswith((".", "__")) for part in parts):
        return False
    return any(suffix.lower() in DATA for suffix in PurePosixPath(path).suffixes[-2:])


def _matches(folder, pattern, path):
    """Whether a data_files pattern takes this path, as `datasets` (by fsspec) matches it: `*` within a folder,
    `**` across folders. Matched part by part, so that no pattern can make the match slow."""
    pattern = (f"{folder}/{pattern.lstrip('/')}" if folder else pattern.lstrip("/")).split("/")
    path, known = path.split("/"), {}

    def match(at, along):  # whether pattern[at:] takes path[along:]
        if (at, along) not in known:
            if at == len(pattern):
                known[at, along] = along == len(path)
            elif pattern[at] == "**":
                known[at, along] = any(match(at + 1, skip) for skip in range(along, len(path) + 1))
            else:
                known[at, along] = along < len(path) and _part(pattern[at].replace("**", "*")).fullmatch(
                    path[along]) is not None and match(at + 1, along + 1)
        return known[at, along]
    return match(0, 0)


@lru_cache(maxsize=1024)
def _part(pattern):
    """One part of a pattern, by fnmatch, whose expressions do not backtrack without end."""
    return re.compile(fnmatch.translate(pattern))
