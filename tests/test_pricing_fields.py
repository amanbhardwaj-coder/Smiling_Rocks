import io,unittest
from openpyxl import Workbook
import app
from workbook_inventory import build_from_items
from test_workbook_inventory import rules
from test_inventory_reconcile import row

def quote(include_center=True, combined=False, side_cost=25):
    wb=Workbook();ws=wb.active;ws.title='14K-18K' if combined else '14K'
    price_headers=['14KDC','18KDC','14KSRP','18KSRP'] if combined else ['DC','SRP']
    ws.append(['No.','Style No','Description','D. Pcs','Gm/Cts','Amt','TTL.Lab','DEFAULT METAL COLOR']+price_headers+
              ['COLLECTION NAME','Style Name','Variations (Yes / No)','Variation Styles','Variation Columns','Available Metals'])
    ws.append([1,'SRR-90001WHT','14K - WG',None,1.716,152.724,59.82,'WG']+([100,200,250,500] if combined else [100,250])+['Fashion Collections','Flora','Yes','SRR-90001WHT','Metal','White'])
    ws.append([None,None,'14K-FINDING',None,.43,43.43])
    ws.append([None,None,'CS - OVL - PKSR' if include_center else 'OVL - PKSR',1,1.2,200])
    ws.append([None,None,'RND - WHSR',10,.1,side_cost])
    f=io.BytesIO();wb.save(f);f.seek(0);return f

class PricingFieldsTests(unittest.TestCase):
    def test_source_metal_finding_sum_and_exclude_center_amount(self):
        i=app.extract(quote())[0]
        p=row();p.update({'Center Color':'E-F','Center Carat Weight':'1.2','Shape':'Oval','Metal Total Weight':'999','Side Stone Total Cost':'999','Total Labour Cost':'999'})
        d,_=build_from_items([i],rules=rules([p]));r=d.iloc[0]
        self.assertEqual(r['Metal Total Weight'],'2.146')
        self.assertEqual(r['Center Color'],'Colored')
        self.assertEqual(r['Side Stone Total Cost'],'25')
        self.assertEqual(r['Total Labour Cost'],'59.82')

    def test_saved_center_weight_can_identify_unique_source_line(self):
        i=app.extract(quote(False))[0]
        p=row();p.update({'Center Carat Weight':'1.2','Shape':'Oval','Center Color':'E-F'})
        d,_=build_from_items([i],rules=rules([p]));r=d.iloc[0]
        self.assertEqual(r['Center Color'],'Colored')
        self.assertEqual(r['Side Stone Total Cost'],'25')

    def test_unresolved_center_leaves_cost_blank_and_audits(self):
        i=app.extract(quote(False))[0]
        p=row();p.update({'Center Carat Weight':'2','Shape':'Oval','Center Color':'E-F'})
        d,report=build_from_items([i],rules=rules([p]));r=d.iloc[0]
        self.assertEqual(r['Center Color'],'')
        self.assertEqual(r['Side Stone Total Cost'],'')
        self.assertIn('pricing_center_assignment_unresolved',set(report['issues']['issue']))

    def test_combined_sheet_never_copies_14k_metal_weight_into_18k(self):
        items=app.extract(quote(combined=True))
        d,_=build_from_items(items,rules=rules([row(),row(purity='18K')]))
        self.assertEqual(d.loc[d['Stock Number'].str.contains('14K'),'Metal Total Weight'].iloc[0],'2.146')
        self.assertEqual(d.loc[d['Stock Number'].str.contains('18K'),'Metal Total Weight'].iloc[0],'')

    def test_missing_side_cost_is_not_zero(self):
        i=app.extract(quote(side_cost=None))[0]
        d,report=build_from_items([i],rules=rules([row()]));self.assertEqual(d.iloc[0]['Side Stone Total Cost'],'')
        self.assertIn('pricing_side_stone_cost_missing',set(report['issues']['issue']))
