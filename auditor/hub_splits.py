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
import re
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
    names = [str(entry.get("config_name", "default")) for entry in configs]
    if config is None:
        defaults = [entry for entry in configs if entry.get("default")]
        chosen = configs[0] if len(configs) == 1 else defaults[0] if defaults else next(
            (entry for entry in configs if entry.get("config_name", "default") == "default"), None)
    else:
        chosen = next((entry for entry in configs if str(entry.get("config_name", "default")) == config), None)
    if chosen is None:
        raise NotFound(f"its card's configs are {', '.join(names)}" +
                       (f", not {config!r}" if config is not None else "; say which"))
    name = str(chosen.get("config_name", "default"))
    folder = str(chosen.get("data_dir") or "").strip("/")
    inside = [path for path in paths if not folder or path.startswith(folder + "/")]
    files = chosen.get("data_files")
    if files is None:
        relative = {path[len(folder) + 1:] if folder else path: path for path in inside if _data(path)}
        splits, how = _by_layout(list(relative))
        splits = {key: [relative[path] for path in value] for key, value in splits.items()}
        return _the_split(splits, split, how), f"config {name} of the card, in {folder or 'the repository'}: {how}"
    patterns = _patterns(files)
    splits = {key: [path for path in inside if any(_glob(folder, pattern).fullmatch(path) for pattern in value)]
              for key, value in patterns.items()}
    how = f"config {name} of the card: " + "; ".join(f"{key} = {', '.join(value)}" for key, value in patterns.items())
    return _the_split(splits, split, how), how


def _patterns(files):
    """{split: [patterns]} from a config's data_files, in any of the forms a card may give them."""
    if isinstance(files, str):
        return {"train": [files]}
    if isinstance(files, dict):
        return {str(key): _strings(value) for key, value in files.items()}
    if isinstance(files, list) and all(isinstance(item, str) for item in files):
        return {"train": list(files)}
    if isinstance(files, list):
        return {str(item.get("split", "train")): _strings(item.get("path")) for item in files if isinstance(item, dict)}
    raise NotFound("its card's data_files cannot be read")


def _strings(value):
    return [value] if isinstance(value, str) else [str(item) for item in value] if isinstance(value, list) else []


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


def _glob(folder, pattern):
    """A data_files pattern, as `datasets` (by fsspec) matches it: `*` within a folder, `**` across folders."""
    pattern = f"{folder}/{pattern.lstrip('/')}" if folder else pattern.lstrip("/")
    out, at = "", 0
    while at < len(pattern):
        if pattern.startswith("**/", at):
            out, at = out + "(?:.*/)?", at + 3
        elif pattern.startswith("**", at):
            out, at = out + ".*", at + 2
        elif pattern[at] == "*":
            out, at = out + "[^/]*", at + 1
        elif pattern[at] == "?":
            out, at = out + "[^/]", at + 1
        elif pattern[at] == "[" and (end := pattern.find("]", at + 2)) > 0:
            inside = pattern[at + 1:end]
            out += "[" + ("^" + re.escape(inside[1:]) if inside.startswith("!") else re.escape(inside)).replace(
                "\\-", "-") + "]"
            at = end + 1
        else:
            out, at = out + re.escape(pattern[at]), at + 1
    return re.compile(out)
