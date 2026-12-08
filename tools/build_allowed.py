"""Regenerate ``data/allowed_guesses.txt`` from the committed sources.

The allowed-guesses list must be a strict superset of ``data/answers.txt``.
This script builds it offline by merging:

* every word in ``data/answers.txt``
* the offline fallback list returned by :func:`wordle.words.fallback_words`
* the curated extras in :data:`EXTRA_GUESSES` below (common words that are
  useful openers or probes but are not fair as answers)

Run it from the project root after editing any of those sources::

    python tools/build_allowed.py

It never touches the network.
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from wordle.words import fallback_words, normalize  # noqa: E402

ANSWERS_PATH = PROJECT_ROOT / "data" / "answers.txt"
ALLOWED_PATH = PROJECT_ROOT / "data" / "allowed_guesses.txt"

EXTRA_GUESSES: tuple[str, ...] = (
    # Vowel-heavy openers and common probe words.
    "adieu", "audio", "ourie", "louie", "aurei", "uraei", "aueri",
    "arise", "raise", "arose", "aries", "serai", "aesir", "anise",
    "irate", "retia", "terai", "tears", "rates", "stare", "least",
    "slate", "stale", "steal", "tales", "teals", "crate", "trace",
    "react", "caret", "cater", "recta", "crane", "nacre", "rance",
    "caner", "trice", "citer", "recit", "soare", "roate", "orate",
    "oater", "salet", "stael", "reast", "crwth", "nymph", "lymph",
    "glyph", "psych", "crypt", "tryst", "wryly", "dryly", "shyly",
    "slyly", "fjord", "zebus", "zizel", "qophs", "qaids", "qanat",
    "qibla", "jujus", "juku", "xylem", "xenia", "xebec", "xeric",
    # Plurals and verb forms of common answers (valid guesses, unfair answers).
    "abets", "abled", "abler", "ached", "aches", "acids", "acorn",
    "acres", "acted", "adage", "added", "adder", "addle", "adept",
    "afoot", "afore", "agile", "aging", "agony", "ailed", "aimed",
    "aired", "aisle", "alder", "algae", "alias", "alibi", "allay",
    "alley", "allot", "aloft", "aloof", "aloud", "altar", "amass",
    "amber", "amble", "amend", "amiss", "amply", "ample", "amuse",
    "angel", "ankle", "annex", "annoy", "antic", "anvil", "aorta",
    "apron", "aptly", "arbor", "ardor", "arrow", "arson", "ascot",
    "ashen", "ashes", "atlas", "atoll", "atoms", "attic", "avail",
    "avert", "await", "awake", "awoke", "axiom", "bacon", "badge",
    "bagel", "baked", "bakes", "balmy", "banjo", "barge", "baron",
    "basil", "basin", "basis", "baste", "batch", "bathe", "baton",
    "bayou", "beads", "beard", "beast", "beefy", "beget", "begun",
    "belly", "belts", "berry", "berth", "bevel", "bible", "bicep",
    "biked", "bikes", "bills", "binge", "bingo", "birch", "bison",
    "bitch", "biter", "bites", "blade", "blast", "blaze", "bleak",
    "bleed", "blend", "bless", "blimp", "blitz", "bloat", "blond",
    "bloom", "blown", "blues", "bluff", "blunt", "blurb", "blurt",
    "blush", "boast", "boats", "bogus", "boned", "bones", "bonus",
    "bored", "bores", "bosom", "bossy", "botch", "bough", "boxer",
    "boxes", "brace", "braid", "brash", "brass", "brawl", "bribe",
    "brick", "bride", "brine", "brink", "brisk", "broil", "bronze",
    "brook", "broom", "broth", "brush", "brute", "buddy", "budge",
    "buggy", "bugle", "bulge", "bulky", "bully", "bunch", "bunny",
    "burly", "burnt", "burst", "bushy", "butte", "cache", "cadet",
    "cagey", "camel", "cameo", "canoe", "canon", "caper", "cargo",
    "carol", "carve", "caste", "cedar", "cello", "chalk", "champ",
    "chant", "chard", "charo", "cheek", "cheer", "chess", "chewy",
    "chili", "chill", "chime", "chimp", "chirp", "chock", "choir",
    "choke", "chomp", "chord", "chore", "chuck", "chump", "chunk",
    "churn", "chute", "cider", "cigar", "cinch", "circa", "civic",
    "clamp", "clang", "clank", "clash", "clasp", "cleat", "cleft",
    "clerk", "cliff", "cling", "clink", "cloak", "clone", "cloth",
    "clout", "clove", "clown", "cluck", "clued", "clump", "clung",
    "coals", "cobra", "cocoa", "colon", "color", "comet", "comfy",
    "comic", "comma", "conch", "condo", "coral", "corny", "couch",
    "cough", "coupe", "cover", "covet", "cower", "coyly", "crack",
    "cramp", "crank", "crate", "crawl", "creak", "cream", "credo",
    "creed", "creek", "creep", "creme", "crept", "crest", "cried",
    "crisp", "croak", "crock", "crone", "crony", "crook", "croon",
    "crumb", "crump", "crush", "crust", "cubic", "cumin", "curio",
    "curly", "curry", "curse", "curvy", "cutie", "cyber", "cynic",
    "dairy", "daisy", "dally", "dandy", "dared", "dares", "dated",
    "dates", "daunt", "dealer", "debit", "debug", "decal", "decay",
    "decor", "decoy", "decry", "deign", "deity", "delta", "delve",
    "demon", "demur", "denim", "dense", "depot", "deter", "detox",
    "devil", "diary", "dicey", "digit", "dimly", "diner", "dingo",
    "dirty", "disco", "ditch", "ditto", "ditty", "diver", "dizzy",
    "dodge", "dodgy", "dogma", "doily", "dolly", "donor", "donut",
    "dopey", "dough", "dowdy", "dowel", "downy", "dowry", "drain",
    "drake", "drape", "drier", "drift", "droll", "drone", "drool",
    "droop", "dross", "drown", "druid", "drunk", "dryer", "duchy",
    "dully", "dummy", "dumpy", "dunce", "dusky", "dusty", "dutch",
    "dwarf", "dwell", "dwelt", "eagle", "easel", "eaten", "eater",
    "ebony", "edict", "edify", "eerie", "egret", "elbow", "elder",
    "elect", "elegy", "elope", "elude", "elves", "email", "ember",
    "emcee", "emery", "emote", "ended", "endow", "enact", "ennui",
    "ensue", "envoy", "epoch", "epoxy", "equip", "erase", "erect",
    "erode", "erupt", "essay", "ether", "ethic", "ethos", "evade",
    "evoke", "exalt", "excel", "exert", "exile", "expel", "extol",
    "exult", "fable", "facet", "fatal", "fatty", "fauna", "feast",
    "fecal", "feign", "fella", "felon", "femur", "feral", "ferry",
    "fetal", "fetch", "fetid", "fetus", "fever", "fewer", "fiery",
    "fifed", "filet", "filly", "filmy", "filth", "finch", "finer",
    "first", "fishy", "flail", "flair", "flake", "flaky", "flank",
    "flare", "fleck", "flesh", "flick", "flier", "fling", "flint",
    "flirt", "float", "flock", "flood", "flora", "floss", "flour",
    "flout", "flown", "fluff", "flung", "flunk", "flush", "flute",
    "foamy", "focal", "foggy", "foist", "folly", "foray", "forge",
    "forgo", "forte", "fossa", "foyer", "frail", "freed", "freer",
    "fried", "frill", "frisk", "fritz", "frock", "frond", "frost",
    "froth", "frown", "froze", "fudge", "fugue", "fungi", "funky",
    "furor", "furry", "fussy", "fuzzy", "gaffe", "gamma", "gamut",
    "gassy", "gaudy", "gauge", "gaunt", "gauze", "gavel", "gawky",
    "gayer", "gazed", "gecko", "geese", "genie", "genre", "getup",
    "girth", "given", "giver", "gizmo", "glade", "gland", "glare",
    "glaze", "gleam", "glean", "glide", "glint", "gloat", "gloom",
    "gloss", "glove", "glued", "gnash", "gnome", "godly", "goner",
    "gooey", "goofy", "goose", "gorge", "gouge", "gourd", "grail",
    "grape", "graph", "grasp", "grate", "gravy", "graze", "greed",
    "greet", "grief", "grill", "grime", "grimy", "grind", "gripe",
    "groan", "groin", "groom", "grope", "growl", "grubs", "gruel",
    "gruff", "grunt", "guile", "guilt", "guise", "gulch", "gully",
    "gumbo", "gummy", "guppy", "gusto", "gusty", "gutsy", "habit",
    "hairy", "halve", "handy", "hardy", "harem", "harpy", "hasty",
    "hatch", "hater", "haunt", "haute", "haven", "havoc", "hazel",
    "heady", "heard", "hedge", "hefty", "heist", "helix", "hello",
    "hefts", "herbs", "hertz", "hilly", "hinge", "hippo", "hippy",
    "hitch", "hoard", "hobby", "hoist", "holly", "homer", "honed",
    "hooch", "hoped", "hopes", "horny", "hound", "howdy", "hubby",
    "huffy", "hulky", "humid", "humor", "hunch", "hunky", "hurry",
    "husky", "hussy", "hutch", "hydro", "hyena", "hymns", "hyper",
    "icily", "icing", "ideal", "idiom", "idiot", "idler", "idyll",
    "igloo", "iliac", "inane", "inbox", "incur", "inept", "inert",
    "infer", "ingot", "inlay", "inlet", "inter", "intro", "irony",
    "islet", "itchy", "jaunt", "jazzy", "jelly", "jerky", "jetty",
    "jewel", "jiffy", "jolly", "joust", "jumbo", "jumpy", "junta",
    "junto", "juror", "kappa", "karma", "kayak", "kebab", "khaki",
    "kinky", "kiosk", "kitty", "knack", "knave", "knead", "kneed",
    "kneel", "knelt", "knife", "knock", "knoll", "koala", "krill",
    "ladle", "lager", "lanky", "lapel", "lapse", "larva", "lasso",
    "latch", "lathe", "latte", "lavas", "leach", "leafy", "leaky",
    "leant", "leapt", "ledge", "leech", "leery", "lefty", "legit",
    "lento", "leper", "levee", "lever", "libel", "liege", "lilac",
    "limbo", "limit", "lingo", "lipid", "lithe", "livid", "llama",
    "loamy", "loath", "lobby", "local", "locus", "lodge", "lofty",
    "loopy", "lorry", "lousy", "lover", "lowly", "loyal", "lucid",
    "lumen", "lumpy", "lunar", "lunge", "lupus", "lurch", "lurid",
    "lusty", "lying", "lyric", "macaw", "macho", "madam", "madly",
    "mafia", "magma", "maize", "malty", "mamma", "mango", "mangy",
    "mania", "manic", "manly", "manor", "maple", "marry", "marsh",
    "mason", "masse", "matey", "mauve", "maxim", "mealy", "meaty",
    "mecca", "medic", "melee", "melon", "mends", "meowy", "merge",
    "merry", "messy", "metro", "midge", "midst", "milky", "mimic",
    "mince", "miner", "minim", "mirth", "miser", "missy", "moist",
    "molar", "moldy", "mommy", "moody", "moose", "mopey", "moped",
    "morph", "mossy", "motel", "motif", "motto", "moult", "mound",
    "mourn", "mousy", "mover", "mower", "mucky", "mucus", "muddy",
    "mulch", "mummy", "munch", "mural", "murky", "mushy", "musky",
    "musty", "muted", "myrrh", "nanny", "nasal", "nasty", "natal",
    "naval", "navel", "needy", "neigh", "nerdy", "newer", "niche",
    "niece", "nifty", "ninja", "ninny", "ninth", "nomad", "nosey",
    "notch", "nudge", "nutty", "nylon", "nymph", "oaken", "obese",
    "occur", "odder", "oddly", "offal", "olive", "ombre", "omega",
    "onset", "opera", "opine", "opium", "optic", "orbit", "organ",
    "ornate", "ought", "ounce", "ovary", "overt", "ovoid", "owing",
    "oxide", "ozone", "paddy", "pagan", "paler", "palsy", "pansy",
    "papal", "parka", "parry", "parse", "pasta", "paste", "pasty",
    "patch", "patio", "patsy", "patty", "pause", "payee", "payer",
    "peach", "pearl", "pecan", "pedal", "penal", "pence", "penne",
    "penny", "perch", "peril", "perky", "pesky", "pesto", "petal",
    "petty", "phony", "piety", "piggy", "pinch", "piney", "pinky",
    "pinto", "piper", "pique", "pixel", "pixie", "pizza", "plaid",
    "plait", "plank", "plaza", "plead", "pleat", "plied", "plier",
    "pluck", "plumb", "plume", "plump", "plunk", "plush", "poesy",
    "poker", "polar", "polka", "polyp", "pooch", "poppy", "porch",
    "poser", "posit", "posse", "pouch", "pouty", "preen", "prick",
    "pricy", "primo", "prism", "privy", "probe", "prone", "prong",
    "prose", "proxy", "prune", "psalm", "pubic", "pudgy", "puffy",
    "pulpy", "pulse", "punch", "pupal", "pupil", "puppy", "puree",
    "purer", "purge", "purse", "pushy", "putty", "pygmy", "quack",
    "quail", "qualm", "quark", "quart", "quasi", "quell", "quill",
    "quilt", "quirk", "quota", "rabbi", "rabid", "racer", "radar",
    "rally", "ramen", "ranch", "randy", "rarer", "raspy", "ratty",
    "raven", "rayon", "razor", "reedy", "reign", "reins", "relay",
    "relic", "remit", "renal", "renew", "repel", "resin", "retch",
    "retro", "retry", "reuse", "revel", "revue", "rhino", "rhyme",
    "rinse", "ripen", "riper", "risen", "riser", "risky", "ritzy",
    "roach", "roast", "robin", "robust", "rocky", "rodeo", "rogue",
    "roomy", "roost", "rotor", "rouge", "rouse", "rowdy", "rower",
    "rugby", "ruler", "rumba", "rumor", "runny", "runic", "rusty",
    "sadly", "safer", "saint", "salad", "sally", "salon", "salsa",
    "salty", "salve", "salvo", "sandy", "saner", "sappy", "sassy",
    "satin", "satyr", "sauce", "saucy", "sauna", "saute", "savor",
    "savoy", "savvy", "scald", "scalp", "scaly", "scamp", "scant",
    "scare", "scarf", "scary", "scoff", "scold", "scone", "scoop",
    "scorn", "scour", "scout", "scowl", "scram", "scrap", "scree",
    "screw", "scrub", "scrum", "scuba", "sedan", "seedy", "segue",
    "seize", "semen", "sepia", "serif", "serum", "sewer", "shack",
    "shaft", "shaky", "shalt", "shard", "shawl", "shear", "sheen",
    "sheep", "sheer", "sheik", "sherd", "shied", "shiny", "shire",
    "shirk", "shoal", "shone", "shook", "shore", "shorn", "shout",
    "shove", "shrew", "shrub", "shrug", "shuck", "shunt", "shush",
    "shyly", "siege", "sieve", "silky", "silts", "sinew", "singe",
    "siren", "sissy", "skate", "skier", "skiff", "skimp", "skirt",
    "skulk", "skull", "skunk", "slain", "slang", "slant", "slash",
    "slate", "slays", "sleek", "sleet", "slept", "slimy", "sling",
    "slink", "sloop", "slope", "slosh", "sloth", "slump", "slung",
    "slunk", "slurp", "slush", "slyly", "smack", "smash", "smear",
    "smell", "smelt", "smirk", "smite", "smith", "smock", "smoky",
    "smote", "snack", "snail", "snare", "snarl", "sneak", "sneer",
    "snide", "sniff", "snipe", "snoop", "snore", "snort", "snout",
    "snowy", "snuck", "snuff", "soapy", "sober", "soggy", "solo",
    "sonar", "sonic", "sooth", "sooty", "sower", "spade", "spank",
    "spawn", "spelt", "spicy", "spied", "spiel", "spike", "spiky",
    "spill", "spilt", "spire", "spite", "splat", "spoil", "spoof",
    "spool", "spoon", "spore", "spout", "spray", "spree", "sprig",
    "spunk", "spurn", "spurt", "squad", "squat", "squib", "stack",
    "staid", "stain", "stair", "stalk", "stall", "stamp", "stank",
    "stash", "static", "stave", "stead", "stealth", "stein", "stern",
    "stew", "stiff", "stilt", "sting", "stingy", "stink", "stint",
    "stoic", "stoke", "stole", "stomp", "stony", "stool", "stoop",
    "stork", "stout", "stove", "stowed", "strap", "straw", "stray",
    "strut", "stump", "stung", "stunk", "stunt", "suave", "sulky",
    "sully", "sumac", "sunny", "surer", "surge", "surly", "sushi",
    "swami", "swamp", "swarm", "swash", "swath", "swear", "sweat",
    "swell", "swept", "swift", "swill", "swine", "swing", "swirl",
    "swish", "swoon", "swoop", "sword", "swore", "sworn", "swung",
    "synod", "syrup", "tabby", "taboo", "tacit", "tacky", "taffy",
    "taint", "tally", "talon", "tamer", "tango", "tangy", "taper",
    "tapir", "tardy", "tarot", "tatty", "taunt", "tawny", "tease",
    "tempo", "tenet", "tenor", "tense", "tenth", "tepee", "tepid",
    "terra", "terse", "testy", "thong", "thorn", "tibia", "tidal",
    "tilde", "timer", "timid", "tipsy", "titan", "tithe", "toast",
    "today", "toddy", "toffy", "toile", "tonal", "tonga", "tonic",
    "tooth", "topaz", "torch", "torso", "torus", "totem", "toxic",
    "toxin", "trace", "tract", "trail", "trait", "tramp", "trash",
    "trawl", "tread", "treed", "trice", "tripe", "trite", "troll",
    "troop", "trope", "trout", "trove", "truce", "trump", "trunk",
    "truss", "tryst", "tubal", "tuber", "tulip", "tulle", "tumor",
    "tunic", "turbo", "tutor", "twang", "tweak", "tweed", "tweet",
    "twine", "twirl", "twist", "twixt", "tying", "udder", "ulcer",
    "ultra", "umbra", "unfed", "unfit", "unify", "unlit", "unmet",
    "unset", "untie", "unwed", "unzip", "usher", "usurp", "utile",
    "utter", "vague", "valet", "valor", "valve", "vapid", "vapor",
    "vault", "vaunt", "vegan", "venom", "venue", "verge", "verse",
    "verso", "verve", "vicar", "vigil", "vigor", "villa", "vinyl",
    "viola", "viper", "viral", "visor", "vista", "vixen", "vocal",
    "vodka", "vogue", "voila", "vomit", "voter", "vouch", "vowel",
    "vying", "wacky", "wafer", "wager", "wagon", "waist", "waive",
    "waltz", "warty", "washy", "watts", "weary", "weave", "wedge",
    "weedy", "weigh", "weird", "welch", "welsh", "wench", "whack",
    "whale", "wharf", "wheat", "whelp", "whiff", "whine", "whiny",
    "whirl", "whisk", "whoop", "wider", "widow", "width", "wield",
    "wimpy", "wince", "winch", "windy", "wiser", "wispy", "witch",
    "witty", "woken", "wooer", "woody", "wooer", "woozy", "wordy",
    "world", "worms", "wordy", "wrack", "wrath", "wreak", "wreck",
    "wrest", "wring", "wrist", "wrung", "wryly", "yacht", "yearn",
    "yeast", "yoked", "yokel", "yolks", "young", "yucca", "yummy",
    "zebra", "zesty", "zonal",
)
"""Common words that are valid guesses but intentionally not answers."""


def build() -> tuple[str, ...]:
    """Merge every source into a sorted, deduplicated allowed list.

    Returns:
        Sorted 5-letter words covering all answers plus the extras.

    Raises:
        SystemExit: If ``data/answers.txt`` is missing.
    """
    if not ANSWERS_PATH.exists():
        raise SystemExit(f"error: {ANSWERS_PATH} not found")

    words: set[str] = set()
    for source in (
        ANSWERS_PATH.read_text(encoding="utf-8").splitlines(),
        fallback_words(),
        EXTRA_GUESSES,
    ):
        for raw in source:
            word = normalize(raw)
            if word is not None:
                words.add(word)
    return tuple(sorted(words))


def main() -> int:
    """Write the merged allowed-guesses file.

    Returns:
        ``0`` on success.
    """
    words = build()
    header = (
        "# Allowed guesses for the Wordle clone.\n"
        "# Generated by tools/build_allowed.py - do not edit by hand.\n"
        "# Must remain a superset of data/answers.txt.\n"
    )
    ALLOWED_PATH.write_text(header + "\n".join(words) + "\n", encoding="utf-8")
    print(f"wrote {len(words)} words to {ALLOWED_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
