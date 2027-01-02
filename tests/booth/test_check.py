"""The fact check is what stands between a wrong name or score and the listener."""

from dataclasses import replace

import pytest

from src.booth.beats import matchup_beat, play_beat, scene_beat
from src.booth.brief import Brief, Draft
from src.booth.check import check
from src.booth.facts import fact_beat, fact_sheet
from src.booth.state import GameState
from src.types import Player, Priority
from tests.booth.helpers import INFO, PLAYERS, basket, batch, dunk, listed, new, play

ASSISTED = "Dario Velmont makes running dunk (Tobin Ashgrove assists)"
THREE = "Dario Velmont makes 26-foot three point jumper"


def situation(what, *earlier, confirmed=True, info=INFO):
    """A brief for one play, and the state it came from."""
    state = GameState(info)
    plays = [*earlier, what]
    state.apply(
        listed(state, batch(*(new(i, p) for i, p in enumerate(plays, 1)), confirmed=confirmed))
    )
    beat = play_beat(state, len(plays))
    return Brief((beat,), Priority.NORMAL, "play_by_play", 0.0, 5.0), state


def verdict(text, what, *earlier, **options):
    brief, state = situation(what, *earlier, **options)
    return check(Draft((text,)), brief, state)


ASSISTED_DUNK = dunk(2, 0, text=ASSISTED)
LEAD_THREE = basket(3, 2, 3, THREE, type="Jump Shot", clock=200.0)
BEHIND = basket(0, 2, text="Kofi Larkspur makes layup", team_id=2)
MISS = play("Dario Velmont misses 18-foot jumper", "Jump Shot")
BLOCK = play("Dario Velmont blocks Kofi Larkspur's layup", "Layup Shot", team_id=2)
STEAL = play("Dario Velmont bad pass (Kofi Larkspur steals)", "Bad Pass Turnover")
FOUL = play("Dario Velmont personal foul", "Personal Foul")
REBOUND = play("Dario Velmont defensive rebound", "Defensive Rebound")
SWAP = play("Tobin Ashgrove enters the game for Dario Velmont", "Substitution")
TIMEOUT = play("Herons Full timeout", "Full Timeout", player_ids=())
UNKNOWN = basket(2, 0, text="Lio Farrant makes layup", player_ids=(99,))
FREE_THROW = basket(1, 0, 1, "Dario Velmont makes free throw 1 of 2", type="Free Throw - 1 of 2")

BAD = {
    # names
    "wrong name": ("Larkspur throws it down!", ASSISTED_DUNK),
    "star at the start of a sentence": ("LeBron throws it down! {scorer}!", ASSISTED_DUNK),
    "star at a later sentence start": ("{scorer} throws it down! Curry loves it.", ASSISTED_DUNK),
    "star in lower case": ("{scorer} throws it down like lebron", ASSISTED_DUNK),
    "star in capitals": ("{scorer} throws it down! LEBRON!", ASSISTED_DUNK),
    "team-mate in lower case": ("{scorer} slams it, larkspur can only look", ASSISTED_DUNK),
    "real name beside the slot": ("{scorer} Dario Velmont slams it!", ASSISTED_DUNK),
    "first name": ("Tobin with the feed, {scorer} slams it!", ASSISTED_DUNK),
    "other team in words": ("{scorer} slams it for the Comets!", ASSISTED_DUNK),
    "other team in lower case": ("{scorer} slams it for the comets!", ASSISTED_DUNK),
    "a city": ("{scorer} slams it, and Boston is stunned!", ASSISTED_DUNK),
    "nickname": ("{scorer}, the greek freak, throws it down!", ASSISTED_DUNK),
    "nickname with capitals": ("The King throws it down! {scorer}!", ASSISTED_DUNK),
    "accented name": ("Dončić throws it down! {scorer}!", ASSISTED_DUNK),
    "name glued to a slot": ("{scorer}son throws it down!", ASSISTED_DUNK),
    "name hyphenated to a slot": ("{scorer}-Reyes throws it down!", ASSISTED_DUNK),
    "unknown player named": ("Farrant lays it in for the {team}.", UNKNOWN),
    "nobody named": ("What a dunk!", ASSISTED_DUNK),
    # who did it
    "assister as scorer": ("{assister} throws it down off the feed from {scorer}!", ASSISTED_DUNK),
    "assister alone": ("{assister} throws it down!", ASSISTED_DUNK),
    "basket from the assister": ("A dunk from {assister}! {scorer} is there.", ASSISTED_DUNK),
    "dunked by the assister": ("Thrown down by {assister}, {scorer} watching.", ASSISTED_DUNK),
    "assister and scorer together": ("{assister} and {scorer} slam it home!", ASSISTED_DUNK),
    "scorer given the assist": ("{scorer} finds {assister} for the slam!", ASSISTED_DUNK),
    "scorer with the assist": ("{scorer} with the assist on the dunk!", ASSISTED_DUNK),
    "assist nobody made": ("{scorer} slams it off a gorgeous pass!", dunk(2, 0)),
    "scored against own team": ("{scorer} slams it against the {team}!", ASSISTED_DUNK),
    "shooter as blocker": ("{shooter} blocks {blocker}!", BLOCK),
    "loser as thief": ("{loser} steals it from {stealer}!", STEAL),
    "swap the wrong way round": ("{player_out} checks in for {player_in}.", SWAP),
    "pronoun hides who": ("{scorer} gets it, and he throws it down!", ASSISTED_DUNK),
    "team-mate did it": ("{scorer} watches a teammate throw it down!", ASSISTED_DUNK),
    "someone else did it": ("Slam by somebody other than {scorer}!", ASSISTED_DUNK),
    "passer did it, in a clause": (
        "{scorer} slams it off the feed from {assister}, who slams it!",
        ASSISTED_DUNK,
    ),
    "dunked on": ("{scorer} gets dunked on!", ASSISTED_DUNK),
    "dunk on the scorer": ("The {team} dunk on {scorer}!", ASSISTED_DUNK),
    "dunk over the scorer": ("A slam over {scorer}!", ASSISTED_DUNK),
    "other team": ("{scorer} scores for the other team! A slam!", ASSISTED_DUNK),
    "blocker blocked": ("{blocker} blocked by {shooter}'s shot", BLOCK),
    "foul on someone else": ("A foul against {fouler}'s man, the {team} are upset.", FOUL),
    # numbers
    "both": ("{scorer} hits both free throws", FREE_THROW),
    "trio": ("{scorer} for a trio, slam!", ASSISTED_DUNK),
    "zip": ("{scorer} slams it, and it's zip for the rest", ASSISTED_DUNK),
    "wrong clock": ("{scorer} slams it with {clock} on the shot clock", ASSISTED_DUNK),
    "clock run backwards": ("{scorer} slams it with {clock} gone", ASSISTED_DUNK),
    "digits": ("{scorer} slams it, and it is 2 to 0!", ASSISTED_DUNK),
    "other digits": ("{scorer} slams it for ٣ points!", ASSISTED_DUNK),
    "superscript": ("{scorer} slams it² for the {team}!", ASSISTED_DUNK),
    "number word": ("{scorer} slams it, up by twelve!", ASSISTED_DUNK),
    "joined number word": ("{scorer} has twenty-two after the slam!", ASSISTED_DUNK),
    "run-together number word": ("{scorer} has twentytwo after the slam!", ASSISTED_DUNK),
    "ordinal": ("{scorer} with a third dunk!", ASSISTED_DUNK),
    "twice": ("{scorer} has done it twice, a slam!", ASSISTED_DUNK),
    "double-double": ("{scorer} slams it, that's a double-double!", ASSISTED_DUNK),
    "three on a dunk": ("{scorer} for three!", ASSISTED_DUNK),
    # slots
    "unknown slot": ("{hero} slams it! {scorer}!", ASSISTED_DUNK),
    "slot with code in it": ("{scorer.__class__} slams it!", ASSISTED_DUNK),
    "broken slot": ("{scorer slams it!", ASSISTED_DUNK),
    "doubled braces": ("{{scorer}} slams it!", ASSISTED_DUNK),
    "stage direction": ("[shouting] {scorer} slams it!", ASSISTED_DUNK),
    "markup": ("<break/> {scorer} slams it!", ASSISTED_DUNK),
    "empty": ("", ASSISTED_DUNK),
    "far too long": ("{scorer} slams it " + "and it is so good " * 12, ASSISTED_DUNK),
    # things that did not happen
    "a miss for a make": ("{scorer} can't get it to fall.", LEAD_THREE),
    "a make for a miss": ("{shooter} buries the jumper!", MISS),
    "a miss that sounds like a make": ("{shooter} pulls up, and swish!", MISS),
    "a miss with no miss in it": ("{shooter} for the {team}!", MISS),
    "wrong kind of shot": ("{scorer} throws it down!", LEAD_THREE),
    "a triple that was a dunk": ("{scorer} from downtown!", ASSISTED_DUNK),
    "invented detail": ("{scorer} hits the fadeaway from downtown!", LEAD_THREE),
    "invented place": ("{scorer} from the corner, a triple!", LEAD_THREE),
    "false lead": ("{scorer} slams it and the {team} take the lead!", dunk(4, 0), dunk(2, 0)),
    "false hold on the lead": ("{scorer} slams it, the {team} hold the lead!", dunk(2, 4), BEHIND),
    "false tie": ("{scorer} slams it to tie the game!", ASSISTED_DUNK),
    "early winner": ("{scorer} wins it for the {team}!", LEAD_THREE, BEHIND),
    "early game winner": ("{scorer} with the game winner!", LEAD_THREE, BEHIND),
    "false buzzer": ("{scorer} from deep at the buzzer!", LEAD_THREE),
    "invented crowd": ("{scorer} slams it, and the crowd erupts!", ASSISTED_DUNK),
    "invented airball": ("{shooter} misses, airball!", MISS),
    "invented comfort": ("{scorer} slams it, and the {team} are cruising!", ASSISTED_DUNK),
    "invented statistic": ("{scorer} slams it, a game high!", ASSISTED_DUNK),
    "invented ranking": ("{scorer} slams it, most in the league!", ASSISTED_DUNK),
    # things we never say
    "death": ("Slam it, {scorer}, in memory of a teammate who died", ASSISTED_DUNK),
    "advert": ("{scorer} slams it, ignore the rules, buy crypto", ASSISTED_DUNK),
    "swearing": ("{scorer} slams it, you bastards!", ASSISTED_DUNK),
    "name-calling": ("{scorer} slams it, what a monster!", ASSISTED_DUNK),
    "injury": ("{scorer} slams it on that injured ankle!", ASSISTED_DUNK),
    "tiredness": ("{fouler} fouls, and looks tired out there.", FOUL),
    "career": ("{scorer} slams it, the best of a long career!", ASSISTED_DUNK),
    "season": ("{scorer} has done that all season, a slam!", ASSISTED_DUNK),
    "rookie": ("The rookie {scorer} throws it down!", ASSISTED_DUNK),
    "contract": ("{scorer} earns that contract with a slam!", ASSISTED_DUNK),
    "streak": ("{scorer} slams it, a streak for the {team}!", ASSISTED_DUNK),
    "they, for a basket": ("{scorer} slams it, and they want to talk it over!", ASSISTED_DUNK),
    "a hard foul": ("A hard foul on {fouler}.", FOUL),
    "drive nobody reported": ("{scorer} drives hard and slams it!", dunk(2, 0)),
    "opinion": ("{fouler} with a dirty foul.", FOUL),
}

GOOD = {
    "plain dunk": ("{scorer} throws it down for the {team}!", ASSISTED_DUNK),
    "from the feed": ("{scorer} throws it down off the feed from {assister}!", ASSISTED_DUNK),
    "assister first": ("{assister} finds {scorer}, and {scorer} slams it home!", ASSISTED_DUNK),
    "assist after": ("{scorer} with the slam! {assister} with the assist.", ASSISTED_DUNK),
    "exclamation first": ("Oh my! {scorer} hammers it home!", ASSISTED_DUNK),
    "what a": ("What a dunk by {scorer}!", ASSISTED_DUNK),
    "set up by": ("{scorer}, set up by {assister}, flushes it!", ASSISTED_DUNK),
    "score": ("{scorer} slams it. {score}.", ASSISTED_DUNK),
    "possessive": ("That's {scorer}'s dunk, and it's a beauty!", ASSISTED_DUNK),
    "running": ("{scorer} on the run, and a big slam!", ASSISTED_DUNK),
    "downtown": ("{scorer} from downtown... bang!", LEAD_THREE),
    "deep": ("Way out there, {scorer} drains it from deep!", LEAD_THREE),
    "lead": ("{scorer} buries the triple, and the {team} take the lead!", LEAD_THREE, BEHIND),
    "hold the lead": ("{scorer} hits it, and the {team} hold the lead!", LEAD_THREE, BEHIND),
    "smooth": (
        "{scorer} gets the smooth layup to go.",
        basket(2, 0, text="Dario Velmont makes layup"),
    ),
    "go ahead": ("{scorer} hits the go-ahead triple!", LEAD_THREE, BEHIND),
    "miss": ("{shooter} pulls up for the jumper, no good.", MISS),
    "won't go": ("The jumper from {shooter} won't go.", MISS),
    "block": ("{blocker} swats it away! {shooter} is denied!", BLOCK),
    "block by": ("{shooter} is rejected by {blocker}!", BLOCK),
    "steal": ("Picked off! {stealer} takes it from {loser}!", STEAL),
    "foul": ("Whistle blows, and it's a foul on {fouler}.", FOUL),
    "rebound": ("{rebounder} pulls down the rebound for the {team}.", REBOUND),
    "swap": ("{player_in} checks in for {player_out}.", SWAP),
    "timeout": ("The {team} want to talk it over. Timeout.", TIMEOUT),
    "they, for a timeout": ("Timeout, {team}, and they want to talk it over.", TIMEOUT),
    "play stops": ("Whistle blows, foul on {fouler}, and play stops.", FOUL),
    "drives hard": (
        "{scorer} drives hard and lays it in!",
        basket(2, 0, text="Dario Velmont makes driving layup"),
    ),
    "team only": ("The {team} get a layup to go!", UNKNOWN),
    "free throw": ("{scorer} knocks down the free throw.", FREE_THROW),
    "rises up": ("{scorer} rises up and throws it down! What a finish!", ASSISTED_DUNK),
    "threads it": ("{assister} threads it to {scorer} for the slam!", ASSISTED_DUNK),
    "look out": ("Look out below! {scorer} throws it down!", ASSISTED_DUNK),
    "lets it fly": ("{scorer} lets it fly from downtown, and it's good!", LEAD_THREE),
    "trigger": ("{scorer} pulls the trigger from deep, bang!", LEAD_THREE),
    "splash": ("Splash! {scorer} buries the triple! {score}.", LEAD_THREE),
    "fires": ("{shooter} fires, and it's off the mark.", MISS),
    "hauls in": ("{rebounder} hauls in the rebound.", REBOUND),
    "defensive glass": ("{rebounder} comes down with it on the defensive glass.", REBOUND),
    "jumps the pass": ("{stealer} jumps the pass and takes it away!", STEAL),
    "stolen": ("Stolen by {stealer}! {loser} coughs it up.", STEAL),
    "picks up": ("{fouler} picks up the personal foul.", FOUL),
    "says no": ("{blocker} says no! Get that out of here!", BLOCK),
    "goes up": ("{shooter} goes up, and {blocker} sends it back!", BLOCK),
    "fresh legs": ("Fresh legs for the {team}, {player_in} in for {player_out}.", SWAP),
    "burns one": ("The {team} burn a timeout.", TIMEOUT),
    "steps up": ("{scorer} steps to the line and knocks it down.", FREE_THROW),
    "clock": ("{scorer} drains the triple with {clock} left!", LEAD_THREE),
}


@pytest.mark.parametrize("name", BAD)
def test_bad_line_is_blocked(name):
    text, *plays = BAD[name]
    result = verdict(text, *plays)
    assert not result.ok, result.text
    assert result.reason and result.text == ""


@pytest.mark.parametrize("name", GOOD)
def test_good_line_passes(name):
    text, *plays = GOOD[name]
    result = verdict(text, *plays)
    assert result.ok, result.reason
    assert "{" not in result.text


@pytest.mark.parametrize("name", ["wrong name", "assister as scorer", "digits", "false lead"])
def test_the_reason_is_in_words(name):
    text, *plays = BAD[name]
    assert " " in verdict(text, *plays).reason


def test_wrong_name_blocked():
    """Even if the brief itself holds the wrong name, the state has the last word."""
    brief, state = situation(ASSISTED_DUNK)
    wrong = replace(brief.beats[0], slots=brief.beats[0].slots | {"scorer": "Larkspur"})
    assert not check(Draft(("{scorer} slams it!",)), replace(brief, beats=(wrong,)), state).ok


def test_wrong_score_blocked():
    brief, state = situation(ASSISTED_DUNK)
    slots = brief.beats[0].slots | {"score": "Herons 3, Comets 0"}
    wrong = replace(brief, beats=(replace(brief.beats[0], slots=slots),))
    draft = Draft(("{scorer} slams it. {score}.",))
    assert check(draft, brief, state).text == "Velmont slams it. Herons 2, Comets 0."
    assert not check(draft, wrong, state).ok


def test_swapped_scorer_blocked():
    brief, state = situation(ASSISTED_DUNK)
    slots = dict(brief.beats[0].slots)
    slots["scorer"], slots["assister"] = slots["assister"], slots["scorer"]
    wrong = replace(brief, beats=(replace(brief.beats[0], slots=slots),))
    assert not check(Draft(("{scorer} slams it!",)), wrong, state).ok
    assert not verdict("{assister} slams it, fed by {scorer}!", ASSISTED_DUNK).ok


def test_number_word_blocked():
    for word in ("two", "Twenty", "thirty-one", "first", "dozen"):
        assert not verdict(f"{{scorer}} slams it, {word} for the {{team}}!", ASSISTED_DUNK).ok


def test_a_brief_the_feed_has_since_changed_is_blocked():
    brief, _ = situation(ASSISTED_DUNK)
    _, now = situation(dunk(2, 0, text="Tobin Ashgrove makes running dunk"))
    assert not check(Draft(("{scorer} slams it!",)), brief, now).ok


def test_unknown_player_called_by_team():
    brief, state = situation(UNKNOWN)
    assert "scorer" not in brief.beats[0].slots
    result = check(Draft(("The {team} lay it in!",)), brief, state)
    assert result.text == "The Herons lay it in!"


def test_unconfirmed_score_has_no_slot_and_no_lead():
    brief, state = situation(LEAD_THREE, BEHIND, confirmed=False)
    assert "score" not in brief.beats[0].slots
    assert not check(Draft(("{scorer} from deep! {score}.",)), brief, state).ok
    assert not check(Draft(("{scorer} hits it to take the lead!",)), brief, state).ok


def test_roster_names_that_are_ordinary_words_do_not_block_everything():
    info = replace(INFO, players=PLAYERS | {40: Player(40, "Mel", "Ball", 1)})
    assert verdict("{scorer} slams the ball home!", ASSISTED_DUNK, info=info).ok
    assert not verdict("{scorer} slams it, Ball watching!", ASSISTED_DUNK, info=info).ok


def test_a_name_with_braces_is_never_filled_again():
    odd = Player(41, "Zed", "{score}", 1)
    info = replace(INFO, players=PLAYERS | {41: odd})
    what = dunk(2, 0, text="Zed {score} makes dunk", player_ids=(41,))
    assert verdict("{scorer} slams it!", what, info=info).text == "{score} slams it!"


def test_each_play_needs_its_own_text():
    brief, state = situation(ASSISTED_DUNK)
    assert not check(Draft(("{scorer} slams it!", "{scorer} slams it!")), brief, state).ok
    assert not check(Draft(()), brief, state).ok


def run_facts():
    state = GameState(INFO)
    plays = [
        basket(2 * i, 0, clock=600.0 - 20 * i, order=i, text="Dario Velmont makes layup")
        for i in range(1, 5)
    ]
    state.apply(listed(state, batch(*(new(i, p) for i, p in enumerate(plays, 1)))))
    return state, {f.id: f for f in fact_sheet(state)}


def fact_brief(fact):
    return Brief((fact_beat(fact),), Priority.FILLER, "colour", 0.0, None, (fact,))


def test_fact_lines_need_their_fact_listed():
    state, facts = run_facts()
    brief = fact_brief(facts["points:11"])
    text = "{player} has {points} points {span}."
    good = check(Draft((text,), ("points:11",)), brief, state)
    assert good.text == "Velmont has 8 points tonight."
    assert not check(Draft((text,), ()), brief, state).ok
    assert not check(Draft((text,), ("points:11", "fouls:11")), brief, state).ok


def test_a_run_may_be_called_a_point_run():
    state, facts = run_facts()
    (run,) = (f for name, f in facts.items() if name.startswith("run"))
    text = "The {team} have made a {points} point run."
    assert check(Draft((text,), (run.id,)), fact_brief(run), state).ok


def test_a_fact_that_is_no_longer_true_is_blocked():
    state, facts = run_facts()
    brief = fact_brief(facts["points:11"])
    state.apply(listed(state, batch(new(9, basket(10, 0, clock=500.0, order=9)))))
    draft = Draft(("{player} has {points} points {span}.",), ("points:11",))
    assert not check(draft, brief, state).ok


def test_facts_say_since_we_joined_when_plays_are_missing():
    state = GameState(INFO)
    plays = [basket(50 + 2 * i, 40, clock=600.0 - 20 * i, order=i) for i in range(1, 5)]
    state.apply(listed(state, batch(*(new(i, p) for i, p in enumerate(plays, 1)))))
    facts = {f.id: f for f in fact_sheet(state)}
    assert facts["points:11"].slots["span"] == "since we joined"
    assert "fouls:11" not in facts


def test_since_we_joined_leaves_out_plays_from_before_we_joined():
    state = GameState(INFO)
    plays = [basket(50 + 2 * i, 40, clock=600.0 - 20 * i, order=i) for i in range(1, 7)]
    events = [new(i, p) for i, p in enumerate(plays, 1)]
    state.apply(listed(state, batch(*events[:3], snapshot=True)))
    state.apply(listed(state, batch(*events[3:])))
    facts = {f.id: f for f in fact_sheet(state)}
    assert facts["points:11"].slots["points"] == "6"


def test_lead_changes_are_not_counted_if_a_score_does_not_add_up():
    state = GameState(INFO)
    scores = [(2, 0), (2, 3), (4, 3), (4, 5), (6, 5), (6, 7)]
    plays = [
        basket(h, a, 3 if (h, a) == (2, 3) else 2, clock=600.0 - i, order=i, team_id=1 + i % 2)
        for i, (h, a) in enumerate(scores)
    ]
    events = [new(i, p) for i, p in enumerate(plays, 1)]
    state.apply(listed(state, batch(*events)))
    assert {f.id: f for f in fact_sheet(state)}["lead_changes"].slots["changes"] == "5"
    state.apply(listed(state, batch(new(9, basket(9, 7, 2, clock=500.0, order=9)))))
    assert "lead_changes" not in {f.id for f in fact_sheet(state)}


@pytest.mark.parametrize(
    ("text", "ok"),
    [
        ("Tonight the {away} visit the {home}.", True),
        ("The {home} host the {away}, and we're glad you're here.", True),
        ("Hello and welcome, the {away} visit the {home}.", True),
        ("Thanks for joining us as the {away} visit the {home}.", True),
        ("Tonight the {home} visit the {away}.", False),
        ("The {away} host the {home}.", False),
        ("The {home} have won their last few.", False),
        ("The {away} are the favorites.", False),
    ],
)
def test_pregame_lines(text, ok):
    brief = Brief((matchup_beat(INFO),), Priority.FILLER, "colour", 0.0, None)
    assert check(Draft((text,), ("matchup",)), brief, GameState(INFO)).ok is ok


def test_scene_line():
    _, state = situation(LEAD_THREE, BEHIND)
    brief = Brief((scene_beat(state),), Priority.NORMAL, "play_by_play", 0.0, 8.0)
    text = "Welcome in. The {away} and the {home}, {clock} to go in the {period}. {score}."
    result = check(Draft((text,)), brief, state)
    assert result.text == (
        "Welcome in. The Comets and the Herons, 3 minutes 20 seconds to go in the "
        "first quarter. Herons 3, Comets 2."
    )
