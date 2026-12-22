"""Merge a private uploaded barcode list into final variant rows."""
import io
import csv
import re
from pathlib import Path
import pandas as pd


def _key(value):
    return re.sub(r'[^a-z0-9]', '', str(value or '').lower())


_SCIENTIFIC = re.compile(r'[+-]?\d+(?:\.\d+)?[eE][+-]?\d+')

def _invalid_saved(value):
    return [v.strip() for v in str(value or '').split('#') if _SCIENTIFIC.fullmatch(v.strip())]

def has_invalid_saved_barcodes(inventory):
    return 'barcode No' in inventory and any(_invalid_saved(v) for v in inventory['barcode No'].fillna(''))

def _text(value, number_format=''):
    if value is None:
        return ''
    if isinstance(value, (int, float)):
        if isinstance(value, float) and (not value.is_integer()):
            raise ValueError('Barcode must be text or a whole number.')
        result=str(int(value))
        if len(result)>15:
            raise ValueError('Long numeric Excel barcode may have lost precision; supply it as text.')
        if re.fullmatch('0+', number_format or ''):
            result=result.zfill(len(number_format))
        return result
    result=str(value).strip()
    if _SCIENTIFIC.fullmatch(result):
        raise ValueError('Scientific-notation barcode must be supplied as its full text value.')
    return result


def load_barcodes(source, issues=None):
    """Return exact-SKU lookup, with barcodes kept as text and deduplicated."""
    if isinstance(source, (str, Path)):
        data=Path(source).read_bytes()
    elif isinstance(source, bytes):
        data=source
    elif hasattr(source, 'getvalue'):
        data=source.getvalue()
    else:
        source.seek(0);data=source.read()
    if isinstance(data, str):data=data.encode('utf-8')
    if data.startswith(b'PK'):
        from openpyxl import load_workbook
        wb=load_workbook(io.BytesIO(data),read_only=True,data_only=True)
        try:
            tables=[(s.title,[[(c.value,c.number_format) for c in row] for row in s]) for s in wb]
        finally:
            wb.close()
    else:
        tables=[('CSV',[[(v,'') for v in row] for row in csv.reader(io.StringIO(data.decode('utf-8-sig')))])]
    lookup={};found=False
    for sheet,rows in tables:
        header=None
        for n,row in enumerate(rows[:50]):
            labels=[_key(c[0]) for c in row]
            skus=[j for j,v in enumerate(labels) if v in ('stocknumber','stocknum','sku')]
            codes=[j for j,v in enumerate(labels) if v in ('barcodeno','barcode','barcodes','barcodenumber')]
            if skus and codes:
                header=n;stock_col=skus[0];barcode_col=codes[0];found=True;break
        if header is None:
            continue
        for n,row in enumerate(rows[header+1:],header+2):
            def cell(j):return row[j] if j<len(row) else (None,'')
            sku=_text(*cell(stock_col)).upper()
            try:
                barcode=_text(*cell(barcode_col))
            except ValueError as error:
                if issues is None:raise ValueError(f'{sheet} row {n}: {error}') from error
                issues.append(dict(stock_number=sku,sheet=sheet,source_row=n,details=str(error)))
                continue
            if not sku:
                if barcode:raise ValueError(f'{sheet} row {n}: barcode has no Stock Number.')
                continue
            values=[v.strip() for v in barcode.split('#') if v.strip()]
            if any(_SCIENTIFIC.fullmatch(v) for v in values):
                if issues is None:raise ValueError(f'{sheet} row {n}: supply full barcode text, not scientific notation.')
                issues.append(dict(stock_number=sku,sheet=sheet,source_row=n,details='Supply full barcode text, not scientific notation.'))
                continue
            existing=lookup.setdefault(sku,[])
            for value in values:
                if value not in existing:existing.append(value)
    if not found:
        raise ValueError('Barcode upload requires Stock Number and barcode No headers.')
    return lookup


def merge_barcodes(inventory, source, reports=None):
    """Uploaded nonblank matches replace saved barcodes; unmatched values survive."""
    result=inventory.copy().fillna('');source_issues=[];lookup=load_barcodes(source,source_issues) if source is not None else {}
    invalid_skus={i['stock_number'] for i in source_issues}
    if 'barcode No' not in result:result['barcode No']=''
    events=[];audit=[];used=set();matched=0;blanked=0;invalid_saved_rows=0
    for index,row in result.iterrows():
        sku=str(row['Stock Number']).strip().upper();values=lookup.get(sku,[])
        old=str(row.get('barcode No','') or '').strip()
        bad_saved=_invalid_saved(old)
        if bad_saved:
            invalid_saved_rows+=1
            events.append(dict(severity='warning',issue='invalid_saved_barcode',stock_number=sku,
                               details='Invalid historical barcode discarded: '+' # '.join(bad_saved)))
        if values:
            value=' # '.join(values);status='matched';matched+=1;used.add(sku)
        elif sku in invalid_skus:
            # An explicitly invalid upload must not fall back to historical
            # values. A separate valid upload for this SKU can still win.
            value='';status='invalid_blank'
        elif bad_saved:
            value=' # '.join(v.strip() for v in old.split('#') if v.strip() and not _SCIENTIFIC.fullmatch(v.strip()))
            status='preserved_valid_existing' if value else 'invalid_blank'
        else:
            value=old;status='preserved_existing' if old else 'missing'
            if source is not None:
                events.append(dict(severity='warning',issue='barcode_upload_unmatched',stock_number=sku,
                                   details='No nonblank exact-SKU barcode in upload; existing value retained.' if old else 'No nonblank exact-SKU barcode in upload.'))
        result.at[index,'barcode No']=value
        if status=='invalid_blank':blanked+=1
        audit.append(dict(stock_number=sku,previous_barcode=old,barcode=value,status=status))
    # Validate the final merged values, including preserved historical values.
    owners={}
    for _,row in result.iterrows():
        sku=str(row['Stock Number']).strip().upper()
        for value in str(row['barcode No'] or '').split('#'):
            value=value.strip()
            if value:owners.setdefault(value,set()).add(sku)
    for value,skus in owners.items():
        if len(skus)>1:
            events.append(dict(severity='error',issue='barcode_assigned_to_multiple_skus',
                               stock_number=','.join(sorted(skus)),details='Barcode '+value+' is assigned to different stock numbers.'))
    output_skus={str(s).strip().upper() for s in result['Stock Number']}
    for invalid in source_issues:
        events.append(dict(severity='warning',issue='invalid_uploaded_barcode',
                           stock_number=invalid['stock_number'],sheet=invalid['sheet'],
                           source_row=invalid['source_row'],details=invalid['details']+
                           (' Invalid value ignored; blank unless another valid upload was supplied.' if invalid['stock_number'] in output_skus
                            else ' Stock number not present in output.')))
    reports=dict(reports or {})
    summary=dict(reports.get('summary',dict(mode='quotation_with_barcodes',candidate_rows=len(result),blocking_issues=0,warnings=0)))
    summary.setdefault('matching_base_styles',0)
    summary.setdefault('new_client_base_styles',result['Stock Number'].str.replace(r'-(?:14K|18K)[WYR]+$','',regex=True).nunique())
    extra=pd.DataFrame(events,columns=['severity','issue','stock_number','details','sheet','source_row'])
    extra['action']='Check the uploaded barcode sheet using complete variant stock numbers; preserve barcode cells as text.'
    reports['issues']=pd.concat([reports.get('issues',pd.DataFrame()),extra],ignore_index=True).fillna('')
    summary['blocking_issues']=int(summary.get('blocking_issues',0))+sum(e['severity']=='error' for e in events)
    summary['warnings']=int(summary.get('warnings',0))+sum(e['severity']=='warning' for e in events)
    summary.update(barcode_matched_rows=matched,barcode_unmatched_rows=len(result)-matched,
                   barcode_unused_skus=len(set(lookup)-used),barcode_invalid_source_rows=len(source_issues),
                   barcode_invalid_saved_rows=invalid_saved_rows,barcode_invalid_blank_rows=blanked,
                   publish_ready=summary['blocking_issues']==0)
    reports.update(summary=summary,barcode_audit=pd.DataFrame(audit))
    reports['barcode_source_issues']=pd.DataFrame(source_issues,columns=['stock_number','sheet','source_row','details'])
    for name in ['master_trace','availability_audit','differences']:
        reports.setdefault(name,pd.DataFrame())
    reports['client_actions']=reports['issues'].groupby(['severity','issue','action']).size().reset_index(name='occurrences')
    return result,reports

