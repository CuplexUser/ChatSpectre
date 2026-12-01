import numpy as np

from chatspectre.analysis.text_features import has_em_dash, is_polished, paste_stats, self_repeats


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


def test_paste_stats_flags_long_messages_faster_than_typing():
    # 170 chars 9 s after the previous message (19 chars/s), then one typed slowly (170 chars after 60 s).
    stream = [(0.0, 100), (9.0, 170), (69.0, 170), (71.0, 20)]
    ps = paste_stats([stream], long_chars=80, max_typing_cps=8)
    assert ps.long_msgs == 3
    assert ps.fast_long_msgs == 1
    assert round(ps.median_fast_cps) == 19


def test_paste_stats_does_not_cross_streams():
    ps = paste_stats([[(0.0, 150)], [(1.0, 150)]], long_chars=80, max_typing_cps=8)
    assert ps.fast_long_msgs == 0


def test_self_repeats_exact_and_near():
    a, b, c = np.eye(3, dtype=np.float32)
    near_a = (a + 0.1 * b) / np.linalg.norm(a + 0.1 * b)
    vectors = {1: a, 2: b, 3: near_a, 4: c}
    assert self_repeats([1, 2, 1, 3, 4], vectors, threshold=0.9) == 2  # exact repeat of 1, near repeat 3~1
    assert self_repeats([1, 2, 4], vectors, threshold=0.9) == 0
