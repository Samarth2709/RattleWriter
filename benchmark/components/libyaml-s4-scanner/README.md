# libyaml-s4-scanner

The scanner of [libyaml](https://github.com/yaml/libyaml) at commit `1ebd83d` (release 0.2.7), with the reader that
feeds it: bytes in, YAML 1.1 tokens out. It decodes UTF-8 and UTF-16, tracks positions, turns indentation into
block-start and block-end tokens, finds simple keys after the fact, and reads every kind of scalar, tag, anchor
and directive.

## Code under test

- `src/scanner.c` and `src/reader.c`, complete upstream files.
- `src/yaml_private.h`: the character macros and the stack, queue and string macros the two files use.

`src/api.c` is shipped complete because it holds the memory, string, stack and queue helpers, the constructor and
the destructor of the parser; a port needs those functions and nothing else from it. `src/yaml.h` is complete too.

## Input

The first line is `<encoding> <chunk> <reads> <depth>`, four decimal numbers, ended by a line feed:

- `encoding`: 0 detect, 1 UTF-8, 2 UTF-16LE, 3 UTF-16BE (`yaml_parser_set_encoding`);
- `chunk`: the read handler returns at most this many bytes per call, 0 for no limit;
- `reads`: the read handler fails after this many calls, 0 for never;
- `depth`: the value of `MAX_NESTING_LEVEL` (what upstream's `yaml_set_max_nest_level` sets; the default is 1000).

Everything after it is one or more streams, separated by the byte 1E. A stream is any sequence of other bytes,
also an empty one. Every stream is read by a new parser.

## Output

For every stream a line `stream`, then one line per token until `stream-end` or an error:

`<type> <start mark> <end mark> <fields>`

A mark is `<index>:<line>:<column>`, in characters, counted from 0. The fields are: the detected encoding
(`stream-start`); major and minor number (`version-directive`); handle and prefix (`tag-directive`); the name
(`alias`, `anchor`); handle and suffix (`tag`); style and value (`scalar`; 1 plain, 2 single-quoted, 3 double-quoted,
4 literal, 5 folded). Strings are written as `=` followed by the bytes; a backslash, a space and anything that
is not printable ASCII is written as `\` and two hex digits. Handles, prefixes, suffixes and names are C strings, so
they end at the first NUL byte (a tag can contain `%00`); scalar values have a length and may contain NUL.

After the last token or an error the scanner is called once more, which gives an empty token. This prints a line with
the result of the call and the token: `1 none 0:0:0 0:0:0`.

An error ends the stream. It is printed as

- `error: READER <problem_offset> <problem_value>` and `problem: <text>`, or
- `error: SCANNER <context mark> <problem mark>`, `context: <text>` (`-` if there is none) and `problem: <text>`.

The texts are constant strings in the source. They are part of libyaml's interface (`parser->problem`,
`parser->context`) and the only thing that tells some sixty causes apart.

## Domain

Any bytes at all after the first line, at most 1,000,000 bytes and 5,000 streams, `chunk` and `reads` at most 99,999 and
`depth` at most 10,000. `depth` times the size of the input is at most 100,000,000 (this only bounds the running time:
the scanner visits every open level for every token). [domain.py](domain.py) is the exact definition; anything it
rejects is never tested. A stream cannot contain the byte 1E, which separates streams.

## Left out

The parser, loader and emitter. The rest of `src/api.c`.
