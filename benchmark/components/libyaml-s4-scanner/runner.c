/* Runner for libyaml-s4-scanner. README.md describes the input and the output. */
#include <yaml.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* src/parser.c defines this variable; the scanner only reads it. */
int MAX_NESTING_LEVEL = 1000;

#define SEPARATOR 0x1E

/* What the read handler serves: one stream, at most `chunk` bytes per call; only the first `reads` calls succeed (0: no limit). */
struct source {
    const unsigned char *bytes;
    size_t size, position, chunk, reads, calls;
};

static int
read_handler(void *data, unsigned char *buffer, size_t size, size_t *size_read)
{
    struct source *source = data;
    size_t length = source->size - source->position;

    if (source->calls++ >= source->reads && source->reads) return 0;
    if (source->chunk && length > source->chunk) length = source->chunk;
    if (length > size) length = size;
    memcpy(buffer, source->bytes + source->position, length);
    source->position += length;
    *size_read = length;
    return 1;
}

/* Print " =" and the bytes; everything but printable ASCII, and the backslash, as \xx. */
static void
print_text(const unsigned char *text, size_t length)
{
    size_t k;

    printf(" =");
    for (k = 0; k < length; k++) {
        if (text[k] > 0x20 && text[k] < 0x7F && text[k] != '\\') putchar(text[k]);
        else printf("\\%02x", text[k]);
    }
}

static void
print_string(const unsigned char *text)
{
    print_text(text, strlen((const char *)text));
}

static void
print_mark(yaml_mark_t mark)
{
    printf(" %lu:%lu:%lu", (unsigned long)mark.index, (unsigned long)mark.line, (unsigned long)mark.column);
}

static void
print_token(const yaml_token_t *token)
{
    static const char *const names[] = {
        "none", "stream-start", "stream-end", "version-directive", "tag-directive", "document-start", "document-end",
        "block-sequence-start", "block-mapping-start", "block-end", "flow-sequence-start", "flow-sequence-end",
        "flow-mapping-start", "flow-mapping-end", "block-entry", "flow-entry", "key", "value", "alias", "anchor",
        "tag", "scalar"
    };

    printf("%s", names[token->type]);
    print_mark(token->start_mark);
    print_mark(token->end_mark);
    switch (token->type) {
        case YAML_STREAM_START_TOKEN:
            printf(" %d", token->data.stream_start.encoding);
            break;
        case YAML_VERSION_DIRECTIVE_TOKEN:
            printf(" %d %d", token->data.version_directive.major, token->data.version_directive.minor);
            break;
        case YAML_TAG_DIRECTIVE_TOKEN:
            print_string(token->data.tag_directive.handle);
            print_string(token->data.tag_directive.prefix);
            break;
        case YAML_ALIAS_TOKEN:
            print_string(token->data.alias.value);
            break;
        case YAML_ANCHOR_TOKEN:
            print_string(token->data.anchor.value);
            break;
        case YAML_TAG_TOKEN:
            print_string(token->data.tag.handle);
            print_string(token->data.tag.suffix);
            break;
        case YAML_SCALAR_TOKEN:
            printf(" %d", token->data.scalar.style);
            print_text(token->data.scalar.value, token->data.scalar.length);
            break;
        default:
            break;
    }
    printf("\n");
}

static void
print_error(const yaml_parser_t *parser)
{
    if (parser->error == YAML_READER_ERROR) {
        printf("error: READER %lu %d\n", (unsigned long)parser->problem_offset, parser->problem_value);
        printf("problem: %s\n", parser->problem);
    }
    else if (parser->error == YAML_SCANNER_ERROR) {
        printf("error: SCANNER");
        print_mark(parser->context_mark);
        print_mark(parser->problem_mark);
        printf("\ncontext: %s\n", parser->context ? parser->context : "-");
        printf("problem: %s\n", parser->problem);
    }
    else printf("error: OTHER\n");
}

static void
scan(struct source *source, yaml_encoding_t encoding)
{
    yaml_parser_t parser;
    yaml_token_t token;
    int done = 0;

    printf("stream\n");
    if (!yaml_parser_initialize(&parser)) exit(2);
    yaml_parser_set_input(&parser, read_handler, source);
    if (encoding) yaml_parser_set_encoding(&parser, encoding);

    while (!done) {
        if (!yaml_parser_scan(&parser, &token)) {
            print_error(&parser);
            break;
        }
        print_token(&token);
        done = (token.type == YAML_STREAM_END_TOKEN);
        yaml_token_delete(&token);
    }

    /* One more call: after the end or an error the scanner makes empty tokens. */
    printf("%d ", yaml_parser_scan(&parser, &token));
    print_token(&token);
    yaml_token_delete(&token);
    yaml_parser_delete(&parser);
}

static size_t
number(const unsigned char **p)
{
    size_t value = 0;

    while (**p >= '0' && **p <= '9') value = value * 10 + (size_t)(*(*p)++ - '0');
    (*p)++; /* the space or the line feed */
    return value;
}

int
main(void)
{
    unsigned char *input = NULL;
    const unsigned char *p, *end;
    size_t size = 0, capacity = 0, got;
    struct source source;
    yaml_encoding_t encoding;

    do {
        if (size == capacity) {
            capacity = capacity ? capacity * 2 : 65536;
            input = realloc(input, capacity);
            if (!input) exit(2);
        }
        got = fread(input + size, 1, capacity - size, stdin);
        size += got;
    } while (got);

    p = input;
    end = input + size;
    encoding = (yaml_encoding_t)number(&p);
    source.chunk = number(&p);
    source.reads = number(&p);
    MAX_NESTING_LEVEL = (int)number(&p);

    for (;;) {
        const unsigned char *separator = p < end ? memchr(p, SEPARATOR, (size_t)(end - p)) : NULL;

        source.bytes = p;
        source.size = (size_t)((separator ? separator : end) - p);
        source.position = source.calls = 0;
        scan(&source, encoding);
        if (!separator) break;
        p = separator + 1;
    }

    free(input);
    return 0;
}
