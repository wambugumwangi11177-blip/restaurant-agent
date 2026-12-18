"""Run the same pure serving calculation used by Aviary's public dashboard."""
from pathlib import Path
from shutil import which
from subprocess import run
from unittest import SkipTest


def test_shared_stock_replay():
    node = which("node")
    if not node:
        raise SkipTest("Node is needed to exercise the browser calculation")
    source = (Path(__file__).parents[1] / "aviary/app.js").read_text()
    logic = source[source.index("function replayShift("):source.index("// End of service replay")]
    checks = """
const assert = require("node:assert/strict");
const ingredient = qty => ({qty, recipe_unit:"g",order_increment:0.25,base_per_buy_unit:1000});
const raw = (ingredient_id,standard_raw_qty)=>({ingredient_id,standard_raw_qty,unit:"g"});
const line = (time_eat,sku,paid_units,free_units,gross_till_kes) =>
  ({time_eat,sku,paid_units,free_units,gross_till_kes});
const stock={rice:ingredient(100),peas:ingredient(20),beans:ingredient(10)};
const recipes={A:[raw("rice",70),raw("peas",30),raw("beans",40)], B:[raw("rice",50)]};
const tickets=[line("12:05","B",2,0,600),line("12:00","A",1,0,500)];
const before=replayShift(tickets,recipes,stock);
assert.equal(before.risk,500); // Two missing ingredients, one blocked sale.
assert.equal(before.served,2); // Failed serving reserves nothing.
assert.equal(before.rows[0].sku,"A");
assert.equal(before.rows[0].missing.size,2);
assert.equal(stock.rice.qty,100);
assert.equal(before.gaps.length,3);
assert.ok(before.gaps.every(g=>g.add===250));
const after=replayShift(tickets,recipes,stock,Object.fromEntries(before.gaps.map(g=>[g.id,g.add])));
assert.equal(after.risk,0);
assert.equal(after.served,3);
const shared=replayShift(tickets,recipes,stock,{beans:250,peas:250});
assert.equal(shared.served,1);
assert.equal(shared.risk,600); // First order uses rice before the next order.
const partial=replayShift([line("12:00","B",3,1,900)],recipes,stock);
assert.equal(partial.risk,300); // The free portion adds no sales exposure.
assert.equal(partial.portions,4);
const unknown=replayShift([line("12:00","A",1,0,500)],{A:[raw("rice",50),raw("water",20)]},stock);
assert.ok(unknown.unchecked.has("water"));
"""
    run([node, "-"], input=logic + checks, text=True, check=True, timeout=15)
