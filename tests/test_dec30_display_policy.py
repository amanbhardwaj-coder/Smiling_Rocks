import unittest
import app
from workbook_inventory import build_from_items
from test_workbook_inventory import confirmed, rules
from test_inventory_reconcile import row

def stone(color, pcs, carat, shape='Round'):
    return dict(shape=shape,color=color,pcs=pcs,carat=carat,description=shape+' '+color)

class Dec30DisplayPolicy(unittest.TestCase):
    def test_nearest_quarter_title_and_actual_weights(self):
        cases=[(.08,'0.08','0.08'),(.24,'0.24','0.24'),(.27,'0.27','0.25'),
               (.40,'0.40','0.50'),(1.20,'1.20','1.25'),(1.36,'1.36','1.25'),
               (2.16,'2.16','2.25'),(1.998,'2.00','2.00')]
        for weight,actual,title in cases:
            with self.subTest(weight=weight):
                i=confirmed(total_dia=weight,total_dia_present=True,columns='Metal, Carat Weight')
                d,_=build_from_items([i],rules=rules([row()]))
                r=d.iloc[0]
                self.assertIn(title+'CT',r['Short Title'])
                self.assertIn(actual+' ct',r['Description'])
                self.assertEqual(r['Weight'],actual)
                self.assertEqual(r['Config field 11'],actual)

    def test_legacy_conversion_uses_nearest_title_and_actual_description(self):
        i=confirmed(total_dia=1.2,total_dia_present=True,centers=[stone('White',1,1.2)])
        d,_=app.convert_items([i])
        r=d.iloc[0]
        self.assertIn('1.25CT',r['Short Title'])
        self.assertIn('1.20 ct',r['Description'])
        self.assertIn('1.20 ct',r['Comments'])

    def test_saved_white_grades_are_normalized_and_colored_grades_removed(self):
        p=row()
        p.update({'Center Color':'E-F','Center Clarity':'SI1','Side Color':'E-F','Side Clarity':'SI1',
                  'Comments':'Center Stone Details\n1 Pcs | 0.30 ct | Oval Pink (E-F/VS)\n\nSide Stone Details\n2 Pcs | 0.20 ct | Round White (/VS)'})
        i=confirmed(total_dia=.5,total_dia_present=True,centers=[stone('Pink',1,.3,'Oval')],sides=[stone('White',2,.2)])
        d,_=build_from_items([i],rules=rules([p]))
        r=d.iloc[0]
        self.assertEqual(r['Center Color'],'Colored') # pricing category, not display grade
        self.assertEqual(r['Center Clarity'],'')
        self.assertEqual(r['Side Color'],'E-F')
        self.assertEqual(r['Side Clarity'],'VS')
        self.assertIn('0.30 ct | Oval Pink\n',r['Comments'])
        self.assertIn('0.20 ct | Round White (E-F/VS)',r['Comments'])

    def test_white_center_and_mixed_sides_keep_only_line_level_white_grade(self):
        i=confirmed(total_dia=1.2,total_dia_present=True,centers=[stone('White',1,.8)],
                    sides=[stone('White',2,.2),stone('Yellow',1,.2,'Pear')])
        d,_=app.convert_items([i]);r=d.iloc[0]
        self.assertEqual(r['Center Color'],'White')
        self.assertEqual(r['Center Clarity'],'VS')
        self.assertEqual(r['Side Color'],'')
        self.assertEqual(r['Side Clarity'],'')
        self.assertIn('Round White (E-F/VS)',r['Comments'])
        self.assertIn('Pear Yellow',r['Comments'])
        self.assertNotIn('Pear Yellow (',r['Comments'])

    def test_source_pricing_color_retained_when_colored_grade_hidden(self):
        from test_pricing_fields import quote
        i=app.extract(quote())[0]
        p=row()
        p.update({'Center Color':'E-F','Center Clarity':'VS1','Center Carat Weight':'1.2','Shape':'Oval',
                  'Side Color':'E-F','Side Clarity':'SI1','Side Carat Weight':'0.1',
                  'Comments':'Center Stone Details\n1 Pcs | 1.20 ct | Oval Pink (E-F/VS)\n\nSide Stone Details\n10 Pcs | 0.10 ct | Round White (SI1)'})
        d,_=build_from_items([i],rules=rules([p]))
        r=d.iloc[0]
        self.assertEqual(r['Center Color'],'Colored')
        self.assertEqual(r['Center Clarity'],'')
        self.assertNotIn('Oval Pink (',r['Comments'])
        self.assertIn('Round White (E-F/VS)',r['Comments'])
        self.assertEqual(r['Side Stone Total Cost'],'25')
        self.assertEqual(r['Metal Total Weight'],'2.146')
        self.assertEqual(r['Total Labour Cost'],'59.82')
