from chatspectre.analysis.scoring import AuthorSignals, score_author
from chatspectre.config import AnalysisParams

P = AnalysisParams()


def test_typical_viewer_not_flagged():
    s = AuthorSignals(msg_count=20, n_iats=19, iat_cv=1.1, iat_median_s=90, account_age_days=900, channels_seen=3)
    r = score_author(s, P)
    assert r.score < P.flag_score
    assert [x.rule for x in r.reasons] == ["cross_channel"]


def test_scripted_account_flagged_with_reasons():
    s = AuthorSignals(
        msg_count=60,
        n_iats=59,
        iat_cv=0.05,
        iat_median_s=45,
        account_age_days=12,
        cluster_share=0.9,
        cluster_count=1,
        clustered_msgs=54,
        topic_join_ratio=20,
        topic_joins=3,
        channels_seen=3,
    )
    r = score_author(s, P)
    rules = {x.rule for x in r.reasons}
    assert {"regular_timing", "young_account", "paraphrase_heavy", "topic_triggered", "cross_channel"} <= rules
    assert r.score >= P.flag_score


def test_single_crowd_message_does_not_count_as_paraphrasing():
    s = AuthorSignals(msg_count=1, cluster_share=1.0, cluster_count=1, clustered_msgs=1)
    assert score_author(s, P).reasons == []


def test_young_account_alone_adds_nothing():
    s = AuthorSignals(msg_count=5, account_age_days=3)
    assert score_author(s, P).reasons == []


def test_young_account_amplifies_behavior():
    s = AuthorSignals(msg_count=40, account_age_days=3, long_msgs=10, fast_long_msgs=4)
    assert {r.rule for r in score_author(s, P).reasons} == {"pasted", "very_young_account"}


def test_paster_profile_is_flagged():
    # Shaped like a real account: an old channel pasting long, polished, repeated talking points.
    s = AuthorSignals(
        msg_count=38,
        account_age_days=4600,
        stream_chars=4761,
        stream_chars_ratio=33.5,
        long_msgs=29,
        fast_long_msgs=17,
        median_fast_cps=19,
        repeats=6,
        repeated_texts=6,
        max_repeats=2,
        rotating_repeats=5,
        ordered_repeats=3,
        polished_msgs=25,
        em_dash_msgs=12,
        replies_received=64,
        repliers=20,
    )
    r = score_author(s, P)
    rules = {x.rule for x in r.reasons}
    assert {"heavy_volume", "pasted_heavy", "script_cycle", "polished_prose", "em_dashes", "ignores_replies"} <= rules
    assert "young_account" not in rules
    assert r.score >= P.flag_score


def test_catchphrase_poster_who_converses_is_not_flagged():
    # Reposts one "hit the like button" line all stream, but chats with several people.
    s = AuthorSignals(
        msg_count=41, repeats=26, repeated_texts=1, max_repeats=27, rotating_repeats=0,
        stream_chars=900, stream_chars_ratio=6, replies_sent=6, reply_partners=5,
    )
    r = score_author(s, P)
    assert r.score < P.flag_score
    assert "script_rotation" not in {x.rule for x in r.reasons}


def test_conversation_lowers_but_never_below_zero():
    s = AuthorSignals(msg_count=30, n_iats=29, iat_cv=0.1, iat_median_s=30, reply_partners=4)
    r = score_author(s, P)
    assert [x.rule for x in r.reasons] == ["regular_timing", "converses"]
    assert r.score == 0.5
    assert score_author(AuthorSignals(msg_count=3, reply_partners=9), P).reasons == []  # nothing to lower


def test_hand_copying_lowers_the_score():
    s = AuthorSignals(msg_count=60, long_msgs=30, fast_long_msgs=10, continuations=7, glued_msgs=12)
    r = score_author(s, P)
    assert [x.rule for x in r.reasons] == ["pasted_heavy", "manual_copy"]
    assert r.score == 1.0


def test_occasional_copy_traces_do_not_lower_a_prolific_paster():
    # 13 traces across 93 long messages: occasional, not how this account works.
    s = AuthorSignals(msg_count=128, long_msgs=93, fast_long_msgs=52, continuations=8, glued_msgs=5)
    assert "manual_copy" not in {x.rule for x in score_author(s, P).reasons}
