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
    s = AuthorSignals(msg_count=40, account_age_days=3, self_repeats=4)
    assert {r.rule for r in score_author(s, P).reasons} == {"self_repeat", "very_young_account"}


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
        self_repeats=5,
        polished_msgs=25,
        em_dash_msgs=12,
    )
    r = score_author(s, P)
    rules = {x.rule for x in r.reasons}
    assert {"heavy_volume", "pasted_heavy", "self_repeat", "polished_prose", "em_dashes"} <= rules
    assert "young_account" not in rules
    assert r.score >= P.flag_score
