"""
Dimension Registry — Pluggable dimension system.

Each dimension is a class that:
1. Has a name and description
2. Knows how to generate a Groq prompt for classification
3. Has an optional keyword-based validator for sanity checking
4. Can be added/removed without touching the rest of the codebase

Adding a new dimension:
1. Create a class below subclassing BaseDimension
2. Add an instance to DIMENSION_REGISTRY
3. Run `mdc db init` to seed it into the database
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class DimensionResult:
    """Result from a dimension analysis."""

    score: float
    confidence: float | None = None
    metadata: dict | None = None


class BaseDimension(ABC):
    """Base class for all MDC dimensions."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Machine name, e.g., 'certainty_collapse'"""
        ...

    @property
    @abstractmethod
    def display_name(self) -> str:
        """Human name, e.g., 'Certainty Collapse'"""
        ...

    @property
    @abstractmethod
    def description(self) -> str:
        """What this dimension detects."""
        ...

    @property
    def score_range(self) -> tuple[float, float]:
        """Min/max score. Override if not -1 to 1."""
        return (-1.0, 1.0)

    @abstractmethod
    def groq_prompt_fragment(self) -> str:
        """
        Return the portion of the Groq prompt that describes this dimension.
        Include examples and calibration guidance.
        """
        ...

    def keyword_validate(self, text: str, groq_score: float) -> dict | None:
        """
        Optional keyword-based sanity check.
        Returns None if no red flags, or a dict describing the discrepancy.
        """
        return None


# ============================================================
# ORIGINAL 7 DIMENSIONS (rewritten with rich prompts)
# ============================================================


class CertaintyCollapse(BaseDimension):
    name = "certainty_collapse"
    display_name = "Certainty Collapse"
    description = (
        "Measures shift from uncertain to certain language. When crowds shift from "
        "'if' to 'when', they've unconsciously decided something is happening."
    )

    UNCERTAINTY_WORDS = {
        "if", "maybe", "possibly", "perhaps", "could", "might",
        "uncertain", "unclear", "unsure", "probably", "likely",
    }
    CERTAINTY_WORDS = {
        "when", "will", "definitely", "certainly", "already",
        "must", "always", "never", "confirmed", "proven",
        "guaranteed", "surely", "absolutely",
    }

    def groq_prompt_fragment(self) -> str:
        return """certainty_collapse: How certain vs. uncertain is the author?
  -1.0 = maximum hedging/doubt ("maybe if things work out, it could possibly improve")
  -0.5 = mild uncertainty ("probably fine, but who knows")
   0.0 = neutral, factual, or no certainty markers
  +0.5 = confident ("this will happen, it's clear")
  +1.0 = absolute conviction ("it's guaranteed, already inevitable, no question")
  Examples from Reddit:
    "lol this might go up who knows" → -0.4
    "Bitcoin will hit 100k by March, guaranteed" → +0.9
    "Company announces new product" → 0.0
    "There's no way this doesn't crash" → +0.7 (certain about negative outcome)"""

    def keyword_validate(self, text: str, groq_score: float) -> dict | None:
        words = set(text.lower().split())
        uncertain = len(words & self.UNCERTAINTY_WORDS)
        certain = len(words & self.CERTAINTY_WORDS)
        if groq_score > 0.5 and uncertain > certain * 2:
            return {"flag": "groq_certain_but_keywords_uncertain", "uncertain": uncertain, "certain": certain}
        if groq_score < -0.5 and certain > uncertain * 2:
            return {"flag": "groq_uncertain_but_keywords_certain", "uncertain": uncertain, "certain": certain}
        return None


class PronounFlip(BaseDimension):
    name = "pronoun_flip"
    display_name = "Pronoun Flip"
    description = (
        "Measures whether language is framed individually or collectively. "
        "When 'they should fix this' becomes 'we need to act', people feel personally affected."
    )

    def groq_prompt_fragment(self) -> str:
        return """pronoun_flip: Is the author speaking individually or collectively?
  -1.0 = purely individual framing ("I think", "my portfolio", "me personally")
  -0.5 = mostly individual with some general ("I think most people feel...")
   0.0 = balanced, neutral, or third-person reporting
  +0.5 = collective framing ("we need to", "our community", "everyone is seeing")
  +1.0 = strong tribal/collective identity ("we're all in this together", "they did this to us")
  Examples from Reddit:
    "My portfolio is down 40%" → -0.7
    "The Fed raised rates" → 0.0
    "We're all gonna make it" → +0.8
    "They keep screwing us over" → +0.6 (collective victim framing)"""


class EmotionalValence(BaseDimension):
    name = "emotional_valence"
    display_name = "Emotional Valence"
    description = (
        "Measures emotional tone, distinguishing between types of negative emotion "
        "(fear vs. anger vs. resignation) and types of positive (hope vs. mania vs. relief)."
    )

    def groq_prompt_fragment(self) -> str:
        return """emotional_valence: What is the emotional tone? Go beyond simple positive/negative.
  -1.0 = intense negative emotion (rage, terror, despair, panic)
  -0.5 = moderate negative (worry, frustration, disappointment, sadness)
   0.0 = neutral, analytical, purely factual
  +0.5 = moderate positive (optimism, satisfaction, amusement, relief)
  +1.0 = intense positive (euphoria, triumph, manic excitement)
  IMPORTANT: Sarcasm and irony should be scored by INTENDED meaning, not surface words.
  "Great, another crash, love this for us" → score the actual despair, not the word "great."
  Examples from Reddit:
    "Fuck this market I'm out" → -0.8
    "Hmm interesting development, worth watching" → +0.1
    "TO THE MOON 🚀🚀🚀" → +0.9
    "I genuinely don't care anymore" → -0.4 (resignation, not anger)"""


class TemporalBleed(BaseDimension):
    name = "temporal_bleed"
    display_name = "Temporal Bleed"
    description = (
        "Detects future events described as if already happened. When people use past tense "
        "for future outcomes, they've mentally accepted the result as inevitable."
    )
    score_range = (0.0, 1.0)

    def groq_prompt_fragment(self) -> str:
        return """temporal_bleed: Does the author treat future/uncertain events as already decided?
  0.0 = normal temporal framing, tenses match reality
  0.3 = slight bleed ("we all know how this ends")
  0.5 = moderate ("this is 2008 all over again" — mapping present to past crisis)
  0.7 = strong ("I already lost everything" when referring to unrealized losses)
  1.0 = extreme ("remember when the grid went down" about a future event)
  Key signals: past tense for future events, treating speculation as memory,
  "we've seen this before" framing, foregone conclusion language.
  Examples from Reddit:
    "Bitcoin might drop to 50k" → 0.0 (normal speculation)
    "This is the top, we all knew it" → 0.5
    "I already sold, this played out exactly like 2021" → 0.6
    "RIP to everyone still holding, it's over" → 0.7"""


class TimeCompression(BaseDimension):
    name = "time_compression"
    display_name = "Time Compression"
    description = (
        "Detects acceleration panic — collective sense that timelines are shortening "
        "and events are happening faster than people can process."
    )
    score_range = (0.0, 1.0)

    def groq_prompt_fragment(self) -> str:
        return """time_compression: Does the author express that events are accelerating beyond normal?
  0.0 = normal pace, no acceleration language
  0.3 = mild ("things are moving pretty fast")
  0.5 = moderate ("can barely keep up with all the news")
  0.7 = strong ("everything is happening at once, it's insane")
  1.0 = extreme acceleration panic ("exponential change, can't process, world is unrecognizable")
  Key signals: "too fast", "can't keep up", overwhelm, information overload,
  timeline compression ("weeks feel like months"), stacking events.
  Examples from Reddit:
    "New iPhone looks decent" → 0.0
    "AI development is wild right now" → 0.3
    "3 major hacks in one week, wtf is happening" → 0.6
    "I literally cannot keep up, every day is a new crisis" → 0.8"""


class SacredProfane(BaseDimension):
    name = "sacred_profane"
    display_name = "Sacred/Profane"
    description = (
        "Detects religious, existential, or apocalyptic language in secular contexts. "
        "When tech forums start saying 'pray' and 'God help us', something feels civilizationally significant. "
        "Nihilistic capitulation ('we're cooked') signals collective surrender."
    )

    def groq_prompt_fragment(self) -> str:
        return """sacred_profane: Is the author using religious/existential language in a secular context?
  -1.0 = deep nihilism/capitulation ("nothing matters, we're cooked, it's all pointless")
  -0.5 = cynical/profane ("this is a joke", "clown world", casual doom)
   0.0 = normal secular language, no existential weight
  +0.5 = mild sacred/reverent ("this is a watershed moment", "historic", "generational")
  +1.0 = full religious/apocalyptic framing ("God help us", "pray", "this is biblical", "end times")
  IMPORTANT: Score based on the weight/gravitas the author assigns, not topic.
  A tech discussion using "pray this deploy works" = mild sacred (+0.3).
  "We are witnessing the death of democracy" in a politics thread = strong sacred (+0.7).
  Examples from Reddit:
    "Earnings beat expectations" → 0.0
    "lmao we're so cooked" → -0.6
    "This is genuinely unprecedented in human history" → +0.6
    "God help us all if this passes" → +0.8"""


class TemporalProximity(BaseDimension):
    name = "temporal_proximity"
    display_name = "Temporal Proximity"
    description = (
        "How imminent does the author feel events are? Measures urgency from "
        "'someday eventually' to 'right now this instant'."
    )
    score_range = (0.0, 1.0)

    def groq_prompt_fragment(self) -> str:
        return """temporal_proximity: How imminent does the author feel the thing they're discussing is?
  0.0 = distant/abstract ("someday", "in the long run", "future generations")
  0.25 = long-term ("next year", "within a few years")
  0.5 = near-term ("next month", "this quarter", "coming weeks")
  0.75 = imminent ("any day now", "this week", "about to")
  1.0 = happening now ("right now", "today", "as we speak", "breaking")
  Score based on the author's FELT urgency, not actual timeline.
  "The recession is coming eventually" → 0.2
  "The recession starts Monday" → 0.9
  Examples from Reddit:
    "AI will change everything someday" → 0.15
    "Earnings next week will be ugly" → 0.6
    "It's happening, check the charts RIGHT NOW" → 0.95"""


# ============================================================
# NEW DIMENSIONS 8-14
# ============================================================


class IronicDetachment(BaseDimension):
    name = "ironic_detachment"
    display_name = "Ironic Detachment"
    description = (
        "Detects sarcasm, irony, and performative indifference masking real anxiety. "
        "'lol everything's fine 🔥' reads as positive to sentiment tools but signals doom. "
        "People retreat into irony when they feel helpless."
    )
    score_range = (0.0, 1.0)

    def groq_prompt_fragment(self) -> str:
        return """ironic_detachment: Is the author using irony/sarcasm to mask genuine emotion?
  0.0 = sincere, straightforward communication (positive OR negative)
  0.3 = light humor/mild sarcasm ("sure, what could go wrong")
  0.5 = clear ironic framing ("oh great, another 'transitory' crisis")
  0.7 = heavy sarcasm masking anxiety ("this is fine 🔥", "love losing money")
  1.0 = full dissociative irony ("lmaooo we're all gonna die anyway who cares")
  Key signals: emoji contradicting tone, "love that for us", "couldn't be better",
  gallows humor, performative apathy, meme language covering genuine distress.
  This is Reddit's PRIMARY coping mechanism — if you're unsure, lean toward detecting it.
  Examples from Reddit:
    "I'm worried about the market" → 0.0 (sincere)
    "Haha I'm in danger" → 0.5
    "Everything is fine, I didn't need that money anyway 🙃" → 0.8
    "Bullish on $ROPE" → 0.9 (dark humor masking despair)"""


class NarrativeConvergence(BaseDimension):
    name = "narrative_convergence"
    display_name = "Narrative Convergence"
    description = (
        "Detects historical analogy and pattern-matching language. When people independently "
        "start saying 'this is just like 2008' or 'this feels like early COVID', the crowd "
        "is converging on a shared narrative about what's coming."
    )
    score_range = (0.0, 1.0)

    def groq_prompt_fragment(self) -> str:
        return """narrative_convergence: Is the author mapping current events to historical patterns?
  0.0 = no historical comparison, discussing present on its own terms
  0.3 = casual comparison ("reminds me a bit of 2020")
  0.5 = explicit analogy ("this is playing out just like the dot-com bubble")
  0.7 = strong pattern-matching ("if you lived through 2008 you recognize this exact setup")
  1.0 = fatalistic historical determinism ("history repeats, this is 1929/2008/COVID all over")
  Key signals: year references, "just like", "reminds me of", "we've seen this before",
  "those who don't learn from history", specific crisis comparisons.
  Examples from Reddit:
    "Market is volatile today" → 0.0
    "Getting 2021 vibes from this rally" → 0.4
    "This is EXACTLY what happened before Lehman collapsed" → 0.8
    "Every empire falls the same way. We're Rome." → 0.9"""


class AgencyReversal(BaseDimension):
    name = "agency_reversal"
    display_name = "Agency Reversal"
    description = (
        "Measures shift from active to passive framing. 'We need to act' → "
        "'Nothing we can do' → 'They did this to us.' Tracks whether people feel "
        "like agents or subjects of events."
    )

    def groq_prompt_fragment(self) -> str:
        return """agency_reversal: Does the author feel like an agent or a victim of events?
  -1.0 = complete helplessness/victimhood ("they did this to us", "we had no choice", "rigged")
  -0.5 = passive/resigned ("nothing we can do", "just have to wait and see")
   0.0 = neutral reporting or balanced framing
  +0.5 = active engagement ("we should", "here's what I'm doing", "time to act")
  +1.0 = full agency/empowerment ("I'm taking control", "we can fix this", "building the solution")
  Key signals: passive voice, blame language, "they/them" as oppressors,
  vs. action verbs, plans, strategies, "I decided to..."
  Examples from Reddit:
    "The Fed is destroying the middle class" → -0.7
    "Market did what it did, we'll see" → -0.2
    "Here's my exit strategy for this scenario" → +0.6
    "Started a community fund to help people affected" → +0.9"""


class TribalBoundaryHardening(BaseDimension):
    name = "tribal_boundary"
    display_name = "Tribal Boundary Hardening"
    description = (
        "Measures in-group/out-group hostility intensity. 'Some people disagree' → "
        "'Those idiots' → 'They're the enemy.' Intensifying tribal language precedes "
        "conflict events and market dislocations."
    )
    score_range = (0.0, 1.0)

    def groq_prompt_fragment(self) -> str:
        return """tribal_boundary: How strongly is the author drawing us-vs-them lines?
  0.0 = no tribal framing, discussing ideas not groups
  0.3 = mild in-group preference ("people like us understand", "the community thinks")
  0.5 = clear out-group criticism ("those people don't get it", "the other side is wrong")
  0.7 = hostile tribalism ("they're destroying everything", dehumanizing language, "enemy")
  1.0 = extreme ("us or them", eliminationist rhetoric, total group vilification)
  Key signals: "they/them" as enemy, name-calling, group stereotyping,
  "real [X] people" gatekeeping, conspiracy framing ("they want you to...").
  Examples from Reddit:
    "The data suggests a downturn" → 0.0
    "Boomers just don't understand crypto" → 0.3
    "The shorts are manipulating everything" → 0.5
    "These corrupt politicians are enemies of the people" → 0.8"""


class EpistemicFracture(BaseDimension):
    name = "epistemic_fracture"
    display_name = "Epistemic Fracture"
    description = (
        "Measures trust in information sources. 'According to reports' → "
        "'Nobody knows what's real' → 'You can't trust anything.' "
        "Collapsing epistemic trust precedes political upheaval."
    )
    score_range = (0.0, 1.0)

    def groq_prompt_fragment(self) -> str:
        return """epistemic_fracture: How much does the author distrust available information?
  0.0 = trusting, cites sources confidently ("studies show", "according to the data")
  0.3 = mild skepticism ("take this with a grain of salt", "if true")
  0.5 = active doubt ("who really knows", "the numbers don't add up")
  0.7 = deep distrust ("they're lying", "the media won't report this", "do your own research")
  1.0 = total epistemic collapse ("nothing is real", "it's all fabricated", "trust no one")
  Key signals: questioning sources, "mainstream media", "they don't want you to know",
  "wake up", conspiratorial framing, rejection of expertise.
  Examples from Reddit:
    "The BLS report shows inflation at 3.2%" → 0.0
    "I'd wait for more data before concluding anything" → 0.2
    "These unemployment numbers are cooked and everyone knows it" → 0.7
    "Every institution is captured, there is no reliable information left" → 0.95"""


class SomaticLanguage(BaseDimension):
    name = "somatic_language"
    display_name = "Somatic Language"
    description = (
        "Detects body/physical metaphors for abstract events. When people say 'this makes me sick' "
        "or 'gut-wrenching', they've moved from intellectual processing to visceral reaction. "
        "This is the 'it got real' signal."
    )
    score_range = (0.0, 1.0)

    def groq_prompt_fragment(self) -> str:
        return """somatic_language: Is the author describing abstract events in physical/body terms?
  0.0 = purely intellectual/analytical framing
  0.3 = light physical metaphor ("hard to swallow", "leaves a bad taste")
  0.5 = moderate body language ("makes my stomach turn", "felt that one")
  0.7 = strong visceral reaction ("physically sick watching this", "can't breathe")
  1.0 = extreme somatic response ("I'm shaking", "threw up", "heart pounding", "numb")
  Key signals: references to stomach, heart, breathing, nausea, pain, tension,
  sleep disruption, appetite changes — when talking about news/markets/events, not health.
  Examples from Reddit:
    "Interesting market dynamics today" → 0.0
    "That earnings report was hard to digest" → 0.2
    "I feel sick looking at my portfolio" → 0.6
    "Haven't slept in 3 days, heart racing every time I check the charts" → 0.9"""


class CountdownInevitability(BaseDimension):
    name = "countdown_inevitability"
    display_name = "Countdown / Inevitability"
    description = (
        "Detects 'locked in' framing — the sense that an outcome is certain and we're "
        "just waiting for it to arrive. Different from temporal proximity (which measures when). "
        "This measures the feeling that the ending is already written."
    )
    score_range = (0.0, 1.0)

    def groq_prompt_fragment(self) -> str:
        return """countdown_inevitability: Does the author treat an outcome as locked in / inevitable?
  0.0 = open/uncertain future, multiple possibilities acknowledged
  0.3 = leaning toward inevitability ("hard to see how this doesn't happen")
  0.5 = probable inevitability ("it's only a matter of time", "the writing is on the wall")
  0.7 = strong inevitability ("everyone knows where this is going", "tick tock")
  1.0 = total fatalism ("it's already decided", "nothing can stop it", "the die is cast")
  Different from certainty_collapse: that measures confidence in ANY direction.
  This measures specifically the sense that a particular outcome is LOCKED IN.
  Different from temporal_proximity: that measures WHEN. This measures WHETHER it's avoidable.
  Examples from Reddit:
    "Could go either way from here" → 0.0
    "The trend is pretty clear at this point" → 0.3
    "We all know how this movie ends" → 0.7
    "This recession is baked in, nothing the Fed does matters now" → 0.9"""


# ============================================================
# Registry
# ============================================================

DIMENSION_REGISTRY: list[BaseDimension] = [
    # Original 7
    CertaintyCollapse(),
    PronounFlip(),
    EmotionalValence(),
    TemporalBleed(),
    TimeCompression(),
    SacredProfane(),
    TemporalProximity(),
    # New dimensions
    IronicDetachment(),
    NarrativeConvergence(),
    AgencyReversal(),
    TribalBoundaryHardening(),
    EpistemicFracture(),
    SomaticLanguage(),
    CountdownInevitability(),
]


def get_dimension(name: str) -> BaseDimension | None:
    """Look up a dimension by machine name."""
    for dim in DIMENSION_REGISTRY:
        if dim.name == name:
            return dim
    return None


def get_all_dimensions() -> list[BaseDimension]:
    """Get all registered dimensions."""
    return DIMENSION_REGISTRY
