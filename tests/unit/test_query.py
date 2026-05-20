from truenas_mcp.query import QueryFilter, QueryOptions, build_query_params


def test_filter_serializes_to_truenas_tuple() -> None:
    f = QueryFilter(field="name", op="=", value="tank")
    assert f.to_truenas() == ["name", "=", "tank"]


def test_options_omits_defaults() -> None:
    assert QueryOptions().to_truenas() == {}


def test_options_serializes_all_set_fields() -> None:
    opts = QueryOptions(limit=10, offset=5, order_by=["name"], count=True, extra={"k": 1})
    assert opts.to_truenas() == {
        "limit": 10,
        "offset": 5,
        "order_by": ["name"],
        "count": True,
        "extra": {"k": 1},
    }


def test_build_query_params_pairs_filters_and_options() -> None:
    filters = [QueryFilter(field="name", op="!=", value="boot")]
    opts = QueryOptions(limit=5)
    assert build_query_params(filters, opts) == [[["name", "!=", "boot"]], {"limit": 5}]


def test_build_query_params_handles_none() -> None:
    assert build_query_params(None, None) == [[], {}]
