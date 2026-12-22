"""Expose row exclusions consistently across legacy, workbook and reference modes."""
import pandas as pd


def attach_source_audit(inventory, reports, diagnostics):
    if reports is None:
        if not diagnostics:
            return None
        issues=pd.DataFrame(diagnostics).fillna('')
        if 'action' not in issues:issues['action']='Correct the source row and upload again.'
        errors=int(issues['severity'].eq('error').sum())
        reports={'summary':dict(mode='quotation',candidate_rows=len(inventory),matching_base_styles=0,
                    new_client_base_styles=0,blocking_issues=errors,warnings=int(issues['severity'].eq('warning').sum()),
                    publish_ready=errors==0), 'issues':issues}
    summary=reports['summary']
    summary['candidate_rows']=len(inventory)
    excluded=[d for d in diagnostics if d.get('quarantined')]
    reports['quarantined_source_rows']=pd.DataFrame(excluded,columns=[
        'severity','issue','stock_number','sheet','source_row','raw_value','details','action'])
    summary.update(quarantined_source_rows=len(excluded),
                   quarantined_styles=len({r.get('stock_number') for r in excluded}),partial_output=bool(excluded))
    if inventory.empty and excluded:
        empty={'severity':'error','issue':'no_valid_source_items','stock_number':'',
               'details':'All source items were excluded; no inventory may be imported.',
               'action':'Correct at least one excluded source item.'}
        reports['issues']=pd.concat([reports['issues'],pd.DataFrame([empty])],ignore_index=True).fillna('')
        summary['blocking_issues']+=1
    summary['publish_ready']=summary['blocking_issues']==0 and not excluded
    summary['safe_for_replacement']=summary['publish_ready']
    for name in ['master_trace','availability_audit','differences','new_items']:
        reports.setdefault(name,pd.DataFrame())
    reports['client_actions']=reports['issues'].groupby(['severity','issue','action']).size().reset_index(name='occurrences')
    return reports
