import io
import unittest
from copy import deepcopy
from unittest.mock import patch
import pandas as pd
from openpyxl import Workbook
import app
from workbook_inventory import build_from_items
from test_inventory_reconcile import item,row


def confirmed(base='SRR-90001WHT',purity='14K',members=None,columns='Metal',**changes):
    value=item(base=base,purity=purity,**changes)
    value['instructions_present']=True
    value['instructions']=dict(collection='Fashion Collections',style='Flora',variation='Yes',
                               styles=','.join(members or [base]),columns=columns)
    return value


def rules(rows):
    return {'profiles':{r['Stock Number']:[r] for r in rows},'source_labels':{}}


class WorkbookOnlyTests(unittest.TestCase):
    def test_file_header_reads_new_collection_not_old_client_label(self):
        w=Workbook();s=w.active;s.title='14K'
        s.append(['No.','Style No','Description','D. Pcs','Gm/Cts','DC','SRP',
                  'BY DEFAULT METAL COLOR','COLLECTION NAME',None,
                  'COLLECTION NAME','Style Name','Variations (Yes / No)','Variation Styles','Variation Columns','Available Metals'])
        s.append([1,'SRR-90001WHT','RING',None,None,100,250,'WG','OLD LABEL',None,
                  'Fashion Collections','Flora','Yes','SRR-90001WHT','Metal','White Yellow, White Rose'])
        b=io.BytesIO();w.save(b);b.seek(0)
        parsed=app.extract(b)
        self.assertEqual(parsed[0]['source_collection'],'OLD LABEL')
        self.assertEqual(parsed[0]['instructions']['collection'],'Fashion Collections')
        self.assertEqual(parsed[0]['instructions']['style'],'Flora')
        self.assertTrue(parsed[0]['available_metals_present'])
        self.assertEqual(parsed[0]['instructions']['available_metals'],'White Yellow, White Rose')

    def test_only_workbook_and_images_create_prices_and_14k_master(self):
        base='SRR-90001WHT'
        rs=[row(purity=p,color=c) for p in ['14K','18K'] for c in ['W','Y']]
        source=[confirmed(),confirmed(purity='18K',dc=130,srp=325)]
        result,report=build_from_items(source,{(base,'W'):['W.jpg'],(base,'Y'):['Y.jpg']},rules=rules(rs))
        self.assertTrue(report['summary']['publish_ready'])
        self.assertEqual(len(result),4)
        self.assertEqual(set(result['Master Stock']),{base+'-14KW'})
        self.assertEqual(set(result[result['Stock Number'].str.contains('18K')]['Total Price']),{'130'})
        self.assertTrue(result['Available Metals'].str.contains('18K Yellow Gold').all())

    def test_shared_styles_create_one_master_with_parent_child_options(self):
        a='SRR-90001WHT';b='SRR-90002WHT';rs=[]
        for base,shape in [(a,'Round'),(b,'Oval')]:
            for color in ['W','Y']:
                r=row(base=base,color=color,master=a+'-14KW');r['Shape']=shape;rs.append(r)
        source=[confirmed(base=base,members=[a,b],columns='Metal, Shape') for base in [a,b]]
        result,report=build_from_items(source,rules=rules(rs))
        self.assertTrue(report['summary']['publish_ready'])
        self.assertEqual(result['Master Stock'].nunique(),1)
        self.assertEqual(set(result['Supported Shape Variations']),{'Oval#Round'})
        self.assertEqual(report['summary']['masters_created'],1)

    def test_confirmed_group_can_merge_old_masters_in_declared_order(self):
        a='SRR-90001WHT';b='SRR-90002WHT'
        source=[confirmed(base=a,members=[b,a]),confirmed(base=b,members=[b,a])]
        result,report=build_from_items(source,rules=rules([row(),row(base=b)]))
        self.assertTrue(report['summary']['publish_ready'])
        self.assertEqual(set(result['Master Stock']),{b+'-14KW'})

    def test_missing_group_member_is_deferred(self):
        a='SRR-90001WHT';b='SRR-90002WHT'
        result,report=build_from_items([confirmed(members=[a,b])],rules=rules([row()]))
        self.assertEqual(len(result),1)
        self.assertTrue(report['summary']['publish_ready'])
        self.assertIn('group_members_deferred',set(report['issues']['issue']))

    def test_missing_confirmation_fields_not_silently_inferred(self):
        source=confirmed();source['instructions']['columns']=''
        result,report=build_from_items([source],rules=rules([row()]))
        self.assertTrue(result.empty)
        self.assertFalse(report['summary']['publish_ready'])

    def test_each_group_style_may_have_its_own_default(self):
        a='SRR-90001WHT';b='SRR-90002WHT'
        source=[confirmed(base=a,members=[a,b]),confirmed(base=b,members=[a,b],color='Y')]
        result,report=build_from_items(source,rules=rules([row(),row(base=b,color='Y')]))
        self.assertTrue(report['summary']['publish_ready'])
        self.assertEqual(set(result['Master Stock']),{a+'-14KW'})

    def test_combined_prices_have_priority(self):
        combined=confirmed(dc=140,srp=350,combined=True)
        result,report=build_from_items([confirmed(),combined],rules=rules([row()]))
        self.assertTrue(report['summary']['publish_ready'])
        self.assertEqual(set(result['Total Price']),{'140'})

    def test_auto_route_needs_no_reference_csv(self):
        with patch.object(app,'extract',return_value=[confirmed()]),patch('saved_inventory_rules.load_rules',return_value=rules([row()])):
            result,report,unknown=app.convert_with_reports(['client.xlsx'])
        self.assertEqual(report['summary']['mode'],'confirmation_workbook')
        self.assertEqual(len(result),1)
        self.assertFalse(unknown)

    def test_no_saved_prices_or_images_are_used(self):
        r=row();r.pop('Total Price');r.pop('Config Field 17');r.pop('Image Url 1')
        result,report=build_from_items([confirmed(dc=117,srp=299)],rules=rules([r]))
        self.assertEqual(result.iloc[0]['Total Price'],'117')
        self.assertEqual(result.iloc[0]['Config Field 17'],'299')
        self.assertEqual(result.iloc[0]['Image Url 1'],'')


if __name__=='__main__':unittest.main()

class PrivateRuleStorageTests(unittest.TestCase):
    def test_rules_are_read_from_hidden_workbook_sheet(self):
        import base64,json,zlib
        from saved_inventory_rules import load_rules
        expected=rules([row()])
        w=Workbook();w.active.title='14K'
        hidden=w.create_sheet('_VDB_Rules');hidden.sheet_state='hidden'
        hidden['A1']='VDB_RULES_V1'
        hidden['A4']=base64.b64encode(zlib.compress(json.dumps(expected).encode())).decode()
        source=io.BytesIO();w.save(source);source.seek(0)
        self.assertEqual(load_rules([source]),expected)


class ClientColorTests(unittest.TestCase):
    def test_color_names_and_two_tone(self):
        from metal_colors import parse_colors,parse_color
        self.assertEqual(parse_colors('white, yellow, rose, white yellow, white rose'),('W','Y','R','WY','WR'))
        self.assertEqual(parse_color('White/Yellow Gold Two Tone'),'WY')
        self.assertEqual(parse_color('yellow white'),'WY')
        for invalid in ['YY','Yellow Yellow','Blue']:
            with self.assertRaises(ValueError):parse_color(invalid)

    def explicit(self,colors='white, yellow, rose',**changes):
        value=confirmed(**changes)
        value['available_metals_present']=True
        value['instructions']['available_metals']=colors
        return value

    def test_explicit_colors_create_both_karats_and_prices(self):
        base='SRR-90001WHT'
        source=[self.explicit(),self.explicit(purity='18K',dc=130,srp=325)]
        result,report=build_from_items(source,{(base,'WY'):['extra.jpg']},rules=rules([row()]))
        self.assertTrue(report['summary']['publish_ready'])
        self.assertEqual(len(result),6)
        self.assertEqual(set(result['Master Stock']),{base+'-14KW'})
        self.assertFalse(result['Stock Number'].str.endswith('WY').any())
        self.assertEqual(set(result[result['Stock Number'].str.contains('18K')]['Config Field 17']),{'325'})
        self.assertTrue(result['Image Url 1'].eq('').all())

    def test_two_tone_is_one_choice(self):
        source=[self.explicit('White Yellow, White Rose',color='WY'),self.explicit('White Yellow, White Rose',purity='18K',color='WY')]
        result,report=build_from_items(source,rules=rules([row(color='WY')]))
        self.assertTrue(report['summary']['publish_ready'])
        self.assertEqual(set(result['Metal']),{'14K White Yellow Gold','18K White Yellow Gold','14K White Rose Gold','18K White Rose Gold'})

    def test_explicit_list_respects_karat_presence_and_adds_default(self):
        result,report=build_from_items([self.explicit()],rules=rules([row()]))
        self.assertTrue(report['summary']['publish_ready'])
        self.assertEqual(len(result),3)
        self.assertTrue(result['Stock Number'].str.contains('-14K').all())
        result,report=build_from_items([self.explicit('Yellow'),self.explicit('Yellow',purity='18K')],rules=rules([row()]))
        self.assertTrue(report['summary']['publish_ready'])
        self.assertEqual(len(result),4)
        self.assertIn('default_metals_added',set(report['issues']['issue']))

    def test_group_uses_first_listed_styles_own_default(self):
        a='SRR-90001WHT';b='SRR-90002WHT'
        source=[self.explicit(base=base,purity=purity,color=color,members=[b,a]) for base,color in [(a,'W'),(b,'Y')] for purity in ['14K','18K']]
        result,report=build_from_items(source,rules=rules([row(),row(base=b,color='Y')]))
        self.assertTrue(report['summary']['publish_ready'])
        self.assertEqual(set(result['Master Stock']),{b+'-14KY'})

    def test_image_code_reversed_tone_and_repeated_color(self):
        mapping,stats=app.load_image_map(io.StringIO('SRR-90001WHT_YW1.jpg\nSRR-90001WHT_YY1.jpg\n'))
        self.assertIn(('SRR-90001WHT','WY'),mapping)
        self.assertEqual(stats['accepted'],1)
        self.assertEqual(stats['skipped'],1)

    def test_present_members_with_conflicting_lists_use_first(self):
        a='SRR-90001WHT';b='SRR-90002WHT'
        result,report=build_from_items([confirmed(members=[a,b]),confirmed(base=b)],rules=rules([row(),row(base=b)]))
        self.assertTrue(report['summary']['publish_ready'])
        self.assertEqual(set(result['Master Stock']),{a+'-14KW'})


class FlexibleLayoutTests(unittest.TestCase):
    def test_staggered_headers_and_detail_values(self):
        w=Workbook();s=w.active;s.title='14K'
        s.append(['No.','Style No','Description','D. Pcs','Gm/Cts','DC','SRP','DEFAULT METAL COLOR'])
        s.append([1,'P.O.','YG',None,None,100,250,'YG','COLLECTION NAME','Style Name','Variations (Yes / No)','Variation Styles','Variation Columns','Available Metals'])
        s.append([None,'SRR-90001WHT','RING',None,None,None,None,None,'Fashion Collections','Flora','No','SRR-90001WHT','NO','Yellow'])
        s.append([2,'SRR-90002WHT','RING',None,None,130,325,'WG','Fashion Collections','Flora','No','SRR-90002WHT','NO','White'])
        b=io.BytesIO();w.save(b);b.seek(0);items=app.extract(b)
        self.assertEqual(len(items),2)
        self.assertEqual(items[0]['instructions']['available_metals'],'Yellow')
        self.assertEqual(items[0]['instructions']['collection'],'Fashion Collections')
        self.assertEqual(items[1]['instructions']['available_metals'],'White')

    def test_no_still_creates_two_karats_for_two_tone(self):
        source=[confirmed(purity=p,color='WY',columns='NO') for p in ['14K','18K']]
        for i in source:
            i['available_metals_present']=True
            i['instructions'].update(variation='No',available_metals='White Yellow')
        result,report=build_from_items(source,rules=rules([row(color='WY')]))
        self.assertTrue(report['summary']['publish_ready'])
        self.assertEqual(set(result['Metal']),{'14K White Yellow Gold','18K White Yellow Gold'})
        self.assertTrue(result['Available Metals'].str.contains('18K White Yellow Gold').all())

    def test_conflicting_values_in_block_are_reported(self):
        w=Workbook();s=w.active;s.title='14K'
        s.append(['No.','Style No','Description','D. Pcs','Gm/Cts','DC','SRP','DEFAULT METAL COLOR','COLLECTION NAME','Style Name','Variations (Yes / No)','Variation Styles','Variation Columns','Available Metals'])
        s.append([1,'SRR-90001WHT','RING',None,None,100,250,'WG','Fashion Collections','Flora','No','SRR-90001WHT','NO','White'])
        s.append([None,None,None,None,None,None,None,None,None,None,None,None,None,'Yellow'])
        b=io.BytesIO();w.save(b);b.seek(0);events=[];app.extract(b,events)
        self.assertIn('conflicting_block_instructions',{e['issue'] for e in events})


class SingleKaratStoneTests(unittest.TestCase):
    def test_standalone_no_accepts_only_uploaded_14k(self):
        source=confirmed(columns='NO')
        source['instructions'].update(variation='No',available_metals='White')
        source['available_metals_present']=True
        result,report=build_from_items([source],rules=rules([row()]))
        self.assertTrue(report['summary']['publish_ready'])
        self.assertEqual(list(result['Stock Number']),['SRR-90001WHT-14KW'])

    def test_unknown_stone_blocks_readiness(self):
        source=confirmed(unrecognized_stones=[{'description':'UNKNOWN - BRSR','pcs':1,'carat':2}])
        _,report=build_from_items([source],rules=rules([row()]))
        self.assertFalse(report['summary']['publish_ready'])
        self.assertIn('unrecognized_source_stone',set(report['issues']['issue']))

    def test_confirmed_shapes_are_parsed_with_color_and_weight(self):
        for code,shape,color_code,color in [('HXA','Hexagon','BRSR','Brown'),('CDL','Cadillac','WHSR','White'),('DMQ','Dutch Marquise','BRSR','Brown')]:
            w=Workbook();s=w.active;s.title='14K'
            s.append(['No.','Style No','Description','D. Pcs','Gm/Cts','DC','SRP'])
            s.append([1,'SRR-90001WHT',f'{code} - {color_code} - VS1',2,0.743,100,250])
            b=io.BytesIO();w.save(b);b.seek(0);parsed=app.extract(b)[0]
            self.assertFalse(parsed['unrecognized_stones'])
            self.assertEqual(parsed['sides'][0]['shape'],shape)
            self.assertEqual(parsed['sides'][0]['color'],color)
            self.assertEqual(parsed['sides'][0]['carat'],0.743)

class SourceStoneRefreshTests(unittest.TestCase):
    def source(self):
        return confirmed(total_dia=2.38,sides=[
            {'shape':'Round','color':'White','pcs':1,'carat':0.03,'description':'RND - WHSR - SI1'},
            {'shape':'Oval','color':'White','pcs':1,'carat':0.25,'description':'OVL - WHSR - SI1'},
            {'shape':'Hexagon','color':'Brown','pcs':1,'carat':2.10,'description':'HXA - BRSR - VS1'}])

    def test_explicit_stone_rule_refreshes_incomplete_saved_profile(self):
        profile=row();profile.update({'Weight':'2.38','Side Carat Weight':'0.28','Side Total Stones':'2','Shape':'Round','Side Stone Shape':'Round','Comments':'old'})
        config=rules([profile]);config['source_stone_overrides']={profile['Stock Number']:{'shape':'Hexagon'}}
        result,report=build_from_items([self.source()],rules=config)
        self.assertTrue(report['summary']['publish_ready'])
        out=result.iloc[0]
        self.assertEqual(out['Shape'],'Hexagon')
        self.assertEqual(out['Side Carat Weight'],'2.38')
        self.assertEqual(out['Side Total Stones'],'3')
        self.assertEqual(out['Side Stone Shape'],'Mixed')
        for shape in ['Round','Oval','Hexagon']:self.assertIn(shape,out['Comments'])
        self.assertEqual(out['Total Price'],'100')

    def test_override_cannot_hide_unrecognized_or_incomplete_stones(self):
        for changes in [{'total_dia':3},{'unrecognized_stones':[{'description':'UNKNOWN'}]}]:
            source=self.source();source.update(changes)
            config=rules([row()]);config['source_stone_overrides']={row()['Stock Number']:{'shape':'Hexagon'}}
            _,report=build_from_items([source],rules=config)
            self.assertFalse(report['summary']['publish_ready'])
            self.assertIn('source_stone_override_unresolved',set(report['issues']['issue']))

