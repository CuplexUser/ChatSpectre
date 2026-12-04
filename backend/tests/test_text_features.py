import numpy as np

from chatspectre.analysis.text_features import (
    has_em_dash,
    has_glued_lines,
    is_continuation,
    is_polished,
    label_repeats,
    MentionResolver,
    mentioned_handles,
    paste_stats,
    repeat_stats,
    talking_points,
)


def test_polished_prose_vs_chat():
    assert is_polished("Peace is simple: Russian troops go back to Russia.")
    assert is_polished("Helping Ukraine isn’t charity—it’s the cheapest way to stop a dictator.")
    assert not is_polished("lol this guy is clueless")  # lowercase start
    assert not is_polished("This is the best stream ever")  # no closing punctuation
    assert not is_polished("Honestly i think he is right.")  # lowercase "i"
    assert not is_polished("Dont listen to him, he is wrong.")  # casual spelling
    assert not is_polished("NATO dead... fantastic news.")  # ellipsis
    assert not is_polished("Great point :face-green-smiling:.")  # emoji
    assert not is_polished("THIS IS ALL LIES.")  # shouting
    assert is_polished("The U.S. sent aid in 2022.")  # "U.S." is not the slang "u"


def test_em_dash_between_words_only():
    assert has_em_dash("charity—it’s")
    assert has_em_dash("Allies would act — together.")
    assert not has_em_dash("— a quote")
    assert not has_em_dash("1987–1995 was an en dash")


def test_mentioned_handles():
    assert mentioned_handles("@viewer1234 Do you get paid per post?") == {"viewer1234"}
    assert mentioned_handles("agree with @Some.One- and @x_y.") == {"some.one", "x_y"}
    assert mentioned_handles("no mentions here") == set()
    assert mentioned_handles("@mike...gtsu. been busy") == {"mike"}
    assert mentioned_handles("@clint.... Damn") == {"clint"}


def test_mention_resolver_matches_short_and_run_on_handles():
    owners = {"mike-nq7gb": "MIKE", "toti5300": "TOTI", "toddt5562": "TODD", "mikeross": "ROSS"}
    r = MentionResolver(owners)
    r.new_stream()
    assert r.resolve("toddt5562") == "TODD"  # exact handles resolve even before the account speaks
    assert r.resolve("mike") is None  # a short form needs someone in the stream it could mean
    r.spoke("mikeross", "ROSS")
    r.spoke("toti5300", "TOTI")
    r.spoke("mike-nq7gb", "MIKE")
    assert r.resolve("mike") == "MIKE"  # the most recent speaker it fits
    assert r.resolve("toti") == "TOTI"
    assert r.resolve("toti5300the") == "TOTI"  # message run into the handle
    assert r.resolve("mi") is None  # too short to guess
    r.new_stream()
    assert r.resolve("toti") is None  # speakers do not carry over to another stream


def test_paste_stats_flags_long_messages_faster_than_typing():
    # 170 chars 9 s after the previous message (19 chars/s), then one typed slowly (170 chars after 60 s).
    stream = [(0.0, 100, True), (9.0, 170, True), (69.0, 170, True), (71.0, 20, True)]
    ps = paste_stats([stream], long_chars=80, max_typing_cps=8)
    assert ps.long_msgs == 3
    assert ps.fast_long_msgs == 1
    assert round(ps.median_fast_cps) == 19


def test_paste_stats_skips_reposts_and_does_not_cross_streams():
    assert paste_stats([[(0.0, 150, True), (2.0, 150, False)]], 80, 8).fast_long_msgs == 0
    assert paste_stats([[(0.0, 150, True)], [(1.0, 150, True)]], 80, 8).fast_long_msgs == 0


def _vectors():
    a, b, c = np.eye(3, dtype=np.float32)
    near_a = (a + 0.1 * b) / np.linalg.norm(a + 0.1 * b)
    return {1: a, 2: b, 3: near_a, 4: c}


def test_label_repeats_merges_exact_and_near_copies():
    labels = label_repeats([1, None, 2, 1, 3, 4], _vectors(), threshold=0.9)
    assert labels[1] is None
    assert labels[0] == labels[3] == labels[4]  # exact copy and near copy of text 1
    assert len({labels[0], labels[2], labels[5]}) == 3


def test_talking_points_count_lines_brought_back_in_other_streams():
    v = _vectors()  # 3 is a rewording of 1; 2 and 4 are unrelated
    posts = [("s1", 1), ("s1", 2), ("s2", 3), ("s2", None), ("s3", 1), ("s3", 4), ("s3", 99)]  # 99: no vector
    tp = talking_points(posts, v, threshold=0.9)
    assert tp.msgs == 3  # text 1, its rewording 3, and text 1 again
    assert tp.streams == 3
    assert tp.lines == 1  # one line, in three streams


def test_talking_points_ignore_repeats_within_one_stream():
    tp = talking_points([("s1", 1), ("s1", 1), ("s1", 3), ("s2", 2)], _vectors(), threshold=0.9)
    assert (tp.msgs, tp.streams, tp.lines) == (0, 0, 0)


def _stats(pattern: str, every_s: float = 60, min_gap_s: float = 0):
    """Repeat stats for a sequence like "A.B.A": letters are texts, "." an unrepeated message, one per `every_s`."""
    posts = [(i * every_s, None if ch == "." else ord(ch)) for i, ch in enumerate(pattern)]
    return repeat_stats([posts], min_gap_s)


def test_catchphrase_is_not_a_script():
    st = _stats("AAAA.A..A..A.A..A.A")
    assert st.repeated_texts == 1 and st.max_repeats == 10
    assert st.rotating_repeats == 0 and st.ordered_repeats == 0


def test_back_to_back_repeats_do_not_rotate():
    st = _stats(".....AA.A..BB.CCC.C....DD")
    assert st.repeated_texts == 4
    assert st.rotating_repeats == 0


def test_script_that_comes_back_in_order():
    st = _stats("....A..BC.D.........A..BC....D")
    assert st.repeated_texts == 4
    assert st.rotating_repeats == 4  # every copy comes after the other script lines
    assert st.ordered_repeats == 3  # A->B, B->C, C->D happen again


def test_rotation_without_fixed_order():
    st = _stats("AB.CABD.ACA..A.CB")  # D only once
    assert st.repeated_texts == 3
    assert st.rotating_repeats >= 3


def test_block_repasted_in_a_burst_is_not_a_script():
    # Four-part block pasted three times in a row, a message every 10 s: insisting, not a script.
    burst = _stats("ABCDABCDABCD", every_s=10, min_gap_s=180)
    assert burst.repeated_texts == 4
    assert burst.rotating_repeats == 0 and burst.ordered_repeats == 0
    # The same lines coming back minutes apart, with other messages in between, are.
    spread = _stats("A.B.C.D......A.B.C.D", every_s=30, min_gap_s=180)
    assert spread.rotating_repeats == 4 and spread.ordered_repeats == 3


def test_glued_lines_from_copying():
    assert has_glued_lines("We're playing those mind games togetherPushing the barrier")
    assert has_glued_lines("They act for their own sake.They offered us")
    assert has_glued_lines("ABRAHAM’S CIRCUMCISIONWhen Abraham rejoiced")
    assert not has_glued_lines("Watch it on YouTube, DeSantis and McDonald agree. NATO is here.")


def test_continuation_of_a_split_passage():
    first = "The one who practices sin is of the devil and takes his inner character and moral values from him, " * 2
    assert is_continuation(first, 0, "not God; for the devil has sinned from the beginning.", 2, max_gap_s=10)
    assert is_continuation("Core Themes in 1 John 4: Divine nature: love is central to who God is, shown through sending Jesus into the world to bring",
                           0, "• life and atone for sins.", 2, max_gap_s=10)
    assert not is_continuation(first, 0, "not God; for the devil has sinned.", 30, max_gap_s=10)  # too late
    assert not is_continuation("lol", 0, "that guy is wild", 2, max_gap_s=10)  # quick chat, not a passage
    assert not is_continuation("A complete sentence that is long enough to be a pasted passage, ending properly here.",
                               0, "Another sentence.", 2, max_gap_s=10)
