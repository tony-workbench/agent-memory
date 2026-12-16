"""The final blind set shares no message with anything used to write or tune the prompt."""
import glob
import json


def texts(path):
    return {json.loads(line)["text"].strip().lower() for line in open(path) if line.strip()}


def test_blind_messages_never_appear_in_dev_or_tuning_sets():
    seen = set().union(*(texts(p) for p in glob.glob("tests/extraction/food_*.jsonl")))
    assert not texts("tests/blind/food_blind_v2.jsonl") & seen
