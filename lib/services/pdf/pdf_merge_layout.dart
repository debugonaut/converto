part of 'pdf_rewrite_inspection.dart';

typedef _MergePage = ({
  _Reference reference,
  _Dictionary dictionary,
  _Reference parent,
  int childIndex,
});
typedef _MergeLink = ({
  int page,
  int annotation,
  int? target,
  List<Object> view,
});

/// Copies inherited page attributes before import and records local links so
/// they can be pointed at the published page tree after the native merge.
class PdfMergeLayout {
  PdfMergeLayout._(this.pageCount, this.rootDefaults, this._links);

  final int pageCount;
  final Set<String> rootDefaults;
  final List<_MergeLink> _links;

  static Future<({PdfMergeLayout layout, File input})> prepare(
    File source,
    File patched, {
    Set<String> defaultsToOverride = const {},
  }) async {
    final pdf = await PdfRewriteInspection.read(source);
    final changed = <_Reference, _Dictionary>{};
    final pages = _pages(
      pdf,
      inheritedChanges: changed,
      defaultsToOverride: defaultsToOverride,
    );
    if (pages.isEmpty) throw ArgumentError('The PDF has no pages to merge.');
    final indices = {
      for (var i = 0; i < pages.length; i++) pages[i].reference: i,
    };
    final links = <_MergeLink>[];
    Map<String, Object>? namedDestinations;
    for (var index = 0; index < pages.length; index++) {
      final annotations = _annotations(pdf, pages[index]);
      for (var slot = 0; slot < annotations.length; slot++) {
        final annotation = pdf._resolve(annotations[slot]);
        if (annotation is! _Dictionary || annotation['/Subtype'] != '/Link') {
          continue;
        }
        final action = pdf._resolve(annotation['/A']);
        var destination = pdf._resolve(
          annotation['/Dest'] ??
              (action is _Dictionary && action['/S'] == '/GoTo'
                  ? action['/D']
                  : null),
        );
        if (destination is String) {
          namedDestinations ??= _namedDestinations(pdf);
          destination = pdf._resolve(
            namedDestinations[_destinationName(destination)],
          );
          if (destination is _Dictionary)
            destination = pdf._resolve(destination['/D']);
        }
        if (destination is! List<Object> || destination.length < 2) continue;
        final target = indices[destination.first];
        if (target == null) continue;
        links.add((
          page: index,
          annotation: slot,
          target: target,
          view: destination
              .skip(1)
              .map((part) => pdf._resolve(part) ?? 'null')
              .toList(),
        ));
      }
    }
    if (changed.isNotEmpty) {
      await source.copy(patched.path);
      await _append(patched, pdf, changed);
    }
    return (
      layout: PdfMergeLayout._(pages.length, _rootDefaults(pdf), links),
      input: changed.isEmpty ? source : patched,
    );
  }

  static Future<void> restoreLinks(
    File output,
    List<PdfMergeLayout> inputs,
  ) async {
    if (inputs.every((input) => input._links.isEmpty)) return;
    await _restoreLinks(output, inputs);
  }

  /// Rebind links to the first retained occurrence of their destination.
  /// The caller rewrites the amended file to discard superseded objects.
  Future<bool> restoreSelectionLinks(File output, List<int> selection) {
    final targets = <int, int>{};
    final sourceLinks = <int, List<_MergeLink>>{};
    for (final link in _links) {
      (sourceLinks[link.page] ??= []).add(link);
    }
    for (final (index, source) in selection.indexed) {
      targets.putIfAbsent(source, () => index);
    }
    final links = [
      for (final (index, source) in selection.indexed)
        for (final link in sourceLinks[source] ?? const <_MergeLink>[])
          (
            page: index,
            annotation: link.annotation,
            target: targets[link.target],
            view: link.view,
          ),
    ];
    return _restoreLinks(output, [
      PdfMergeLayout._(selection.length, const {}, links),
    ], discardOmittedPages: true);
  }

  static Future<bool> _restoreLinks(
    File output,
    List<PdfMergeLayout> inputs, {
    bool discardOmittedPages = false,
  }) async {
    final pdf = await PdfRewriteInspection.read(output);
    final pages = _pages(pdf);
    if (pages.length !=
        inputs.fold(0, (count, input) => count + input.pageCount)) {
      _unverifiable();
    }
    final changed = <_Reference, _Dictionary>{};
    final pruned = <_Reference, Object>{};
    if (discardOmittedPages) _separateRepeatedPages(pdf, pages, changed);
    var offset = 0;
    for (final input in inputs) {
      for (final link in input._links) {
        final page = pages[offset + link.page];
        final annotations = _annotations(pdf, page);
        final reference = annotations.elementAtOrNull(link.annotation);
        final annotation = pdf._resolve(reference);
        if (annotation is! _Dictionary || annotation['/Subtype'] != '/Link') {
          _unverifiable();
        }
        final target = link.target;
        final destination = target == null
            ? null
            : [pages[offset + target].reference, ...link.view];
        final updated = {...annotation};
        final action = pdf._resolve(annotation['/A']);
        if (destination == null) {
          updated.remove('/Dest');
          if (action is _Dictionary && action['/S'] == '/GoTo')
            updated.remove('/A');
        } else if (annotation['/Dest'] == null &&
            action is _Dictionary &&
            action['/S'] == '/GoTo') {
          updated['/A'] = {...action, '/D': destination};
        } else {
          updated['/Dest'] = destination;
        }
        if (reference is _Reference) {
          changed[reference] = updated;
        } else {
          final current = changed[page.reference] ?? page.dictionary;
          final adjusted = List<Object>.of(
            pdf._resolve(current['/Annots']) as List<Object>,
          );
          adjusted[link.annotation] = updated;
          changed[page.reference] = {...current, '/Annots': adjusted};
        }
      }
      offset += input.pageCount;
    }
    if (discardOmittedPages) {
      final retained = pages.map((page) => page.reference).toSet();
      final omitted = <_Reference>{};
      for (final entry in pdf._objects.entries) {
        final object = entry.value.value;
        if (object is _Dictionary &&
            object['/Type'] == '/Page' &&
            !retained.contains(entry.key)) {
          omitted.add(entry.key);
        }
      }
      if (omitted.isNotEmpty) {
        for (final entry in pdf._objects.entries) {
          if (entry.value.stream || omitted.contains(entry.key)) continue;
          final object = changed[entry.key] ?? entry.value.value;
          final updated = _withoutOmittedPages(object, omitted);
          if (!identical(updated, object)) pruned[entry.key] = updated;
        }
      }
    }
    if (changed.isEmpty && pruned.isEmpty) return false;
    await _append(output, pdf, {...changed, ...pruned});
    return true;
  }

  static void _separateRepeatedPages(
    PdfRewriteInspection pdf,
    List<_MergePage> pages,
    Map<_Reference, _Dictionary> changed,
  ) {
    final seen = <_Reference>{};
    // Distinct leaves make a link unambiguous even when the input page was
    // selected twice. Readers disagree on which occurrence of a reused leaf
    // a destination should address.
    var nextObject = pdf._objects.keys.fold<int>(
      int.tryParse('${pdf._trailer['/Size']}') ?? 0,
      (next, ref) => math.max(next, ref.object + 1),
    );
    for (final (index, page) in pages.indexed) {
      if (seen.add(page.reference)) continue;
      final reference = (object: nextObject++, generation: 0);
      final parent = changed[page.parent] ?? pdf._resolve(page.parent);
      if (parent is! _Dictionary) _unverifiable();
      final kids = pdf._resolve(parent['/Kids']);
      if (kids is! List<Object>) _unverifiable();
      final updated = List<Object>.of(kids)..[page.childIndex] = reference;
      changed[page.parent] = {...parent, '/Kids': updated};
      changed[reference] = page.dictionary;
      pages[index] = (
        reference: reference,
        dictionary: page.dictionary,
        parent: page.parent,
        childIndex: page.childIndex,
      );
    }
  }

  static Object _withoutOmittedPages(Object value, Set<_Reference> omitted) {
    if (value is _Reference && omitted.contains(value)) return 'null';
    if (value is List<Object>) {
      final updated = value
          .map((item) => _withoutOmittedPages(item, omitted))
          .toList();
      return updated.indexed.any((item) => !identical(item.$2, value[item.$1]))
          ? updated
          : value;
    }
    if (value is _Dictionary) {
      final updated = <String, Object>{};
      for (final entry in value.entries) {
        final resolved = _withoutOmittedPages(entry.value, omitted);
        if (!identical(entry.value, resolved)) updated[entry.key] = resolved;
      }
      if (updated.isNotEmpty) return {...value, ...updated};
    }
    return value;
  }

  static Set<String> _rootDefaults(PdfRewriteInspection pdf) {
    final catalog = pdf._resolve(pdf._trailer['/Root']);
    if (catalog is! _Dictionary) _unverifiable();
    final root = pdf._resolve(catalog['/Pages']);
    if (root is! _Dictionary) _unverifiable();
    return {
      for (final key in ['/Resources', '/Rotate', '/CropBox'])
        if (root[key] != null && root[key] != 'null') key,
    };
  }

  static List<Object> _annotations(PdfRewriteInspection pdf, _MergePage page) {
    final annotations = pdf._resolve(page.dictionary['/Annots']);
    return annotations is List<Object> ? annotations : const [];
  }

  static Map<String, Object> _namedDestinations(PdfRewriteInspection pdf) {
    final root = pdf._resolve(pdf._trailer['/Root']);
    if (root is! _Dictionary) _unverifiable();
    final legacy = pdf._resolve(root['/Dests']);
    final destinations = <String, Object>{
      if (legacy is _Dictionary)
        for (final entry in legacy.entries) entry.key.substring(1): entry.value,
    };
    final names = pdf._resolve(root['/Names']);
    final visited = <Object>{};
    void read(Object? raw, int depth) {
      if (raw == null || depth > 128 || !visited.add(raw)) return;
      final branch = pdf._resolve(raw);
      if (branch is! _Dictionary) return;
      final entries = pdf._resolve(branch['/Names']);
      if (entries is List<Object>) {
        for (var i = 0; i + 1 < entries.length; i += 2) {
          final key = pdf._resolve(entries[i]);
          if (key is String)
            destinations[_destinationName(key)] = entries[i + 1];
        }
      }
      final kids = pdf._resolve(branch['/Kids']);
      if (kids is List<Object>) {
        for (final kid in kids) {
          read(kid, depth + 1);
        }
      }
    }

    if (names is _Dictionary) read(names['/Dests'], 0);
    return destinations;
  }

  static String _destinationName(String token) {
    if (token.startsWith('/')) return token.substring(1);
    if (token.startsWith('<')) {
      var hex = token
          .substring(1, token.length - 1)
          .replaceAll(RegExp(r'\s'), '');
      if (hex.length.isOdd) hex += '0';
      return hex.replaceAllMapped(
        RegExp(r'[0-9a-fA-F]{2}'),
        (match) => String.fromCharCode(int.parse(match[0]!, radix: 16)),
      );
    }
    if (!token.startsWith('(')) return token;
    return token.substring(1, token.length - 1).replaceAllMapped(
      RegExp(r'\\([0-7]{1,3}|\r\n|[\s\S])|\r\n?'),
      (match) {
        final escaped = match[1];
        if (escaped == null) return '\n';
        final octal = int.tryParse(escaped, radix: 8);
        if (octal != null) return String.fromCharCode(octal & 255);
        return switch (escaped) {
          'n' => '\n',
          'r' => '\r',
          't' => '\t',
          'b' => '\b',
          'f' => '\f',
          '\r' || '\n' || '\r\n' => '',
          _ => escaped,
        };
      },
    );
  }

  static List<_MergePage> _pages(
    PdfRewriteInspection pdf, {
    Map<_Reference, _Dictionary>? inheritedChanges,
    Set<String> defaultsToOverride = const {},
  }) {
    if (pdf._trailer.containsKey('/Prev') ||
        pdf._trailer.containsKey('/XRefStm')) {
      _unverifiable();
    }
    final root = pdf._resolve(pdf._trailer['/Root']);
    if (root is! _Dictionary) _unverifiable();
    final result = <_MergePage>[];
    final visited = <_Reference>{};
    const inheritable = ['/Resources', '/MediaBox', '/CropBox', '/Rotate'];

    void visit(
      Object? reference,
      _Dictionary inherited,
      int depth,
      _Reference? parent,
      int childIndex,
    ) {
      if (depth > 128 || reference is! _Reference) {
        _unverifiable();
      }
      final dictionary = pdf._resolve(reference);
      if (dictionary is! _Dictionary) _unverifiable();
      final attributes = {
        for (final key in inheritable)
          if (dictionary[key] != null && dictionary[key] != 'null')
            key: dictionary[key]!
          else if (inherited[key] != null)
            key: inherited[key]!,
      };
      if (dictionary['/Type'] == '/Pages') {
        if (!visited.add(reference)) _unverifiable();
        final kids = pdf._resolve(dictionary['/Kids']);
        if (kids is! List<Object>) _unverifiable();
        for (final (index, kid) in kids.indexed) {
          visit(kid, attributes, depth + 1, reference, index);
        }
        return;
      }
      if (dictionary['/Type'] != '/Page' || parent == null) _unverifiable();
      // Imported pages share the first document's root. Materialize defaults
      // when they would otherwise inherit an unrelated value from that root.
      for (final key in defaultsToOverride) {
        final value = switch (key) {
          '/Resources' => <String, Object>{},
          '/Rotate' => '0',
          '/CropBox' => attributes['/MediaBox'] ?? 'null',
          _ => throw StateError('Unknown inherited page key.'),
        };
        attributes.putIfAbsent(key, () => value);
      }
      if (inheritedChanges != null &&
          attributes.entries.any(
            (entry) => dictionary[entry.key] != entry.value,
          )) {
        inheritedChanges[reference] = {...dictionary, ...attributes};
      }
      result.add((
        reference: reference,
        dictionary: dictionary,
        parent: parent,
        childIndex: childIndex,
      ));
    }

    visit(root['/Pages'], const {}, 0, null, 0);
    return result;
  }

  /// Append only the changed dictionaries. All original streams and object
  /// numbers remain intact, including any encrypted strings in the base file.
  static Future<void> _append(
    File output,
    PdfRewriteInspection pdf,
    Map<_Reference, Object> updated,
  ) async {
    final writer = await output.open(mode: FileMode.append);
    try {
      var offset = await writer.length();
      final xref = StringBuffer('xref\n');
      final references = updated.keys.toList()
        ..sort((left, right) => left.object.compareTo(right.object));
      for (final ref in references) {
        final object =
            '\n${ref.object} ${ref.generation} obj\n'
            '${_encode(updated[ref]!)}\nendobj\n';
        xref.writeln('${ref.object} 1');
        xref.writeln(
          '${(offset + 1).toString().padLeft(10, '0')} '
          '${ref.generation.toString().padLeft(5, '0')} n ',
        );
        await writer.writeString(object, encoding: latin1);
        offset += object.length;
      }
      final size = math.max(
        int.tryParse('${pdf._trailer['/Size']}') ?? 0,
        references.last.object + 1,
      );
      final trailer = {
        ...pdf._trailer,
        '/Size': '$size',
        '/Prev': '${pdf._xref}',
      };
      await writer.writeString(
        '${xref}trailer\n${_encode(trailer)}\nstartxref\n$offset\n%%EOF\n',
        encoding: latin1,
      );
    } finally {
      await writer.close();
    }
  }

  static String _encode(Object value) => switch (value) {
    _Reference ref => '${ref.object} ${ref.generation} R',
    _Dictionary dict =>
      '<<${dict.entries.map((entry) => '${_encode(entry.key)} ${_encode(entry.value)}').join(' ')}>>',
    List<Object> list => '[${list.map(_encode).join(' ')}]',
    String token when token.startsWith('/') =>
      '/${token.substring(1).replaceAllMapped(RegExp(r'[^\x21-\x7e]|[#/%()<>\[\]{}]'), (match) => '#${match[0]!.codeUnitAt(0).toRadixString(16).padLeft(2, '0')}')}',
    String token => token,
    _ => throw StateError('Unsupported PDF object.'),
  };
}
