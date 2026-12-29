"""Source-only recalculation inputs. Missing/ambiguous cost data stays blank."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from itertools import combinations
import re

NEW_FIELDS=('Metal Total Weight','Side Stone Total Cost','Total Labour Cost')

def number(value):
    try:
        n=Decimal(str(value).replace(',','').strip())
        return n if n.is_finite() and n>=0 else None
    except (InvalidOperation,ValueError,TypeError):return None

def fmt(value):
    if value is None:return ''
    return format(value.quantize(Decimal('0.000001'),rounding=ROUND_HALF_UP).normalize(),'f')

def metal_purity(description, sheet_purity, combined):
    label=str(description or '').strip().upper()
    m=re.match(r'^(14|18)\s*K\s*[- ]',label)
    if m:return m[1]+'K'
    if label=='FINDING' and not combined:return sheet_purity
    return None

def category(colors):
    if not colors or any(not c for c in colors):return ''
    normalized={'White' if c.casefold()=='white' else 'Yellow' if 'yellow' in c.casefold() else 'Colored' for c in colors}
    return next(iter(normalized)) if len(normalized)==1 else 'Colored'

def pricing_values(item, row=None, reviewed_center=None):
    result=dict.fromkeys(NEW_FIELDS,'');result['Center Color']=''
    notes=[]
    if 'pricing_stones' not in item:return result,notes
    metals=[m['weight'] for m in item['pricing_metals'] if m['purity']==item['purity']]
    if metals and all(number(v) is not None for v in metals):
        result['Metal Total Weight']=fmt(sum(number(v) for v in metals))
    else:notes.append(('pricing_metal_weight_missing','No complete explicit metal-weight lines for this karat.'))
    if item.get('pricing_labour_header'):
        result['Total Labour Cost']=fmt(number(item.get('pricing_labour')))
        if not result['Total Labour Cost']:notes.append(('pricing_labour_missing','TTL.Lab is missing or invalid.'))
    stones=item['pricing_stones']
    if item.get('unrecognized_stones') and any(not s.get('shape') or not s.get('color') for s in stones):
        notes.append(('pricing_stone_assignment_unresolved','Unrecognized source stone lines prevent a verified cost breakdown.'))
        return result,notes
    selected=[i for i,s in enumerate(stones) if s['explicit_center']]
    if reviewed_center is not None:
        selected=[i for i,s in enumerate(stones) if s['record']==reviewed_center]
        if len(selected)!=1:
            notes.append(('pricing_center_assignment_unresolved','Reviewed center line is not uniquely identifiable.'))
            return result,notes
    elif not selected:
        cw=number((row or {}).get('Center Carat Weight'))
        if cw and cw>0:
            shape=str((row or {}).get('Shape','')).strip().casefold()
            # Prefer an exact aggregate/per-piece match, and never apportion a
            # line cost without knowing which physical stones belong to center.
            same=[i for i,s in enumerate(stones) if not shape or s['shape'].casefold()==shape]
            matches=[]
            for i in same:
                s=stones[i]; c=number(s['carat']); p=number(s['pcs'])
                if c is not None and p and (abs(c-cw)<=Decimal('0.005') or abs(c/p-cw)<=Decimal('0.005')):
                    matches.append((i,))
            if not matches and len(same)<=12:
                for k in range(2,len(same)+1):
                    for idx in combinations(same,k):
                        if abs(sum(number(stones[i]['carat']) for i in idx)-cw)<=Decimal('0.005'):
                            matches.append(idx)
            if len(matches)==1:selected=list(matches[0])
            elif len(stones)==1 and len(same)==1 and not number((row or {}).get('Side Carat Weight')):
                # The approved profile defines a center-only design; source
                # updates its actual weight. The sole line is the whole center.
                selected=[0]
            else:
                notes.append(('pricing_center_assignment_unresolved','Saved center weight/shape does not uniquely identify source center lines; side cost left blank.'))
                return result,notes
    if selected:
        result['Center Color']=category([stones[i]['color'] for i in selected])
        if not result['Center Color']:notes.append(('pricing_center_color_missing','Center color missing from source.'))
    if item.get('pricing_amount_header'):
        sides=[number(s['amount']) for i,s in enumerate(stones) if i not in selected]
        if any(v is None for v in sides):
            notes.append(('pricing_side_stone_cost_missing','At least one side-stone Amt is blank or invalid.'))
        else:result['Side Stone Total Cost']=fmt(sum(sides,Decimal(0)))
    return result,notes
