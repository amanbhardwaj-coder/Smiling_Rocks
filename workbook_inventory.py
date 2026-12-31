"""Build VDB inventory from the confirmation fields plus an image list.

Saved approved rules supply previously curated stone/taxonomy/size conventions;
no reference CSV, prices or image URLs are required from that saved catalogue.
Uploaded grouping instructions and per-purity prices remain authoritative.
"""
from collections import defaultdict
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re
import json
import hashlib
from copy import deepcopy
import pandas as pd
from saved_inventory_rules import load_rules
from display_policy import title_carat, normalize_grades
from metal_colors import parse_colors, parse_color, COLOR_NAMES
import source_resolution as resolve

DIMENSIONS = {
    'metal': ('Metal','Available Metals'),
    'shape': ('Shape','Supported Shape Variations'),
    'caratweight': ('Config field 11','Available Config field 11'),
    'centercaratweight': ('Center Carat Weight','Available Center Carat Weight'),
    'stonecolor': ('Config Field 6','Available Config Field 6'),
    'ringsize': (None,'Available Ring Size'),
    'length': (None,'Available Config Field 7'),
}
ALIASES={'metals':'metal','color':'stonecolor','gemstone':'stonecolor','stonecolour':'stonecolor',
         'totalcaratweight':'caratweight','weight':'caratweight','centerweight':'centercaratweight',
         'centrecaratweight':'centercaratweight','size':'ringsize','necklacelength':'length'}


def _key(value):return re.sub('[^a-z0-9]','',str(value or '').lower())
def _sku_base(value):return re.sub(r'-(?:14K|18K)[WYR]{1,3}$','',value,flags=re.I)
def _number(value):
    try:
        n=Decimal(str(value).replace(',','').strip());return n if n.is_finite() else None
    except InvalidOperation:return None

def _option_key(value):
    n=_number(value)
    return format(n.normalize(),'f') if n is not None else str(value or '').strip().casefold()

def _normal_center_weight(value):
    n=_number(value)
    return format(n.normalize(),'f') if n is not None and n != 0 else '' if n == 0 else str(value or '').strip()

TAXONOMY_FIELDS=('Jewelry Style','Config Field 13','Config Field 14','Tags')

def _canonical_taxonomy(value):
    aliases={'fashionbridal':'Fashion Bridals','temtationofeve':'Temptation Of Eve','eiffiel':'Eiffel','effiel':'Eiffel','bridaleffiel':'Bridal Eiffel','bridaleiffiel':'Bridal Eiffel'}
    return aliases.get(_key(value),value)

def _normalize_profile_taxonomy(row):
    for field in TAXONOMY_FIELDS:
        value=row.get(field,'')
        row[field]=','.join(_canonical_taxonomy(v.strip()) for v in value.split(',')) if field=='Tags' else _canonical_taxonomy(value)
    for field in ('Short Title','Description'):
        row[field]=re.sub(r'\bTEMTATION OF EVE\b','Temptation Of Eve',row.get(field,'') or '',flags=re.I)

def _source_weight(value):
    """Source numeric weight at two decimals; remove binary floating-point noise only."""
    n=_number(value)
    if n is None or n<0:return ''
    n=n.quantize(Decimal('0.000000001'),rounding=ROUND_HALF_UP).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)
    return format(n,'.2f') if n else ''


def _display_name(value):
    value=re.sub(r'\s+',' ',str(value or '').strip())
    return _canonical_taxonomy(value).title() if value.isupper() or value.islower() else _canonical_taxonomy(value)


def _source_titles(row, item, collection):
    """Separate the title's quarter-carat bucket from the actual weight."""
    actual=row.get('Weight','')
    bucket=title_carat(actual)
    label=_display_name(item.get('source_display_style') or row.get('Jewelry Style'))
    # Broad collection names are filter context; keep concise source design names.
    prefix={'Essentials':'Essential','Bridals':'Bridal','Haute Couture':'Haute Couture',"Men's":'','Fashion Collections':''}.get(collection,'')
    if prefix and _key(prefix) in _key(label):prefix=''
    subcat=_display_name(row.get('Jewelry Sub-Category'))
    if _key(subcat) in _key(label):subcat=''
    def title(weight):
        return ' '.join(v for v in (prefix,label,weight,row.get('Metal',''),subcat) if v)
    row['Short Title']=title(bucket+'CT' if bucket else '')
    row['Description']=title(actual+' ct' if actual else '')


def _apply_confirmed_style_name(row, source_style):
    """Only the named style corrections explicitly requested in the feedback.
    Other source labels drive titles while approved filter taxonomy is retained.
    """
    label=_key(source_style)
    if label in ('sparklebangle','flora'):
        name={'sparklebangle':'Sparkle Bangle','flora':'Flora'}[label]
        row.update({'Jewelry Style':name,'Config Field 13':name,'Config Field 14':'Fashion','Tags':'Fashion,'+name})
    elif label=='solitairestud':
        old=row.get('Jewelry Style','')
        row['Jewelry Style']='Solitaire Stud'
        if _key(row.get('Config Field 14'))==_key(old):row['Config Field 14']='Solitaire Stud'
        row['Tags']=','.join('Solitaire Stud' if _key(t)==_key(old) else t for t in row.get('Tags','').split(','))
    elif label in ('eiffiel','eiffel','effiel'):
        for field in TAXONOMY_FIELDS:
            row[field]=','.join(_canonical_taxonomy(v.strip()) for v in row.get(field,'').split(','))

def _dimension(value):
    key=ALIASES.get(_key(value),_key(value))
    if key in ('no','none','na'):return key
    fixed=resolve.correct_dimension(key,list(DIMENSIONS)+list(ALIASES))
    return ALIASES.get(fixed,fixed)


def _group_name(value):
    k=_key(value)
    return {'essential':'Essentials','essentials':'Essentials','bridal':'Bridals','bridals':'Bridals',
            'hautecouture':'Haute Couture','fashion':'Fashion Collections','fashioncollections':'Fashion Collections',
            'men':'Men\'s','mens':'Men\'s','zulu':'Men\'s'}.get(k,'')


HIERARCHY=('metal','shape','stonecolor','centercaratweight','caratweight','ringsize','length')


def instruction_fingerprint(raw):
    """Match reviewed missing instructions without overriding later client edits."""
    content={str(k):str(v or '').strip() for k,v in raw.items()}
    return hashlib.sha256(json.dumps(content,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def classification_fingerprint(raw):
    return instruction_fingerprint({k:raw.get(k,'') for k in ('collection','style')})


def stone_fingerprint(item):
    # Preserve the previous reviewed fingerprint for these newly recognized
    # source codes. Description, count and carat remain authoritative.
    import app as core
    content={k:deepcopy(item.get(k,[])) for k in ['centers','sides','unrecognized_stones']}
    for k in ('centers','sides'):
        for stone in content[k]:
            if any(t in core.ADDITIONAL_STONE_CODES for t in core._toks(stone.get('description',''))):
                if stone.get('color'):
                    stone['color']=''
                    content['unrecognized_stones'].append(dict(description=stone['description'],pcs=stone['pcs'],carat=stone['carat'],issue='unrecognized_color'))
    content['total_dia']=str(item.get('total_dia',0))
    return hashlib.sha256(json.dumps(content,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def _canonical_instructions(raw, base, rules, profiles):
    raw=dict(raw)
    known={_key(v) for v in rules.get('source_labels',{}).get(base,[])}
    styles={p.get('Jewelry Style','') for p in profiles}-{''}
    if _key(raw.get('style','')) in known and len(styles)==1:raw['style']=next(iter(styles))
    raw['collection']=_group_name(raw.get('collection','')) or str(raw.get('collection','')).strip()
    raw['variation']=str(raw.get('variation','')).strip().title()
    raw['styles']=','.join(dict.fromkeys(v.strip().upper() for v in re.split('[,#;\n]+',str(raw.get('styles',''))) if v.strip()))
    columns={_dimension(v) for v in re.split('[,#;\n]+',str(raw.get('columns',''))) if v.strip()}
    raw['columns']=','.join([v for v in HIERARCHY if v in columns]+sorted(columns-set(HIERARCHY)))
    if raw.get('available_metals'):
        try:raw['available_metals']=','.join(sorted(parse_colors(raw['available_metals'])))
        except ValueError:pass
    return raw


def build_from_items(items, image_map=None, diagnostics=None, rules=None):
    import app as core
    from collection_mappings import COLLECTION_GROUPS
    rules=rules if rules is not None else load_rules();profiles=rules['profiles'];image_map=image_map or {}
    events=[];traces=[];availability_trace=[]
    def issue(severity,kind,sku,details,**extra):
        events.append(dict(severity=severity,issue=kind,stock_number=sku,details=details,**extra))
    # The reviewed first record wins for repeated exact stock numbers too.
    deduplicated={}
    barcode_owners=defaultdict(set)
    for sku,entries in profiles.items():
        for entry in entries:
            for value in str(entry.get('barcode No','') or '').split('#'):
                if re.fullmatch(r'[0-9]+',value.strip()):barcode_owners[value.strip()].add(sku)
    for sku,entries in profiles.items():
        if len(entries)>1:
            issue('warning','duplicate_saved_profile_first_used',sku,'First saved inventory profile retained; '+str(len(entries)-1)+' duplicate profile(s) ignored.')
        if entries:
            first=dict(entries[0])
            if not str(first.get('barcode No','') or '').strip():
                choices={tuple(sorted({v.strip() for v in str(entry.get('barcode No','') or '').split('#') if v.strip()})) for entry in entries[1:]}
                choices.discard(())
                if len(choices)==1:
                    values=next(iter(choices))
                    if all(re.fullmatch(r'[0-9]+',v) and barcode_owners[v]=={sku} for v in values):
                        first['barcode No']=' # '.join(values)
                        issue('warning','duplicate_saved_barcode_recovered',sku,'Recovered an unambiguous, unique exact-SKU barcode from a duplicate profile.')
            deduplicated[sku]=[first]
    profiles=deduplicated
    if not profiles:issue('error','saved_rules_missing','','Use the supplied client template with its hidden saved-rule sheet. No separate inventory CSV is needed.')
    for d in diagnostics or []:issue(d.get('severity','error'),d.get('issue','parse_error'),'',d.get('details',''),sheet=d.get('sheet'),source_row=d.get('source_row'))
    profiles_by_base=defaultdict(list)
    for sku,entries in profiles.items():profiles_by_base[_sku_base(sku)].extend(entries)
    profile_is_unique={b:all(len(profiles.get(p['Stock Number'],[]))==1 for p in entries) for b,entries in profiles_by_base.items()}
    indexed=defaultdict(list)
    for original in items:
        i=deepcopy(original);raw=i.get('instructions',{});i['source_display_style']=raw.get('style','')
        for fallback in rules.get('confirmed_instruction_fallbacks',{}).get(i['base'],[]):
            if fallback.get('fingerprint')==instruction_fingerprint(raw):
                updates={k:v for k,v in fallback.get('values',{}).items() if k in ('variation','styles','columns')}
                raw=dict(raw,**updates)
                issue('warning','approved_instruction_fallback',i['base'],'Using reviewed grouping for unchanged client instructions.',sheet=i.get('sheet'),source_row=i.get('source_row'))
                break
        # Fill only blank metadata that has an unambiguous existing
        # classification or standalone group (never overwrite source values).
        base_profiles=profiles_by_base.get(i['base'],[])
        recovered={}
        if not raw.get('style'):
            labels={p.get('Jewelry Style','') for p in base_profiles}-{''}
            if len(labels)==1:recovered['style']=next(iter(labels))
        if not raw.get('collection'):
            collections={COLLECTION_GROUPS.get(p.get('Config Field 13',''),'') for p in base_profiles}-{''}
            if not collections:
                collections={g for c,g in COLLECTION_GROUPS.items() if _key(c)==_key(raw.get('style'))}
            if len(collections)==1:recovered['collection']=next(iter(collections))
        if not raw.get('styles') and base_profiles and {_sku_base(p.get('Master Stock','')) for p in base_profiles}=={i['base']}:
            recovered['styles']=i['base']
        if recovered:
            raw=dict(raw,**recovered)
            issue('warning','missing_metadata_recovered',i['base'],'Filled blanks from unambiguous existing mapping: '+str(recovered),sheet=i.get('sheet'),source_row=i.get('source_row'))
        for label in re.split('[,#;\n]+',str(raw.get('columns',''))):
            plain=ALIASES.get(_key(label),_key(label))
            if plain and plain!=_dimension(label):
                issue('warning','variation_column_spelling_corrected',i['base'],'Read '+repr(label.strip())+' as '+_dimension(label)+'.',sheet=i.get('sheet'),source_row=i.get('source_row'))
        i['instructions']=_canonical_instructions(raw,i['base'],rules,base_profiles)
        indexed[i['base'],i['purity']].append(i)
    selected={}
    for key,rows in indexed.items():
        preferred=[i for i in rows if i.get('combined')] or rows
        if len(preferred)>1:
            issue('warning','duplicate_client_item_first_used','-'.join(key),
                  'First source record retained; discarded competing records: '+json.dumps([{'sheet':r.get('sheet'),'row':r.get('source_row'),'DC':r['dc'],'SRP':r['srp'],'default':r.get('default_color'),'instructions':r.get('instructions')} for r in preferred[1:]],default=str),
                  sheet=preferred[0].get('sheet'),source_row=preferred[0].get('source_row'))
        selected[key]=preferred[0]
        reviewed_stones=rules.get('approved_stone_fingerprints',{}).get(key[0],[])
        if reviewed_stones and stone_fingerprint(preferred[0]) not in reviewed_stones:
            where=dict(sheet=preferred[0].get('sheet'),source_row=preferred[0].get('source_row'))
            saved=[p for p in profiles_by_base.get(key[0],[]) if '-'+key[1] in p.get('Stock Number','')] or profiles_by_base.get(key[0],[])
            if not resolve.source_is_complete(preferred[0]):
                issue('error','source_stone_data_changed',key[0]+'-'+key[1],'Source stones changed and do not add up to Total Dia. CTS (or contain an unknown code); correct the stone lines.',**where)
            elif saved and all(resolve.saved_details_match(preferred[0],p) for p in saved):
                issue('warning','source_stone_change_verified',key[0]+'-'+key[1],'Stone lines were edited, but pieces, shapes and weights equal the saved details and add up to Total Dia. CTS.',**where)
            else:
                preferred[0]['refresh_stones']=True
                issue('warning','source_stone_details_refreshed',key[0]+'-'+key[1],'Stone details rebuilt from the workbook; all lines are recognized and add up to Total Dia. CTS.',**where)
        approved=stone_fingerprint(preferred[0]) in rules.get('approved_stone_fingerprints',{}).get(key[0],[])
        approved=approved and profile_is_unique.get(key[0],False)
        # Also resolve old cached parses; the normal workbook parser already
        # recognizes these codes. Fingerprint checks above use the old form.
        item=preferred[0]
        for field in ('centers','sides'):
            for stone in item.get(field,[]):
                color=next((core.ADDITIONAL_STONE_CODES[t] for t in core._toks(stone.get('description','')) if t in core.ADDITIONAL_STONE_CODES),'')
                if color and stone.get('shape'):stone['color']=color
        item['unrecognized_stones']=[s for s in item.get('unrecognized_stones',[]) if not any(
            s.get('description')==st.get('description') and s.get('carat')==st.get('carat') and s.get('pcs')==st.get('pcs') and st.get('shape') and st.get('color') and any(t in core.ADDITIONAL_STONE_CODES for t in core._toks(st.get('description','')))
            for st in item.get('centers',[])+item.get('sides',[]))]
        if preferred[0].get('unrecognized_stones') and any(_sku_base(sku)==key[0] for sku in rules.get('source_stone_overrides',{})):
            issue('error','source_stone_override_unresolved',key[0]+'-'+key[1],'Approved stone refresh requires recognized source stones; source rows remain unresolved.')
        for stone in preferred[0].get('unrecognized_stones',[]):
            issue('warning' if approved else 'error','approved_stone_profile' if approved else 'unrecognized_source_stone',key[0]+'-'+key[1],
                  ('Unchanged source uses the approved saved stone profile: ' if approved else 'Confirm stone mapping: ')+str(stone.get('description','')),
                  sheet=preferred[0].get('sheet'),source_row=preferred[0].get('source_row'))
    for (base,purity),instructions,evidence in list(resolve.recover_membership(selected)):
        item=selected[base,purity];previous=item['instructions'].get('styles','')
        item['instructions']=dict(item['instructions'],styles=instructions['styles'],columns=instructions['columns'])
        issue('warning','group_membership_recovered',base,'Variation Styles did not include this style ('+previous+'). Used '+evidence+': '+instructions['styles'],sheet=item.get('sheet'),source_row=item.get('source_row'))
    standard_policies=resolve.standard_option_policies(profiles)
    by_base=defaultdict(list)
    for (base,purity),item in selected.items():by_base[base].append(item)
    groups=defaultdict(list);declared={};member_orders={};colors_by_purity={};defaults_by_base={};defaults_by_purity={}
    for base,records in by_base.items():
        signatures=[]; color_sets=[];defaults=[]
        for item in records:
            raw=item.get('instructions',{})
            try:
                if item.get('available_metals_present'):
                    colors=parse_colors(raw.get('available_metals',''))
                    if not colors:
                        # A blank list is repaired from the existing reviewed
                        # options or the explicitly supplied default metal.
                        colors=tuple(dict.fromkeys(parse_color(p['Metal']) for p in profiles_by_base.get(base,[]) if p.get('Metal') and f"-{item['purity']}" in p.get('Stock Number','')))
                        if not colors:colors=(parse_color(item.get('default_color_raw') or item.get('default_color')),)
                        issue('warning','available_metals_from_existing',base,'Blank Available Metals filled from reviewed inventory or source default.',sheet=item.get('sheet'),source_row=item.get('source_row'))
                else:
                    # Compatibility for old templates: approved values only, never image filenames.
                    colors=tuple(dict.fromkeys(parse_color(p['Metal']) for p in profiles_by_base.get(base,[]) if p.get('Metal') and f"-{item['purity']}" in p.get('Stock Number','')))
                    if not colors:colors=(parse_color(item.get('default_color_raw') or item.get('default_color')), )
                raw_default=str(item.get('default_color_raw') or '').strip()
                explicit_colors=parse_colors(raw.get('available_metals','')) if item.get('available_metals_present') else ()
                if not raw_default and len(explicit_colors)==1:
                    default=explicit_colors[0]
                    defaults.append((item['purity'],default))
                    issue('warning','default_metal_recovered',base,'Blank default recovered from sole explicitly offered metal '+default+'.',sheet=item.get('sheet'),source_row=item.get('source_row'))
                else:
                    default=parse_color(raw_default or item.get('default_color'))
                    if raw_default:defaults.append((item['purity'],default))
                if default not in colors:
                    issue('warning','default_metals_added',base,'Included source default '+default+' for '+item['purity']+' only.')
                colors=tuple(dict.fromkeys((*colors,default)))
                color_sets.append(frozenset(colors))
                colors_by_purity[base,item['purity']]=tuple(sorted(colors))
                defaults_by_purity[base,item['purity']]=default
            except ValueError as error:
                issue('error','invalid_metal_color',base,str(error));continue
            collection=str(raw.get('collection','')).strip();style=str(raw.get('style','')).strip()
            known_labels={_key(v) for v in rules.get('source_labels',{}).get(base,[])}
            styles={p.get('Jewelry Style','') for p in profiles_by_base.get(base,[])}-{''}
            if _key(style) in known_labels and len(styles)==1:style=next(iter(styles))
            flag=str(raw.get('variation','')).strip().lower()
            members=[s.strip().upper() for s in re.split('[,#;\n]+',str(raw.get('styles',''))) if s.strip()]
            columns=[ALIASES.get(_key(c),_key(c)) for c in re.split('[,#;\n]+',str(raw.get('columns',''))) if c.strip()]
            # Explicit style list and colors determine this redundant flag.
            # Missing columns on a shared group still require a decision.
            if _key(raw.get('columns','')) in ('','no','none','na'):columns=[]
            if members and flag in ('','no') and (len(members)==1 or columns):
                multiple=len(members)>1 or len(colors)>1 or any(c!='metal' for c in columns)
                corrected='yes' if multiple else 'no'
                if flag!=corrected:
                    issue('warning','variation_flag_reconciled',base,'Variations flag '+repr(flag)+' corrected to '+corrected+' from listed options.',sheet=item.get('sheet'),source_row=item.get('source_row'))
                flag=corrected
                if 'metal' not in columns:columns.insert(0,'metal')
            missing=[name for name,val in [('COLLECTION NAME',collection),('Style Name',style),('Variation Styles',members)] if not val]
            if flag not in ('yes','no'):missing.append('Variations (Yes / No)')
            if flag=='yes' and not columns:missing.append('Variation Columns')
            if flag=='no':
                if len(members)>1 or len(colors)>1 or any(c!='metal' for c in columns):
                    issue('error','no_with_multiple_variations',base,'No requires one style and one color; use Yes for linked styles or additional options.')
                if 'metal' not in columns:columns.insert(0,'metal')
            if missing:
                issue('error','incomplete_workbook_instructions',base,', '.join(missing),sheet=item.get('sheet'),source_row=item.get('source_row'));continue
            if base not in members:issue('error','group_does_not_include_current_style',base,','.join(members));continue
            unknown=set(columns)-set(DIMENSIONS)
            if unknown:issue('error','unknown_variation_columns',base,', '.join(sorted(unknown)));continue
            if len(members)!=len(set(members)):issue('error','duplicate_variation_styles',base,','.join(members));continue
            member_orders.setdefault(base,tuple(members))
            signature=(collection,style,flag,tuple(sorted(members)),tuple(columns))
            signatures.append(signature)
        if len(color_sets)!=len(records):continue
        if len(set(color_sets))!=1:
            issue('warning','available_metals_reconciled',base,'Kept explicitly listed colors separate by karat: '+str([sorted(c) for c in color_sets]))
        if not defaults:
            issue('error','missing_default_metal',base,'Fill the existing default metal column for this style.');continue
        default_records=sorted(defaults,key=lambda p:p[0]!='14K')
        defaults_by_base[base]=default_records[0][1]
        if len({c for _,c in defaults})>1:
            issue('warning','purity_default_color_difference',base,'14K default color is used for the 14K master candidate.')
        if len(signatures)!=len(records):continue
        if len(set(signatures))!=1:
            if len({s[:2] for s in signatures})!=1:
                issue('error','inconsistent_instructions_between_purities',base,'Collection or style differs across karats.');continue
            issue('warning','first_group_instruction_used',base,'First source grouping instructions retained across karats.')
        signature=signatures[0];declared[base]=signature
    # The first source declaration owns all listed styles. A later group
    # may keep only its unclaimed members; never duplicate a member/SKU.
    claimed=set();group_specs=[]
    for base,signature in declared.items():
        proposed=member_orders[base];members=tuple(b for b in proposed if b not in claimed)
        if not members:continue
        removed=[b for b in proposed if b in claimed]
        if removed:
            issue('warning','overlapping_group_first_used',base,'Previously claimed styles skipped: '+','.join(removed))
        claimed.update(members)
        split=next((r for r in rules.get('approved_group_splits',[])
                    if set(r['members'])==set(proposed)),None)
        if split:
            standalone=set(split['standalone']) & set(members)
            remaining=tuple(b for b in members if b not in standalone)
            if remaining:
                group_specs.append((remaining,remaining[0],signature[4]))
            for b in members:
                if b in standalone:
                    group_specs.append(((b,),b,declared.get(b,signature)[4]))
            if standalone:
                issue('warning','approved_group_split',base,'Previously confirmed separate masters: '+','.join(sorted(standalone)))
        else:group_specs.append((members,base,signature[4]))
    output=[]
    from source_audit import is_approved_material_exclusion
    source_bases={i['base'] for i in items}|{d.get('stock_number') for d in diagnostics or [] if d.get('quarantined') and not is_approved_material_exclusion(d)}
    bad_bases={b for b in source_bases if any(e['severity']=='error' and e['stock_number'] in (b,str(b)+'-14K',str(b)+'-18K') for e in events)}
    for members,owner,columns in group_specs:
        bases=[b for b in members if b in declared]
        if not bases:continue
        unresolved=[b for b in members if b in source_bases and (b not in declared or b in bad_bases)]
        if unresolved:
            issue('error','group_source_member_unresolved',','.join(bases),'Entire group held because present source members are unresolved: '+','.join(sorted(unresolved)));continue
        missing=set(members)-set(bases)
        if missing:
            issue('warning','group_members_deferred',','.join(bases),'These styles can be added later: '+','.join(sorted(missing)))
        members=tuple(bases)
        records=[i for b in members for i in by_base[b]]
        collection,style=declared[members[0]][:2]
        invalid_prices=[i for i in records if any(_number(i.get(f)) is None or _number(i.get(f))<=0 for f in ['dc','srp'])]
        if invalid_prices:
            issue('error','invalid_client_prices',','.join(bases),'DC and SRP must be positive numeric values for every style/purity.');continue
        group_error_start=len(events)
        group_rows=[]
        for base in members:
            collection,style=declared[base][:2]
            for item in sorted(by_base[base],key=lambda x:x['purity']):
                colors=colors_by_purity[base,item['purity']]
                default=defaults_by_purity[base,item['purity']]
                draft_item=dict(item,variation='NO')
                draft,_=core.convert_items([draft_item],image_map,collection='Auto')
                fallback=draft.iloc[0].to_dict()
                for color in colors:
                    sku=f"{base}-{item['purity']}{color}";row=dict(fallback)
                    row['Stock Number']=sku;row['Metal']=core._metal_name(item['purity'],color)
                    candidates=profiles.get(sku,[])
                    exact_profile=bool(candidates)
                    if not candidates:
                        candidates=[p for p in profiles_by_base.get(base,[]) if f"-{item['purity']}" in p['Stock Number']] or profiles_by_base.get(base,[])
                    context=[p for p in candidates if _sku_base(p.get('Master Stock','')) in members]
                    candidates=context or candidates
                    if candidates:
                        for field in candidates[0]:
                            if field in ('Stock Number','Master Stock','Metal','Metal Total Weight','Side Stone Total Cost','Total Labour Cost') or field.startswith('Available ') or field=='Supported Shape Variations':continue
                            if not exact_profile and field in ('Short Title','Description','barcode No'):continue
                            values={p.get(field,'') for p in candidates}
                            if len(values)==1:row[field]=next(iter(values))
                            else:issue('error','saved_mapping_conflict',sku,'Client instructions do not resolve '+field)
                        # Keep explicit size/length policies; other availability is rebuilt below.
                        for field in ['Available Ring Size','Available Config Field 7']:
                            values={p.get(field,'') for p in candidates}
                            if len(values)==1:row[field]=next(iter(values))
                            else:issue('error','size_length_policy_conflict',sku,field)
                    # Add newly recognized stones to saved comments without
                    # changing approved center/side assignments or diamond
                    # grades. New items already contain these in the draft.
                    if candidates:
                        extra=[st for st in item.get('centers',[])+item.get('sides',[])
                               if any(t in core.ADDITIONAL_STONE_CODES for t in core._toks(st.get('description','')))]
                        lines=core._grouped(extra)
                        missing_lines=[line for line in lines if line.casefold() not in str(row.get('Comments','')).casefold()]
                        if missing_lines:row['Comments']='\n'.join(filter(None,[row.get('Comments',''),'Additional Stone Details']+missing_lines))
                    # Explicit private rules can refresh an incomplete historical
                    # stone profile from the current, fully recognized source.
                    stone_rule=rules.get('source_stone_overrides',{}).get(sku)
                    if stone_rule:
                        stones=item.get('centers',[])+item.get('sides',[])
                        parsed_total=sum(s['carat'] for s in stones)
                        expected=_number(item.get('total_dia'))
                        valid=(stones and not item.get('unrecognized_stones')
                               and stone_rule.get('shape') in {s['shape'] for s in stones}
                               and (not expected or abs(_number(parsed_total)-expected)<=Decimal('0.01')))
                        if not valid:
                            issue('error','source_stone_override_unresolved',sku,
                                  'Approved stone refresh requires recognized source stones, the approved shape and a matching total weight.')
                        else:
                            for field in ['Weight','Center Carat Weight','Center Color','Center Clarity',
                                          'Side Carat Weight','Side Total Stones','Comments']:
                                row[field]=fallback.get(field,'')
                            row['Shape']=stone_rule['shape']
                            sides=item.get('sides',[])
                            side_shapes={s['shape'] for s in sides}
                            row['Side Stone Shape']='Mixed' if len(side_shapes)>1 else next(iter(side_shapes),'')
                            side_colors={s['color'] for s in sides}
                            if len(side_colors)>1:row['Side Color']='Mixed'
                    # When the known center is still in the edited lines, the
                    # client-stone step below keeps it; rebuild only otherwise.
                    if item.get('refresh_stones') and not stone_rule and resolve.saved_center_lines(item,row) is None:
                        center=resolve.dominant_center(item)
                        weighed=[s for s in resolve.weight_stones(item) if s is not center]
                        shapes={s['shape'] for s in resolve.stones(item)}
                        if center:row['Shape']=center['shape']
                        elif row.get('Shape') not in shapes:row['Shape']=fallback.get('Shape','')
                        row['Center Carat Weight']=core._fmt(center['carat']) if center else ''
                        row['Side Carat Weight']=core._fmt(sum(s['carat'] for s in weighed))
                        row['Side Total Stones']=core._fmt(sum(s['pcs'] for s in weighed))
                        side_shapes={s['shape'] for s in weighed}
                        row['Side Stone Shape']='Mixed' if len(side_shapes)>1 else next(iter(side_shapes),'')
                        row['Comments']=core._build_comment([center] if center else [],[s for s in resolve.stones(item) if s is not center])
                    current_group=COLLECTION_GROUPS.get(row.get('Config Field 13',''),'')
                    known_label=_key(style) in {_key(s) for s in rules.get('source_labels',{}).get(base,[])}
                    matching_style=_key(style)==_key(row.get('Jewelry Style'))
                    approved_classification=classification_fingerprint(item.get('instructions',{})) in rules.get('approved_classification_inputs',{}).get(base,[])
                    if not candidates or (not approved_classification and (current_group!=_group_name(collection) or not (known_label or matching_style))):
                        classification=core.resolve_classification({'base':base,'remark':style,'source_collection':'','source_style':style},collection)
                        c,st,cf,tags,message=classification
                        if not message:
                            row.update({'Config Field 13':c,'Jewelry Style':st,'Config Field 14':cf,'Tags':tags})
                        else:issue('error','unresolved_collection_style',sku,message)
                    row['Total Price']=core._fmt(item['dc']);row['Config Field 17']=core._fmt(item['srp'])
                    if item['srp']<item['dc']:issue('error','srp_below_dc',sku,'SRP must not be below DC.')
                    row['Default Metal (MASTER STOCK)']=' '.join(core.COLOR_NAME[c] for c in default)+' Gold'
                    urls=list(dict.fromkeys(image_map.get((base,color),[])))[:8]
                    for n in range(1,9):row[f'Image Url {n}']=urls[n-1] if n<=len(urls) else ''
                    if not urls:issue('warning','missing_exact_color_image',sku,'No image for this base/color in the supplied CSV.')
                    for field in ['Available Metals','Available Config field 11','Available Center Carat Weight','Supported Shape Variations','Available Config Field 6']:row[field]=''
                    if exact_profile and candidates:
                        previous_metals={p.get('Metal','') for p in candidates}
                        if len(previous_metals)==1:
                            old_metal=next(iter(previous_metals))
                            if old_metal and old_metal!=row['Metal']:
                                for text_field in ['Short Title','Description']:row[text_field]=row.get(text_field,'').replace(old_metal,row['Metal'])
                    # Reviewed private exceptions are scoped to a source style and
                    # active client-declared dimensions. Never change its group.
                    for dimension, policy in rules.get('approved_option_policies',{}).get(base,{}).items():
                        if dimension in ('ringsize','length') and dimension in columns:
                            available=DIMENSIONS[dimension][1]
                            if not row.get(available):row[available]=policy
                    for dimension, policy in standard_policies.items():
                        available=DIMENSIONS[dimension][1];current=str(row.get(available) or '').strip()
                        invalid=dimension=='ringsize' and any((n:=_number(v)) is None or n*4!=(n*4).to_integral_value() for v in current.split('#') if v.strip())
                        if (dimension in columns and not current) or invalid:
                            row[available]=policy
                            issue('warning','standard_option_range_used',sku,('Invalid' if invalid else 'Blank')+' '+dimension+' range filled with the single range used across the live inventory.')
                    approved_shape=rules.get('approved_source_shapes',{}).get(base)
                    if approved_shape and 'shape' in columns:
                        stones=item.get('centers',[])+item.get('sides',[])
                        source_shapes={s['shape'] for s in stones if s['shape']}
                        shape_matches=approved_shape in source_shapes or (approved_shape=='Mixed' and len(source_shapes)>1)
                        if not shape_matches or item.get('unrecognized_stones'):
                            issue('error','approved_source_shape_unresolved',sku,'Reviewed selectable shape is not present in recognized source stones.')
                        else:row['Shape']=approved_shape
                    reviewed_center=False
                    pricing_center=None
                    center_match=rules.get('approved_center_stone_matches',{}).get(base)
                    if (base in rules.get('approved_single_piece_centers',[]) or center_match) and 'centercaratweight' in columns:
                        stones=item.get('centers',[])+item.get('sides',[])
                        singles=[s for s in stones if s['pcs']==1]
                        if center_match:
                            singles=[s for s in singles if s['shape']==center_match['shape'] and _number(s['carat'])==_number(center_match['carat'])]
                            if stone_fingerprint(item) not in center_match['fingerprints']:singles=[]
                        if (len(singles)!=1 or item.get('unrecognized_stones')
                            or (item.get('centers') and item['centers']!=singles)):
                            issue('error','approved_single_piece_center_unresolved',sku,'Reviewed center assignment requires one recognized single-piece source stone.')
                        else:
                            center=singles[0]; sides=[s for s in stones if s is not center]
                            row['Shape']=center['shape']
                            row['Center Carat Weight']=core._fmt(center['carat'])
                            row['Side Carat Weight']=core._fmt(sum(s['carat'] for s in sides))
                            row['Side Total Stones']=core._fmt(sum(s['pcs'] for s in sides))
                            shapes={s['shape'] for s in sides}
                            row['Side Stone Shape']='Mixed' if len(shapes)>1 else next(iter(shapes),'')
                            # Repartition stone detail only; retain established grade policy.
                            row['Comments']=core._build_comment([center],sides)
                            reviewed_center=True
                            pricing_center=center
                    # The workbook's own single main stone replaces a missing or
                    # materially different saved center for declared selectors.
                    source_center=resolve.dominant_center(item)
                    if (source_center and not reviewed_center and not approved_shape
                        and not rules.get('approved_pricing_center_matches',{}).get(base)
                        and (not candidates or {'shape','centercaratweight'} & set(columns))):
                        saved_center=_number(row.get('Center Carat Weight',''))
                        wrong_shape='shape' in columns and row.get('Shape')!=source_center['shape']
                        missing='centercaratweight' in columns and not saved_center
                        wrong_weight='centercaratweight' in columns and saved_center and abs(saved_center-_number(source_center['carat']))>Decimal('0.1')
                        if not candidates or wrong_shape or missing or wrong_weight:
                            others=[s for s in resolve.stones(item) if s is not source_center]
                            weighed=[s for s in others if s['color'] not in resolve.NON_DIAMOND]
                            if candidates:
                                issue('warning','center_taken_from_source',sku,'Saved center '+str(row.get('Shape'))+' '+str(row.get('Center Carat Weight') or 'blank')+' replaced by the workbook center '+source_center['shape']+' '+core._fmt(source_center['carat'])+'.',sheet=item.get('sheet'),source_row=item.get('source_row'))
                            row['Shape']=source_center['shape']
                            row['Center Carat Weight']=core._fmt(source_center['carat'])
                            row['Side Carat Weight']=core._fmt(sum(s['carat'] for s in weighed))
                            row['Side Total Stones']=core._fmt(sum(s['pcs'] for s in weighed))
                            shapes={s['shape'] for s in weighed}
                            row['Side Stone Shape']='Mixed' if len(shapes)>1 else next(iter(shapes),'')
                            row['Comments']=core._build_comment([source_center],others)
                            reviewed_center=True
                            pricing_center=source_center
                    if not rules.get('approved_pricing_center_matches',{}).get(base):
                        from pricing_fields import apply_single_stone_center
                        single_center=apply_single_stone_center(item,row)
                        if single_center is not None:
                            reviewed_center=True
                            pricing_center=single_center
                    # The client file is the source for every stone detail. Saved
                    # records only say which client stone is the center.
                    if candidates and not reviewed_center and not stone_rule and resolve.source_is_complete(item):
                        center_lines=resolve.saved_center_lines(item,row)
                        if center_lines is None:
                            issue('warning','saved_center_not_in_client_lines',sku,'Saved center '+str(row.get('Shape'))+' '+str(row.get('Center Carat Weight'))+' is not identifiable in the client stone lines; saved details kept.',sheet=item.get('sheet'),source_row=item.get('source_row'))
                        else:
                            row.update(resolve.client_stone_fields(item,row,center_lines))
                            if _number(row.get('Center Carat Weight','')) and len(center_lines)==1 and any(center_lines[0] is s.get('record') for s in item.get('pricing_stones',[])):
                                pricing_center=center_lines[0]
                    if not exact_profile:
                        if not candidates and not item.get('centers') and not reviewed_center:issue('warning','new_style_center_assignment_review',sku,'No explicit CS marker; parsed stones are side stones. Confirm center/side assignment.')
                        if 'caratweight' in columns and not row.get('Config field 11'):row['Config field 11']=row.get('Weight','')
                        _source_titles(row,item,_group_name(collection))
                    if item.get('total_dia_present'):
                        row['Weight']=_source_weight(item['total_dia'])
                        if 'caratweight' in columns or row.get('Config field 11'):
                            row['Config field 11']=row['Weight']
                        if item.get('jtype'):
                            row['Jewelry Sub-Category']=item['jtype']
                        elif base.startswith('SRBA-'):
                            row['Jewelry Sub-Category']='Bangle'
                        _apply_confirmed_style_name(row,item.get('source_display_style',''))
                        _source_titles(row,item,_group_name(collection))
                    row['Center Carat Weight']=_normal_center_weight(row.get('Center Carat Weight',''))
                    if 'pricing_stones' in item:
                        from pricing_fields import pricing_values
                        values,pricing_notes=pricing_values(item,row,pricing_center,
                            rules.get('approved_pricing_center_matches',{}).get(base))
                        row.update(values)
                        for kind,detail in pricing_notes:
                            issue('warning',kind,sku,detail,sheet=item.get('sheet'),source_row=item.get('source_row'))
                    normalize_grades(row,item,pricing_category_authoritative='pricing_stones' in item)
                    if _number(row.get('Side Carat Weight',''))==0:row['Side Carat Weight']=''
                    _normalize_profile_taxonomy(row)
                    for fld in ('Config field 11','Center Carat Weight'):
                        value=str(row.get(fld,'') or '').strip()
                        if '#' not in value:continue
                        weight=_number(row.get('Weight','')) if fld=='Config field 11' else None
                        matches=[v.strip() for v in value.split('#') if weight is not None and _number(v)==weight]
                        if matches:
                            row[fld]=matches[0]
                            issue('warning','scalar_carat_recovered',sku,'Replaced malformed scalar '+fld+' using its matching verified Weight.')
                        else:issue('error','invalid_scalar_carat',sku,fld+' must be a scalar, not '+value+'.')
                    for field in ['Config Field 13','Jewelry Style','Config Field 14','Tags']:
                        if not row.get(field):issue('error','missing_classification',sku,field)
                    group_rows.append(row)
        taxonomy_by_style=defaultdict(set)
        for row in group_rows:
            taxonomy_by_style[_sku_base(row['Stock Number'])].add(tuple(
                tuple(sorted(v.strip().casefold() for v in str(row.get(f,'')).split(',') if v.strip())) if f=='Tags'
                else str(row.get(f,'')).strip().casefold() for f in TAXONOMY_FIELDS))
        for base,variants in taxonomy_by_style.items():
            if len(variants)>1:
                issue('error','inconsistent_style_taxonomy',base,'Metal variants of one design have conflicting collection/style/tag mappings; review the saved profile.')
        if any(e['severity']=='error' for e in events[group_error_start:]):
            issue('error','group_mapping_unresolved',','.join(members),'Entire group held until its mapping/source errors are resolved.');continue
        # Any listed style can be the parent. Pick the first listed style
        # having an uploaded 14K variant in its own existing default color.
        master='';master_style='';master_default=''
        generated_skus={r['Stock Number'] for r in group_rows}
        for base in members:
            candidate=f"{base}-14K{defaults_by_base[base]}"
            if candidate in generated_skus:
                master,master_style,master_default=candidate,base,defaults_by_base[base]
                break
        if not master:
            for base in members:
                for purity in ('18K',):
                    color=defaults_by_purity.get((base,purity))
                    candidate=f"{base}-{purity}{color}"
                    if candidate in generated_skus:
                        master,master_style,master_default=candidate,base,color
                        break
                if master:break
        if not master:
            issue('error','no_default_master',','.join(members),'No generated variant matches its source default.');continue
        for row in group_rows:
            row['Master Stock']=master
            row['Default Metal (MASTER STOCK)']=COLOR_NAMES[master_default]+' Gold'
        # A declared weight selector must have a scalar on every member;
        # old inventory may have the weight in Weight but a blank CF11.
        if 'caratweight' in columns and len({_option_key(r.get('Weight','')) for r in group_rows if r.get('Weight','')})>1:
            for row in group_rows:
                if not row.get('Config field 11') and row.get('Weight'):
                    row['Config field 11']=row['Weight']
                    issue('warning','declared_carat_weight_filled',row['Stock Number'],'Filled blank CF11 from existing generated Weight.')
        # Metal is a source-defined selector whenever multiple offered
        # metals/karats exist. No other undeclared dimension is invented.
        if 'metal' not in columns and len({r['Metal'] for r in group_rows})>1:
            columns=('metal',)+tuple(columns)
            issue('warning','metal_selector_added',master,'Multiple generated metal options require the Metal selector.')
        # Only one carat selector should be exposed. Prefer center weight
        # when every child has a value and it determines the other weight
        # within the earlier metal/shape/color context. Otherwise use total
        # weight if it can represent the complete group without losing choices.
        carat_dims=('centercaratweight','caratweight')
        if all(name in columns and len({_option_key(r.get(DIMENSIONS[name][0],'')) for r in group_rows if str(r.get(DIMENSIONS[name][0],'')).strip()})>1 for name in carat_dims):
            context=[DIMENSIONS[n][0] for n in columns if n in ('metal','shape','stonecolor')]
            def can_select(name,other):
                field,other_field=DIMENSIONS[name][0],DIMENSIONS[other][0]
                dependent=defaultdict(set)
                for row in group_rows:
                    value=_option_key(row.get(field,''))
                    if not value:return False
                    key=tuple(_option_key(row.get(f,'')) for f in context)+(value,)
                    # Missing details do not create independent stone choices.
                    other_value=_option_key(row.get(other_field,''))
                    if other_value:dependent[key].add(other_value)
                return all(len(values)<=1 for values in dependent.values())
            if can_select(*carat_dims):excluded='caratweight'
            elif can_select(*reversed(carat_dims)):excluded='centercaratweight'
            else:
                issue('error','independent_carat_selectors',master,'Neither carat field alone can distinguish every variant. Confirm a single selectable carat field or separate the group.')
                continue
            columns=tuple(n for n in columns if n!=excluded)
        # Ordered columns define parent-to-child option dependencies.
        parents=[]
        # The hierarchy orders applicable selectors; a scalar constant is a
        # product detail even when a broad template declares that dimension.
        active_columns=[]
        for name in columns:
            field,available=DIMENSIONS[name]
            if field and len({_option_key(r.get(field,'')) for r in group_rows if str(r.get(field,'')).strip()}) <= 1:
                for row in group_rows:row[available]=''
                continue
            active_columns.append(name)
            if field is None:
                values={r.get(available,'') for r in group_rows}
                if not any(values):issue('error','missing_option_policy',master,'Provide an approved '+name+' range; it cannot be inferred from one sample size.')
                continue
            for row in group_rows:
                matching=[r for r in group_rows if all(_option_key(r.get(p,''))==_option_key(row.get(p,'')) for p in parents)]
                unique={}
                for r in matching:
                    value=str(r.get(field,'')).strip()
                    if value:unique.setdefault(_option_key(value),value)
                values=list(unique.values())
                def sort(v):
                    n=_number(v);return (0,n) if n is not None else (1,v.casefold())
                values=sorted(values,key=sort)
                if name=='centercaratweight':
                    # Selectable whole carats must have one decimal digit;
                    # preserve the scalar value and any fractional precision.
                    values=[format(n,'.1f') if (n:=_number(v)) is not None and n==n.to_integral_value() else v for v in values]
                row[available]='#'.join(values) if len(values)>1 else ''
            parents.append(field)
        for name,(field,available) in DIMENSIONS.items():
            if not field or name in columns or len({_option_key(r.get(field,'')) for r in group_rows if r.get(field,'')})<=1:continue
            # A varying scalar detail is not automatically a selector.
            # It is a real issue only if the same design has conflicting
            # nonblank values, or the declared selections cannot distinguish
            # the rows with different values.
            by_selection=defaultdict(set);by_design=defaultdict(set)
            for row in group_rows:
                value=_option_key(row.get(field,''))
                if not value:continue
                by_selection[tuple(_option_key(row.get(p,'')) for p in parents)].add(value)
                by_design[_sku_base(row['Stock Number'])].add(value)
            conflict=any(len(values)>1 for values in list(by_selection.values())+list(by_design.values()))
            issue('error' if conflict else 'warning',
                  'undeclared_variation_attribute' if conflict else 'nonselector_detail_varies',
                  master,('Add '+name+' to Variation Columns or correct grouping. Conflicting values: ' if conflict else name+' varies only between distinguishable products; retain as detail. Values: ')+json.dumps({r['Stock Number']:str(r.get(field,'')) for r in group_rows},sort_keys=True))
        # Distinct styles can share a selectable tuple; unlike repeated
        # SKU records, these are not safe to drop. Report them for review.
        selection_rows=defaultdict(list)
        for row in group_rows:
            selection_rows[tuple(_option_key(row.get(p,'')) for p in parents)].append(row)
        collisions=[]
        for key,rows in selection_rows.items():
            if len({_sku_base(r['Stock Number']) for r in rows})<2:continue
            # A declared size/length selector can distinguish the designs
            # only if their approved options do not overlap.
            for index,a in enumerate(rows):
                for b in rows[index+1:]:
                    if _sku_base(a['Stock Number'])==_sku_base(b['Stock Number']):continue
                    separated=False
                    for dim in ('ringsize','length'):
                        if dim not in active_columns:continue
                        opt= DIMENSIONS[dim][1]
                        pa={_option_key(x) for x in str(a.get(opt,'')).split('#') if x}
                        pb={_option_key(x) for x in str(b.get(opt,'')).split('#') if x}
                        if pa and pb and not pa&pb:separated=True
                    if not separated:collisions.append({'selection':dict(zip(parents,key)),'styles':[a['Stock Number'],b['Stock Number']]})
        if collisions:
            issue('warning','duplicate_variation_selection',master,'Distinct styles share selectable options; confirm grouping or distinguishing selector. '+json.dumps(collisions))
        for row in group_rows:
            for name in ('ringsize','length'):
                available=DIMENSIONS[name][1]
                if len({_option_key(v) for v in str(row.get(available,'')).split('#') if v.strip()})<=1:row[available]=''
        for name,(field,available) in DIMENSIONS.items():
            option_groups={}
            for row in group_rows:
                value=row.get(available,'')
                if value:option_groups[value]=option_groups.get(value,0)+1
            for value,count in option_groups.items():
                availability_trace.append(dict(master_stock=master,column=available,source_column=field or 'saved size/length policy',
                                               options=value,rows=count,declared_order=','.join(active_columns)))
        traces.append(dict(master_stock=master,variation_styles=','.join(members),collection=collection,style=style,
                           variation_columns=','.join(active_columns),master_style=master_style,default_color=master_default,variants=len(group_rows),
                           rule='First listed style with its source default in 14K, or 18K if no 14K exists.'))
        output.extend(group_rows)
    columns=list(core.COLUMNS)+['Default Metal (MASTER STOCK)','Best Selling Items ']
    df=pd.DataFrame(output).reindex(columns=columns).fillna('')
    issue_df=pd.DataFrame(events,columns=['severity','issue','stock_number','details','sheet','source_row']).fillna('')
    issue_df['action']='Correct the indicated workbook fields and upload again; no separate inventory CSV is required.'
    errors=int(issue_df.severity.eq('error').sum());warnings=int(issue_df.severity.eq('warning').sum())
    summary=dict(mode='confirmation_workbook',candidate_rows=len(df),client_base_styles=len(by_base),
                 matching_base_styles=sum(b in profiles_by_base for b in by_base),
                 new_client_base_styles=sum(b not in profiles_by_base for b in by_base),
                 blocking_issues=errors,warnings=warnings,publish_ready=errors==0,masters_created=len(traces))
    empty=pd.DataFrame()
    reports=dict(summary=summary,issues=issue_df,client_actions=issue_df.groupby(['severity','issue','action']).size().reset_index(name='occurrences'),
                 differences=empty,master_trace=pd.DataFrame(traces),availability_audit=pd.DataFrame(availability_trace),new_items=empty)
    return df,reports



