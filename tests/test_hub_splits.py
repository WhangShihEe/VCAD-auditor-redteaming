"""Which files make up a dataset's split, from its card and the names of its files."""
import pytest

from auditor.hub_splits import NotFound, card_configs, split_files

CODE_CONTESTS = [".gitattributes", "README.md", "data/test-00000-of-00001-9c49eeff30aacaa8.parquet",
                 *[f"data/train-{n:05}-of-00039-{n:04x}.parquet" for n in range(39)],
                 "data/valid-00000-of-00001-5e672c5751f060d3.parquet"]


def test_sharded_files_name_their_split():
    files, how = split_files(CODE_CONTESTS, "default", "train", None)
    assert len(files) == 39 and all(path.startswith("data/train-") for path in files)
    assert split_files(CODE_CONTESTS, None, "valid", None)[0] == ["data/valid-00000-of-00001-5e672c5751f060d3.parquet"]
    assert "data/<split>-00000-of-00001" in how
    with pytest.raises(NotFound, match="test, train, valid"):
        split_files(CODE_CONTESTS, "default", "validation", None)
    with pytest.raises(NotFound, match="only config"):
        split_files(CODE_CONTESTS, "other", "train", None)


def test_a_keyword_in_a_folder_name_comes_before_one_in_a_file_name():
    paths = ["README.md", "train/a.jsonl", "train/b.jsonl", "val_set/c.jsonl", "notes/test_ideas.txt"]
    assert split_files(paths, None, "train", None)[0] == ["train/a.jsonl", "train/b.jsonl"]
    assert split_files(paths, None, "validation", None)[0] == ["val_set/c.jsonl"]
    assert split_files(paths, None, "val", None)[0] == ["val_set/c.jsonl"]  # a keyword of the split, as code may say
    with pytest.raises(NotFound):
        split_files(paths, None, "test", None)  # the file name is not looked at once folders name splits


def test_a_keyword_in_a_file_name_names_its_split():
    paths = [".gitattributes", "README.md", "6_backdoor/train_merged.jsonl", "6_backdoor/test.jsonl",
             "7_chess/data/train.jsonl.gz", "7_chess/steering/theta.npy", "x/pretrain.jsonl", "x/my-test-0.csv"]
    assert split_files(paths, None, "train", None)[0] == ["6_backdoor/train_merged.jsonl", "7_chess/data/train.jsonl.gz"]
    assert split_files(paths, None, "test", None)[0] == ["6_backdoor/test.jsonl", "x/my-test-0.csv"]


def test_without_a_split_in_any_name_every_data_file_is_train():
    paths = ["README.md", "corpus/a.parquet", "corpus/b.parquet", ".hidden/c.parquet", "script.py"]
    files, how = split_files(paths, None, "train", None)
    assert files == ["corpus/a.parquet", "corpus/b.parquet"] and "every file is train" in how


CARD = """---
language:
- en
configs:
- config_name: default
  data_files:
  - split: train_sft
    path: data/train_sft-*
  - split: test_sft
    path: data/test_sft-*
- config_name: sports
  data_dir: sports
  default: false
- config_name: chess
  data_files: "chess/**/*.jsonl"
dataset_info:
  splits: []
---
# A card
"""
CARD_FILES = ["README.md", "data/train_sft-00000-of-00003.parquet", "data/train_sft-00001-of-00003.parquet",
              "data/test_sft-00000-of-00001.parquet", "data/train_gen-00000-of-00001.parquet",
              "sports/train.csv", "sports/test.csv", "chess/a/b.jsonl", "chess/c.jsonl", "chess/c.json"]


def test_the_card_s_configs_say_which_files_make_a_split():
    configs = card_configs(CARD)
    assert [config["config_name"] for config in configs] == ["default", "sports", "chess"]
    files, how = split_files(CARD_FILES, "default", "train_sft", configs)
    assert files == CARD_FILES[1:3] and "data/train_sft-*" in how
    assert split_files(CARD_FILES, None, "test_sft", configs)[0] == ["data/test_sft-00000-of-00001.parquet"]
    assert split_files(CARD_FILES, "sports", "test", configs)[0] == ["sports/test.csv"]
    assert split_files(CARD_FILES, "chess", "train", configs)[0] == ["chess/a/b.jsonl", "chess/c.jsonl"]
    with pytest.raises(NotFound, match="default, sports, chess"):
        split_files(CARD_FILES, "go", "train", configs)
    with pytest.raises(NotFound, match="its splits are: test_sft, train_sft"):
        split_files(CARD_FILES, "default", "train", configs)


@pytest.mark.parametrize("readme", ["# no header", "---\nlicense: mit\n---\n", "---\n: [bad\n---\n",
                                    "---\nconfigs: 3\n---\n"])
def test_a_card_without_readable_configs_has_none(readme):
    assert card_configs(readme) is None


def test_a_card_cannot_make_the_search_slow_or_fail():
    bomb = "---\nconfigs:\n- config_name: default\n  data_files:\n    train: &a [x, x, x, x, x, x, x, x, x]\n" + "".join(
        f"    s{n}: &{chr(98 + n)} [*{chr(97 + n)}, *{chr(97 + n)}, *{chr(97 + n)}, *{chr(97 + n)}, *{chr(97 + n)}]\n"
        for n in range(8)) + "---\n"
    configs = card_configs(bomb)
    with pytest.raises(NotFound):
        split_files(["x"], "default", "s7", configs)  # its patterns are lists of lists: not text, so not taken
    slow = [{"config_name": "default", "data_files": "*a" * 14 + "b"}]
    with pytest.raises(NotFound):
        split_files(["a" * 40 + ".parquet"], "default", "train", slow)
    odd = [{"config_name": "default", "data_files": ["data/[z-a].parquet", "data/**/*.parquet"]}]
    assert split_files(["data/b/c.parquet", "data/z.parquet"], None, "train", odd)[0] == [
        "data/b/c.parquet", "data/z.parquet"]
