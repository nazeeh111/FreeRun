"""A finite, executable, two-instruction language. No evaluation of source strings."""

import math
import statistics
import itertools

DOMAINS = ("coding", "science", "automation")

# Each task requests a small library of independent, two-instruction functions.
# Indices identify DSL opcodes. Labels and paraphrases are part of the public grammar.
LEXICON = {
    "coding": (
        [
            "lowercase|make lower case|fold capitals down|use small letters|convert caps to lowercase",
            "uppercase|capitalize every letter|use block capitals|convert to upper case|raise lowercase letters",
            "reverse the characters|read backwards|invert character order|last character first|mirror the string",
            "keep letters|retain alphabetic characters|discard nonletters|select letters only|remove every nonalphabetic symbol",
            "keep digits|drop nondigits|select numeric characters|filter to decimal digits|retain only numerals",
            "remove whitespace|strip spaces throughout|omit blank characters|drop all whitespace|close the gaps",
            "remove duplicates|retain first occurrences|deduplicate symbols|keep each character once|drop repeated characters",
            "sort the characters|order by code point|arrange characters ascending|alphabetize the symbols|apply lexical ordering",
        ],
        [
            "take the first three|keep a prefix of three|read three from the left|return the leading triple|extract the first 3 symbols",
            "take the last three|keep a suffix of three|read the final three|return the trailing triple|extract the last 3 symbols",
            "take even indices|step by two from zero|keep alternating starting at first|select positions 0 2 4 and so on|return every second character starting at zero",
            "take odd indices|step by two from one|keep alternating starting at second|select positions 1 3 5 and so on|return every second character starting at one",
            "report length|count the characters|return the size|how many symbols remain|measure string length",
            "count distinct characters|report unique count|measure alphabet size|count different symbols|compute cardinality of the set",
            "join with dots|insert periods between symbols|separate with full stops|delimit characters with dots|make a period separated string",
            "rotate left once|move the head to the end|cycle forward by one|append the first character to the tail|shift left circularly",
        ],
    ),
    "science": (
        [
            "take absolute values|compute magnitudes|remove signs|use unsigned amplitudes|reflect negatives above zero",
            "square the samples|raise to power two|multiply each value by itself|compute per sample energy|apply a quadratic transform",
            "center by the mean|subtract the average|remove DC offset|demean the signal|use deviations from the arithmetic mean",
            "compute first differences|use successive increments|subtract preceding samples|take forward differences|use changes between neighbors",
            "average neighbors|smooth in pairs|use adjacent midpoints|two sample moving average|combine consecutive samples at half weight",
            "clamp to the unit interval|clip between zero and one|truncate into range zero to one|saturate at 0 and 1|limit each measurement to the unit interval",
            "reverse time|read samples backwards|invert time order|use descending sample indices|last observation first",
            "integrate by cumulative sum|form running totals|use prefix sums|accumulate observations|make a cumulative series",
        ],
        [
            "compute the mean|estimate the average|report arithmetic mean|sum divided by count|calculate the sample average",
            "find the median|report middle order statistic|estimate the fiftieth percentile|take the central sorted value|calculate sample median",
            "find the maximum|take the largest|report upper extreme|measure the highest sample|choose the peak value",
            "find the minimum|take the smallest|report lower extreme|measure the lowest sample|choose the trough value",
            "compute root mean square|report RMS level|take square root of mean energy|measure quadratic mean|calculate effective amplitude",
            "compute population variance|average squared deviation from mean|report second central moment|use variance without correction|calculate mean squared fluctuation",
            "integrate by trapezoids|measure trapezoidal area|use endpoint half weights|estimate area with linear interpolation|sum unit width trapezoids",
            "compute the range|report peak to peak amplitude|subtract minimum from maximum|measure total span|take the difference of extremes",
        ],
    ),
    "automation": (
        [
            "select active accounts|filter enabled users|keep active rows|only enabled customers|limit to live accounts",
            "select inactive accounts|filter disabled users|keep inactive rows|only disabled customers|limit to dormant accounts",
            "select purchases|keep orders|filter buying events|take sales records|only checkout rows",
            "select refunds|keep returns|filter reimbursement events|take reversal records|only refunded rows",
            "select east region|keep eastern accounts|filter east users|take east records|only customers in the east",
            "select west region|keep western accounts|filter west users|take west records|only customers in the west",
            "select quantities above two|filter bulk events|only amounts greater than 2|keep at least three units|take large quantities",
            "select quantities up to two|filter small events|only amounts at most 2|keep fewer than three units|take low quantities",
        ],
        [
            "queue one email per user|send each customer one email|deduplicate mail by account|mail distinct users|email each account once",
            "sum units per account|aggregate quantity by user|total each customer quantity|group and add units|accumulate amounts by customer",
            "count events per user|tally rows by account|report customer event counts|group and count records|count occurrences for each account",
            "queue one email per event|mail each record id|notify separately for each event|send mail keyed by event|email once for every row",
            "store most recent amount per user|last value wins by account|save final quantity for each customer|remember latest units per account|keep last amount per customer",
            "store earliest amount per user|first value wins by account|save initial quantity for each customer|remember oldest units per account|keep first amount per customer",
            "store highest amount per user|largest value wins by account|save maximum quantity for each customer|remember peak units per account|keep greatest amount per customer",
            "write net balance per user|net purchases against refunds|add orders and subtract returns by account|store signed sum per customer|post net units by user",
        ],
    ),
}


def execute(domain, program, x):
    a, b = divmod(program, 8)
    if domain == "coding":
        text = [
            x.lower(),
            x.upper(),
            x[::-1],
            "".join(c for c in x if c.isalpha()),
            "".join(c for c in x if c.isdigit()),
            "".join(x.split()),
            "".join(dict.fromkeys(x)),
            "".join(sorted(x)),
        ][a]
        return [
            text[:3],
            text[-3:],
            text[::2],
            text[1::2],
            len(text),
            len(set(text)),
            ".".join(text),
            text[1:] + text[:1],
        ][b]
    if domain == "science":
        y = [
            [abs(v) for v in x],
            [v * v for v in x],
            [v - statistics.mean(x) for v in x],
            [v - u for u, v in itertools.pairwise(x)],
            [(u + v) / 2 for u, v in itertools.pairwise(x)],
            [max(0, min(1, v)) for v in x],
            x[::-1],
            [sum(x[: k + 1]) for k in range(len(x))],
        ][a]
        return float(
            [
                statistics.mean(y),
                statistics.median(y),
                max(y),
                min(y),
                math.sqrt(statistics.mean(v * v for v in y)),
                statistics.pvariance(y),
                sum((u + v) / 2 for u, v in itertools.pairwise(y)),
                max(y) - min(y),
            ][b]
        )
    if domain != "automation":
        raise ValueError(domain)
    # Event fields are id, customer, active flag, kind, region and quantity.
    # The output is an effect plan keyed by account or event. It never sends mail.
    actions = {}
    for eid, user, enabled, kind, region, count in x:
        if not [
            enabled,
            not enabled,
            kind == "sale",
            kind == "refund",
            region == "E",
            region == "W",
            count > 2,
            count <= 2,
        ][a]:
            continue
        if b in (0, 3):
            actions[eid if b == 3 else user] = "mail"
        elif b == 1:
            actions[user] = actions.get(user, 0) + count
        elif b == 2:
            actions[user] = actions.get(user, 0) + 1
        elif b == 4:
            actions[user] = count
        elif b == 5:
            actions.setdefault(user, count)
        elif b == 6:
            actions[user] = max(actions.get(user, 0), count)
        else:
            actions[user] = actions.get(user, 0) + count * (1 if kind == "sale" else -1)
    return actions


def agrees(domain, a, b):
    if domain == "science":
        return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9)
    return type(a) is type(b) and a == b


def public_check(domain, slot, code):
    if type(code) is not int or not 0 <= code < 64:
        return False
    return all(agrees(domain, execute(domain, code, x), y) for x, y in slot["examples"])
