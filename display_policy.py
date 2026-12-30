"""Client-approved Dec 30 display policy; never changes actual weights or costs."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re

DISPLAY_POLICY = {
    'title_carat': 'nearest_quarter_half_up',
    'subquarter_title': 'actual',
    'description_and_stone_weights': 'actual',
    'white_diamond_color': 'E-F',
    'white_diamond_clarity': 'VS',
    'colored_stone_grade': 'hidden',
}

def title_carat(actual):
    try:
        value = Decimal(str(actual))
    except InvalidOperation:
        return ''
    if not value.is_finite() or value <= 0:
        return ''
    step = Decimal('0.25')
    if value >= step:
        value = (value / step).to_integral_value(rounding=ROUND_HALF_UP) * step
    return format(value, '.2f')

# Only recognized grading suffixes are changed; descriptive parentheses stay intact.
_GRADE = re.compile(r'\s*\((?:(?:[D-M](?:\s*[-_]\s*[D-M])?)\s*)?(?:/\s*)?(?:IF|FL|VVS[12]?|VS[12]?|SI[123]?|I[123])\)\s*$', re.I)
_COLORS = ('Fancy Vivid Yellow','Black Onyx','Dark Brown','Pink Shell','White','Yellow',
           'Blue','Pink','Green','Red','Brown','Ruby','Emerald','Rainbow','Violet',
           'Orange','Black','Pearl','Malachite','Shell','Turquoise','Citrine')
_DETAIL = re.compile(r'^\s*\d+(?:\.\d+)?\s+Pcs\s*\|[^|]*\|\s*(.+)$', re.I)

def _detail_color(line):
    match = _DETAIL.match(line)
    if not match:
        return None
    label = _GRADE.sub('', match[1]).strip().casefold()
    return next((c for c in _COLORS if label == c.casefold() or label.endswith(' '+c.casefold())), None)

def normalize_grades(row, item=None, pricing_category_authoritative=False):
    """Normalize display grades, retaining physical color and saved stone partition.

    Center Color is the pricing category (White/Yellow/Colored), not E-F.
    Mixed/colored aggregates have no grade; white detail lines still show E-F/VS.
    """
    from pricing_fields import category, number
    item = item or {}
    colors = {'center': [], 'side': []}
    role = 'side'
    lines = []
    for line in str(row.get('Comments') or '').splitlines():
        header = line.strip().casefold()
        if header == 'center stone details':
            role = 'center'
        elif header == 'side stone details':
            role = 'side'
        elif header == 'additional stone details':
            role = 'additional'
        color = _detail_color(line)
        if color:
            if role in colors:
                colors[role].append(color)
            line = _GRADE.sub('', line).rstrip()
            if color == 'White':
                line += ' (E-F/VS)'
        lines.append(line)
    if lines:
        row['Comments'] = '\n'.join(lines)
    for role, source_key in [('center','centers'),('side','sides')]:
        if not colors[role]:
            colors[role] = [s.get('color','') for s in item.get(source_key,[])]
    if not pricing_category_authoritative:
        center = category(colors['center'])
        if not center and row.get('Center Color') in ('White','Yellow','Colored'):
            center = row['Center Color']
        if not center and number(row.get('Center Carat Weight')) and row.get('Center Color') in ('E-F','G-H'):
            center = 'White'
        row['Center Color'] = center
    # Pricing can intentionally be blank when source assignment is ambiguous.
    center_display = row.get('Center Color') or category(colors['center'])
    row['Center Clarity'] = 'VS' if center_display == 'White' and (number(row.get('Center Carat Weight')) or colors['center']) else ''
    sides = colors['side']
    side_white = bool(sides) and all(c == 'White' for c in sides)
    if not sides and (number(row.get('Side Carat Weight')) or number(row.get('Side Total Stones'))):
        side_white = row.get('Side Color') in ('E-F','G-H','White')
    row['Side Color'] = 'E-F' if side_white else ''
    row['Side Clarity'] = 'VS' if side_white else ''
