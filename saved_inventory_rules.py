"""Load private conversion rules from the uploaded client workbook.

This module contains no inventory data. The optional deployment setting
SMILING_ROCKS_RULES_FILE can point to a private zlib JSON file. Normal operation
reads the hidden _VDB_Rules sheet in the supplied client workbook/template.
"""
import base64
import io
import json
import os
import shutil
import tempfile
from pathlib import PurePosixPath
import zipfile
import zlib
import xml.etree.ElementTree as E

NS={'s':'http://schemas.openxmlformats.org/spreadsheetml/2006/main',
    'r':'http://schemas.openxmlformats.org/officeDocument/2006/relationships'}


def _read_workbook(source):
    with zipfile.ZipFile(source) as archive:
        if 'xl/workbook.xml' not in archive.namelist():
            for name in archive.namelist():
                if name.lower().endswith('.xlsx') and not name.startswith('__MACOSX/'):
                    with archive.open(name) as original,tempfile.TemporaryFile() as nested:
                        shutil.copyfileobj(original,nested);nested.seek(0)
                        rules=_read_workbook(nested)
                    if rules:return rules
            return None
        book=E.fromstring(archive.read('xl/workbook.xml'))
        sheet=next((s for s in book.findall('s:sheets/s:sheet',NS) if s.get('name')=='_VDB_Rules'),None)
        if sheet is None:return None
        rid=sheet.get('{'+NS['r']+'}id')
        relationships=E.fromstring(archive.read('xl/_rels/workbook.xml.rels'))
        target=next(r.get('Target') for r in relationships if r.get('Id')==rid)
        if target.startswith('/'):path=target.lstrip('/')
        else:path=str(PurePosixPath('xl')/target)
        if '..' in PurePosixPath(path).parts:raise ValueError('Invalid saved-rule worksheet path.')
        root=E.fromstring(archive.read(path));shared=[]
        if 'xl/sharedStrings.xml' in archive.namelist():
            shared=[''.join(si.itertext()) for si in E.fromstring(archive.read('xl/sharedStrings.xml'))]
        values={}
        for row in root.findall('s:sheetData/s:row',NS):
            for c in row:
                if c.get('t')=='inlineStr':value=''.join(c.find('s:is',NS).itertext())
                elif c.get('t')=='s':value=shared[int(c.findtext('s:v','0',NS))]
                else:value=c.findtext('s:v','',NS)
                values[c.get('r')]=value
        if values.get('A1')!='VDB_RULES_V1':raise ValueError('Unrecognized saved conversion rules version.')
        chunks=[(int(key[1:]),value) for key,value in values.items() if key.startswith('A') and key[1:].isdigit() and int(key[1:])>=4]
        encoded=''.join(value for _,value in sorted(chunks))
        return json.loads(zlib.decompress(base64.b64decode(encoded)))


def load_rules(sources=None):
    found=None
    for source in sources or []:
        rules=_read_workbook(source)
        if rules is not None:
            if found is not None and found!=rules:raise ValueError('Uploaded workbooks contain different saved rule versions.')
            found=rules
    if found is not None:return found
    private_path=os.environ.get('SMILING_ROCKS_RULES_FILE')
    if private_path:
        with open(private_path,'rb') as f:return json.loads(zlib.decompress(f.read()))
    return {'profiles':{},'source_labels':{}}



def embed_rules(source, destination, rules):
    """Embed private rules without rewriting any existing product/photo ZIP part.

    This does not publish catalogue contents. Callers keep the resulting workbook
    and JSON/zlib payload private; only this generic writer belongs in Git.
    """
    from pathlib import Path
    import re
    source=Path(source);destination=Path(destination)
    encoded=base64.b64encode(zlib.compress(json.dumps(rules,separators=(',',':')).encode())).decode()
    tag=lambda name:'{'+NS['s']+'}'+name
    with zipfile.ZipFile(source) as original:
        book=E.fromstring(original.read('xl/workbook.xml'));rels=E.fromstring(original.read('xl/_rels/workbook.xml.rels'))
        types=E.fromstring(original.read('[Content_Types].xml'));sheets=book.find(tag('sheets'))
        existing=next((s for s in sheets if s.get('name')=='_VDB_Rules'),None)
        if existing is None:
            index=max([int(re.search(r'sheet(\d+)\.xml$',n)[1]) for n in original.namelist() if re.search(r'^xl/worksheets/sheet\d+\.xml$',n)]+[0])+1
            part=f'xl/worksheets/sheet{index}.xml'
            rid='rId'+str(max([int(m[1]) for r in rels if (m:=re.fullmatch(r'rId(\d+)',r.get('Id','')))]+[0])+1)
            E.SubElement(sheets,tag('sheet'),{'name':'_VDB_Rules','sheetId':str(max(int(s.get('sheetId')) for s in sheets)+1),
                             '{'+NS['r']+'}id':rid,'state':'veryHidden'})
            E.SubElement(rels,'{http://schemas.openxmlformats.org/package/2006/relationships}Relationship',
                Id=rid,Type=NS['r']+'/worksheet',Target=part[3:])
            E.SubElement(types,'{http://schemas.openxmlformats.org/package/2006/content-types}Override',PartName='/'+part,
                ContentType='application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml')
        else:
            existing.set('state','veryHidden');rid=existing.get('{'+NS['r']+'}id')
            target=next(r.get('Target') for r in rels if r.get('Id')==rid)
            part=target.lstrip('/') if target.startswith('/') else str(PurePosixPath('xl')/target)
        root=E.Element(tag('worksheet'));data=E.SubElement(root,tag('sheetData'))
        values={1:'VDB_RULES_V1',2:'Private reviewed inventory conventions. Keep this sheet.',3:str(rules.get('revision',''))}
        values.update({n+4:encoded[start:start+30000] for n,start in enumerate(range(0,len(encoded),30000))})
        for number,value in values.items():
            r=E.SubElement(data,tag('row'),r=str(number));c=E.SubElement(r,tag('c'),r=f'A{number}',t='inlineStr')
            E.SubElement(E.SubElement(c,tag('is')),tag('t')).text=value
        updates={part:E.tostring(root,encoding='utf-8',xml_declaration=True),
                 'xl/workbook.xml':E.tostring(book,encoding='utf-8',xml_declaration=True),
                 'xl/_rels/workbook.xml.rels':E.tostring(rels,encoding='utf-8',xml_declaration=True),
                 '[Content_Types].xml':E.tostring(types,encoding='utf-8',xml_declaration=True)}
        destination.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=destination.parent,suffix='.xlsx',delete=False) as handle:temporary=Path(handle.name)
        try:
            with zipfile.ZipFile(temporary,'w',zipfile.ZIP_DEFLATED,allowZip64=True) as output:
                for info in original.infolist():
                    if info.filename in updates:output.writestr(info,updates[info.filename])
                    else:
                        with original.open(info.filename) as inp,output.open(info,'w') as out:shutil.copyfileobj(inp,out)
                if part not in original.namelist():output.writestr(part,updates[part])
            os.replace(temporary,destination)
        finally:
            temporary.unlink(missing_ok=True)
