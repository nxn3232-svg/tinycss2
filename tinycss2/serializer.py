import re


def serialize(nodes):
    """Serialize nodes to CSS syntax.

    This should be used for :term:`component values`
    instead of just :meth:`tinycss2.ast.Node.serialize` on each node
    as it takes care of corner cases such as ``;`` between declarations,
    and consecutive identifiers
    that would otherwise parse back as the same token.

    :type nodes: :term:`iterable`
    :param nodes: An iterable of :class:`tinycss2.ast.Node` objects.
    :returns: A :obj:`string <str>` representing the nodes.

    """
    chunks = []
    _serialize_to(nodes, chunks.append)
    return ''.join(chunks)


def serialize_identifier(value):
    """Serialize any string as a CSS identifier

    :type value: :obj:`str`
    :param value: A string representing a CSS value.
    :returns:
        A :obj:`string <str>` that would parse as an
        :class:`tinycss2.ast.IdentToken` whose
        :attr:`tinycss2.ast.IdentToken.value` attribute equals the passed
        ``value`` argument.

    """
    if value == '-':
        return r'\-'

    if value[:2] == '--':
        return '--' + serialize_name(value[2:])

    if value[0] == '-':
        result = '-'
        value = value[1:]
    else:
        result = ''
    c = value[0]
    result += (
        c if c in ('abcdefghijklmnopqrstuvwxyz_'
                   'ABCDEFGHIJKLMNOPQRSTUVWXYZ') or ord(c) > 0x7F else
        r'\A ' if c == '\n' else
        r'\D ' if c == '\r' else
        r'\C ' if c == '\f' else
        '\\%X ' % ord(c) if c in '0123456789' else
        '\\' + c
    )
    result += serialize_name(value[1:])
    return result


def serialize_name(value):
    return ''.join(
        c if c in ('abcdefghijklmnopqrstuvwxyz-_0123456789'
                   'ABCDEFGHIJKLMNOPQRSTUVWXYZ') or ord(c) > 0x7F else
        r'\A ' if c == '\n' else
        r'\D ' if c == '\r' else
        r'\C ' if c == '\f' else
        '\\' + c
        for c in value
    )


_replacement_string_value = {
    '"': r'\"',
    '\\': r'\\',
    '\n': r'\A ',
    '\r': r'\D ',
    '\f': r'\C ',
}
_re_string_value = ''.join(re.escape(char) for char in _replacement_string_value)
_re_string_value = re.compile(f'[{_re_string_value}]', re.MULTILINE)
def _serialize_string_value_match(match):
    return _replacement_string_value[match.group(0)]
def serialize_string_value(value):
    return _re_string_value.sub(_serialize_string_value_match, value)


def serialize_url(value):
    return ''.join(
        r"\'" if c == "'" else
        r'\"' if c == '"' else
        r'\\' if c == '\\' else
        r'\ ' if c == ' ' else
        r'\9 ' if c == '\t' else
        r'\A ' if c == '\n' else
        r'\D ' if c == '\r' else
        r'\C ' if c == '\f' else
        r'\(' if c == '(' else
        r'\)' if c == ')' else
        c
        for c in value
    )


# https://drafts.csswg.org/css-syntax/#serialization-tables
def _serialize_to(nodes, write):
    """Serialize an iterable of nodes to CSS syntax.

    White chunks as a string by calling the provided :obj:`write` callback.

    """
    _serialize_actions([['nodes', iter(nodes), None]], write)


def _serialize_node_to(node, write):
    """Serialize a single node to CSS syntax, like :func:`_serialize_to`
    but without the separators added between nodes in a list.

    """
    _serialize_actions([['node', node, None]], write)


def _serialize_actions(stack, write):
    # The tokenizer builds arbitrarily deeply nested blocks and functions
    # iteratively, so serialization must not recurse either: a few hundred
    # nested blocks in otherwise tiny input used to raise RecursionError.
    # Each stack frame is [kind, payload, previous_type], where kind is
    # 'nodes' (an iterator of nodes), 'node' (a single node), 'write'
    # (a literal chunk) or 'function-close' (a function node whose closing
    # parenthesis may be suppressed by an eof-in-string error).
    # Whether a function's closing parenthesis is suppressed depends on
    # the last argument of the innermost nested function, so cache it per
    # node: walking that chain for every enclosing function would make
    # serializing deeply nested functions quadratic.
    function_close_cache = {}
    while stack:
        frame = stack[-1]
        kind, payload = frame[0], frame[1]
        if kind == 'write':
            stack.pop()
            write(payload)
        elif kind == 'function-close':
            stack.pop()
            chain = []
            function = payload
            while True:
                cached = function_close_cache.get(id(function))
                if cached is not None:
                    suppress = cached[1]
                    break
                if function.type != 'function' or not function.arguments:
                    suppress = False
                    break
                chain.append(function)
                last = function.arguments[-1]
                if last.type == 'error' and last.kind == 'eof-in-string':
                    suppress = True
                    break
                function = last
            for node in chain:
                function_close_cache[id(node)] = (node, suppress)
            if not suppress:
                write(')')
        elif kind == 'nodes':
            try:
                node = next(payload)
            except StopIteration:
                stack.pop()
                continue
            serialization_type = (node.type if node.type != 'literal'
                                  else node.value)
            if (frame[2], serialization_type) in BAD_PAIRS:
                write('/**/')
            elif frame[2] == '\\' and not (
                    serialization_type == 'whitespace' and
                    node.value.startswith('\n')):
                write('\n')
            frame[2] = serialization_type
            if serialization_type == 'declaration':
                stack.append(['write', ';', None])
            stack.append(['node', node, None])
        else:  # 'node'
            stack.pop()
            node = payload
            if node.type == '() block':
                stack.append(['write', ')', None])
                stack.append(['nodes', iter(node.content), None])
                write('(')
            elif node.type == '[] block':
                stack.append(['write', ']', None])
                stack.append(['nodes', iter(node.content), None])
                write('[')
            elif node.type == '{} block':
                stack.append(['write', '}', None])
                stack.append(['nodes', iter(node.content), None])
                write('{')
            elif node.type == 'function':
                stack.append(['function-close', node, None])
                stack.append(['nodes', iter(node.arguments), None])
                write(serialize_identifier(node.name))
                write('(')
            elif node.type == 'declaration':
                if node.important:
                    stack.append(['write', '!important', None])
                stack.append(['nodes', iter(node.value), None])
                write(serialize_identifier(node.name))
                write(':')
            elif node.type == 'qualified-rule':
                stack.append(['write', '}', None])
                stack.append(['nodes', iter(node.content), None])
                stack.append(['write', '{', None])
                stack.append(['nodes', iter(node.prelude), None])
            elif node.type == 'at-rule':
                if node.content is None:
                    stack.append(['write', ';', None])
                else:
                    stack.append(['write', '}', None])
                    stack.append(['nodes', iter(node.content), None])
                    stack.append(['write', '{', None])
                stack.append(['nodes', iter(node.prelude), None])
                write('@')
                write(serialize_identifier(node.at_keyword))
            else:
                node._serialize_to(write)


BAD_PAIRS = set(
    [(a, b)
        for a in ('ident', 'at-keyword', 'hash', 'dimension', '#', '-', 'number')
        for b in ('ident', 'function', 'url', 'number', 'percentage',
                  'dimension', 'unicode-range')] +
    [(a, b)
        for a in ('ident', 'at-keyword', 'hash', 'dimension')
        for b in ('-', '-->')] +
    [(a, b)
        for a in ('#', '-', 'number', '@')
        for b in ('ident', 'function', 'url')] +
    [(a, b)
        for a in ('unicode-range', '.', '+')
        for b in ('number', 'percentage', 'dimension')] +
    [('@', b) for b in ('ident', 'function', 'url', 'unicode-range', '-')] +
    [('unicode-range', b) for b in ('ident', 'function', '?')] +
    [(a, '=') for a in '$*^~|'] +
    [('ident', '() block'), ('|', '|'), ('/', '*')]
)
