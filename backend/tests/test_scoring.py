from chatspectre.analysis.scoring import AuthorSignals, score_author
from chatspectre.config import AnalysisParams

P = AnalysisParams()


def test_typical_viewer_not_flagged():
    s = AuthorSignals(msg_count=20, n_iats=19, iat_cv=1.1, iat_median_s=90, account_age_days=900, channels_seen=3)
    r = score_author(s, P)
    assert r.score < P.flag_score
    assert r.reasons == []  # following a genre across channels is not behavior on its own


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


def test_volume_and_channels_alone_do_not_flag():
    s = AuthorSignals(msg_count=384, stream_chars=3877, stream_chars_ratio=29, channels_seen=4)
    assert score_author(s, P).reasons == []


def test_fragment_bursts_are_typing_not_bursts():
    chatty = AuthorSignals(msg_count=100, burst_max=9, burst_chars=180)
    assert score_author(chatty, P).reasons == []
    pasting = AuthorSignals(msg_count=100, burst_max=9, burst_chars=1400)
    assert [r.rule for r in score_author(pasting, P).reasons] == ["burst"]


def test_channel_owner_not_scored():
    owner = AuthorSignals(msg_count=125, repeats=40, repeated_texts=8, rotating_repeats=30, channel_owner=True)
    r = score_author(owner, P)
    assert r.score == 0
    assert [x.rule for x in r.reasons] == ["channel_owner"]


def test_ignores_replies_only_for_long_message_accounts():
    short = AuthorSignals(msg_count=384, long_msgs=40, replies_received=8, repliers=6)
    assert score_author(short, P).reasons == []
    broadcaster = AuthorSignals(msg_count=128, long_msgs=93, replies_received=12, repliers=6)
    assert [r.rule for r in score_author(broadcaster, P).reasons] == ["ignores_replies"]


def test_copy_ring_and_look_alike_names():
    s = AuthorSignals(
        msg_count=64, ring_partners=["@Sam-x9y8z", "@RedEagleNow"], ring_shared_texts=7, alike_names=["@Sam-x9y8z"]
    )
    r = score_author(s, P)
    assert [x.rule for x in r.reasons] == ["copy_ring", "look_alike_names"]
    assert "@Sam-x9y8z, @RedEagleNow" in r.reasons[0].detail
    # A look-alike name without shared texts means nothing.
    assert score_author(AuthorSignals(msg_count=64, alike_names=["@Sam-x9y8z"]), P).reasons == []


def test_rule_weights_override_and_switch_off():
    s = AuthorSignals(msg_count=60, fast_long_msgs=10, long_msgs=30, self_corrections=3)
    default = score_author(s, P)
    assert [(x.rule, x.weight) for x in default.reasons] == [("pasted_heavy", 2.5), ("self_corrects", -1.5)]
    tuned = score_author(s, P.merged({"rule_weights": {"pasted_heavy": 4, "self_corrects": 0}}))
    assert [(x.rule, x.weight) for x in tuned.reasons] == [("pasted_heavy", 4.0)]


def test_talking_points_need_several_lines_across_many_streams():
    # Brings eight slogans, as is or reworded, back across 29 streams.
    worker = AuthorSignals(msg_count=320, talking_msgs=195, talking_streams=29, talking_lines=8)
    assert [x.rule for x in score_author(worker, P).reasons] == ["talking_points_heavy"]
    fewer = AuthorSignals(msg_count=100, talking_msgs=50, talking_streams=10, talking_lines=3)
    assert [x.rule for x in score_author(fewer, P).reasons] == ["talking_points"]
    # A regular who greets the host in every stream has one recurring line, not talking points.
    greeter = AuthorSignals(msg_count=60, talking_msgs=30, talking_streams=30, talking_lines=1)
    assert score_author(greeter, P).reasons == []
    # Lines that come back now and then, among much else, are not what the account mostly says.
    chatter = AuthorSignals(msg_count=600, talking_msgs=120, talking_streams=30, talking_lines=10)
    assert score_author(chatter, P).reasons == []


def test_talking_points_need_volume():
    # A viewer who makes the same few points in a couple of messages per stream is not recycling a script.
    s = AuthorSignals(msg_count=39, talking_msgs=16, talking_streams=10, talking_lines=3)
    assert score_author(s, P).reasons == []


def test_paying_for_super_chats_lowers_the_score():
    s = AuthorSignals(msg_count=60, long_msgs=30, fast_long_msgs=10, superchats=5)
    assert [x.rule for x in score_author(s, P).reasons] == ["pasted_heavy", "pays_superchats"]
    assert score_author(AuthorSignals(msg_count=5, superchats=9), P).reasons == []  # nothing to lower
