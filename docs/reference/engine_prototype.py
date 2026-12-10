"""
Reference prototype of the CardWise recommendation engine (Python).
Purpose: cross-check the TypeScript engine in apps/api/src/modules/recommendation.
Run from repo root:  python3 docs/reference/engine_prototype.py
The TypeScript implementation MUST reproduce these scores within +/-1.0 and the same ranking.
Spec: docs/04-QUESTIONNAIRE-AND-ENGINE-SPEC.md
"""
import json
cards=json.load(open('data/cards.seed.json'))['cards']
Q={q['id']:q for q in json.load(open('data/questionnaire.json'))['questions']}
def opt(qid,v): return next(o for o in Q[qid]['options'] if o['value']==v)
def reward(slice_,rate,cap,base):
    if cap is None: return slice_*rate/100
    cs=cap*100/rate
    return slice_*rate/100 if slice_<=cs else cap+(slice_-cs)*base/100
def rec(a):
    S=opt('monthly_spend',a['monthly_spend'])['midpoint']
    online=a['online_shopper']=='yes'
    onl=.35 if online else 0; cat=.45 if online else .70
    upi={'yes':.15,'maybe':.10,'no':0}[a['upi_on_card']]
    plats=a.get('platforms',[]) if online else []
    cats=a['categories']
    inc=opt('income',a['income']); sc=opt('credit_score',a['credit_score'])
    maxfee=opt('fee_tolerance',a['fee_tolerance'])['maxFee']
    out=[]
    for c in cards:
        r=c['rewards'];base=r['baseRatePct'];m=0
        pr={p['platform']:p for p in r['platformRates']}
        for p in plats:
            sl=S*onl/len(plats)
            e=pr.get(p)
            m+=reward(sl,e['ratePct'],e['monthlyCapRs'],base) if e else sl*base/100
        cr={x['category']:x for x in r['categoryRates']}
        for k in cats:
            sl=S*cat/len(cats); e=cr.get(k)
            m+=reward(sl,e['ratePct'],e['monthlyCapRs'],base) if e else sl*base/100
        if r['upiRatePct'] is not None: m+=S*upi*r['upiRatePct']/100
        used=(onl if plats else 0)+cat+upi
        m+=S*(1-used)*base/100
        ben=m*12; ann=S*12
        f=c['fees']; eff=0 if (f['annualWaiverSpend'] and ann>=f['annualWaiverSpend']) else f['annual']
        net=ben-eff
        e=c['eligibility']
        # eligibility
        if inc['max'] is not None and inc['max']<e['minMonthlyIncome']: continue
        im=10 if inc['min']>=1.5*e['minMonthlyIncome'] else 7 if inc['min']>=e['minMonthlyIncome'] else 3
        if sc['min'] is None: sm=3
        else:
            if sc['max']<e['minCreditScore']: continue
            sm=10 if sc['min']>=e['minCreditScore']+50 else 7 if sc['min']>=e['minCreditScore'] else 3
        if sc['value']=='new_to_credit': sm=10 if e['minCreditScore']==0 else None
        if sm is None: continue
        feeok = maxfee is None or (f['joining']<=maxfee and eff<=maxfee)
        out.append(dict(c=c,net=net,ben=ben,eff=eff,elig=min(im,sm),feeok=feeok))
    return out,a
def score(out,a):
    el=[x for x in out if x['feeok']]
    mx=max([x['net'] for x in el],default=0)
    maxf=opt('fee_tolerance',a['fee_tolerance'])['maxFee'] or 5000
    res=[]
    for x in el:
        c=x['c']; f=c['fees']
        v=45*max(0,min(1,x['net']/mx)) if mx>0 else 0
        fee=max(f['joining'],x['eff'])
        ff=15*max(0,1-fee/maxf)
        p=a['reward_pref'];t=c['rewards']['type'];lo=c['features']['loungeVisitsPerYear']
        if p=='no_pref': pf=10
        elif p=='cashback': pf=15 if t=='cashback' else 5 if t=='points' else 3
        elif p=='points': pf=15 if t=='points' else 8 if t=='travel' else 5
        else: pf=15 if t=='travel' else 8 if lo>0 else 0
        u=a['upi_on_card']; ue=c['features']['upiEnabled']
        uf=(7 if ue else 0) if u=='yes' else (5 if ue else 3) if u=='maybe' else 4
        em=c['features']['emiConversion']; e=a['emi']
        low=em['available'] and em['interestAprPct']<=14
        ef=(8 if low else 4 if em['available'] else 0) if e=='often' else (5 if low else 3 if em['available'] else 1) if e=='sometimes' else 4
        s=v+ff+pf+uf+ef+x['elig']
        res.append((round(s,1),c['id'],round(x['net']),round(v,1),round(ff,1),pf,uf+ef,x['elig']))
    return sorted(res,key=lambda r:(-r[0],-r[2],r[1]))
P={
'student_new':dict(income='under_25k',credit_score='new_to_credit',monthly_spend='under_10k',online_shopper='yes',platforms=['amazon'],categories=['dining','entertainment'],fee_tolerance='free_only',upi_on_card='maybe',emi='never',reward_pref='cashback'),
'online_shopper_mid':dict(income='50k_100k',credit_score='750_plus',monthly_spend='25k_50k',online_shopper='yes',platforms=['amazon','flipkart'],categories=['groceries','bills_utilities'],fee_tolerance='up_to_500',upi_on_card='no',emi='sometimes',reward_pref='cashback'),
'fashion_fan':dict(income='25k_50k',credit_score='700_749',monthly_spend='10k_25k',online_shopper='yes',platforms=['myntra'],categories=['entertainment','dining'],fee_tolerance='up_to_500',upi_on_card='no',emi='sometimes',reward_pref='points'),
'upi_lover':dict(income='25k_50k',credit_score='650_699',monthly_spend='10k_25k',online_shopper='no',categories=['groceries','bills_utilities'],fee_tolerance='free_only',upi_on_card='yes',emi='never',reward_pref='cashback'),
'commuter_fuel':dict(income='50k_100k',credit_score='750_plus',monthly_spend='25k_50k',online_shopper='no',categories=['fuel','dining'],fee_tolerance='up_to_500',upi_on_card='no',emi='never',reward_pref='cashback'),
'foodie':dict(income='100k_200k',credit_score='750_plus',monthly_spend='50k_100k',online_shopper='no',categories=['dining','entertainment'],fee_tolerance='up_to_1500',upi_on_card='no',emi='never',reward_pref='points'),
'frequent_flyer':dict(income='above_200k',credit_score='750_plus',monthly_spend='above_100k',online_shopper='no',categories=['travel','dining'],fee_tolerance='any',upi_on_card='no',emi='never',reward_pref='travel'),
'emi_heavy':dict(income='50k_100k',credit_score='700_749',monthly_spend='25k_50k',online_shopper='yes',platforms=['amazon','flipkart'],categories=['groceries'],fee_tolerance='up_to_500',upi_on_card='no',emi='often',reward_pref='cashback'),
'simple_flat':dict(income='100k_200k',credit_score='750_plus',monthly_spend='50k_100k',online_shopper='no',categories=['groceries','dining','fuel'],fee_tolerance='up_to_1500',upi_on_card='no',emi='sometimes',reward_pref='cashback'),
'low_income_high_fee_ok':dict(income='under_25k',credit_score='below_650',monthly_spend='under_10k',online_shopper='no',categories=['bills_utilities'],fee_tolerance='any',upi_on_card='no',emi='never',reward_pref='no_pref'),
}
if __name__ == "__main__":
    import sys
    golden=[]
    for k,a in P.items():
        out,a=rec(a); r=score(out,a)
        top=[dict(cardId=x[1],score=x[0],netAnnualValueRs=x[2]) for x in r[:3]]
        golden.append(dict(persona=k,answers=a,expectedTop3=top,
            feeRelaxedOnly=[x['c']['id'] for x in out if not x['feeok']]))
        print(k,[(t['cardId'],t['score']) for t in top])
    if "--write" in sys.argv:
        json.dump(dict(_note="Derived from docs/reference/engine_prototype.py. Score tolerance +/-1.0. If the TS engine disagrees, investigate before editing expectations.",
          scoreTolerance=1.0,personas=golden),open("data/personas.golden.json","w"),indent=2)
