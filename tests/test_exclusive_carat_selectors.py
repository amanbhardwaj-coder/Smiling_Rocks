import unittest
from workbook_inventory import build_from_items
from test_workbook_inventory import confirmed,rules
from test_inventory_reconcile import row
import app
from test_converter import quotation
from openpyxl import load_workbook
import io

TOTAL='Available Config field 11'
CENTER='Available Center Carat Weight'

class ExclusiveCaratSelectors(unittest.TestCase):
    def build(self, pairs, metals=None):
        bases=[f'SRR-{90001+i}WHT' for i in range(len(pairs))]
        profiles=[];items=[]
        for i,(c,t) in enumerate(pairs):
            colors=metals[i] if metals else ['W']
            item=confirmed(base=bases[i],members=bases,color=colors[0],columns='Metal, Center Carat Weight, Carat Weight')
            item['available_metals_present']=True
            item['instructions']['available_metals']=', '.join({'W':'White','Y':'Yellow'}[x] for x in colors)
            items.append(item)
            for color in colors:
                p=row(base=bases[i],color=color)
                p.update({'Center Carat Weight':c,'Config field 11':t,'Weight':t})
                profiles.append(p)
        return build_from_items(items,rules=rules(profiles))

    def test_zero_side_weight_from_saved_profile_is_blank(self):
        p=row();p['Side Carat Weight']='0.000'
        d,report=build_from_items([confirmed()],rules=rules([p]))
        self.assertEqual(d.iloc[0]['Side Carat Weight'],'')

    def test_center_preferred_when_complete_and_distinct(self):
        d,report=self.build([('2','2.00'),('3','3.00')])
        self.assertTrue(report['summary']['publish_ready'])
        self.assertEqual(set(d[CENTER]),{'2.0#3.0'})
        self.assertEqual(set(d[TOTAL]),{''})
        self.assertEqual(set(d['Config field 11']),{'2.00','3.00'})

    def test_available_center_preserves_fractional_precision(self):
        d,report=self.build([("3.00","3.00"),("2.160","2.16"),("0.168","0.168"),("2","2")])
        self.assertTrue(report["summary"]["publish_ready"])
        self.assertEqual(set(d[CENTER]),{"0.168#2.0#2.16#3.0"})
        self.assertEqual(set(d["Center Carat Weight"]),{"0.168","2","2.16","3"})
        self.assertEqual(set(d[TOTAL]),{""})

    def test_total_preferred_when_center_missing(self):
        d,report=self.build([('','0.5'),('1','1'),('2','2')])
        self.assertTrue(report['summary']['publish_ready'])
        self.assertEqual(set(d[CENTER]),{''})
        self.assertEqual(set(d[TOTAL]),{'0.5#1#2'})

    def test_single_child_option_is_blank(self):
        d,report=self.build([('2','2'),('3','3')],metals=[['W','Y'],['Y']])
        self.assertTrue(report['summary']['publish_ready'])
        self.assertEqual(set(d.loc[d['Metal']=='14K White Gold',CENTER]),{''})
        self.assertEqual(set(d.loc[d['Metal']=='14K Yellow Gold',CENTER]),{'2.0#3.0'})

    def test_independent_weights_are_not_silently_hidden(self):
        d,report=self.build([('1','2'),('1','3'),('2','2')])
        self.assertFalse(report['summary']['publish_ready'])

    def test_legacy_single_center_value_is_not_an_option(self):
        source=quotation('14K',{'DC':100,'SRP':200},default='WG',variation='NO')
        book=load_workbook(source);book.active['C3']='CS - RND - WHSR'
        data=io.BytesIO();book.save(data);data.seek(0)
        d,_=app.convert([data])
        self.assertEqual(set(d['Center Carat Weight']),{'0.5'})
        self.assertEqual(set(d['Available Metals']),{''})
        self.assertEqual(set(d[CENTER]),{''})

if __name__=='__main__':unittest.main()
