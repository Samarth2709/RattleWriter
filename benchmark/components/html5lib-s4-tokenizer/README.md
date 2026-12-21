# html5lib-s4-tokenizer

The tokenizer of [html5lib-python](https://github.com/html5lib/html5lib-python) at commit `fd4f032`, with the
character stream it reads from. It turns an HTML document into start tags, end tags, text, comments, doctypes
and parse errors, following the HTML5 specification (with html5lib's own deviations, which a port must keep).

## Code under test

- `src/html5lib/_tokenizer.py`: `HTMLTokenizer`, all 67 states and the character reference code.
- `src/html5lib/_inputstream.py`: `HTMLUnicodeInputStream` (chunked reading, CR LF handling, invalid characters,
  positions, `charsUntil`, `unget`).
- `src/html5lib/_trie/`: `has_keys_with_prefix` and `longest_prefix`, used to find named character references.
- `src/html5lib/constants.py`: the tables, including the 2,231 named character references.

Not exercised: `HTMLBinaryInputStream` and encoding detection (the input is already text), `characterErrorsUCS2`
(only for narrow Python builds), and the trie methods the tokenizer does not call. `deps/` holds `six` 1.17.0 (MIT)
and `webencodings` 0.6.1 (BSD); the runner only needs them to import the modules.

## Input

UTF-8 text. Every non-empty line is one document and is tokenized on its own, from a fresh state:

    <state> <last> <parser> <follow> <chunk> <document>

| Field | Meaning |
|---|---|
| `state` | the state to start in: `data`, `rcdata`, `rawtext`, `script`, `plaintext` or `cdata` |
| `last` | the name of the last start tag, which decides which end tag leaves `rcdata`, `rawtext` and `script`; `-` for none |
| `parser` | what the tokenizer sees as its parser when it meets `<![CDATA[`: `none` (no parser), `empty` (no open element), `html` (the current node is an HTML element) or `foreign` (it is an SVG element) |
| `follow` | `1`: after each start tag, switch the state as the tree builder would (`title` and `textarea` to rcdata, `style`, `xmp`, `iframe`, `noembed` and `noframes` to rawtext, `script` to script data, `plaintext` to plaintext) |
| `chunk` | the stream's `_defaultChunkSize`, 1 to 20000: how many characters it reads at a time |
| `document` | everything up to the end of the line, with the escapes `\\`, `\n`, `\r`, `\t`, `\f`, `\0` and `\u{HEX}` |

A document is a sequence of Unicode code points. `\u{d800}` is a lone surrogate: it is kept as it is, and two
adjacent surrogates are still two code points.

## Output

One line for each token, in order: `<line>:<column> <token>`, where the position is `stream.position()` at the moment the
tokenizer hands the token over (several tokens can be handed over at the same position, and the position may be well past the
token). Tokens:

    StartTag "name" "attr"="value" ...        a "/" follows the name if the tag is self-closing
    EndTag "name" "attr"="value" ...          attributes of end tags keep duplicates
    Characters "text"
    SpaceCharacters "text"
    Comment "text"
    Doctype "name" "public" "system" correct=1     "-" for an identifier that is absent
    ParseError code key=value ...

After the last token comes `<line>:<column> end errors=<n>`, with the stream's final position and the number of stream errors
never reported. In quoted strings `"` and `\` get a backslash, and everything outside printable ASCII is `\u{hex}`.

## Domain

At most 1,000,000 bytes and 2,000 lines, valid UTF-8. A document has at most 200,000 code points. Any malformed markup
is allowed. The digits of a numeric character reference (`&#...`, `&#x...`) number at most 4,000 and their value is below 2^63, so every
integer fits in 64 bits. A document has at most 10,000 distinct words (split at white space, `/`, `>`, and also when split at `=` and
quotes too), which bounds the number of attributes of one tag. [domain.py](domain.py) is the exact definition.
