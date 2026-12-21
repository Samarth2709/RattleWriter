# jmespath-s1-comparator

`TreeInterpreter.visit_comparator` from [jmespath.py](https://github.com/jmespath/jmespath.py) at commit
`2812594`, with its helpers `_equals`, `_is_special_number_case`, `_is_comparable` and `_is_actual_number`.
It evaluates the six comparison operators of a JMESPath query on two JSON values.

`src/jmespath/visitor.py` is an excerpt. The code under test is the four helpers, the operator table and
`visit_comparator`. `Visitor.visit` (dispatch on the node type) and `visit_literal` are included so the
excerpt runs; they are not under test.

## Input

UTF-8 text, one comparison per line; empty lines are skipped. Lines end with LF, the last LF is optional.
A line has three fields separated by one TAB:

    <op> TAB <left> TAB <right>

`<op>` is `eq`, `ne`, `lt`, `gt`, `lte` or `gte`. `<left>` and `<right>` are JSON texts, which may
contain spaces (and CR) where JSON allows white space. If an object repeats a key, the last value counts.

## Output

One line per comparison: `true`, `false`, `null` (the comparison does not apply to these types), or
`error: TypeError` when Python refuses to order the two values (a number against a string).

Equality of arrays and objects is Python's `==` on lists and dicts, so it ignores the order of object
keys, and inside a container `0 == false` and `1 == true` hold. Strings are ordered by code point.

## Domain

- At most 2,000,000 bytes of valid UTF-8 in the format above.
- Numbers are integers that fit in signed 64 bits. No fractions, no
  exponents, no `NaN` or `Infinity`.
- Arrays and objects nest at most 500 deep.
- No string contains an unpaired surrogate (`\ud800` without its partner).

[domain.py](domain.py) is the exact definition.
