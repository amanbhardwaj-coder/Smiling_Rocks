import io
import unittest
from unittest.mock import patch
import pandas as pd
from openpyxl import Workbook
from barcode_mapping import load_barcodes,merge_barcodes
import app

class BarcodeTests(unittest.TestCase):
    def test_text_leading_zeros_multiple_codes_and_repeated_rows(self):
        data=io.StringIO('Stock Number,barcode No\nSRR-90001WHT-14KW,00123 # 00456\nsrr-90001wht-14kw,00456 # 00789\n')
        self.assertEqual(load_barcodes(data),{'SRR-90001WHT-14KW':['00123','00456','00789']})

    def test_match_includes_purity_and_color_and_preserves_unmatched(self):
        frame=pd.DataFrame({'Stock Number':['SRR-90001WHT-14KW','SRR-90001WHT-18KW','SRR-90001WHT-14KY'],'barcode No':['old','keep','']})
        data=io.StringIO('Stock Number,barcode No\nSRR-90001WHT-14KW,00001\nSRR-90001WHT,99999\n')
        result,report=merge_barcodes(frame,data)
        self.assertEqual(list(result['barcode No']),['00001','keep',''])
        self.assertEqual(report['summary']['barcode_matched_rows'],1)
        self.assertEqual(report['summary']['barcode_unmatched_rows'],2)
        self.assertEqual(report['summary']['barcode_unused_skus'],1)
        self.assertEqual(list(frame['barcode No']),['old','keep',''])

    def test_duplicate_barcode_across_different_skus_blocks(self):
        frame=pd.DataFrame({'Stock Number':['A-14KW','B-14KW']})
        _,report=merge_barcodes(frame,io.StringIO('Stock Number,barcode No\nA-14KW,001\nB-14KW,001\n'))
        self.assertFalse(report['summary']['publish_ready'])
        self.assertEqual(report['summary']['blocking_issues'],1)

    def test_xlsx_supports_preamble_and_zero_number_format(self):
        w=Workbook();s=w.active;s.append(['Barcode sheet']);s.append(['Stock Number','barcode No']);s.append(['A-14KW',123]);s['B3'].number_format='000000'
        b=io.BytesIO();w.save(b);b.seek(0)
        self.assertEqual(load_barcodes(b),{'A-14KW':['000123']})

    def test_missing_header_or_scientific_notation_rejected(self):
        for text in ['Style,Value\nA,123\n','Stock Number,barcode No\nA,1.234E+13\n','Stock Number,barcode No\nA,001 # 1.234E+13\n']:
            with self.assertRaises(ValueError):load_barcodes(io.StringIO(text))

    def test_blank_upload_does_not_erase_existing(self):
        result,report=merge_barcodes(pd.DataFrame({'Stock Number':['A'],'barcode No':['0001']}),io.StringIO('Stock Number,barcode No\nA,\n'))
        self.assertEqual(result.iloc[0]['barcode No'],'0001')
        self.assertTrue(report['summary']['publish_ready'])

    def test_existing_reports_errors_survive_merge(self):
        report={'summary':{'blocking_issues':2,'warnings':0},'issues':pd.DataFrame([{'severity':'error','issue':'old','action':'fix'}])}
        _,new=merge_barcodes(pd.DataFrame({'Stock Number':['A']}),io.StringIO('Stock Number,barcode No\nA,001\n'),report)
        self.assertEqual(new['summary']['blocking_issues'],2)
        self.assertFalse(new['summary']['publish_ready'])
        self.assertNotIn('barcode_matched_rows',report['summary'])

    def test_api_route_merges_barcode_and_audit(self):
        frame=pd.DataFrame({'Stock Number':['A'],'barcode No':['old']})
        with patch.object(app,'extract',return_value=[{}]),patch.object(app,'convert_items',return_value=(frame,set())):
            result,report,_=app.convert_with_reports(['input'],barcodes=io.StringIO('Stock Number,barcode No\nA,001\n'))
        self.assertEqual(result.iloc[0]['barcode No'],'001')
        self.assertIn('barcode_audit',report)

    def test_unrelated_bad_row_is_audited_without_blocking_valid_match(self):
        result,report=merge_barcodes(pd.DataFrame({'Stock Number':['A']}),io.StringIO('Stock Number,barcode No\nA,001\nOTHER,7.89E+13\n'))
        self.assertEqual(result.iloc[0]['barcode No'],'001')
        self.assertTrue(report['summary']['publish_ready'])
        self.assertEqual(report['summary']['barcode_invalid_source_rows'],1)
        self.assertEqual(len(report['barcode_source_issues']),1)

    def test_relevant_bad_row_blocks(self):
        _,report=merge_barcodes(pd.DataFrame({'Stock Number':['A']}),io.StringIO('Stock Number,barcode No\nA,7.89E+13\n'))
        self.assertFalse(report['summary']['publish_ready'])
        self.assertIn('invalid_uploaded_barcode',set(report['issues']['issue']))

    def test_cli_accepts_upload_and_writes_barcode_audit(self):
        import tempfile
        from pathlib import Path
        from zipfile import ZipFile
        from contextlib import redirect_stdout
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder);w=Workbook();s=w.active;s.title='14K'
            s.append(['No.','Style No','Description','D. Pcs','Gm/Cts','DC','SRP','DEFAULT METAL COLOR','Collection'])
            s.append([1,'SRR-90001WHT','RING',None,None,100,250,'WG','Flora'])
            w.save(folder/'source.xlsx');(folder/'codes.csv').write_text('Stock Number,barcode No\nSRR-90001WHT-14KW,000123 # 000456\n')
            output=folder/'output.csv'
            with redirect_stdout(io.StringIO()):app._run_cli([str(folder/'source.xlsx'),'--barcodes',str(folder/'codes.csv'),'-o',str(output)])
            result=pd.read_csv(output,dtype=str,keep_default_na=False)
            self.assertEqual(result.iloc[0]['barcode No'],'000123 # 000456')
            with ZipFile(output.with_suffix('.audit.zip')) as z:self.assertIn('barcode_audit.csv',z.namelist())
