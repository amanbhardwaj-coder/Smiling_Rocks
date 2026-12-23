import unittest
from workbook_inventory import build_from_items
from unittest.mock import patch
import pandas as pd

BASE='SRR-99999WHT'
def record(karat, colors, default, base=BASE, members=BASE, columns='Metal',flag='Yes'):
 return dict(base=base,purity=karat,default_color_raw=default,default_color=default,dc=100,srp=250,available_metals_present=True,instructions=dict(collection='Essentials',style='Solitaire',variation=flag,styles=members,columns=columns,available_metals=colors),centers=[],sides=[],unrecognized_stones=[],total_dia=1)
def profile(sku):
 return {'Stock Number':sku,'Master Stock':sku,'Metal':'14K White Gold','Config Field 13':'Solitaire','Jewelry Style':'Solitaire','Config Field 14':'Solitaire','Tags':'Solitaire','Center Carat Weight':'0.5000'}
def build(items):
 profiles={i['base']+'-'+i['purity']+i['default_color']:[profile(i['base']+'-'+i['purity']+i['default_color'])] for i in items}
 with patch('app.convert_items',return_value=(pd.DataFrame([profile(BASE+'-14KW')]),set())),patch('app.resolve_classification',return_value=('Solitaire','Solitaire','Solitaire','Solitaire','')):
  return build_from_items(items,rules={'profiles':profiles,'source_labels':{}})
class TestClientOptions(unittest.TestCase):
 def test_karat_specific(self):
  df,audit=build([record('14K','White','W',flag='No'),record('18K','White Yellow','WY',flag='No')])
  self.assertEqual(set(df['Stock Number']),{BASE+'-14KW',BASE+'-18KWY'})
  self.assertEqual(set(df['Master Stock']),{BASE+'-14KW'})
  self.assertEqual(set(df['Available Metals']),{'14K White Gold#18K White Yellow Gold'})
  self.assertEqual(set(df['Center Carat Weight']),{'0.5'})
 def test_only_14k_multiple_colors(self):
  df,audit=build([record('14K','White, Rose','W')])
  self.assertEqual(set(df['Stock Number']),{BASE+'-14KW',BASE+'-14KR'})
 def test_default_included_only_own_karat(self):
  df,audit=build([record('14K','White','WY'),record('18K','Rose','R')])
  self.assertEqual(set(df['Stock Number']),{BASE+'-14KW',BASE+'-14KWY',BASE+'-18KR'})
 def test_18k_only(self):
  df,audit=build([record('18K','Rose','R',flag='No')])
  self.assertEqual(set(df['Stock Number']),{BASE+'-18KR'})
  self.assertEqual(set(df['Master Stock']),{BASE+'-18KR'})
  self.assertEqual(set(df['Available Metals']),{''})
 def test_ordinary_center_values(self):
  from workbook_inventory import _normal_center_weight
  for raw,expected in [('1.00','1'),('0.50','0.5'),('0.1680','0.168'),('',''),('0.00','')]:
   self.assertEqual(_normal_center_weight(raw),expected)
if __name__=='__main__':unittest.main()
