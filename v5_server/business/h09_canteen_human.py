"""Pure fixed-quantum building blocks for the explicit v2 canteen policy.

This module does not authorize jobs, mutate a wallet, or start production.
Callers must publish its candidate together with the existing CAS writer.
"""
from copy import deepcopy
from fractions import Fraction
from hashlib import sha256
import json
from v5_server.business.h09_backhome_skills import RULES_SHA256 as SKILL_RULES_SHA256

PHYSICAL_Q=3605054560081613234275680000
INCOME_Q=PHYSICAL_Q*100
V1_PHYSICAL_Q=7308
V1_INCOME_Q=730800
MAX_UINT32=0xffffffff
RULES_DOCUMENT={'version':2,'skill_rules_sha256':SKILL_RULES_SHA256,
    'physical_quantum':PHYSICAL_Q,'income_quantum':INCOME_Q,
    'fraction_bounds':'0 <= each persisted physical/fatigue/service remainder < Q; income/bank remainder < 100Q',
    'migration':'only confirmed local v1 phases, 7308 physical and 730800 income divide new quantum exactly',
    'fatigue':'one shared productive service tick charges each authorized human once, independent of menu count; NPC has no fabricated fatigue',
    'arithmetic':'exact integer fixed-quantum; seconds and intermediate products may exceed uint64 but are not wire values',
    'tick_policy':'only completed productive service ticks publish work and charge each actual human once; menus share stock and capacity in stable slot order; partial service retains old-rate value and never produces or charges early',
    'capacity_policy':'v2 full bank clears bank remainder and stops later slots, while current food full-tick physical work and row income remain; adopted v1 fractions stay intact until next v2 capacity boundary',
    'scope':'pure arithmetic components; production eligibility and RPC are separately validated'}
RULES_SHA256=sha256(json.dumps(RULES_DOCUMENT,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def fail(code):raise ValueError('canteen-human-'+code)
def integer(value,low=0,high=MAX_UINT32):return type(value) is int and low<=value<=high

def _phase(value,denominator):
    if type(value) is not int or not 0<=value<denominator:fail('phase-invalid')
    return value

def from_v1_phase(phase,bank_phase):
    """Convert confirmed local v1 fractions exactly; unknown capture is not input."""
    if (type(phase) is not dict or set(phase)!={'sold','cooked','income','ingredients'}
            or type(phase['ingredients']) is not dict):fail('v1-phase-invalid')
    scale=PHYSICAL_Q//V1_PHYSICAL_Q
    assert scale*V1_PHYSICAL_Q==PHYSICAL_Q and scale*V1_INCOME_Q==INCOME_Q
    result={'sold':_phase(phase['sold'],V1_PHYSICAL_Q)*scale,
            'cooked':_phase(phase['cooked'],V1_PHYSICAL_Q)*scale,
            'income':_phase(phase['income'],V1_INCOME_Q)*scale,
            'ingredients':{item:_phase(value,V1_PHYSICAL_Q)*scale for item,value in phase['ingredients'].items()}}
    return result,_phase(bank_phase,V1_INCOME_Q)*scale

def rate_units_per_second(coefficients):
    """Return fixed-q physical progress per second for a validated coefficient."""
    if type(coefficients) is not dict or type(coefficients.get('physical_per_tick')) is not Fraction:
        fail('coefficient-invalid')
    tick=coefficients.get('tick_seconds')
    if not integer(tick,1):fail('coefficient-invalid')
    rate=coefficients['physical_per_tick']/tick
    units=rate*PHYSICAL_Q
    if units.denominator!=1 or units.numerator<0:fail('quantum-not-divisible')
    return units.numerator

def service_units_for_seconds(seconds,tick_seconds):
    """Convert a fixed-rate productive interval to a bounded service phase."""
    if not integer(seconds,0,0xffffffffffffffff) or not integer(tick_seconds,1):fail('service-input')
    units=Fraction(PHYSICAL_Q,tick_seconds)
    if units.denominator!=1:fail('service-quantum-not-divisible')
    return seconds*units.numerator

def fatigue_cost_units(value):
    if type(value) is not Fraction or not 0<=value<=1:fail('service-worker')
    units=value*PHYSICAL_Q
    if units.denominator!=1:fail('service-worker')
    return units.numerator

def advance_service(*,units,service_phase,workers):
    """Charge each authorized human once per completed productive tick.

    `units` is the productive service phase shared by all menus, not one
    charge per dish. Worker carries are fixed-q fractions of one fatigue unit.
    The caller partitions rate/stock/capacity boundaries before invoking this.
    """
    if type(units) is not int or units<0 or type(workers) is not dict:fail('service-input')
    _phase(service_phase,PHYSICAL_Q)
    projected=deepcopy(workers);maximum=None
    for hero,row in projected.items():
        if (not integer(hero,1) or type(row) is not dict or set(row)!={'fatigue','carry','cost_units'}
                or not integer(row['fatigue']) or type(row['cost_units']) is not int
                or not 0<=row['cost_units']<=PHYSICAL_Q):fail('service-worker')
        carry=_phase(row['carry'],PHYSICAL_Q)
        rate=row['cost_units']
        if carry>row['fatigue']*PHYSICAL_Q:fail('service-worker')
        if rate:
            ticks=(row['fatigue']*PHYSICAL_Q-carry)//rate
            maximum=ticks if maximum is None else min(maximum,ticks)
    allowed=units
    if maximum is not None:
        allowed=min(allowed,max(0,maximum*PHYSICAL_Q-service_phase))
    ticks,next_phase=divmod(service_phase+allowed,PHYSICAL_Q)
    for row in projected.values():
        cost_units=row['cost_units']
        debit,row['carry']=divmod(row['carry']+ticks*cost_units,PHYSICAL_Q)
        row['fatigue']-=debit
        if row['fatigue']<0 or row['carry']>row['fatigue']*PHYSICAL_Q:fail('service-fatigue')
    return {'units':allowed,'ticks':ticks,'service_phase':next_phase,'workers':projected}

def advance_food(*,seconds,recipe,coefficients,phase,bank_phase,remaining,stock,bank,capacity):
    """Research helper, not a production entry point: continuous single food.

    `seconds` is an already selected period with fixed rates and sufficient
    authorized productive staffing. Caller handles shared service/fatigue and
    time partitioning across multiple foods before applying this candidate.
    """
    if (not integer(seconds,0,0xffffffffffffffff) or type(recipe) is not dict
            or type(recipe.get('ingredients')) is not dict or not integer(recipe.get('sell'),1)
            or not integer(remaining) or type(stock) is not dict or not integer(bank)
            or not integer(capacity,1) or bank>capacity):fail('input-invalid')
    if (type(phase) is not dict or set(phase)!={'sold','cooked','income','ingredients'}
            or type(phase['ingredients']) is not dict or set(phase['ingredients'])!=set(recipe['ingredients'])):
        fail('phase-invalid')
    current=deepcopy(phase)
    _phase(current['sold'],PHYSICAL_Q);_phase(current['cooked'],PHYSICAL_Q)
    _phase(current['income'],INCOME_Q);_phase(bank_phase,INCOME_Q)
    for item,quantity in recipe['ingredients'].items():
        if not integer(item,1) or not integer(quantity,1) or not integer(stock.get(item)):
            fail('stock-invalid')
        _phase(current['ingredients'][item],PHYSICAL_Q)
    rise=coefficients.get('price_percent') if type(coefficients) is dict else None
    if type(rise) is not int or rise<=-100:fail('coefficient-invalid')
    work=min(rate_units_per_second(coefficients)*seconds,remaining*PHYSICAL_Q-current['sold'])
    if work<0:fail('remaining-invalid')
    if any(stock[item]==0 for item in recipe['ingredients']):work=0
    for item,quantity in recipe['ingredients'].items():
        work=min(work,((stock[item]+1)*PHYSICAL_Q-1-current['ingredients'][item])//quantity)
    price_units=recipe['sell']*(100+rise)
    if bank==capacity:work=0
    elif work:
        # Stop at the first quantum that fills the bank; do not advance a later
        # period after the capacity boundary under a stale rate.
        to_full=((capacity-bank)*INCOME_Q-bank_phase+price_units-1)//price_units
        work=min(work,to_full)
    sold,current['sold']=divmod(current['sold']+work,PHYSICAL_Q)
    cooked,current['cooked']=divmod(current['cooked']+work,PHYSICAL_Q)
    income,current['income']=divmod(current['income']+price_units*work,INCOME_Q)
    earned,next_bank_phase=divmod(bank_phase+price_units*work,INCOME_Q)
    if bank+earned>capacity:fail('capacity-overflow')
    if bank+earned==capacity:next_bank_phase=0
    next_stock=dict(stock);debits={}
    for item,quantity in recipe['ingredients'].items():
        debit,current['ingredients'][item]=divmod(current['ingredients'][item]+quantity*work,PHYSICAL_Q)
        next_stock[item]-=debit;debits[item]=debit
    return {'phase':current,'bank_phase':next_bank_phase,'sold':sold,'cooked':cooked,
            'income':income,'bank':bank+earned,'stock':next_stock,'debits':debits,'work':work}

def tick_work(coefficients):
    value=coefficients.get('physical_per_tick') if type(coefficients) is dict else None
    if type(value) is not Fraction:fail('coefficient-invalid')
    scaled=value*PHYSICAL_Q
    if scaled.denominator!=1 or scaled.numerator<=0:fail('quantum-not-divisible')
    return scaled.numerator

def finish_partial_tick(*,service_phase,prior_work,new_tick_work):
    """Retain the old-rate work and add only the unelapsed new-rate share."""
    _phase(service_phase,PHYSICAL_Q)
    if (type(prior_work) is not int or prior_work<0 or type(new_tick_work) is not int or new_tick_work<=0):
        fail('partial-tick-invalid')
    rest,remainder=divmod(new_tick_work*(PHYSICAL_Q-service_phase),PHYSICAL_Q)
    if remainder:fail('partial-tick-quantum-not-divisible')
    return prior_work+rest

def accrue_partial(*,seconds,tick_seconds,service_phase,pending_work,coefficients):
    """Accumulate a strictly incomplete interval; publish no production."""
    _phase(service_phase,PHYSICAL_Q)
    if (type(pending_work) is not list or type(coefficients) is not list
            or len(pending_work)!=len(coefficients) or len(pending_work)>16
            or any(type(v) is not int or v<0 for v in pending_work)
            or any(type(c) is not dict or c.get('tick_seconds')!=tick_seconds for c in coefficients)):
        fail('partial-tick-invalid')
    next_phase=service_phase+service_units_for_seconds(seconds,tick_seconds)
    if next_phase>=PHYSICAL_Q:fail('partial-tick-boundary')
    work=[old+seconds*rate_units_per_second(coeff) for old,coeff in zip(pending_work,coefficients)]
    return {'service_phase':next_phase,'pending_work':work}

def advance_interval(*, seconds, tick_seconds, service_phase, pending, slots,
                     stock, bank, bank_phase, capacity, workers):
    """Project one fixed-rate interval into detached, serializable state.

    `pending` parallels slots and distinguishes incomplete work from one
    completed tick held by a stock/capacity boundary. A held tick is never
    enlarged while blocked. All actual production is delegated to the bounded
    ordered tick engine; this wrapper only accounts for the partial tick.
    """
    if (not integer(seconds, 0, 0xffffffffffffffff) or not integer(tick_seconds, 1)
            or type(slots) is not list or type(pending) is not list
            or len(slots) != len(pending)):
        fail('interval-input')
    _phase(service_phase, PHYSICAL_Q)
    entries = deepcopy(pending)
    for entry in entries:
        if (type(entry) is not dict or set(entry) != {'work', 'complete'}
                or type(entry['work']) is not int or not 0 <= entry['work'] <= PHYSICAL_Q
                or type(entry['complete']) is not bool):
            fail('interval-pending-invalid')
    current = deepcopy(slots)
    total = service_phase + service_units_for_seconds(seconds, tick_seconds)
    ticks, remainder = divmod(total, PHYSICAL_Q)
    if ticks:
        for row, entry in zip(current, entries):
            if entry['complete']:
                row['first_work'] = entry['work']
            elif service_phase:
                blocked = bank >= capacity or any(stock.get(i, 0) <= 0 for i in row['recipe']['ingredients'])
                if blocked:
                    # Work earned before the blockage survives, but the
                    # blocked interval contributes no additional work.
                    row['first_work'] = entry['work'] or None
                else:
                    row['first_work'] = finish_partial_tick(service_phase=service_phase,
                        prior_work=entry['work'], new_tick_work=row['tick_work'])
        result = advance_ticks(ticks=ticks, slots=current, stock=stock, bank=bank,
            bank_phase=bank_phase, capacity=capacity, workers=workers)
        current = result['slots']
        for row, entry in zip(current, entries):
            held = row['first_work']
            entry['work'] = 0 if held is None else held
            entry['complete'] = held is not None
            row['first_work'] = None
    else:
        result = {'slots': current, 'stock': dict(stock), 'bank': bank,
                  'bank_phase': bank_phase, 'workers': deepcopy(workers),
                  'productive_ticks': 0, 'segments': 0}
    # Work on a partial tick is only accumulated while the current slot can
    # plausibly produce; zero inventory and full storage never create debt.
    can_run = False
    budget = advance_service(units=PHYSICAL_Q, service_phase=0, workers=result['workers'])
    if result['bank'] < capacity and budget['ticks']:
        for row, entry in zip(current, entries):
            if row['remaining'] <= 0 or any(result['stock'].get(i, 0) <= 0
                    for i in row['recipe']['ingredients']):
                continue
            can_run = True
            if entry['complete']:
                continue
            amount, extra = divmod(row['tick_work'] * remainder, PHYSICAL_Q)
            if extra:
                fail('partial-tick-quantum-not-divisible')
            # With no full tick, `remainder` includes the previous phase.
            # Its corresponding work is already present in `entry`.
            if not ticks and service_phase:
                previous, extra = divmod(row['tick_work'] * service_phase, PHYSICAL_Q)
                if extra:
                    fail('partial-tick-quantum-not-divisible')
                amount -= previous
            entry['work'] += amount
            if entry['work'] > PHYSICAL_Q:
                fail('interval-pending-invalid')
    if not can_run:
        for entry in entries:
            if entry['work']:
                entry['complete'] = True
    result.update(slots=current, pending=entries, service_phase=remainder if can_run else 0)
    return result

def _work_slot(slot,work,stock,bank,bank_phase,capacity,*,strict):
    """Advance one menu candidate in display order for a completed tick block."""
    row=deepcopy(slot);phase=row['phase'];recipe=row['recipe'];work=min(work,row['remaining']*PHYSICAL_Q-phase['sold'])
    if work<=0:return row,stock,bank,bank_phase,False
    if any(stock.get(iid,0)==0 for iid in recipe['ingredients']):return row,stock,bank,bank_phase,False
    debit={iid:(phase['ingredients'][iid]+quantity*work)//PHYSICAL_Q for iid,quantity in recipe['ingredients'].items()}
    if any(stock.get(iid,0)<amount for iid,amount in debit.items()):
        if strict:fail('batch-boundary')
        return row,stock,bank,bank_phase,False
    if strict and any(stock[iid]-amount==0 for iid,amount in debit.items()):
        fail('batch-boundary')
    amount=recipe['sell']*(100+row['price_percent'])*work
    income,new_income=divmod(phase['income']+amount,INCOME_Q)
    earned,new_bank_phase=divmod(bank_phase+amount,INCOME_Q)
    if strict and bank+earned>=capacity:fail('batch-boundary')
    earned=min(earned,capacity-bank)
    if bank+earned==capacity:new_bank_phase=0
    sold,phase['sold']=divmod(phase['sold']+work,PHYSICAL_Q)
    cooked,phase['cooked']=divmod(phase['cooked']+work,PHYSICAL_Q)
    phase['income']=new_income
    next_stock=dict(stock)
    for iid,quantity in recipe['ingredients'].items():
        used,phase['ingredients'][iid]=divmod(phase['ingredients'][iid]+quantity*work,PHYSICAL_Q)
        next_stock[iid]-=used
    row['remaining']-=sold;row['sold']+=sold;row['cooked']+=cooked;row['income']+=income
    if any(not integer(row[key]) for key in ('remaining','sold','cooked','income')):fail('counter-overflow')
    return row,next_stock,bank+earned,new_bank_phase,True

def advance_ticks(*,ticks,slots,stock,bank,bank_phase,capacity,workers):
    """Advance completed ticks in bounded blocks, never one iteration per tick.

    Each slot owns a validated recipe, q phases and fixed per-tick work. A
    `first_work` override can carry a prior partial tick's already accumulated
    old-rate value plus its new-rate remainder. Slot order is authoritative.
    `workers` is the already-authorized set of human employees for these ticks.
    """
    if (not integer(ticks,0,0xffffffffffffffff) or type(slots) is not list or len(slots)>16
            or type(stock) is not dict or not integer(bank) or not integer(capacity,1) or bank>capacity):
        fail('ticks-input')
    _phase(bank_phase,INCOME_Q)
    rows=deepcopy(slots);wallet=dict(stock);working=deepcopy(workers)
    if any(not integer(i,1) or not integer(v) for i,v in wallet.items()):fail('stock-invalid')
    for row in rows:
        keys={'recipe','remaining','phase','sold','cooked','income','tick_work','price_percent','first_work'}
        if type(row) is not dict or set(row)!=keys or type(row['recipe']) is not dict:fail('slot-invalid')
        recipe=row['recipe'];phase=row['phase']
        if (not integer(recipe.get('sell'),1) or type(recipe.get('ingredients')) is not dict
                or any(not integer(i,1) or not integer(n,1) or i not in wallet for i,n in recipe['ingredients'].items())
                or any(not integer(row[k]) for k in ('remaining','sold','cooked','income'))
                or type(row['tick_work']) is not int or row['tick_work']<=0
                or (row['first_work'] is not None and (type(row['first_work']) is not int or not 0<=row['first_work']<=PHYSICAL_Q))
                or type(row['price_percent']) is not int or row['price_percent']<=-100
                or type(phase) is not dict or set(phase)!={'sold','cooked','income','ingredients'}
                or type(phase['ingredients']) is not dict or set(phase['ingredients'])!=set(recipe['ingredients'])):fail('slot-invalid')
        _phase(phase['sold'],PHYSICAL_Q);_phase(phase['cooked'],PHYSICAL_Q);_phase(phase['income'],INCOME_Q)
        for value in phase['ingredients'].values():_phase(value,PHYSICAL_Q)
    disabled=set();elapsed=0;done=0;iterations=0
    # A partially accumulated tick can carry zero work on some/all slots.
    # Consume this single time boundary separately: it is not automatically a
    # productive tick, so it must not be charged as part of a bulk block.
    if ticks and any(row['first_work'] is not None for row in rows) and bank<capacity:
        budget=advance_service(units=PHYSICAL_Q,service_phase=0,workers=working)
        if budget['ticks']:
            productive=False
            for index,row in enumerate(rows):
                if bank>=capacity:break
                work=row['tick_work'] if row['first_work'] is None else row['first_work']
                rows[index],wallet,bank,bank_phase,changed=_work_slot(row,work,wallet,bank,bank_phase,capacity,strict=False)
                if changed or work==0:rows[index]['first_work']=None
                productive|=changed
                if not changed and work>0:disabled.add(index)
            if productive:
                working=budget['workers'];done=1
            elapsed=1;iterations=1
    # Find the maximum count whose total shared stock/bank effects fit. The
    # predicate is monotone; <=64 iterations even for a uint64-sized interval.
    def batch(n):
        current=deepcopy(rows);s=dict(wallet);b=bank;bp=bank_phase;productive=False
        for index,row in enumerate(current):
            if index in disabled:continue
            work=row['tick_work']*n
            if n and row['first_work'] is not None:work+=row['first_work']-row['tick_work']
            if work<0:fail('slot-invalid')
            if n>1 and any(wallet[iid]>0 and s[iid]==0 for iid in row['recipe']['ingredients']):
                fail('batch-boundary')
            current[index],s,b,bp,changed=_work_slot(row,work,s,b,bp,capacity,strict=True)
            productive|=changed
        return current,s,b,bp,productive
    while elapsed<ticks and bank<capacity:
        iterations+=1
        if iterations>3+len(rows)*2:fail('boundary-limit')
        budget=advance_service(units=(ticks-elapsed)*PHYSICAL_Q,service_phase=0,workers=working)
        remaining=budget['ticks']
        finish=[]
        for index,row in enumerate(rows):
            if index in disabled:continue
            required=row['remaining']*PHYSICAL_Q-row['phase']['sold']
            if required<=0 or any(wallet.get(iid,0)==0 for iid in row['recipe']['ingredients']):continue
            first=row['tick_work'] if row['first_work'] is None else row['first_work']
            finish.append(1+max(0,required-first+row['tick_work']-1)//row['tick_work'])
        if not finish:break
        remaining=min(remaining,max(finish))
        if remaining<=0:break
        low,high=0,remaining
        while low<high:
            mid=(low+high+1)//2
            try:
                batch(mid)
            except ValueError as error:
                if str(error)!='canteen-human-batch-boundary':raise
                high=mid-1
            else:low=mid
        if low:
            rows,wallet,bank,bank_phase,productive=batch(low)
            for index,row in enumerate(rows):
                if index not in disabled:row['first_work']=None
            if not productive:break
            charged=advance_service(units=low*PHYSICAL_Q,service_phase=0,workers=working)
            working=charged['workers'];done+=low;elapsed+=low
            continue
        # At a shared-resource boundary execute exactly one tick in slot order.
        productive=False
        for index,row in enumerate(rows):
            if bank>=capacity:break
            if index in disabled:continue
            work=row['tick_work'] if row['first_work'] is None else row['first_work']
            rows[index],wallet,bank,bank_phase,changed=_work_slot(row,work,wallet,bank,bank_phase,capacity,strict=False)
            if changed or work==0:rows[index]['first_work']=None
            productive|=changed
            if not changed and work>0:disabled.add(index)
        if not productive:break
        charged=advance_service(units=PHYSICAL_Q,service_phase=0,workers=working)
        working=charged['workers'];done+=1;elapsed+=1
    return {'slots':rows,'stock':wallet,'bank':bank,'bank_phase':bank_phase,
            'workers':working,'productive_ticks':done,'segments':iterations}
