import io
import unittest
from openpyxl import Workbook
import app
from workbook_inventory import build_from_items
from test_workbook_inventory import confirmed, rules
from test_inventory_reconcile import row

class LatestClientRequirements(unittest.TestCase):
    def test_explicit_total_including_zero_is_read_from_workbook(self):
        w=Workbook(); s=w.active; s.title='14K'
        s.append(['No.','Style No','Description','D. Pcs','Gm/Cts','DC','SRP','DEFAULT METAL COLOR'])
        s.append([1,'SRBA-90001WHT','BANGLE',None,None,100,250,'YG'])
        s.append([None,None,'RND - WHSR - SI1',2,0.8])
        s.append([None,None,'Total Dia. CTS',0,0]) # total immediately follows label
        # Actual file uses column F/G; here put it in D/E instead.
        s['C4']=None;s['D4']='Total Dia. CTS';s['E4']=0
        f=io.BytesIO();w.save(f);f.seek(0)
        i=app.extract(f)[0]
        self.assertTrue(i.get('total_dia_present'))
        self.assertEqual(i['total_dia'],0)
        self.assertEqual(i['jtype'],'Bangle')

    def test_latest_weight_wins_saved_weight_and_title_uses_quarter_steps(self):
        i=confirmed(total_dia=5.255,total_dia_present=True)
        p=row();p.update({'Weight':'8.98','Config field 11':'9.00','Side Color':'E-F','Side Clarity':'SI1','Comments':'Approved grades'})
        d,_=build_from_items([i],rules=rules([p]));r=d.iloc[0]
        self.assertEqual(r['Weight'],'5.26')
        self.assertIn('5.25CT',r['Short Title'])
        self.assertIn('5.26',r['Description'])
        self.assertEqual(r['Config field 11'],'5.26')
        self.assertEqual(r['Side Clarity'],'VS')
        self.assertEqual(r['Comments'],'Approved grades')

    def test_subquarter_and_zero_and_decimal_boundary(self):
        for weight,actual,title in [(0.08,'0.08','0.08CT'),(1.998,'2.00','2.00CT'),(0,'','')]:
            i=confirmed(total_dia=weight,total_dia_present=True)
            p=row();d,_=build_from_items([i],rules=rules([p]));r=d.iloc[0]
            self.assertEqual(r['Weight'],actual)
            if title: self.assertIn(title,r['Short Title'])
            else:
                self.assertNotIn('CT',r['Short Title'])
                self.assertNotIn('ct',r['Description'].lower().split())

    def test_source_bangle_and_new_style_title(self):
        i=confirmed(base='SRBA-90001WHT',jtype='Bangle',total_dia=2.815,total_dia_present=True)
        i['instructions']['style']='SPARKLE BANGLE'
        p=row(base=i['base']);p.update({'Jewelry Sub-Category':'Jewelry','Jewelry Style':'Bangle','Config Field 13':'Bangle'})
        config=rules([p]);config['source_labels']={i['base']:['SPARKLE BANGLE','Bangle']}
        d,_=build_from_items([i],rules=config);r=d.iloc[0]
        self.assertEqual(r['Jewelry Sub-Category'],'Bangle')
        self.assertIn('Sparkle Bangle',r['Short Title'])
        self.assertEqual(r['Jewelry Style'],'Sparkle Bangle')
        self.assertEqual(r['Short Title'].lower().count('bangle'),1)

    def test_actual_total_selectors_are_not_rounded_to_title(self):
        a,b='SRR-90001WHT','SRR-90002WHT'
        items=[confirmed(base=x,members=[a,b],columns='Metal, Carat Weight',total_dia=t,total_dia_present=True) for x,t in [(a,0.50),(b,0.65)]]
        profiles=[row(base=x) for x in [a,b]]
        d,_=build_from_items(items,rules=rules(profiles))
        self.assertEqual(set(d['Available Config field 11']),{'0.50#0.65'})
        self.assertEqual(set(d['Weight']),{'0.50','0.65'})
        self.assertTrue(d.loc[d['Weight']=='0.50','Short Title'].str.contains('0.50CT',regex=False).all())
        self.assertTrue(d.loc[d['Weight']=='0.65','Short Title'].str.contains('0.75CT',regex=False).all())

    def test_blank_default_with_one_explicit_metal_uses_only_that_metal(self):
        i=confirmed(default_color_raw='',default_color='W',available_metals_present=True)
        i['instructions']['available_metals']='Yellow'
        d,report=build_from_items([i],rules=rules([row()]))
        self.assertEqual(list(d['Stock Number']),['SRR-90001WHT-14KY'])
        self.assertEqual(list(d['Master Stock']),['SRR-90001WHT-14KY'])
        self.assertIn('default_metal_recovered',set(report['issues']['issue']))

    def test_blank_default_with_multiple_explicit_metals_remains_blocked(self):
        i=confirmed(default_color_raw='',default_color='W',available_metals_present=True)
        i['instructions']['available_metals']='White, Yellow'
        d,report=build_from_items([i],rules=rules([row()]))
        self.assertTrue(d.empty)
        self.assertIn('missing_default_metal',set(report['issues']['issue']))

    def test_equivalent_repeated_instruction_cells_are_not_blocking(self):
        w=Workbook();s=w.active;s.title='14K'
        s.append(['No.','Style No','Description','D. Pcs','Gm/Cts','DC','SRP','DEFAULT METAL COLOR',
                  'COLLECTION NAME','Style Name','Variations (Yes / No)','Variation Styles','Variation Columns','Available Metals'])
        s.append([1,'SRR-90001WHT','RING',None,None,100,250,'YG','Fashion Collections','Flora','Yes','SRR-90001WHT','Metal','Yellow'])
        s.append([None,None,'RND - WHSR - SI1',1,0.5,None,None,None,'Fashion Collections','Flora','No','SRR-90001WHT','Metal','14K-YG'])
        f=io.BytesIO();w.save(f);f.seek(0);diagnostics=[]
        parsed=app.extract(f,diagnostics)
        self.assertEqual(len(parsed),1)
        self.assertFalse([x for x in diagnostics if x['severity']=='error'])
        self.assertTrue([x for x in diagnostics if x['issue']=='equivalent_block_instructions'])

    def test_duplicate_source_rows_are_audited_even_if_text_fields_match(self):
        i=confirmed(total_dia=0.5,total_dia_present=True)
        j=dict(i,source_row=20)
        d,report=build_from_items([i,j],rules=rules([row()]))
        self.assertEqual(len(d),1)
        self.assertIn('duplicate_client_item_first_used',set(report['issues']['issue']))

if __name__=='__main__':unittest.main()
