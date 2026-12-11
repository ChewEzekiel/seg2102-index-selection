"""config.yaml records the parameters; these tests keep it equal to what the code uses."""

import yaml
from run_selection import DEPLOYED, SHARES
from selection import MIXES, REPO
from validate import ROUNDS, SCOPES

CONFIG = yaml.safe_load((REPO / "config.yaml").read_text(encoding="utf-8"))


def test_measured_values_are_unchanged():
    assert (CONFIG["runs"], CONFIG["warmup"], CONFIG["batch_share"]) == (5, 1, 0.01)
    assert CONFIG["output_root"] == "results/raw/measurement"


def test_recorded_parameters_equal_the_constants_in_the_code():
    assert CONFIG["rounds"] == len(ROUNDS)
    assert CONFIG["deployed_shares"] == list(DEPLOYED)
    assert sorted({*CONFIG["sweep_shares"], *CONFIG["deployed_shares"]}) == SHARES
    assert tuple(CONFIG["sensitivity_without"]) == SCOPES["without q12 q13 q22"]
    assert CONFIG["write_cost_share"] in DEPLOYED
    assert set(CONFIG["scale"]["shares"]) <= set(DEPLOYED)
    assert set(CONFIG["scale"]["weights"]) <= set(MIXES)
