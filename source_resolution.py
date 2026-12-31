"""Evidence-based resolution of recurring client-workbook problems (Dec 31 2026).

Nothing here guesses. Each helper returns None unless the workbook's own stone
lines, its other karat sheet, a sibling style, or one uniform saved inventory
policy gives exactly one answer. Every use is reported by the caller.
"""
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from difflib import get_close_matches
import re

# Listed in Stone Info but never part of Total Dia. CTS (client-confirmed).
NON_DIAMOND = {'Pearl', 'Malachite', 'Black Onyx', 'Shell', 'Pink Shell', 'Turquoise'}
POLICY_FIELDS = {'ringsize': 'Available Ring Size', 'length': 'Available Config Field 7'}
_LINE = re.compile(r'^\s*([\d.]+)\s+Pcs\s*\|\s*([\d.]+)\s*ct\s*\|\s*(.+?)\s*(?:\([^)]*\))?\s*$', re.I)


def _dec(value):
    try:
        n = Decimal(str(value).replace(',', '').strip())
        return n if n.is_finite() else None
    except InvalidOperation:
        return None


def stones(item):
    return item.get('centers', []) + item.get('sides', [])


def weight_stones(item):
    return [s for s in stones(item) if s.get('color') not in NON_DIAMOND]


def source_is_complete(item, tolerance=Decimal('0.01')):
    """All lines recognized and their weights add up to the supplied total."""
    lines = stones(item)
    total = _dec(item.get('total_dia'))
    if not lines or item.get('unrecognized_stones') or not total:
        return False
    if any(not s.get('shape') or not s.get('color') for s in lines):
        return False
    return any(abs(sum((_dec(s['carat']) for s in group), Decimal(0)) - total) <= tolerance
               for group in (lines, weight_stones(item)) if group)


def dominant_center(item):
    """The one single-piece stone that outweighs every other individual stone."""
    if not source_is_complete(item):
        return None
    lines = weight_stones(item)
    explicit = item.get('centers', [])
    singles = [s for s in lines if s['pcs'] == 1]
    if len(singles) != 1 or (explicit and explicit != singles):
        return None
    center = singles[0]
    if any(s is not center and _dec(s['carat']) / _dec(s['pcs']) >= _dec(center['carat']) for s in lines):
        return None
    # Graduated pieces taper through several sizes of one shape. Their largest
    # stone is only the end of that run, so it is not a separate center.
    others = [s for s in lines if s is not center]
    if (len(others) >= 4 and {s['shape'] for s in lines} == {center['shape']}
            and _dec(center['carat']) < 2 * max(_dec(s['carat']) / _dec(s['pcs']) for s in others)):
        return None
    # A tiny accent stone in an otherwise plain pave piece is not a center.
    if _dec(center['carat']) < Decimal('0.25') and len(lines) > 1:
        return None
    return center


def saved_details_match(item, profile):
    """Saved Stone Info has the same shape/color, pieces and weight as the source."""
    saved = {}
    for line in str(profile.get('Comments') or '').splitlines():
        m = _LINE.match(line)
        if m:
            pcs, carat = saved.get(m[3].casefold(), (Decimal(0), Decimal(0)))
            saved[m[3].casefold()] = (pcs + _dec(m[1]), carat + _dec(m[2]))
    source = defaultdict(lambda: [Decimal(0), Decimal(0)])
    for s in stones(item):
        key = f"{s['shape']} {s['color']}".casefold()
        source[key][0] += _dec(s['pcs'])
        source[key][1] += _dec(s['carat'])
    ignored = {f"{s['shape']} {s['color']}".casefold() for s in stones(item) if s['color'] in NON_DIAMOND}
    # Non-diamond lines are appended to Stone Info later when absent.
    wanted = {k: v for k, v in source.items() if k not in ignored or k in saved}
    return bool(saved) and set(saved) == set(wanted) and all(
        saved[k][0] == v[0] and abs(saved[k][1] - v[1]) <= Decimal('0.011') for k, v in wanted.items())


def standard_option_policies(profiles):
    """One range used by practically the whole live inventory, else nothing."""
    result = {}
    for dimension, field in POLICY_FIELDS.items():
        counts = Counter(str(p.get(field) or '').strip() for entries in profiles.values() for p in entries)
        counts.pop('', None)
        if counts:
            value, used = counts.most_common(1)[0]
            if used >= 20 and used / sum(counts.values()) >= 0.99:
                result[dimension] = value
    return result


def correct_dimension(name, known):
    """Correct a clear misspelling (Shpae -> shape); never map unrelated words."""
    if not name or name in known:
        return name
    match = get_close_matches(name, known, n=2, cutoff=0.78)
    return match[0] if len(match) == 1 else name


def recover_membership(selected):
    """Yield (key, instructions, evidence) for rows whose list omits themselves.

    selected: {(base, purity): item}
    """
    def members(item):
        return [v for v in str(item.get('instructions', {}).get('styles', '')).split(',') if v]
    lists = defaultdict(dict)
    for (base, purity), item in selected.items():
        listed = members(item)
        if base in listed:
            for member in listed:
                lists[member].setdefault(frozenset(listed), item)
    for (base, purity), item in selected.items():
        listed = members(item)
        if not listed or base in listed:
            continue
        other = next((i for (b, p), i in selected.items()
                      if b == base and p != purity and base in members(i)), None)
        if other:
            yield (base, purity), other['instructions'], 'the ' + str(other.get('sheet') or 'other karat') + ' sheet'
        elif len(lists[base]) == 1:
            source = next(iter(lists[base].values()))
            yield (base, purity), source['instructions'], 'the group list on ' + source['base']
        # No evidence: stays a blocking client error.


def saved_center_lines(item, row):
    """Source lines forming the center that the saved record already designates.

    Returns a list of lines, [] when the record names no center stone, or None
    when a named center cannot be tied to exact client lines (caller keeps the
    saved details and reports). The workbook has no center marker, so this
    never promotes pave totals or accents to a center.
    """
    from itertools import combinations
    if item.get('centers'):
        return list(item['centers'])
    text = str(row.get('Comments') or '')
    head, marker, rest = text.partition('Center Stone Details')
    named = {}
    if marker:
        for line in re.split('Side Stone Details|Additional Stone Details', rest)[0].splitlines():
            m = _LINE.match(line)
            if m:
                pcs, carat = named.get(m[3].casefold(), (Decimal(0), Decimal(0)))
                named[m[3].casefold()] = (pcs + _dec(m[1]), carat + _dec(m[2]))
    saved = _dec(row.get('Center Carat Weight') or '')
    if not named:
        # A headerless record keeps its weight only as a size selector, except
        # when it plainly equals the one main single stone.
        main = dominant_center(item)
        close = main and saved and abs(_dec(main['carat']) - saved) <= Decimal('0.15')
        return [main] if close and main['shape'] == row.get('Shape') else []
    lines, chosen = weight_stones(item), []
    for label, (pcs, carat) in named.items():
        same = [s for s in lines if f"{s['shape']} {s['color']}".casefold() == label]
        if len(same) > 12:
            return None
        limit = max(Decimal('0.15'), carat * Decimal('0.15'))
        options = sorted((abs(sum(_dec(s['carat']) for s in group) - carat), n, group)
                         for n, group in enumerate(g for size in range(1, len(same) + 1) for g in combinations(same, size))
                         if sum(_dec(s['pcs']) for s in group) == pcs)
        options = [o for o in options if o[0] <= limit]
        if not options or (len(options) > 1 and options[1][0] - options[0][0] < Decimal('0.005')):
            return None
        chosen.extend(options[0][2])
    if saved:
        # The saved weight must describe these stones, combined or per stone.
        total = sum(_dec(s['carat']) for s in chosen)
        each = total / sum(_dec(s['pcs']) for s in chosen)
        if min(abs(total - saved), abs(each - saved)) > max(Decimal('0.15'), saved * Decimal('0.15')):
            only = dominant_center(item)
            if not (only and len(chosen) == 1 and chosen[0] is only):
                return None
    return chosen


def client_stone_fields(item, row, center):
    """Stone fields rebuilt from client lines, retaining the center/side choice."""
    import app as core
    lines = stones(item)
    detail = center
    if not _dec(row.get('Center Carat Weight') or ''):
        # A blank center weight means the record prices every stone as side
        # stone. Keep that pricing choice; update only the listed facts.
        center = []
    sides = [s for s in lines if not any(s is c for c in center)]
    weighed = [s for s in sides if s['color'] not in NON_DIAMOND]
    fields = {
        'Side Carat Weight': core._fmt(sum(s['carat'] for s in weighed)),
        'Side Total Stones': core._fmt(sum(s['pcs'] for s in weighed)),
        'Comments': core._build_comment(detail, [s for s in lines if not any(s is c for c in detail)]),
    }
    if not center and _dec(row.get('Center Carat Weight') or ''):
        # Here the saved center weight is only the piece's size option; adding
        # a side weight too would count the same stones twice.
        return {'Comments': fields['Comments']}
    shapes = {s['shape'] for s in weighed}
    fields['Side Stone Shape'] = 'Mixed' if len(shapes) > 1 else next(iter(shapes), '')
    if center:
        total = sum(_dec(s['carat']) for s in center)
        pieces = sum(_dec(s['pcs']) for s in center)
        saved = _dec(row.get('Center Carat Weight') or '') or total
        # Pairs keep their established display: combined or per-stone weight.
        each = pieces > 1 and abs(total / pieces - saved) < abs(total - saved)
        fields['Center Carat Weight'] = core._fmt(total / pieces if each else total)
        if len({s['shape'] for s in center}) == 1:
            fields['Shape'] = center[0]['shape']
    elif detail and len({s['shape'] for s in detail}) == 1:
        fields['Shape'] = detail[0]['shape']
    elif row.get('Shape') not in {s['shape'] for s in lines} and row.get('Shape') != 'Mixed':
        fields['Shape'] = max(weighed or lines, key=lambda s: s['carat'])['shape']
    return fields
