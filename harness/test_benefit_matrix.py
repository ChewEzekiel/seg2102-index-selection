from benefit_matrix import collections_read, items, ixscans


def test_collections_read_finds_nested_lookups():
    spec = {
        "collection": "orders",
        "pipeline": [
            {"$match": {"from": "not a collection"}},
            {
                "$lookup": {
                    "from": "lineitem",
                    "pipeline": [{"$lookup": {"from": "customer", "as": "c"}}],
                    "as": "l",
                }
            },
        ],
    }
    assert collections_read(spec) == {"orders", "lineitem", "customer"}
    assert collections_read({"collection": "customer", "pipeline": []}) == {"customer"}


def test_ixscans_reads_only_what_it_is_given():
    scan = {
        "stage": "IXSCAN",
        "indexName": "a_idx",
        "isMultiKey": True,
        "indexBounds": {"a": ["[1, 2)"]},
    }
    planner = {
        "winningPlan": {"stage": "FETCH", "inputStage": scan},
        "rejectedPlans": [{"stage": "IXSCAN", "indexName": "b_idx"}],
    }
    plan = {"stages": [{"$cursor": {"queryPlanner": planner}}]}
    winning = [v for k, v in items(plan) if k == "winningPlan"]
    assert ixscans(winning) == [("a_idx", True, {"a": ["[1, 2)"]})]
    assert len(ixscans(plan)) == 2
