"""
lexicon.py – the vocabulary of the Prompt Enhancement Engine.

Every phrase that can end up in a Wan prompt lives here, so prompts stay short, consistent and
reviewable. Placeholders:
    {S}    subject noun phrase   "The man" / "The same man"
    {pos}  possessive            his / her / their
    {obj}  object pronoun        him / her / them
    {loc}  location phrase with a leading space, or ""   " along the road"
Primary phrases are finite third-person-singular verb phrases ("starts walking ...").
Supporting phrases are participial phrases ("holding his smartphone ...") so no pronoun-verb
agreement is ever needed ("they scrolls").
`cost` is a rough number of seconds the movement needs; the simplifier uses it to keep each
clip doable in ~5 seconds.
"""

# ── Primary actions ───────────────────────────────────────────────────────────
# kind: locomotion | stationary | talking | seated | dance
# solo_arc: phases for the five clips when there is no supporting action
# support_arc: phases when a supporting action shares the clips

PRIMARY_ACTIONS: dict[str, dict] = {
    "walk": {
        "kind": "locomotion",
        "patterns": [r"\bwalk\w*", r"\bstroll\w*", r"\bwander\w*", r"\bstride\w*", r"\bstep\w* forward"],
        "phrases": {
            "start":    ("starts walking naturally{loc}, arms swinging gently with each step", 1.5),
            "continue": ("keeps walking{loc} with a steady, relaxed stride", 1.0),
            "stride":   ("walks{loc} with confident steps, the outfit moving naturally", 1.0),
            "slow":     ("slows the pace slightly while walking{loc}", 1.5),
            "stop":     ("slows down and stops naturally{loc}", 2.0),
            "resume":   ("resumes walking confidently{loc}", 1.5),
        },
        "solo_arc": ["start", "continue", "stride", "slow", "resume"],
        "support_arc": ["start", "continue", "slow", "stop", "resume"],
        "persistent_arc": ["start", "continue", "stride", "slow", "resume"],
    },
    "jog": {
        "kind": "locomotion",
        "patterns": [r"\bjog\w*"],
        "phrases": {
            "start":    ("starts jogging{loc} at an easy pace", 1.5),
            "continue": ("keeps jogging{loc} with a steady rhythm", 1.0),
            "stride":   ("jogs{loc} with light, even steps", 1.0),
            "slow":     ("eases into a slower jog{loc}", 1.5),
            "stop":     ("slows to a walk and stops{loc}", 2.5),
            "resume":   ("starts jogging again{loc}", 1.5),
        },
        "solo_arc": ["start", "continue", "stride", "slow", "resume"],
        "support_arc": ["start", "continue", "slow", "stop", "resume"],
        "persistent_arc": ["start", "continue", "stride", "slow", "resume"],
    },
    "run": {
        "kind": "locomotion",
        "patterns": [r"\brun\b", r"\bruns\b", r"\brunning\b", r"\bsprint\w*", r"\bdash\w*"],
        "phrases": {
            "start":    ("starts running{loc} with an energetic stride", 1.5),
            "continue": ("keeps running{loc} at a steady speed", 1.0),
            "stride":   ("runs{loc} with powerful, natural strides", 1.0),
            "slow":     ("eases into a slower run{loc}", 1.5),
            "stop":     ("slows to a walk and stops{loc}", 2.5),
            "resume":   ("starts running again{loc}", 1.5),
        },
        "solo_arc": ["start", "continue", "stride", "slow", "resume"],
        "support_arc": ["start", "continue", "slow", "stop", "resume"],
        "persistent_arc": ["start", "continue", "stride", "slow", "resume"],
    },
    "stand": {
        "kind": "stationary",
        "patterns": [r"\bstand\w*", r"\bwait\w*", r"\bstay\w* still"],
        "phrases": {
            "start":     ("stands naturally{loc}, shifting weight slightly", 1.0),
            "continue":  ("stands relaxed{loc}, breathing calmly", 0.5),
            "turn":      ("turns slightly to one side, showing the outfit", 2.0),
            "glance":    ("looks toward the viewer with a relaxed expression", 1.0),
            "turn_back": ("turns back to face the viewer", 1.5),
            "close":     ("stands confidently{loc}, facing the viewer", 0.5),
        },
        "solo_arc": ["start", "turn", "glance", "turn_back", "close"],
        "support_arc": ["start", "continue", "continue", "continue", "close"],
        "persistent_arc": ["start", "continue", "turn", "turn_back", "close"],
    },
    "pose": {
        "kind": "stationary",
        "patterns": [r"\bpos(e|es|ing)\b", r"\bmodel(s|ing|ling)?\b", r"\bshow\w* (off )?(the |his |her |their )?([\w-]+ )?(outfit|clothes|look|dress|shirt|t-shirt|suit|jacket|kurta)\b",
                     r"\bshowcas\w*", r"\bpresent\w* (the |his |her )?(outfit|look)"],
        "phrases": {
            "start":     ("poses naturally{loc}, showing the full outfit", 1.0),
            "continue":  ("holds a relaxed pose{loc}", 0.5),
            "turn":      ("turns slowly to show the side of the outfit", 2.0),
            "turn_back": ("turns back toward the viewer", 1.5),
            "glance":    ("holds a relaxed pose, looking at the viewer", 1.0),
            "close":     ("strikes a confident final pose", 1.0),
        },
        "solo_arc": ["start", "turn", "turn_back", "glance", "close"],
        "support_arc": ["start", "continue", "continue", "continue", "close"],
        "persistent_arc": ["start", "turn", "turn_back", "continue", "close"],
    },
    "sit": {
        "kind": "seated",
        "patterns": [r"\bsit\b", r"\bsits\b", r"\bsitting\b", r"\bseated\b", r"\bsat\b"],
        "phrases": {
            # "start" begins from the standing reference; the other phases continue from the last
            # frame of the "start" clip (scene_planner sets start_from), so they only say "stays seated".
            "start":    ("bends {pos} knees and sits down naturally{loc}", 2.5),
            "continue": ("stays seated comfortably{loc}, relaxed", 1.0),
            "glance":   ("stays seated{loc}, looking ahead calmly", 0.5),
            "shift":    ("stays seated{loc}, shifting posture slightly", 1.5),
            "close":    ("stays seated{loc}, turning to face the viewer with confidence", 1.0),
        },
        "solo_arc": ["start", "continue", "glance", "shift", "close"],
        "support_arc": ["start", "continue", "continue", "continue", "close"],
        "persistent_arc": ["start", "continue", "glance", "shift", "close"],
    },
    "dance": {
        "kind": "dance",
        "patterns": [r"\bdanc\w*", r"\bgroov\w*"],
        "phrases": {
            "start":    ("starts dancing{loc} with simple, rhythmic steps", 1.5),
            "continue": ("keeps dancing with smooth, natural movements", 1.0),
            "turn":     ("does a slow, graceful turn while dancing", 2.0),
            "groove":   ("dances with relaxed, flowing arm movements", 1.0),
            "close":    ("finishes the dance in a confident pose", 1.5),
        },
        "solo_arc": ["start", "continue", "turn", "groove", "close"],
        "support_arc": ["start", "continue", "groove", "continue", "close"],
        "persistent_arc": ["start", "continue", "turn", "groove", "close"],
    },
    # Talking to the viewer: advertising, presenting, explaining. {topic} is what the hand points at.
    "present": {
        "kind": "talking",
        "patterns": [],      # found through SUPPORTING_ACTIONS["present"], see action_understanding
        "phrases": {
            "start":    ("stands in place, looks at the viewer and talks with a friendly smile", 1.5),
            "continue": ("stands in place and talks to the viewer, explaining with small, natural hand gestures", 1.5),
            "point":    ("stands in place and talks to the viewer while gesturing with one open hand toward {topic}", 2.0),
            "nod":      ("stands in place and talks to the viewer, nodding slightly with a confident expression", 1.5),
            "close":    ("stands in place, finishes speaking and smiles confidently at the viewer", 1.5),
        },
        "solo_arc": ["start", "continue", "point", "nod", "close"],
        "support_arc": ["start", "continue", "point", "nod", "close"],
        "persistent_arc": ["start", "continue", "point", "nod", "close"],
    },
    # Any other action the user wrote ("jumping with joy", "ties her shoelaces"): {act} is the
    # user's own verb phrase, used as written. It has no patterns; action_understanding picks it
    # when nothing above matches.
    "custom": {
        "kind": "stationary",
        "patterns": [],
        "phrases": {
            "start":   ("{act}", 2.0),
            "natural": ("{act}, with relaxed, natural movement", 2.0),
            "outfit":  ("{act}, the outfit moving naturally", 2.0),
            "easy":    ("{act}, at an easy, unhurried pace", 2.0),
            "close":   ("{act}, ending with a confident look toward the viewer", 2.5),
        },
        "solo_arc": ["start", "natural", "outfit", "easy", "close"],
        "support_arc": ["start", "natural", "outfit", "easy", "close"],
        "persistent_arc": ["start", "natural", "outfit", "easy", "close"],
    },
}

# What a presenter points at, when the prompt names it. Only things that are in the picture anyway:
# the place behind the character, or the clothes. Anything else ("software", "a car") is not named,
# because the model would have to invent it.
PLACE_TOPICS = (r"building|house|villa|home|tower|plaza|apartments?|flats?|office|shop|store|mall|showroom|market|"
                r"hotel|restaurant|cafe|school|college|university|campus|hospital|clinic|factory|farmhouse|"
                r"park|garden|gym|mosque|stadium|museum")
OUTFIT_TOPICS = (r"t-shirt|shirt|dress|suit|jacket|coat|hoodie|kurta|shalwar kameez|kameez|saree|sari|abaya|"
                 r"trousers|jeans|sweater|outfit|clothes|clothing|uniform")

# Used when no action is recognised at all: a neutral, ad-friendly interpretation (never an invented activity).
DEFAULT_PRIMARY = "pose"

# Where the character sits. Open ground is always called "the ground" (the image shows which ground);
# a seat is named so the model uses the one in the picture.
GROUND_WORDS = {"ground", "floor", "grass", "lawn", "sand", "pavement", "sidewalk", "footpath", "carpet",
                "rug", "snow", "dirt", "road", "street", "path", "walkway", "trail", "field", "beach",
                "park", "garden", "bridge", "campus"}
SEAT_WORDS = {"chair", "bench", "sofa", "couch", "stool", "armchair", "steps", "stairs", "staircase",
              "wall", "rock", "swing", "bed", "ledge", "log", "seat"}
# Nouns that follow a preposition but are not a place ("looks at the viewer", "talks on the phone").
NOT_A_PLACE = {"phone", "smartphone", "mobile", "camera", "call", "book", "cup", "coffee", "tea", "bag",
               "bags", "hand", "hands", "air", "way", "outfit", "moment", "music", "screen", "viewer",
               "lens", "umbrella", "pocket", "ear", "side", "time", "rhythm", "beat", "face", "mirror"}


# ── Supporting actions ────────────────────────────────────────────────────────
# Checked in order: the first match wins (phone_call before phone_check).
# schedule: supporting phase per clip ("none" = clip has no supporting action)
# compatible: primary actions it can be combined with in a 5-second clip
# persistent: an object state that lasts all clips (uses the primary's persistent_arc)

SUPPORTING_ACTIONS: dict[str, dict] = {
    "phone_call": {
        "object": "phone",
        "patterns": [r"\btalk\w* on (the |his |her |their |a )?(mobile |cell )?phone", r"\bphone call\b",
                     r"\bon a call\b", r"\bcall(s|ing)? (someone|a friend|his|her|their)\b",
                     r"\bspeak\w* on (the |his |her |their )?phone", r"\bon the phone\b"],
        "phrases": {
            "begin":   ("raising {pos} phone to {pos} ear", 1.5),
            "engaged": ("talking on the phone naturally", 0.5),
            "focus":   ("listening on the call and nodding slightly", 0.5),
            "end":     ("ending the call and lowering the phone", 1.5),
        },
        "schedule": ["begin", "engaged", "focus", "end", "none"],
        "compatible": ["walk", "jog", "stand", "pose", "sit"],
        "persistent": False,
    },
    "phone_check": {
        "object": "smartphone",
        "patterns": [r"\b(watch|check|look|scroll|text|read|brows|us|stare|glanc)\w*\b[^.,;]{0,25}\b(phone|smartphone|mobile|cellphone|cell phone)\b",
                     r"\b(phone|smartphone|mobile)\b[^.,;]{0,15}\b(screen|in (his|her|their) hand)"],
        "phrases": {
            "begin":   ("holding {pos} smartphone in one hand", 0.5),
            "engaged": ("looking down at {pos} smartphone and scrolling with {pos} thumb", 1.0),
            "focus":   ("focused on the phone screen", 0.5),
            "end":     ("putting the smartphone into {pos} pocket", 2.0),
        },
        "schedule": ["begin", "engaged", "focus", "end", "none"],
        "compatible": ["walk", "stand", "pose", "sit"],
        "persistent": False,
    },
    "coffee": {
        "object": "coffee cup",
        "patterns": [r"\b(drink|sip|hold|carr)\w*\b[^.,;]{0,20}\b(coffee|cup|tea|latte|drink)\b"],
        "phrases": {
            "begin":   ("holding a cup of coffee", 0.5),
            "engaged": ("taking a slow sip of coffee", 1.5),
        },
        "schedule": ["begin", "engaged", "begin", "engaged", "begin"],
        "compatible": ["walk", "stand", "pose", "sit"],
        "persistent": True,
    },
    "bags": {
        "object": "shopping bags",
        "patterns": [r"\b(carr|hold)\w*\b[^.,;]{0,20}\b(shopping )?bags?\b", r"\bshopping bags?\b"],
        "phrases": {
            "begin":   ("carrying shopping bags in one hand", 0.5),
            "engaged": ("glancing briefly at the shopping bags", 1.0),
        },
        "schedule": ["begin", "begin", "engaged", "begin", "begin"],
        "compatible": ["walk", "stand", "pose"],
        "persistent": True,
    },
    "book": {
        "object": "book",
        "patterns": [r"\bread\w*\b[^.,;]{0,15}\b(book|novel|magazine)\b", r"\b(book|novel)\b in (his|her|their) hand"],
        "phrases": {
            "begin":   ("holding an open book", 0.5),
            "engaged": ("reading the book attentively", 0.5),
            "focus":   ("turning a page of the book", 1.5),
            "end":     ("closing the book", 1.5),
        },
        "schedule": ["begin", "engaged", "focus", "end", "none"],
        "compatible": ["walk", "stand", "sit"],
        "persistent": False,
    },
    "umbrella": {
        "object": "umbrella",
        "patterns": [r"\bumbrella\b"],
        "phrases": {
            "begin":   ("holding an open umbrella", 0.5),
            "engaged": ("tilting the umbrella slightly", 1.0),
        },
        "schedule": ["begin", "begin", "engaged", "begin", "begin"],
        "compatible": ["walk", "stand", "pose"],
        "persistent": True,
    },
    "music": {
        "object": None,
        "patterns": [r"\blisten\w* to music\b", r"\bheadphones?\b", r"\bearphones?\b", r"\bearbuds?\b"],
        "phrases": {"engaged": ("nodding slightly to the rhythm of music", 0.5)},
        "schedule": ["engaged", "engaged", "none", "engaged", "none"],
        "compatible": ["walk", "jog", "run", "stand", "pose", "sit", "dance"],
        "persistent": False,
    },
    # Advertising / talking to the viewer. On its own it becomes the primary action "present"; with
    # another action ("walks while advertising ...") it is what the character does meanwhile.
    "present": {
        "object": None,
        "patterns": [
            r"\badvert[iy]+[sz]e?(s|d|ing)?\b", r"\bpromot(e|es|ing)\b", r"\bmarketing\b", r"\bsell(s|ing)?\b",
            r"\bpresent(s|ing)?\b(?! (the |his |her |their )?(outfit|look|clothes))", r"\bintroduc(e|es|ing)\b",
            r"\bexplain(s|ing)?\b", r"\bdescrib(e|es|ing)\b", r"\btel+(s|ing)?\b", r"\bannounc(e|es|ing)\b",
            r"\bdemonstrat(e|es|ing)\b", r"\brecommend(s|ing)?\b", r"\btalk(s|ing)?\b", r"\bspeak(s|ing)?\b",
        ],
        "phrases": {
            "begin":   ("looking at the viewer and talking", 1.0),
            "engaged": ("talking to the viewer and gesturing with one hand", 1.0),
            "focus":   ("explaining to the viewer with a confident smile", 1.0),
            "end":     ("ending the talk with a friendly smile", 1.0),
        },
        "schedule": ["begin", "engaged", "focus", "engaged", "end"],
        "compatible": ["walk", "stand", "pose", "sit"],
        "persistent": False,
    },
    "look_around": {
        "object": None,
        "patterns": [r"\blook\w* around\b", r"\bglanc\w* around\b", r"\badmir\w* (the )?(view|scenery|surroundings|city)",
                     r"\bsightsee\w*", r"\btak\w* in the (view|scenery)"],
        "phrases": {
            "engaged": ("looking around at the surroundings", 1.0),
            "focus":   ("glancing to one side with curiosity", 1.0),
        },
        "schedule": ["none", "engaged", "focus", "none", "none"],
        "compatible": ["walk", "stand", "pose", "sit"],
        "persistent": False,
    },
    "wave": {
        "object": None,
        "patterns": [r"\bwav(e|es|ing)\b"],
        "phrases": {"engaged": ("waving at the viewer with a friendly smile", 1.5)},
        "schedule": ["none", "engaged", "none", "engaged", "none"],
        "compatible": ["walk", "stand", "pose", "sit"],
        "persistent": False,
    },
    "smile": {
        "object": None,
        "patterns": [r"\bsmil\w*", r"\blaugh\w*"],
        "phrases": {"engaged": ("smiling naturally", 0.5)},
        "schedule": ["engaged", "none", "engaged", "none", "engaged"],
        "compatible": ["walk", "jog", "run", "stand", "pose", "sit", "dance"],
        "persistent": False,
    },
}

# ── Things the enhancer must never ask for (they would change the character) ──
# _CLAUSE_TAIL: up to three following words, stopping at a conjunction, so
# "takes off his jacket and dances" keeps "dances" and "wearing a new hat walks" keeps "walks".
_CLAUSE_TAIL = r"(?:\s+(?!(?:and|then|while|before|after|walk\w*|run\w*|jog\w*|danc\w*|sit\w*|stand\w*|pos\w*)\b)\w+){0,3}"
APPEARANCE_CHANGE_PATTERNS = [
    r"\b(take|takes|taking|took) off\b" + _CLAUSE_TAIL,
    r"\bremov\w* (his|her|their|the) (jacket|shirt|coat|hat|cap|glasses|sunglasses|shoes|clothes|scarf|tie)\b",
    r"\bput\w* on (a |an |his |her |their |the )?(jacket|coat|hat|cap|glasses|sunglasses|scarf|shirt|hoodie|tie|shoes)\b",
    r"\bchang\w* (his |her |their )?(clothes|outfit|shirt|dress)\b",
    r"\bchang\w* into\b" + _CLAUSE_TAIL,
    r"\b(dye|dyes|dyed|cut|cuts) (his|her|their) hair\b",
    r"\b(wear|wears|wearing) (a |an )?(different|new|another)\b" + _CLAUSE_TAIL,
    r"\bswap\w* (outfit|clothes)\b",
]
DISALLOWED_PATTERNS = [r"\b(undress\w*|naked|nude|strip\w*)\b"]

# ── Locations (used to pick a preset and to keep prompts away from other places) ──
# noun -> (preset id, locomotion preposition, stationary preposition)
LOCATIONS: dict[str, tuple[str, str, str]] = {
    "road": ("road", "along", "on"), "street": ("city_street", "along", "on"),
    "sidewalk": ("city_street", "along", "on"), "pavement": ("city_street", "along", "on"),
    "city": ("city_street", "through", "in"), "downtown": ("city_street", "through", "in"),
    "path": ("park", "along", "on"), "walkway": ("park", "along", "on"), "trail": ("park", "along", "on"),
    "park": ("park", "through", "in"), "garden": ("park", "through", "in"),
    "forest": ("park", "through", "in"), "field": ("park", "across", "in"),
    "campus": ("campus_path", "across", "on"), "university": ("campus_path", "across", "at"),
    "college": ("campus_path", "across", "at"),
    "mall": ("mall_entrance", "through", "at"), "shop": ("mall_entrance", "past", "at"),
    "store": ("mall_entrance", "past", "at"), "market": ("city_street", "through", "in"),
    "studio": ("studio", "across", "in"), "office": ("studio", "across", "in"),
    "room": ("studio", "across", "in"), "beach": ("", "along", "on"), "bridge": ("", "across", "on"),
    "station": ("", "through", "at"), "cafe": ("", "past", "outside"), "street market": ("city_street", "through", "in"),
}

# ── Framing per action kind (one shot per clip, clip order) ───────────────────
# The camera never moves. The video model gets ONE picture as input; a moving camera makes it invent
# new surroundings, and with few sampling steps the old and new picture overlap (buildings and people
# look doubled or transparent). Variety comes from the framing instead: ad_jobs crops the reference
# frame of each clip to the shot named here (scenes.SHOTS), so the first frame already has it.
SHOT_PLANS: dict[str, list[str]] = {
    "locomotion": ["wide", "full", "knee", "full", "wide"],
    "stationary": ["wide", "knee", "waist", "full", "wide"],
    "walk_talk":  ["full", "knee", "full", "knee", "full"],    # close enough to see the face speak; a waist-up walk melts
    "talking":    ["knee", "waist", "full", "waist", "knee"],
    "seated":     ["wide", "wide", "wide", "wide", "wide"],
    "dance":      ["wide", "full", "wide", "full", "wide"],
}
# The words "camera" and "tripod" are never used in a prompt: the model then paints them into the scene.
CAMERA_SHOTS: dict[str, str] = {
    "wide":  "Static wide full-body shot with fixed framing.",
    "full":  "Static full-body shot with fixed framing.",
    "knee":  "Static knee-up shot with fixed framing.",
    "waist": "Static waist-up shot with fixed framing.",
    "close": "Static close shot of the face and shoulders with fixed framing.",
    "hold":  "Static shot with fixed framing.",   # continues from another clip
}

# Camera wishes the user may write. A shot name replaces the framing of clips 2 and 5; None means the
# wish needs a moving camera or a view the reference picture does not show, so it is left out.
CAMERA_HINTS: list[tuple[str, object]] = [
    (r"\bclose[- ]?up\b", "close"),
    (r"\bfrom behind\b|\bbehind (him|her|them)\b|\bside view\b|\bfrom the side\b|\blow[- ]angle\b|"
     r"\bdrone\b|\baerial\b|\bfrom above\b|\bzoom\w*\b|\bcamera (moves|pans|follows|circles|rotates)\b", None),
]

# ── Environmental movement ────────────────────────────────────────────────────
# Only movement the model can add without repainting the scene. Moving clouds, changing light and
# traffic made it paint clouds over the buildings or fade the picture, so those stay still.
AMBIENT_MOTIONS: dict[str, str] = {
    "trees":   "Leaves on the trees sway very gently.",
    "grass":   "Grass and plants move softly.",
    "water":   "The water ripples gently.",
}

# ── Negative prompt (sent through the provider's negative_prompt parameter) ───
BASE_NEGATIVE = ("overexposed, static, blurred details, subtitles, painting, gray cast, worst quality, low quality, "
                 "JPEG artifacts, deformed anatomy, extra limbs, fused fingers, cluttered background, frozen frame")
CONSISTENCY_NEGATIVE = ("different person, face change, identity change, different hairstyle, different clothes, "
                        "outfit change, clothing color change, extra people, morphing, flickering, distorted face, "
                        "deformed hands")
UPLOADED_BG_NEGATIVE = "different background, scene change, new location, background replacement"
