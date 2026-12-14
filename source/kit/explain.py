"""Human-readable views of independently checked predictions."""
import json
from itertools import permutations

def number(order):
    return sum(k*5**i for i,k in enumerate(reversed(order)))

def options(forecast, jobs, deadline):
    if forecast["status"]!="identified":
        return []
    feasible=[]
    for order in sorted(set(permutations(jobs))):
        vector,=forecast["vectors"][number(order)]
        if vector[1]<=deadline:
            cost=sum((k+1)*t for k,t in zip(order, vector))
            feasible.append((cost,order,vector))
    return sorted(feasible)

def advise(forecast, jobs, deadline):
    status=forecast["status"]
    feasible=options(forecast,jobs,deadline)
    if not feasible:
        return {"order":None,"reason":status if status!="identified" else "no_feasible_order"}
    cost,order,ticks=feasible[0]
    return {"order":list(order),"cost":cost,"completion_ticks":ticks,"feasible_orders":len(feasible)}

def render(raw,problem,scores):
    run=json.loads((raw/'run.json').read_bytes())
    pred=json.loads((raw/'predictions.json').read_bytes())
    before=scores['baseline']
    after=scores['revision']
    rows=['# SubNet · Which job should go first?', '', 'Run `'+scores['run_id']+'`', '',
          'Order jobs 0, 1, 1 and 2 so the second finishes by tick 4. Minimise total completion time weighted by job kind plus one. Equal costs favour the lexicographically first order.', '',
          f'The policy recommended {after["decisions"]} orders and abstained in {len(run["worlds"])-after["decisions"]} worlds. Full enumeration on unseen cases confirmed {after["correct_decisions"]} recommendations. The relocation-only policy made {before["correct_decisions"]} correct recommendations with the same observations.', '',
          '| World | Rule supported | Order | Cost | Second job completes | Exact forecasts |',
          '|---|---|---|---:|---:|---:|']
    notes=[]
    wording={'original':'Original','relocate':'Premium moved','repeat':'Repeat premium','third':'Third-job premium'}
    for key,trace in run['worlds'].items():
        forecast=pred['worlds'][key]['revision']
        row=scores['worlds'][key]['revision']
        proposal=run['proposals'][key]['revision']
        models=forecast['models']
        answer=advise(forecast,[0,1,1,2],4)
        if answer['order'] is not None:
            if forecast['decision']!={k:answer[k] for k in ['order','cost']}:raise ValueError('decision mismatch')
            label=wording[models[0][-1]]
            order=' → '.join(map(str,answer['order']))
            cost=answer['cost']
            tick=answer['completion_ticks'][1]
        else:
            label='Unresolved' if models else ('Refuted' if proposal else 'No fit')
            order,cost,tick='Abstain','—','—'
        rows.append(f'| {key} | {label} | {order} | {cost} | {tick} | {row["exact"]}/625 |')
        notes.extend(['',f'## {key} · {label}',''])
        for phase,title in [('detect','Initial checks'),('distinguish','Follow-up experiments')]:
            if trace[phase]:
                notes.append(title+' measured '+', '.join(f'{n} × kind {k} in {tick} ticks' for k,n,tick in trace[phase])+'.')
                notes.append('')
        if proposal:
            for (jobs,expected),(_,actual) in zip(proposal['forecasts'],trace['challenge']):
                notes.append(f'- On {jobs} the model predicted {expected} and the simulator returned {actual}.')
            notes.append('')
        if models:
            notes.append('Surviving rules in [R, P, L, A, mode] order are `'+json.dumps(models)+'`.')
        if len(models)>1:
            notes.append('The available probes cannot resolve the pause before job three. Both answers remain possible.')
        if not models:
            notes.append('Both challenges contradicted the proposed rule. All forecasts were withdrawn.' if proposal else 'Every permitted rule contradicted the measurements. No forecast was issued.')
        if answer['order'] is not None:
            notes.append(f'Of {answer["feasible_orders"]} feasible orders, {answer["order"]} won with completion ticks {answer["completion_ticks"]} and cost {answer["cost"]}.')
    rows.extend(['',f'Of 5,000 simulated queues, {after["exact"]:,} had a unique exact forecast, {after["forecast"]-after["exact"]:,} retained alternatives and {5000-after["forecast"]:,} received no forecast. The observed vector was in {after["coverage"]:,} of {after["forecast"]:,} issued sets. These are deterministic synthetic cases with a fixed rule grammar.','', 'The frozen criteria and the receipt determine qualification. This report explains the decisions.'])
    return '\n'.join(rows+notes)+'\n'
