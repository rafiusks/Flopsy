from flopsy.utils import expand_prompt_wildcards


def test_no_wildcards_passthrough():
    assert expand_prompt_wildcards("a plain prompt", 42) == "a plain prompt"


def test_empty_string():
    assert expand_prompt_wildcards("", 42) == ""


def test_single_group_picks_one_option():
    result = expand_prompt_wildcards("a {duck|dog|cat}", 42)
    assert result in {"a duck", "a dog", "a cat"}
    assert "|" not in result


def test_deterministic_same_seed():
    a = expand_prompt_wildcards("a {duck|dog|cat}", 42)
    b = expand_prompt_wildcards("a {duck|dog|cat}", 42)
    assert a == b


def test_different_seeds_eventually_differ():
    results = {expand_prompt_wildcards("a {duck|dog|cat}", s) for s in range(20)}
    assert len(results) >= 2


def test_multiple_groups_independent():
    result = expand_prompt_wildcards("{a|b} and {c|d}", 42)
    left, _, right = result.partition(" and ")
    assert left in {"a", "b"}
    assert right in {"c", "d"}


def test_nested_groups():
    result = expand_prompt_wildcards("{big {red|blue}|small green} cat", 100)
    assert result in {"big red cat", "big blue cat", "small green cat"}


def test_empty_option_allowed():
    for seed in range(50):
        result = expand_prompt_wildcards("a {|very }pretty cat", seed)
        assert result in {"a pretty cat", "a very pretty cat"}


def test_single_option_group():
    assert expand_prompt_wildcards("a {duck}", 42) == "a duck"


def test_expand_prompt_variables_basic() -> None:
    from flopsy.utils import expand_prompt_variables

    result = expand_prompt_variables(
        "a $subject cat",
        variables={"subject": ["orange", "black", "white"]},
    )
    assert result == "a {orange|black|white} cat"


def test_expand_prompt_variables_multiple_refs() -> None:
    from flopsy.utils import expand_prompt_variables

    result = expand_prompt_variables(
        "$subject wearing $outfit",
        variables={"subject": ["a", "b"], "outfit": ["x", "y"]},
    )
    assert result == "{a|b} wearing {x|y}"


def test_expand_prompt_variables_unknown_passes_through() -> None:
    from flopsy.utils import expand_prompt_variables

    result = expand_prompt_variables(
        "a $unknown cat",
        variables={"subject": ["orange"]},
    )
    assert result == "a $unknown cat"


def test_expand_prompt_variables_respects_word_boundary() -> None:
    from flopsy.utils import expand_prompt_variables

    result = expand_prompt_variables(
        "a $subject, wearing",
        variables={"subject": ["cat"]},
    )
    assert result == "a {cat}, wearing"


def test_expand_prompt_variables_empty_variables() -> None:
    from flopsy.utils import expand_prompt_variables

    assert expand_prompt_variables("$subject", variables={}) == "$subject"


def test_expand_prompt_variables_empty_text() -> None:
    from flopsy.utils import expand_prompt_variables

    assert expand_prompt_variables("", variables={"subject": ["a"]}) == ""


def test_expand_prompt_variables_no_dollar_sign_shortcut() -> None:
    from flopsy.utils import expand_prompt_variables

    assert expand_prompt_variables("plain text no refs", variables={"subject": ["a"]}) == "plain text no refs"


def test_expand_prompt_variables_pin_overrides_wildcard() -> None:
    from flopsy.utils import expand_prompt_variables

    result = expand_prompt_variables(
        "a $subject",
        variables={"subject": ["cat", "dog", "bird"]},
        pins={"subject": "dog"},
    )
    assert result == "a dog"


def test_expand_prompt_variables_pin_unknown_variable() -> None:
    from flopsy.utils import expand_prompt_variables

    result = expand_prompt_variables(
        "a $unknown",
        variables={},
        pins={"unknown": "literal value"},
    )
    assert result == "a literal value"


def test_expand_prompt_variables_pin_value_not_in_list() -> None:
    from flopsy.utils import expand_prompt_variables

    result = expand_prompt_variables(
        "a $subject",
        variables={"subject": ["cat"]},
        pins={"subject": "mouse"},
    )
    assert result == "a mouse"


def test_expand_prompt_variables_adjacent_identifiers() -> None:
    from flopsy.utils import expand_prompt_variables

    # Two variable refs back-to-back should both get expanded.
    result = expand_prompt_variables(
        "$a$b",
        variables={"a": ["X"], "b": ["Y"]},
    )
    assert result == "{X}{Y}"
