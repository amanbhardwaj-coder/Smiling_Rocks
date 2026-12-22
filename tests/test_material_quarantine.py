import io
import unittest
from openpyxl import Workbook
import app
from test_converter import quotation
from test_workbook_inventory import confirmed,rules
from test_inventory_reconcile import row
from workbook_inventory import build_from_items


def mixed_book(include_unknown=True):
    w=Workbook();s=w.active;s.title='14K'
    s.append(['No.','Style No','Description','D. Pcs','Gm/Cts','DC','SRP','DEFAULT METAL COLOR'])
    for n,base,metal in [(1,'SRR-90001WHT','WG'),(2,'SRBH-90002WHT',' SILVER'),(3,'SRR-90003WHT','BLUE'),(4,'SRNL-90004WHT','14K - FINDING'),(5,'SRR-90005WHT','YG')]:
        if not include_unknown and metal=='BLUE':continue
        s.append([n,base,'RING',None,None,100,250,metal]);s.append([None,None,'RND - WHSR',1,.5])
    b=io.BytesIO();w.save(b);b.seek(0);return b

class MaterialQuarantineTests(unittest.TestCase):
    def test_unknown_and_non_gold_rows_do_not_stop_healthy_neighbors(self):
        diagnostics=[];items=app.extract(mixed_book(),diagnostics)
        self.assertEqual([i['base'] for i in items],['SRR-90001WHT','SRR-90005WHT'])
        self.assertEqual({r['stock_number'] for r in diagnostics},{'SRBH-90002WHT','SRR-90003WHT','SRNL-90004WHT'})
        self.assertTrue(all(r['source_row'] and r['sheet']=='14K' and r['raw_value'] for r in diagnostics))
        self.assertEqual({r['issue'] for r in diagnostics},{'unsupported_material','unknown_default_metal'})

    def test_legacy_route_returns_quarantine_audit_and_no_fabricated_skus(self):
        result,report,_=app.convert_with_reports([mixed_book()])
        self.assertEqual(len(result),6)
        self.assertEqual(report['summary']['quarantined_source_rows'],3)
        self.assertEqual(report['summary']['approved_excluded_source_rows'],2)
        self.assertEqual(report['summary']['unapproved_excluded_source_rows'],1)
        self.assertFalse(report['summary']['safe_for_replacement'])
        self.assertTrue(report['summary']['partial_output'])
        self.assertEqual(len(report['quarantined_source_rows']),3)

    def test_approved_materials_are_audited_but_not_partial(self):
        result,report,_=app.convert_with_reports([mixed_book(include_unknown=False)])
        self.assertEqual(len(result),6)
        summary=report['summary']
        self.assertEqual(summary['approved_excluded_source_rows'],2)
        self.assertEqual(summary['unapproved_excluded_source_rows'],0)
        self.assertTrue(summary['safe_for_replacement'])
        self.assertTrue(summary['publish_ready'])
        self.assertFalse(summary['partial_output'])

    def test_all_unsupported_returns_audited_empty_result(self):
        result,report,_=app.convert_with_reports([quotation('14K',{'DC':49,'SRP':125},default='SILVER')])
        self.assertTrue(result.empty)
        self.assertFalse(report['summary']['publish_ready'])
        self.assertEqual(report['summary']['quarantined_source_rows'],1)

    def test_material_with_color_word_cannot_become_gold(self):
        result,report,_=app.convert_with_reports([quotation('14K',{'DC':49,'SRP':125},default='White Silver')])
        self.assertTrue(result.empty)
        self.assertEqual(report['summary']['quarantined_source_rows'],1)

    def test_only_applicable_declared_selectors_get_available_values(self):
        source=confirmed(columns='Metal, Shape, Stone Color, Center Carat Weight, Carat Weight')
        r=row();r.update({'Shape':'Round','Config Field 6':'White','Config field 11':'0.50'})
        result,report=build_from_items([source],rules=rules([r]))
        for f in ['Supported Shape Variations','Available Config Field 6','Available Center Carat Weight','Available Config field 11']:
            self.assertTrue(result[f].eq('').all(),f)

    def test_gold_unknown_value_with_color_substring_is_not_accepted(self):
        with self.assertRaises(ValueError):app._metal_color('UNKNOWNWG')

class ReferenceQuarantineTests(unittest.TestCase):
    def test_reference_mode_does_not_reintroduce_quarantined_stock(self):
        import pandas as pd
        from inventory_reconcile import build_inventory
        reference=io.StringIO(pd.DataFrame([row(),row(base='SRBH-90002WHT')]).to_csv(index=False))
        result,report=build_inventory([mixed_book()],reference)
        self.assertFalse(result['Stock Number'].str.startswith('SRBH-90002WHT').any())
        self.assertEqual(report['summary']['quarantined_source_rows'],3)

class CliAuditTests(unittest.TestCase):
    def test_cli_writes_partial_csv_and_audit_for_healthy_rows(self):
        import tempfile,json,zipfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as folder:
            source=Path(folder)/'mixed.xlsx';out=Path(folder)/'inventory.csv';source.write_bytes(mixed_book().getvalue())
            from contextlib import redirect_stdout
            with redirect_stdout(io.StringIO()):app._run_cli([str(source),'-o',str(out)])
            self.assertTrue(out.exists())
            with zipfile.ZipFile(out.with_suffix('.audit.zip')) as z:
                summary=json.loads(z.read('summary.json'))
                self.assertTrue(summary['partial_output']);self.assertFalse(summary['safe_for_replacement'])
                self.assertIn('quarantined_source_rows.csv',z.namelist())

    def test_cli_all_excluded_is_nonzero_and_still_writes_audit(self):
        import tempfile
        from pathlib import Path
        from contextlib import redirect_stdout
        with tempfile.TemporaryDirectory() as folder:
            source=Path(folder)/'silver.xlsx';out=Path(folder)/'inventory.csv';source.write_bytes(quotation('14K',{'DC':49,'SRP':125},default='SILVER').getvalue())
            with self.assertRaises(SystemExit) as error,redirect_stdout(io.StringIO()):app._run_cli([str(source),'-o',str(out)])
            self.assertEqual(error.exception.code,2);self.assertTrue(out.with_suffix('.audit.zip').exists())
