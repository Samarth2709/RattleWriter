# sortedcontainers-s5-all

The full [sortedcontainers](https://github.com/grantjenks/python-sortedcontainers) library at commit
`3ac3586`: `SortedList`, `SortedKeyList`, `SortedDict` (with `SortedKeysView`, `SortedItemsView`,
`SortedValuesView`, and `iloc`), and `SortedSet`.

## Code under test

- `src/sortedcontainers/sortedlist.py`: lines 1–1499, 1504–1513, 1589–2429, 2434–2444.
- `src/sortedcontainers/sorteddict.py`: lines 1–519, 530–545, 558–746.
- `src/sortedcontainers/sortedset.py`: lines 1–661, 671–684.

Out of scope: `__reduce__` (pickle helpers) and `_check` (debug assertions) in all three modules.

## Determinism seams

1. **Key functions**: fixed deterministic callables (`id`, `neg`, `abs`, `mod5`, `mod10`, `div4`) whose
   `repr` is `key:<name>`. Upstream `identity` is normalized to `key:identity` in `repr`/`dump`.
2. **`SortedSet` backing set**: Python's built-in `set` iterates in hash-table order, which affects
   sublist layout in the incremental branches of `update`/`difference_update` and tie order under
   non-injective keys. The runner binds `sortedset.set` to `OrderedSet`, a `set` subclass whose
   `__iter__` yields elements in ascending order and whose `difference`/`intersection`/`symmetric_difference`/`copy`
   return `OrderedSet`.
3. **Deprecation warnings**: `SortedDict.iloc` emits a `DeprecationWarning`; the runner suppresses
   `DeprecationWarning` so stderr stays empty.

## Input

One operation per line, fields separated by single spaces. Empty lines are ignored. The runner holds
three slots (`0`, `1`, `2`) each for `SortedList`/`SortedKeyList` (`l_*`), `SortedDict` (`d_*`), and
`SortedSet` (`s_*`), initialized empty.

- Value lists: `[]` or `[1,2,3]`.
- Dict pair lists: `[]` or `[1:10,2:-,3:30]` (`-` denotes `None` as a dict value).
- Optional integer arguments: `-` for `None`. Booleans: `0` or `1`.
- Keys: `none`, `default` (`l_new` only), `explicit_none` (`d_new` only), `id`, `neg`, `abs`, `mod5`, `mod10`, `div4`.

### Command families

- **`l_*`**: All operations from `sortedcontainers-s4-lists`, prefixed with `l_` (`l_new`, `l_subnew`,
  `l_reset`, `l_clear`, `l_key`, `l_add`, `l_update`, `l_discard`, `l_remove`, `l_in`, `l_len`, `l_get`,
  `l_slice`, `l_del`, `l_delslice`, `l_iter`, `l_rev`, `l_islice`, `l_irange`, `l_irk`, `l_bl`, `l_br`,
  `l_bkl`, `l_bkr`, `l_count`, `l_pop`, `l_index`, `l_copy`, `l_concat`, `l_rconcat`, `l_iadd`, `l_mul`,
  `l_rmul`, `l_imul`, `l_cmp`, `l_repr`, `l_notimpl`, `l_dump`).
- **`d_*`**: `d_new <s> <key> <none|pairs|dict> <pairs|->`, `d_fromkeys <s> <vals> <v|->`,
  `d_reset <s> <load>`, `d_clear <s>`, `d_key <s>`, `d_len <s>`, `d_iter <s>`, `d_rev <s>`, `d_repr <s>`,
  `d_set <s> <k> <v|->`, `d_get <s> <k>`, `d_getdef <s> <k> <v|->`, `d_del <s> <k>`, `d_in <s> <k>`,
  `d_pop <s> <k> [def]`, `d_popitem <s> [i]`, `d_peekitem <s> [i]`, `d_setdefault <s> <k> [def]`,
  `d_update <s> <dict|pairs|slot> <arg>`, `d_copy <dst> <src>`, `d_or <dst> <src> <slot|dict|bad> [arg]`,
  `d_ror <dst> <proxy|bad> [pairs] <src>`, `d_ior <s> <slot|dict|pairs> <arg>`,
  `d_cmp <s> <eq|ne> <slot|dict> <arg>`, `d_bl`, `d_br`, `d_bkl`, `d_bkr`, `d_index`, `d_islice`,
  `d_irange`, `d_irk`, `d_vget <s> <keys|items|values|iloc> <i>`,
  `d_vslice <s> <keys|items|values|iloc> <start> <stop> <step>`,
  `d_vdel <s> <keys|items|values|iloc> <i>`,
  `d_vdelslice <s> <keys|items|values|iloc> <start> <stop> <step>`,
  `d_vsetop <s> <keys|items> <and|or|sub|xor> <t>`, `d_dump <s>`.
- **`s_*`**: `s_new <s> <key> <vals|->`, `s_reset <s> <load>`, `s_clear <s>`, `s_key <s>`, `s_len <s>`,
  `s_iter <s>`, `s_rev <s>`, `s_repr <s>`, `s_add <s> <v>`, `s_discard <s> <v>`, `s_remove <s> <v>`,
  `s_in <s> <v>`, `s_count <s> <v>`, `s_get <s> <i>`, `s_slice <s> <start> <stop> <step>`,
  `s_del <s> <i>`, `s_delslice <s> <start> <stop> <step>`, `s_pop <s> [i]`, `s_copy <dst> <src>`,
  `s_cmp <s> <op> <slot|set|frozenset|list> <arg>`, `s_pred <s> <isdisjoint|issubset|issuperset> <slot|vals>`,
  `s_bin <dst> <src> <sub|and|xor|or|rand|rxor|ror> <slot|vals>`,
  `s_multi <dst> <src> <diff|inter|union> <vals1> <vals2>`,
  `s_upd <s> <diff|inter|symdiff|union> <slot|vals> [vals2]`,
  `s_bl`, `s_br`, `s_bkl`, `s_bkr`, `s_index`, `s_islice`, `s_irange`, `s_irk`, `s_dump <s>`.

Errors (`IndexError`, `KeyError`, `ValueError`, `TypeError`, `NotImplementedError`, `AttributeError`)
are reported as `error: <ExceptionName>`.

### Dump lines

- `l_dump`: `type=SL len=... load=... offset=... index=[...] maxes=[...] lists=[...]`, or for a `SortedKeyList`
  `type=SKL key=... len=... load=... offset=... index=[...] maxes=[...] keys=[...] lists=[...]`. Sublists are separated by `|`.
- `d_dump`: `key=... order=[...] items=[k:v,...] list={<l_dump of the inner list>}`. `order` is the insertion order of the
  underlying `dict`. It decides the order of equal sort keys when `update` rebuilds the list.
- `s_dump`: `key=... set=[...] list={<l_dump of the inner list>}`, with the set in ascending order.

### Python rules the runner relies on

- `SortedKeyList` is a subclass of `SortedList` with its own `__radd__`, so Python evaluates `SortedList + SortedKeyList`
  (`l_concat`) as `right.__radd__(left)`: the result is a `SortedKeyList` with the right operand's key, and the right operand's
  values come first before the stable sort by key. In every other combination the left operand's `__add__` runs.
- `n * key_list` (`l_rmul`) runs the `__rmul__` inherited from `SortedList`, which builds the result without passing the key:
  a `SortedKeyList` whose key is `identity`.
- Sorting is stable: values with equal keys keep the order in which they were given or stored.
- A `dict` keeps insertion order. Assigning to a key that is present keeps its place; a key that was deleted and
  inserted again goes to the end. `dict(pairs)` with a repeated key keeps the first place and the last value.
- `d_ror` is `dict | SortedDict` and runs `SortedDict.__ror__`. `bad` operands are the list `[1]` (not a `Mapping`): `TypeError`.
- `d_vsetop` on `items` builds a `SortedSet` of `(key, value)` pairs compared as tuples. Two pairs with the same key are
  compared by value, and comparing `None` with an integer is a `TypeError`.

## Domain

- At most 600,000 bytes, ASCII only, canonical decimal integers.
- Values/keys lie in `[-(2^63 - 1), 2^63 - 1]`; positions/slices/multipliers in `[-2^62, 2^62]`;
  load factors in `[4, 2^62 - 1]`.
- Per-slot size upper bound `<= 70,000` and total estimated work `<= 2,500,000`.

[domain.py](domain.py) is the exact definition; anything it rejects is never tested.
