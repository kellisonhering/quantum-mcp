"""Reproducible 12-case logical circuit benchmark manifest (no score-based filtering)."""
import json
import math
from pathlib import Path
import random

RNG = random.Random(20261229)


def g(name, *qubits, params=None):
    result = {"gate":name,"qubits":list(qubits)}
    if params is not None:
        result["params"] = params
    return result


def random_gate(n):
    name = RNG.choice(["h","x","z","s","t","rz","cx","cx"])
    q = RNG.randrange(n)
    if name == "cx":
        return g(name,q,RNG.choice([i for i in range(n) if i != q]))
    if name == "rz":
        return g(name,q,params=[RNG.choice([math.pi/4,-math.pi/4,math.pi/2])])
    return g(name,q)


def inverse(op):
    name = op["gate"]
    if name in ("s","t"):
        return g(name+"dg",*op["qubits"])
    if name == "rz":
        return g(name,*op["qubits"],params=[-op["params"][0]])
    return dict(op)


cases = []
categories = {}
for i in range(12):
    n = 3 + i % 3
    if i < 4:
        category = "inserted_identity"
        gates = [random_gate(n) for _ in range(6)]
        for _ in range(2):
            op = random_gate(n)
            k = RNG.randrange(len(gates)+1)
            gates[k:k] = [op,inverse(op)]
    elif i < 8:
        category = "structured_algebra"
        a,b,c = RNG.sample(range(n),3)
        if i == 4:
            gates = [g("h",a),g("h",b),g("cx",a,b),g("h",a),g("h",b),
                     g("rz",c,params=[math.pi/4]),g("rz",c,params=[math.pi/4])]
        elif i == 5:
            gates = [g("cx",a,b),g("cx",a,c),g("cx",a,b),
                     g("rz",c,params=[math.pi/2]),g("cx",a,c),g("z",a)]
        elif i == 6:
            gates = [g("cx",a,b),g("cx",b,c),g("cx",a,b),g("cx",b,c),
                     g("h",b),g("h",b),g("t",a)]
        else:
            gates = [g("h",a),g("z",a),g("h",a),g("cx",b,c),
                     g("rz",b,params=[math.pi/4]),g("rz",b,params=[-math.pi/4]),g("cx",b,c)]
    else:
        category = "unmodified_random"
        gates = [random_gate(n) for _ in range(9+i%3)]
    case_id = f"benchmark-{i+1:02d}"
    cases.append({"id":case_id,"num_qubits":n,"reference":gates})
    categories[case_id]=category
# All 12 generated cases are kept, in order; no baseline scores are consulted.
here=Path(__file__).resolve().parent
(here/"cases.json").write_text(json.dumps(cases,indent=2)+"\n")
(here/"case_categories.json").write_text(json.dumps(categories,indent=2)+"\n")
