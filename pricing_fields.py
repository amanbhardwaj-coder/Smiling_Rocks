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


def separate_charge_rows(item, rows, formulas, idx):
    """Identify blank-I stone lines demonstrably billed in Y, within this block.

    Y must contain precisely G(row)*H(row) (either order), and the product's
    DC or TTL.Cost USD formula must reference that Y cell or its SUM range.
    Never classify a blank amount merely because a stone has a rate.
    """
    start=item['source_row']
    end=start
    while end<len(rows) and not str(rows[end][idx['no']] or '').strip().removesuffix('.0').isdigit():
        end+=1
    refs=set()
    header=formulas[start-1]
    for field in ('dc','total_cost','14kdc','18kdc'):
        pos=idx.get(field)
        if pos is None or pos>=len(header):continue
        value=header[pos]
        if not isinstance(value,str) or not value.startswith('='):continue
        for a,b in re.findall(r'(?i)(?<![A-Z0-9_!])\$?Y\$?(\d+)\s*:\s*\$?Y\$?(\d+)',value):
            refs.update(range(max(start,int(a)),min(end,int(b))+1))
        refs.update(int(a) for a in re.findall(r'(?i)(?<![A-Z0-9_!])\$?Y\$?(\d+)\b',value) if start<=int(a)<=end)
    candidates=set()
    for y in refs:
        row=formulas[y-1]
        formula=row[24] if len(row)>24 else None
        if not isinstance(formula,str):continue
        m=re.fullmatch(r'=\s*\$?([GH])\$?(\d+)\s*\*\s*\$?([GH])\$?(\d+)\s*',formula,re.I)
        if not m or m[1].upper()==m[3].upper() or m[2]!=m[4]:continue
        line=int(m[2])
        if not start<=line<=end:continue
        if number(rows[line-1][6]) is None or number(rows[line-1][7]) is None:continue
        candidates.add(line)
    return {s['source_row'] for s in item['pricing_stones']
            if s['source_row'] in candidates and s['amount'] in (None,'')}

def detail_groups(text):
    groups={}
    for line in text.splitlines():
        if not line.strip():continue
        m=re.fullmatch(r'([0-9.]+) Pcs \| ([0-9.]+) ct \| (.+?)(?: \(.*\))?',line.strip())
        if not m:return None
        key=m[3].casefold()
        if key in groups:return None
        groups[key]=(number(m[1]),number(m[2]))
    return groups

def detail_matches(stones, groups):
    if not groups:return None
    selected=[]
    for key,(pcs,ct) in groups.items():
        same=[i for i,s in enumerate(stones) if f"{s['shape']} {s['color']}".casefold()==key]
        if len(same)>15:
            # Large groups can still be identified by their complete aggregate.
            if sum(number(stones[i]['pcs']) for i in same)==pcs and abs(sum(number(stones[i]['carat']) for i in same)-ct)<=Decimal('0.005'):
                selected.extend(same);continue
            return None
        matches=[]
        for k in range(1,len(same)+1):
            for subset in combinations(same,k):
                if sum(number(stones[i]['pcs']) for i in subset)==pcs and abs(sum(number(stones[i]['carat']) for i in subset)-ct)<=Decimal('0.005'):
                    matches.append(subset)
        if len(matches)!=1:return None
        selected.extend(matches[0])
    return selected

def comment_partition(stones, row):
    """Match reviewed stone details, not rounded/display carat selectors."""
    text=str(row.get('Comments') or '')
    if text.startswith('Center Stone Details'):
        center,_,side=text.removeprefix('Center Stone Details').partition('Side Stone Details')
        centers=detail_groups(center)
        sides=detail_groups(side)
        selected=detail_matches(stones,centers)
        if selected is not None:return selected
        side_indices=detail_matches(stones,sides)
        if side_indices is None:return None
        remaining=[i for i in range(len(stones)) if i not in side_indices]
        if not remaining:
            # Source contains the mount/side stones only, not the saved center.
            return []
        # If the verified side detail matches, center weight may have changed.
        # Require the remaining source center shape/color and counts to agree.
        actual={}
        for i in remaining:
            s=stones[i];key=f"{s['shape']} {s['color']}".casefold()
            actual[key]=actual.get(key,Decimal(0))+number(s['pcs'])
        if centers and actual=={k:v[0] for k,v in centers.items()}:return remaining
        return None
    # A headerless full-stone description, no side weight, and a rounded total
    # selector do not identify a particular center. All recorded stones belong
    # to the ordinary (column-I) stone cost.
    if not number(row.get('Side Carat Weight')):
        group=detail_groups(text)
        matched=detail_matches(stones,group)
        cw=number(row.get('Center Carat Weight'))
        if matched is not None and len(matched)==len(stones) and cw is not None and abs(sum(number(s['carat']) for s in stones)-cw)<=Decimal('0.05'):
            return []
    return None

def apply_single_stone_solitaire(item, row):
    """For explicitly classified solitaires, one recognized stone is the center.
    Never infer a center from a lone source line containing multiple pieces.
    """
    if not re.match(r'^solitaire(?:\b|$)',str(row.get('Jewelry Style') or '').strip(),re.I):
        return None
    stones=item.get('pricing_stones',[])
    if len(stones)!=1 or item.get('unrecognized_stones'):return None
    stone=stones[0]
    if number(stone['pcs'])!=1 or not number(stone['carat']) or not stone['shape'] or not stone['color']:return None
    if item.get('total_dia_present') and (number(item.get('total_dia')) is None or abs(number(item['total_dia'])-number(stone['carat']))>Decimal('0.005')):return None
    if (number(row.get('Center Carat Weight'))==number(stone['carat']) and row.get('Shape')==stone['shape']
        and not number(row.get('Side Carat Weight')) and not number(row.get('Side Total Stones'))):
        return None
    import app as core
    center=stone['record']
    row.update({'Shape':stone['shape'],'Center Carat Weight':fmt(number(stone['carat'])),
                'Center Clarity':(row.get('Center Clarity') or row.get('Side Clarity') or '') if stone['color']=='White' else '',
                'Side Carat Weight':'','Side Total Stones':'','Side Color':'','Side Clarity':'','Side Stone Shape':'',
                'Comments':core._build_comment([center],[])})
    return center

def pricing_values(item, row=None, reviewed_center=None, approved_pricing=None):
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
    selected=[i for i,s in enumerate(stones) if s['explicit_center'] or s.get('separate_priced')]
    if approved_pricing is not None:
        # An explicit private approval covers only the verified source stone
        # composition, not prices: all amounts are read from the current file.
        from workbook_inventory import stone_fingerprint
        reviewed=[]
        targets=approved_pricing.get('centers',[])
        valid=bool(targets) and stone_fingerprint(item) in approved_pricing.get('fingerprints',[])
        for target in targets:
            matches=[i for i,s in enumerate(stones) if s['record']==target and i not in reviewed]
            if len(matches)!=1:
                valid=False;break
            reviewed.extend(matches)
        if (not valid or not set(selected).issubset(reviewed)
            or (reviewed_center is not None and not any(stones[i]['record']==reviewed_center for i in reviewed))):
            notes.append(('pricing_center_assignment_unresolved','Approved pricing center assignment no longer matches the source; review the changed stone lines.'))
            return result,notes
        selected=reviewed
    elif reviewed_center is not None:
        reviewed=[i for i,s in enumerate(stones) if s['record']==reviewed_center]
        if len(reviewed)!=1:
            notes.append(('pricing_center_assignment_unresolved','Reviewed center line is not uniquely identifiable.'))
            return result,notes
        selected=sorted(set(selected+reviewed))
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
            elif (len(stones)==1 and len(same)==1 and number(stones[0]['pcs'])<=2
                  and not number((row or {}).get('Side Carat Weight'))):
                selected=[0]
            elif (details:=comment_partition(stones,row or {})) is not None:selected=details
            elif (str((row or {}).get('Comments','')).startswith('Center Stone Details')
                  and item.get('total_dia_present') and number((row or {}).get('Side Carat Weight'))
                  and (total:=sum(number(s['carat']) for s in stones)) < cw-Decimal('0.05')
                  and abs(total-number(item['total_dia']))<=Decimal('0.005')
                  and abs(total-number(row['Side Carat Weight']))<=Decimal('0.05')):
                # Source total proves that the separately specified larger
                # center is not in the stone list. All listed amounts are sides.
                selected=[]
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
