"""Word lists for the fact check. Lower case throughout.

Three kinds: words never allowed, words allowed only if the play or fact supports them
(`CLAIMS` and `DETAILS`), and the plain words a sentence may start with.
"""

import re


def _any(*words: str) -> re.Pattern:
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

BANNED = {
    "injury or health": _any(
        "injur(?:y|ed|ies)", "hurt(?:s|ing)?", "limp(?:s|ing)?", "ankle", "knee", "hamstring",
        "achilles", "groin", "concussion", "surgery", "rehab", "sore(?:ness)?", "sprain(?:ed)?",
        "pain", "bleed(?:s|ing)?", "blood", "sick", "ill(?:ness)?", "healthy", "recover(?:y|ing)",
        "sidelined", "wince[sd]?", "wincing", "shaken up", "tired", "fatigued?", "exhausted",
        "gassed", "weary", "load management", "wheelchair", "stretcher", "trainer",
    ),
    "contracts or money": _any(
        "contracts?", "salary", "million(?:s|aire)?", "free agen(?:t|ts|cy)", "trade[sd]?",
        "traded", "deadline", "signed", "extension", "draft(?:ed)?", "lottery", "waived",
        "owners?", "front office", "paid", "payday",
    ),
    "career or season history": _any(
        "career", "seasons?", "year(?:s|-old)?", "rookie", "sophomore", "veteran", "vet", "mvp",
        "all-?stars?", "super-?stars?", "stars?", "champ(?:s|ion|ions|ionship)?", "titles?",
        "rings?", "legend(?:ary)?", "goat", "hall of fame", "greatest", "history", "historic",
        "records?", "ever", "always", "usual(?:ly)?", "averag(?:e|es|ing)", "former", "college",
        "hometown", "record-breaking", "milestone", "playoffs?", "standings", "ranked", "seed",
        "last (?:night|week|game|month)", "all night", "all game", "alma mater", "born",
    ),
    "an earlier play it can't prove": _any(
        "again", "another", "straight", "consecutive", "in a row", "streak", "back-to-back",
        "back to back", "hot hand", "heating up", "heat check", "on fire", "cold", "still",
        "keeps?", "continues?", "career-high", "season-high", "finally", "extends?",
        "stretch(?:es)?",
        "pads?", "trims?", "cuts? (?:the|it|into)", "within", "double-digit", "answers?",
        "responds?",
        "since", "comeback", "rally", "rallies", "momentum",
    ),
    "a nickname or a guess about a person": _any(
        "king", "chef", "freak", "joker", "mamba", "beard", "prince", "claw", "slim reaper",
        "big (?:man|fella|guy|boy)", "kid", "youngster", "old man", "captain", "point guard",
        "guards?", "forwards?", "cent(?:er|re)s?", "wingman", "seven-footer", "lefty", "southpaw",
        "bearded", "brothers?", "father", "dad", "son", "wife", "family", "mother",
        "he", "she", "him", "his", "her", "hers", "himself", "herself", "they", "them", "their",
        "this man", "that man", "my man", "the man", "young man", "that guy", "this guy",
    ),
    "an opinion about a person": _any(
        "lazy", "selfish", "awful", "terrible", "worst", "best", "dirty", "embarrass(?:ed|ing)?",
        "pathetic", "stupid", "dumb", "chok(?:e|es|ed|er)", "coward", "cheat(?:s|er|ing)?", "fraud",
        "overrated", "underrated", "soft", "afraid", "scared", "angry", "furious", "frustrated",
        "nervous", "confident", "wants", "thinks", "feels", "knows", "hates?", "damn", "hell",
        "drunk", "arrest(?:ed)?", "suspend(?:ed)?", "ejected", "bet(?:s|ting)?", "gambl(?:e|ing)",
        "odds", "favou?rites?", "underdogs?",
    ),
    "something the feed never tells us": _any(
        "crowd", "fans?", "arena", "building", "roof", "stands", "bench (?:erupts|goes|is)",
        "coach(?:es)?", "referees?", "refs?", "officials?", "replay", "review", "challenge",
        "camera", "screen", "watch(?:ing)? (?:at|on)", "viewers?", "tv", "poster(?:ized?|s)?",
        "wide open", "contested", "defenders?", "left (?:hand|side|wing|corner)",
        "right (?:hand|side|wing|corner)", "feet", "foot(?:er)?", "inches", "yards?",
        "weather", "outside the arena", "home (?:court|crowd|team|side)", "possession",
    ),
}  # fmt: skip

# A line may use these words only if the play or fact makes the claim true.
CLAIMS = {
    "made": _any(
        "scor(?:es?|ed|ing)", "makes?", "made", "hits?", "drain(?:s|ed)?", "bur(?:y|ies|ied)",
        "knock(?:s|ed)?(?: it)? down", "s[ia]nks?", "cash(?:es|ed)?", "converts?", "converted",
        "finish(?:es|ed)?", "pours?", "nail(?:s|ed)", "buckets?", "swish(?:es)?", "count it",
        "good", "splash(?:es)?", "goes down", "drops?", "rattles in", "falls", "net", "nothing but",
        "puts? (?:it )?in", "(?:gets|got) (?:it|one) to go", "in it goes", "it'?s in",
        "on the board",
        "deliver(?:s|ed)?", "connect(?:s|ed)?", "money", "points?",
    ),
    "missed": _any(
        "miss(?:es|ed)?", "no good", "off the mark", "(?:comes?|falls?|came|fell) (?:up )?short",
        "rims? out", "rattles out", "off the (?:rim|iron|front|back)", "clanks?", "bricks?",
        "won'?t (?:go|fall)", "can'?t", "cannot", "couldn'?t", "does ?n'?t", "did ?n'?t",
        "is ?n'?t",
        "was ?n'?t", "not", "no", "never", "without", "fails?", "failed", "almost", "nearly",
        "empty", "wide", "won'?t", "hasn'?t", "haven'?t", "scoreless", "drought", "wayward",
        "airball", "air ball", "stays? out", "out of", "nope", "unable",
    ),
    "dunk": _any(  # longest first: the first alternative that fits is the one matched
        "(?:slam|jam|hammer|throw)s? (?:it|the ball) home", "flush(?:es)? (?:it|the ball) home",
        "dunk(?:s|ed)?", "slam(?:s|med)?", "jam(?:s|med)?", "flush(?:es|ed)?", "throwdown",
        "hammer(?:s|ed)?", "thr(?:ow|ows|ew|own)(?: it)? down", "stuff(?:s|ed)?",
        "rocks? the rim", "yam(?:s|med)?",
    ),
    "three": _any(
        "triples?", "downtown", "beyond the arc", "behind the arc", "from deep", "deep",
        "long range", "long distance", "way out", "treys?", "arc", "outside",
        "(?<!mid-)(?<!mid )range",
        "perimeter", "distance", "bombs?",
    ),
    "layup": _any("lay-?ups?", "lays?", "laid", "off the glass", "at the rim", "scoops?"),
    "jumper": _any("jump(?:er|ers|s)?", "jump-?shots?", "mid-?range", "pulls? up",
        "shooter'?s touch"),
    "free_throw": _any("free throws?", "line", "stripe", "foul shots?", "charity"),
    "block": _any(
        "block(?:s|ed)?", "reject(?:s|ed|ion)?", "swat(?:s|ted)?", "denie[sd]", "denial", "deny",
        "stuff(?:s|ed)?", "turn(?:s|ed) (?:it |that )?away", "sen(?:ds|t) (?:it|that) back",
        "smother(?:s|ed)?",
    ),
    "steal": _any(
        "steals?", "stole", "stolen", "pick(?:s|ed)? (?:it |that )?off", "picks? the pocket",
        "pockets?", "strip(?:s|ped)?", "takeaway", "intercept(?:s|ed|ion)?", "swipe[sd]?",
        "takes? it away", "theft",
    ),
    "turnover": _any(
        "turn(?:s|ed)? it over", "turnovers?", "giv(?:es?|en) it away", "gave it away",
        "giveaway", "los(?:es?|t)", "thr(?:ows?|ew|own) (?:it )?away", "coughs?", "sloppy",
        "travel(?:s|ed|ling|ing)?",
    ),
    "foul": _any("foul(?:s|ed)?", "whistles?", "hack(?:s|ed)?", "contact", "flagrant", "technical"),
    "rebound": _any("rebound(?:s|ed)?", "boards?", "off the glass", "cleans?", "glass", "caroms?"),
    "substitution": _any(
        "check(?:s|ed|ing)? in", "check(?:s|ed|ing)? out", "enter(?:s|ed|ing)?", "substitution",
        "subs?", "bench", "line-?ups?", "replac(?:e|es|ed|ing)", "swap", "fresh legs",
        "com(?:es|ing) in", "takes? a seat", "sits?",
    ),
    "timeout": _any("time-?outs?", "huddles?", "talk it over", "break"),
    "period_end": _any("end of", "quarter is over", "ends?", "period is over", "horn", "is over"),
    "halftime": _any("half", "halftime", "half-time", "intermission", "locker rooms?"),
    "takes_lead": _any("(?:take|takes|took) (?:over )?the lead", "goes? ahead", "go-ahead",
        "went ahead", "in front", "on top", "(?:gives?|gave) .{0,30}the lead", "lead change"),
    "leads": _any("leads?", "leading", "led", "ahead", "advantage", "edge", "in front", "on top",
        "up by", "in control", "cushion", "margin"),
    "ties": _any("ties?", "tied", "level", "even", "evens", "evened", "all square", "knotted",
        "deadlock(?:ed)?", "equali[sz]e[sr]?", "locked"),
    "trails": _any("trail(?:s|ed|ing)?", "behind", "deficit", "down by", "chas(?:e|es|ing)"),
    "final": _any("wins?", "won", "winners?", "winning", "victor(?:y|ious)", "seals?", "sealed",
        "clinch(?:es|ed)?", "ices?", "iced", "daggers?", "final", "game over",
        "it'?s (?:all )?over", "all over", "beats?",
        "ballgame", "ball game", "defeat(?:s|ed)?", "for good", "wrap(?:s|ped)? up", "finale",
        "puts? .{0,12}away", "decid(?:es|ed|er|ing)", "survives?", "champions"),
    "game_winner": _any("game-?winn(?:er|ing)", "game winn(?:er|ing)", "winning (?:shot|basket)",
        "winner", "walk-?off"),
    "buzzer": _any("buzzer", "buzzer-?beater", "horn", "expires?", "expired", "zeroe?s",
        "last-?gasp",
        "beats? the clock", "no time"),
    "late": _any("clutch", "crunch time", "closing", "dying", "late", "final seconds", "seconds",
        "minutes?", "moments", "time left", "winding down", "stretch run"),
    "run": _any("(?<!on the )run", "runs", "unanswered", "surge", "spurt", "burst", "roll",
        "rolling"),
    "lead_changes": _any("lead changes", "see-?saw", "back and forth", "back-and-forth"),
    "matchup": _any("host(?:s|ed|ing)?", "visit(?:s|ed|ing|ors?)?", "road", "tonight", "welcome",
        "at home", "meet", "face", "facing", "matchup", "home", "tip-?off", "underway"),
    "assist": _any("assist(?:s|ed)?", "dimes?", "dish(?:es|ed)?", "feeds?", "fed", "set up",
        "sets up", "lob(?:s|bed)?", "find(?:s)?", "found", "pass(?:es|ed)?", "help", "helper",
        "delivery"),
    "correction": _any("correction", "wiped", "taken off", "comes off", "came off", "belongs?"),
    "recap": _any("moments ago", "ago", "earlier", "missed it"),
}  # fmt: skip

# If a play makes one claim, these other claims' words are fine too.
IMPLIED = {
    "takes_lead": {"leads"},
    "lead_changes": {"leads"},
    "game_winner": {"final", "late"},
    "final": {"buzzer"},
    "buzzer": {"late"},
    "tied": {"ties"},
    "turnover": {"assist"},
    "correction": {"missed", "made", "final"},
}

# Descriptions that need the same words in the feed's own text.
DETAILS = {
    "driving": _any("driving", "drives?", "drove"),
    "cutting": _any("cutting", "cuts?"),
    "running": _any("running", "on the (?:run|move)"),
    "alley oop": _any("alley[ -]oop", "oop", "lob(?:s|bed)?"),
    "hook": _any("hook"),
    "floater": _any("float(?:er|ers|s|ing)?"),
    "fadeaway": _any("fade-?away", "fad(?:es|ing)"),
    "step back": _any("step[ -]?back", "steps back"),
    "pull up": _any("pull-?up", "pulls up"),
    "turnaround": _any("turnaround", "turns around"),
    "reverse": _any("reverse"),
    "bank": _any("bank(?:s|ed)?"),
    "tip": _any("tips?", "tipped", "tip-?in"),
    "putback": _any("put-?back", "puts it back"),
    "finger roll": _any("finger roll"),
    "spin": _any("spin(?:s|ning)?"),
    "crossover": _any("crossover", "crosses over"),
    "corner": _any("corners?"),
    "wing": _any("wing"),
    "elbow": _any("elbow"),
    "baseline": _any("baseline"),
    "fast break": _any("fast[ -]?break", "transition", "coast to coast"),
    "traffic": _any("traffic"),
    "offensive": _any("offensive", "second[ -]chance"),
    "defensive": _any("defensive"),
    "and one": _any("and-?one", "through (?:the )?contact"),
    "bad pass": _any("bad pass"),
    "travel": _any("travel(?:s|ed|ling|ing)?"),
    "shooting foul": _any("shooting foul"),
    "personal foul": _any("personal foul"),
    "technical": _any("technical"),
    "flagrant": _any("flagrant"),
    "offensive foul": _any("offensive foul", "charg(?:e|es|ing)"),
    "full timeout": _any("full time-?out"),
}  # fmt: skip

# Real players people are likely to name from memory, in case the model writes one in
# lower case. Capital letters are caught without a list.
FAMOUS = frozenset(
    """lebron curry steph durant giannis antetokounmpo jokic nikola luka doncic embiid tatum
    kawhi westbrook kobe shaq jordan michael magic bird wembanyama wemby zion morant lillard
    dame booker davis harden kyrie irving butler edwards brunson haliburton shai maxey banchero
    greek
    lakers celtics knicks sixers raptors pistons pacers cavaliers cavs mavericks mavs spurs
    nuggets timberwolves clippers warriors pelicans grizzlies blazers wizards
    flagg cade cunningham lamelo donovan mitchell klay draymond iverson duncan garnett""".split()
)

# Everyday words that are also names. They stay allowed in lower case.
EVERYDAY = frozenset(
    """a an and the of in on for from to with at by it ball will more long short early little
    wall day new city golden green white brown black young hill love cook may grant house strong
    hard rose bridges banks wells fields carry reed price battle key dick wood""".split()
)

STARTERS = frozenset(
    """a absolutely ah all alley an and at away back bang basket beautiful big blocked boom bottom
    bucket buckets but by called can cash caught check clean cold confident cool correction
    count crisp denied down downtown drained driving drives earlier easy end every fast fine for
    foul free from game get gets give giveaway gone good got great guess half halftime hammer
    hammered he hear here how huge i in inside into is it its job just knocked laid last late
    lead let level long look looks lovely missed moments my nice no not nothing now of off oh on
    open or out over perfect picked pinpoint plain play pretty pulls pure quick quiet rebound
    rejected right rises rising second shot simple slam slammed smooth so soft splash steal
    stolen strong stripped substitution sweet swish take takes textbook that the then there
    these they this throws throwdown thunderous tied tight time timeout to tonight too tough
    triple trouble turnover two unbelievable up wait way we welcome well what when whistle who
    with wow yes you""".split()
)
