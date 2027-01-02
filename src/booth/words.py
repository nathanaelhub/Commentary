"""Word lists for the fact check. Lower case throughout.

A line may only use the plain words in `VOCABULARY`, plus words that say something
happened (`CLAIMS`, `DETAILS`), and those only if the play or fact supports them.
"""

import re


def _any(patterns: str) -> re.Pattern:
    """Any of these, as whole words. Put a longer pattern before a shorter one that starts it."""
    words = [" ".join(p.split()) for p in patterns.split(";")]
    return re.compile(rf"\b(?:{'|'.join(words)})\b")


NUMBER_WORDS = frozenset(
    """zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen
    fifteen sixteen seventeen eighteen nineteen twenty thirty forty fifty sixty seventy eighty
    ninety hundred hundreds thousand million ones twos threes fours fives tens twenties thirties
    forties first second third fourth fifth sixth seventh eighth ninth tenth once twice thrice
    double doubles doubled quadruple quintuple single pair pairs couple dozen dozens firsts
    seconds-long halves nil naught""".split()
)
NUMBER_STARTS = re.compile(r"(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)\w+")

# A line may use these words only if the play or fact makes the claim true.
CLAIMS = {
    "made": _any(
        """scor(?:es?|ed|ing); makes?; made; hits?; drain(?:s|ed)?; bur(?:y|ies|ied);
        knock(?:s|ed)?(?: it)? down; s[ia]nks?; cash(?:es|ed)?; converts?; converted;
        finish(?:es|ed)?; pours?; nail(?:s|ed); buckets?; count it; good; splash(?:es)?;
        goes down; drops?; falls; puts? (?:it )?in; (?:gets|got) (?:it|one) to go; in it
        goes; it'?s in; on the board; deliver(?:s|ed)?; connect(?:s|ed)?; points?"""
    ),
    "missed": _any(
        """miss(?:es|ed)?; no good; off the mark; won'?t (?:go|fall); can'?t; cannot;
        couldn'?t; does ?n'?t; did ?n'?t; is ?n'?t; was ?n'?t; not; no; never; without;
        fails?; failed; almost; nearly; won'?t; hasn'?t; haven'?t; scoreless; drought;
        stays? out; out of; nope; unable"""
    ),
    "shot": _any(
        """fires?; launch(?:es)?; lets? (?:it|this) (?:fly|go); puts? (?:it|this) up; pulls?
        the trigger; shoots?; goes up; catches; gathers; steps? to; calmly; attempt"""
    ),
    "dunk": _any(
        """(?:slam|jam|hammer|throw)s? (?:it|the ball) home; flush(?:es)? (?:it|the ball)
        home; dunk(?:s|ed)?; slam(?:s|med)?; jam(?:s|med)?; flush(?:es|ed)?; throwdown;
        hammer(?:s|ed)?; thr(?:ow|ows|ew|own)(?: it)? down; stuff(?:s|ed)?; rocks? the
        rim; yam(?:s|med)?"""
    ),
    "three": _any(
        """triples?; downtown; beyond the arc; behind the arc; from deep; deep; long range;
        long distance; way out; treys?; arc; outside; (?<!mid-)(?<!mid )range; perimeter;
        distance; bombs?"""
    ),
    "layup": _any("lay-?ups?; lays?; laid; at the rim; scoops?"),
    "jumper": _any("""jump(?:er|ers|s)?; jump-?shots?; mid-?range; pulls? up; shooter'?s touch"""),
    "free_throw": _any("free throws?; line; stripe; foul shots?; charity"),
    "block": _any(
        """says no; block(?:s|ed)?; reject(?:s|ed|ion)?; swat(?:s|ted)?; denie[sd]; denial;
        deny; stuff(?:s|ed)?; turn(?:s|ed) (?:it |that )?away; sen(?:d|ds|t) (?:it|that)
        back; smother(?:s|ed)?"""
    ),
    "steal": _any(
        """jumps the pass; reads the pass; right there; steals?; stole; stolen; pick(?:s|ed)?
        (?:it |that )?off; picks? the pocket; pockets?; strip(?:s|ped)?; takeaway;
        intercept(?:s|ed|ion)?; swipe[sd]?; takes? it away; theft"""
    ),
    "turnover": _any(
        """turn(?:s|ed)? it over; turnovers?; giv(?:es?|en) it away; gave it away; giveaway;
        los(?:es?|t); thr(?:ows?|ew|own) (?:it )?away; coughs?; sloppy;
        travel(?:s|ed|ling|ing)?"""
    ),
    "foul": _any(
        """whistled; picks up; play stops; foul(?:s|ed)?; whistles?(?: blows?)?;
        hack(?:s|ed)?; contact; flagrant; technical"""
    ),
    "rebound": _any(
        """hauls? (?:it )?in; secures?; snares?; corrals?; rebound(?:s|ed)?; boards?; pulls?
        (?:it )?(?:down|in|off); off the glass; cleans?; glass; caroms?"""
    ),
    "substitution": _any(
        """check(?:s|ed|ing)? in; check(?:s|ed|ing)? out; enter(?:s|ed|ing)?; substitution;
        changes?; subs?; bench; line-?ups?; replac(?:e|es|ed|ing); swap; fresh legs;
        com(?:es|ing) in; takes? a seat; sits?"""
    ),
    "timeout": _any(
        """time-?outs?; they want to talk it over; play stops; want; time is
        called; burns?; regroup; stops? the clock; huddles?; talk it over; break"""
    ),
    "period_end": _any(
        """end of; quarter is over; ends?; period is over; horn(?: sounds)?; is over"""
    ),
    "halftime": _any("half; halftime; half-time; intermission; locker rooms?"),
    "takes_lead": _any(
        """(?:take|takes|took) (?:over )?the lead; goes? ahead; go-ahead; went ahead; in
        front; on top; (?:gives?|gave) .{0,30}the lead; lead change"""
    ),
    "leads": _any(
        """holds? the lead; leads?; leading; led; ahead; advantage; edge; in front; on top; up by;
        in control; cushion; margin"""
    ),
    "ties": _any(
        """ties?; tied; level; even; evens; evened; all square; knotted; deadlock(?:ed)?;
        equali[sz]e[sr]?; locked"""
    ),
    "trails": _any("""trail(?:s|ed|ing)?; behind; deficit; down by; chas(?:e|es|ing)"""),
    "final": _any(
        """wins?; won; winners?; winning; victor(?:y|ious); seals?; sealed; clinch(?:es|ed)?;
        ices?; iced; daggers?; final; game over; it'?s (?:all )?over; all over; beats?;
        ballgame; ball game; defeat(?:s|ed)?; for good; wrap(?:s|ped)? up; finale; puts?
        .{0,12}away; decid(?:es|ed|er|ing); survives?; champions"""
    ),
    "game_winner": _any(
        """game-?winn(?:er|ing); game winn(?:er|ing); winning (?:shot|basket); winner;
        walk-?off"""
    ),
    "buzzer": _any(
        """buzzer; buzzer-?beater; horn; expires?; expired; zeroe?s; last-?gasp; beats? the
        clock; no time"""
    ),
    "late": _any(
        """clutch; crunch time; closing; dying; late; final seconds; seconds; minutes?;
        moments; time left; winding down; stretch run"""
    ),
    "run": _any("""(?<!on the )run; runs; unanswered; surge; spurt; burst; roll; rolling"""),
    "lead_changes": _any("lead changes; see-?saw; back and forth; back-and-forth"),
    "matchup": _any(
        """host(?:s|ed|ing)?; visit(?:s|ed|ing|ors?)?; road; tonight; night; evening;
        basketball; teams?; game time; at home; meet; face; facing; matchup; home;
        tip-?off; underway"""
    ),
    "assist": _any(
        """assist(?:s|ed)?; dimes?; dish(?:es|ed)?; feeds?; fed; set up; threads?; sets up;
        lob(?:s|bed)?; find(?:s)?; found; pass(?:es|ed)?; help; helper; delivery"""
    ),
    "correction": _any(
        """correction; wiped; comes off; came off; belongs?(?: to)?; taken off the board;
        counts?; stands; leaves; did"""
    ),
    "recap": _any("moments ago; ago; came to; earlier; missed it"),
}

# If a play makes one claim, these other claims' words are fine too.
IMPLIED = {
    "takes_lead": {"leads"},
    "lead_changes": {"leads"},
    "game_winner": {"final", "late"},
    "final": {"buzzer"},
    "buzzer": {"late"},
    "tied": {"ties"},
    "made": {"shot"},
    "missed": {"shot"},
    "turnover": {"assist"},
    "correction": {"missed", "made"},
}

# Descriptions that need the same words in the feed's own text.
DETAILS = {
    "driving": _any("driving; drives? hard; drives?; drove"),
    "cutting": _any("cutting; cuts?"),
    "running": _any("running; on the (?:run|move)"),
    "alley oop": _any("alley[ -]oop; oop; lob(?:s|bed)?"),
    "hook": _any("hook"),
    "floater": _any("float(?:er|ers|s|ing)?"),
    "fadeaway": _any("fade-?away; fad(?:es|ing)"),
    "step back": _any("step[ -]?back; steps back"),
    "pull up": _any("pull-?up; pulls up"),
    "turnaround": _any("turnaround; turns around"),
    "reverse": _any("reverse"),
    "bank": _any("bank(?:s|ed)?"),
    "tip": _any("tips?; tipped; tip-?in"),
    "putback": _any("put-?back; puts it back"),
    "finger roll": _any("finger roll"),
    "spin": _any("spin(?:s|ning)?"),
    "crossover": _any("crossover; crosses over"),
    "corner": _any("corners?"),
    "wing": _any("wing"),
    "elbow": _any("elbow"),
    "baseline": _any("baseline"),
    "fast break": _any("fast[ -]?break; transition; coast to coast"),
    "traffic": _any("traffic"),
    "offensive": _any("offensive; second[ -]chance"),
    "defensive": _any("defensive"),
    "and one": _any("and-?one; through (?:the )?contact"),
    "bad pass": _any("bad pass"),
    "travel": _any("travel(?:s|ed|ling|ing)?"),
    "shooting foul": _any("shooting foul"),
    "personal foul": _any("personal foul"),
    "technical": _any("technical"),
    "flagrant": _any("flagrant"),
    "offensive foul": _any("offensive foul; charg(?:e|es|ing)"),
    "full timeout": _any("full time-?out"),
}

# Everyday words that are also names. They stay allowed in lower case.
EVERYDAY = frozenset(
    """a an and the of in on for from to with at by it ball will more long short early little
    wall day new city golden green white brown black young hill love cook may grant house strong
    hard rose bridges banks wells fields carry reed price battle key dick wood""".split()
)

# The only other words a line may use. Anything else is rejected, so names, nicknames and
# claims nobody thought of are caught without having to be listed.
VOCABULARY = frozenset(
    """a about ah all an and are as at authority away ball bang basket beautiful beauty been
    believe below big boom but by call called calls can come comes down emphatic everyone
    fantastic fine floor for from game get gets glad go goes going goodness gorgeous got
    grabs great had has have heads hear hello here how huge i in incredible into is it its joined
    joining just last left let like look lovely massive my nice now of off oh on out picture play
    power powerful pulls ready rises sensational shot sight smooth so spectacular stay style superb
    take takes thank thanks that the then there this thunderous time to together up us way we
    welcome well what when with wow yes you your""".split()
)
