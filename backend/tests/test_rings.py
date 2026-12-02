from chatspectre.analysis.rings import find_rings
from chatspectre.analysis.text_features import (
    is_self_correction,
    max_chars_in_window,
    name_stem,
    names_alike,
    ring_key,
)


def test_ring_needs_several_shared_texts():
    key_authors = {
        "victory is near friends": {"sam1", "sam2", "stop"},
        "the bridge is gone again": {"sam1", "sam2"},
        "here comes the paid crowd": {"sam1", "stop"},
        "follow the money everyone": {"alice", "bob"},  # one shared phrase is a coincidence
    }
    rings = find_rings(key_authors, min_shared=2, max_authors=25)
    assert len(rings) == 1
    ring = rings[0]
    assert ring.members == {"sam1", "sam2", "stop"}
    assert ring.partners["sam1"] == {"sam2", "stop"}
    assert ring.shared["sam2"] == {"victory is near friends", "the bridge is gone again"}


def test_crowd_phrases_do_not_link_accounts():
    crowd = {f"viewer{i}" for i in range(40)}
    rings = find_rings({"thank you gentlemen great show": crowd, "god bless you all today": crowd}, 2, 25)
    assert rings == []


def test_ring_key_ignores_emoji_and_letter_stretching():
    assert ring_key("kiev in threeee days :face_with_tears_of_joy:", 3) == ring_key("kiev in threee days", 3)
    assert ring_key(":flexed_biceps: :flexed_biceps: :fire: lol", 3) is None
    assert ring_key("follow the money", 4) is None


def test_name_stems_and_look_alikes():
    assert name_stem("@Sam-a1b2c") == "sam"
    assert name_stem("@sunnyday1355") == "sunnyday"
    assert names_alike("@Sam-a1b2c", "@Sam-x9y8z", 0.75)
    assert names_alike("@RedEagleNow", "@RedEagleNews-y8z", 0.75)
    assert not names_alike("@bluefox436", "@mapletree1013", 0.75)


def test_self_corrections():
    assert is_self_correction("they*", 10.0, 14.0)
    assert is_self_correction("*their", 10.0, 14.0)
    assert not is_self_correction("they*", 10.0, 200.0)  # too late to be a fix
    assert not is_self_correction("*sigh* that was a long one", 10.0, 14.0)
    assert not is_self_correction("they*", None, 14.0)


def test_burst_characters_only_count_windows_with_enough_messages():
    fragments = [(float(i * 5), 12) for i in range(10)]  # ten short fragments in 45 s
    assert max_chars_in_window(fragments, 60, min_msgs=8) == 120
    pastes = [(0.0, 190), (20.0, 190), (40.0, 190), (300.0, 5)]
    assert max_chars_in_window(pastes, 60, min_msgs=1) == 570
    assert max_chars_in_window(pastes, 60, min_msgs=8) == 0
