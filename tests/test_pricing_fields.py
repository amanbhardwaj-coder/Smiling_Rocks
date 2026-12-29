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

class PricingRecheckTests(unittest.TestCase):
    def source_separate_quote(self, linked=True, additional_blank=False):
        wb=Workbook();ws=wb.active;ws.title='14K'
        ws.append(['No.','Picture','Style No','Description','D. Pcs','D.Size','Gm/Cts','Price','Amt','Set Code','Set.Price','Set.Lab','CFP.Lb + Other','TTL.Lab','Total','Tag No.','Unit Price','Qty','TTL.Cost USD','DUTY','DC','SRP','DEFAULT METAL COLOR','COLLECTION NAME',None,'COLLECTION NAME','Style Name','Variations (Yes / No)','Variation Styles','Variation Columns','Available Metals'])
        ws.append([1,None,'SRR-90001WHT','14K - WG',None,None,2,80,160,None,None,None,None,20,None,None,None,None,'=Q2*R2+SUM(Y2:Y5)' if linked else '=Q2*R2',None,100,250,'WG','Flora',None,'Fashion Collections','Flora','No','SRR-90001WHT','Metal','White'])
        ws.append([None,None,None,'RND - WHSR',10,None,.2,100,20])
        ws.append([None,None,None,'OVL - YLSR',1,None,2,100,None])
        ws['Y5']='=H4*G4'
        if additional_blank:ws.append([None,None,None,'RND - WHSR',1,None,.1,100,None])
        f=io.BytesIO();wb.save(f);f.seek(0);return f

    def test_separately_billed_source_center_excluded_even_when_profile_has_no_center(self):
        from pricing_fields import pricing_values
        i=app.extract(self.source_separate_quote())[0]
        r,_=pricing_values(i,{'Shape':'Round','Center Carat Weight':''})
        self.assertEqual(r['Side Stone Total Cost'],'20')
        self.assertEqual(r['Center Color'],'Yellow')

    def test_unlinked_extra_formula_does_not_authorize_exclusion(self):
        from pricing_fields import pricing_values
        i=app.extract(self.source_separate_quote(linked=False))[0]
        r,_=pricing_values(i,{})
        self.assertEqual(r['Side Stone Total Cost'],'')

    def test_additional_unpriced_stone_is_not_silently_zeroed(self):
        from pricing_fields import pricing_values
        i=app.extract(self.source_separate_quote(additional_blank=True))[0]
        r,_=pricing_values(i,{})
        self.assertEqual(r['Side Stone Total Cost'],'')

    def test_rounded_selector_does_not_override_exact_center_detail(self):
        from pricing_fields import pricing_values
        i=app.extract(quote(False))[0]
        r,_=pricing_values(i,{'Shape':'Oval','Center Carat Weight':'1.25','Comments':'Center Stone Details\n1 Pcs | 1.20 ct | Oval Pink\n\nSide Stone Details\n10 Pcs | 0.10 ct | Round White (E-F/VS)'})
        self.assertEqual(r['Side Stone Total Cost'],'25')

    def test_source_center_weight_changed_but_side_details_match(self):
        from pricing_fields import pricing_values
        i=app.extract(quote(False))[0]
        r,_=pricing_values(i,{'Shape':'Oval','Center Carat Weight':'1.5','Comments':'Center Stone Details\n1 Pcs | 1.50 ct | Oval Pink\n\nSide Stone Details\n10 Pcs | 0.10 ct | Round White (E-F/VS)'})
        self.assertEqual(r['Side Stone Total Cost'],'25')

    def test_only_side_stones_in_source_matches_reviewed_side_details(self):
        from pricing_fields import pricing_values
        i=app.extract(quote(False))[0]
        i['pricing_stones']=i['pricing_stones'][1:]
        r,_=pricing_values(i,{'Shape':'Oval','Center Carat Weight':'3','Comments':'Center Stone Details\n1 Pcs | 3.00 ct | Oval Pink\n\nSide Stone Details\n10 Pcs | 0.10 ct | Round White (E-F/VS)'})
        self.assertEqual(r['Side Stone Total Cost'],'25')
        self.assertEqual(r['Center Color'],'')

    def test_headerless_total_weight_profile_not_center_assignment(self):
        from pricing_fields import pricing_values
        i=app.extract(quote(False))[0]
        r,_=pricing_values(i,{'Shape':'Oval','Center Carat Weight':'1.35','Side Carat Weight':'','Comments':'1 Pcs | 1.20 ct | Oval Pink\n10 Pcs | 0.10 ct | Round White (E-F/VS)'})
        self.assertEqual(r['Side Stone Total Cost'],'225')

    def test_absent_center_and_revised_source_side_weight(self):
        from pricing_fields import pricing_values
        i=app.extract(quote(False))[0]
        i['pricing_stones']=i['pricing_stones'][1:]
        i['total_dia_present']=True;i['total_dia']=.1
        r,_=pricing_values(i,{'Shape':'Oval','Center Carat Weight':'3','Side Carat Weight':'.11','Comments':'Center Stone Details\n1 Pcs | 3.00 ct | Oval Pink\n\nSide Stone Details\n11 Pcs | 0.11 ct | Round White (E-F/VS)'})
        self.assertEqual(r['Side Stone Total Cost'],'25')

    def test_single_stone_center_only_profile_keeps_zero_side_cost(self):
        from pricing_fields import pricing_values
        i=app.extract(quote(False))[0];i['pricing_stones']=i['pricing_stones'][:1]
        r,_=pricing_values(i,{'Shape':'Oval','Center Carat Weight':'1.25','Side Carat Weight':'','Comments':'1 Pcs | 1.20 ct | Oval Pink'})
        self.assertEqual(r['Side Stone Total Cost'],'0')

class ApprovedPricingAssignmentTests(unittest.TestCase):
    def fixture(self):
        from workbook_inventory import stone_fingerprint
        i=app.extract(quote(False))[0]
        p=row();p.update({'Shape':'Round','Center Carat Weight':'2','Side Carat Weight':'0.1'})
        saved=rules([p])
        saved['approved_pricing_center_matches']={i['base']:{
            'fingerprints':[stone_fingerprint(i)],
            'centers':[i['pricing_stones'][0]['record']]}}
        return i,saved

    def test_approved_source_assignment_recalculates_amount_without_changing_selectors(self):
        i,saved=self.fixture()
        i['pricing_stones'][1]['amount']=37
        d,report=build_from_items([i],rules=saved)
        r=d.iloc[0]
        self.assertEqual(r['Side Stone Total Cost'],'37')
        self.assertEqual(r['Center Color'],'Colored')
        self.assertEqual(r['Shape'],'Round')
        self.assertEqual(r['Center Carat Weight'],'2')

    def test_approved_assignment_does_not_reuse_stale_fingerprint(self):
        i,saved=self.fixture()
        saved['approved_pricing_center_matches'][i['base']]['fingerprints']=['stale']
        saved['profiles'][i['base']+'-14KW'][0].update({'Shape':'Oval','Center Carat Weight':'1.2'})
        d,report=build_from_items([i],rules=saved)
        self.assertEqual(d.iloc[0]['Side Stone Total Cost'],'')
        self.assertIn('pricing_center_assignment_unresolved',set(report['issues']['issue']))

    def test_approved_multiple_center_lines_exclude_both(self):
        from copy import deepcopy
        from workbook_inventory import stone_fingerprint
        i,saved=self.fixture()
        # Two separate source rows, each with its own amount.
        second=deepcopy(i['pricing_stones'][0])
        second['carat']=1.3;second['record']['carat']=1.3;second['amount']=220
        i['pricing_stones'].append(second);i['sides'].append(second['record'])
        saved['approved_pricing_center_matches'][i['base']]={'fingerprints':[stone_fingerprint(i)],'centers':[i['pricing_stones'][0]['record'],second['record']]}
        d,_=build_from_items([i],rules=saved)
        self.assertEqual(d.iloc[0]['Side Stone Total Cost'],'25')

class SingleStoneSolitaireTests(unittest.TestCase):
    def fixture(self, solitaire=True, extra_stone=False):
        i=app.extract(quote(False))[0]
        if not extra_stone:
            i['sides']=i['sides'][:1]
            i['pricing_stones']=i['pricing_stones'][:1]
        label='Solitaire Ring' if solitaire else 'Flora'
        i['instructions'].update({'collection':'Essentials' if solitaire else 'Fashion Collections','style':label})
        p=row()
        p.update({'Jewelry Style':label,'Config Field 13':'Essential' if solitaire else 'Flora',
                  'Shape':'Oval','Center Carat Weight':'','Side Carat Weight':'1.2','Side Total Stones':'1',
                  'Side Color':'Pink','Side Stone Shape':'Oval','Side Clarity':'SI1','Center Clarity':''})
        return i,rules([p])

    def test_unmarked_single_stone_solitaire_is_center_not_side(self):
        i,r=self.fixture()
        df,_=build_from_items([i],rules=r)
        v=df.iloc[0]
        self.assertEqual(v['Center Carat Weight'],'1.2')
        self.assertEqual(v['Center Color'],'Colored')
        self.assertEqual(v['Side Stone Total Cost'],'0')
        for field in ('Side Carat Weight','Side Total Stones','Side Color','Side Clarity','Side Stone Shape'):
            self.assertEqual(v[field],'')
        self.assertTrue(v['Comments'].startswith('Center Stone Details'))
        self.assertEqual(v['Center Clarity'],'')

    def test_multi_stone_solitaire_not_repartitioned_by_single_stone_rule(self):
        i,r=self.fixture(extra_stone=True)
        df,_=build_from_items([i],rules=r)
        self.assertEqual(df.iloc[0]['Center Carat Weight'],'')
        self.assertEqual(df.iloc[0]['Side Stone Total Cost'],'225')

    def test_other_jewelry_with_single_stone_is_center(self):
        i,r=self.fixture(solitaire=False)
        df,_=build_from_items([i],rules=r)
        self.assertEqual(df.iloc[0]['Center Carat Weight'],'1.2')
        self.assertEqual(df.iloc[0]['Side Stone Total Cost'],'0')

    def test_existing_single_center_weight_is_refreshed_from_source(self):
        i,r=self.fixture()
        p=r['profiles'][i['base']+'-14KW'][0]
        p.update({'Center Carat Weight':'1','Side Carat Weight':'','Side Total Stones':''})
        df,_=build_from_items([i],rules=r)
        self.assertEqual(df.iloc[0]['Center Carat Weight'],'1.2')

    def test_one_line_with_multiple_physical_stones_is_not_single_center(self):
        i,r=self.fixture(solitaire=False)
        i['pricing_stones'][0]['pcs']=2
        i['pricing_stones'][0]['record']['pcs']=2
        df,_=build_from_items([i],rules=r)
        self.assertEqual(df.iloc[0]['Center Carat Weight'],'')
        self.assertEqual(df.iloc[0]['Side Stone Total Cost'],'200')
