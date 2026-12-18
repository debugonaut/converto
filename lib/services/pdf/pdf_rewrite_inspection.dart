import 'dart:convert';
import 'dart:io';
import 'dart:math' as math;

part 'pdf_merge_layout.dart';

typedef _Reference = ({int object, int generation});
typedef _Dictionary = Map<String, Object>;
typedef _PdfObject = ({Object value, bool stream});
typedef ScanPageSize = ({double width, double height, double unit});

/// Inspects object headers in the pinned engine's classic full rewrite.
/// Xref offsets let us skip image, attachment and page-content stream bytes.
class PdfRewriteInspection {
  PdfRewriteInspection._(this._objects, this._trailer, this._xref);
  final Map<_Reference, _PdfObject> _objects;
  final _Dictionary _trailer;
  final int _xref;
  static const _maxHeader = 4 * 1024 * 1024;

  /// Restore the source Info reference that pdf_manipulator 5.0.1's full
  /// writer copies as an object but leaves out of the trailer. Keeping the
  /// source object preserves custom entries as well as known metadata fields.
  /// Returns true when an output intent calls for keeping the source PDF.
  static Future<bool> preserveCompressionMetadata(
    File source,
    File candidate,
  ) async {
    final original = await source.open();
    _Reference? info;
    try {
      var position = await _startXref(original);
      final seen = <int>{};
      while (seen.add(position)) {
        final trailer = (await _readTrailer(original, position)).values;
        final value = trailer['/Info'];
        if (value is _Reference) {
          info = value;
          break;
        }
        if (value == 'null') break;
        if (value != null) _unverifiable();
        final previous = trailer['/Prev'];
        if (previous == null) break;
        if (previous is! String) _unverifiable();
        final offset = int.tryParse(previous);
        if (offset == null || offset < 0 || offset >= position) _unverifiable();
        position = offset;
      }
    } finally {
      await original.close();
    }

    final rewritten = await candidate.open();
    int? insertionOffset;
    List<int>? suffix;
    try {
      final xref = await _startXref(rewritten);
      final trailer = await _readTrailer(rewritten, xref);
      final table = trailer.table;
      final root = trailer.values['/Root'];
      if (table == null || root is! _Reference) _unverifiable();
      final catalog = await _readRewriteDictionary(rewritten, table, root);
      if (catalog.containsKey('/OutputIntents')) return true;
      if (info == null || trailer.values['/Info'] == info) return false;
      if (trailer.values['/Info'] != null) _unverifiable();
      // Confirm the referenced dictionary survived the rewrite before linking it.
      await _readRewriteDictionary(rewritten, table, info);
      insertionOffset = xref + trailer.dictionaryOffset! + 2;
      await rewritten.setPosition(insertionOffset);
      suffix = await rewritten.read(await rewritten.length() - insertionOffset);
    } finally {
      await rewritten.close();
    }

    final writer = await candidate.open(mode: FileMode.append);
    try {
      // Only the trailer moves. All xref entries and startxref stay valid.
      await writer.truncate(insertionOffset);
      await writer.setPosition(insertionOffset);
      await writer.writeString('\n  /Info ${info.object} ${info.generation} R');
      await writer.writeFrom(suffix);
    } finally {
      await writer.close();
    }
    return false;
  }

  static Future<int> _startXref(RandomAccessFile file) async {
    final length = await file.length();
    final start = math.max(0, length - 8192);
    await file.setPosition(start);
    final tail = latin1.decode(await file.read(length - start));
    final match = RegExp(r'startxref\s+(\d+)\s+%%EOF\s*$').firstMatch(tail);
    if (match == null) _unverifiable();
    final position = int.tryParse(match[1]!);
    if (position == null || position >= start + match.start) _unverifiable();
    return position;
  }

  static Future<({_Dictionary values, String? table, int? dictionaryOffset})>
  _readTrailer(RandomAccessFile file, int offset) async {
    final remaining = await file.length() - offset;
    await file.setPosition(offset);
    final prefix = latin1.decode(await file.read(math.min(remaining, 4096)));
    if (prefix.startsWith('xref')) {
      const cap = 32 * 1024 * 1024;
      await file.setPosition(offset);
      final section = latin1.decode(await file.read(math.min(remaining, cap)));
      final match = RegExp(r'(?:^|[\r\n])trailer\s*(?=<<)').firstMatch(section);
      if (match == null) _unverifiable();
      final parsed = _ObjectParser(section.substring(match.end)).value();
      if (parsed is! _Dictionary) _unverifiable();
      return (
        values: parsed,
        table: section.substring(0, match.start + 1),
        dictionaryOffset: match.end,
      );
    }
    final values = await _readObjectDictionary(file, offset);
    if (values['/Type'] != '/XRef') _unverifiable();
    return (values: values, table: null, dictionaryOffset: null);
  }

  static Future<_Dictionary> _readRewriteDictionary(
    RandomAccessFile file,
    String table,
    _Reference reference,
  ) async {
    final section = RegExp(r'^xref\r?\n0 (\d+)\r?\n').firstMatch(table);
    if (section == null || reference.object >= int.parse(section[1]!)) {
      _unverifiable();
    }
    final stride = table[section.end + 19] == '\r' ? 21 : 20;
    final offset = section.end + reference.object * stride;
    final row = RegExp(
      r'(\d{10}) (\d{5}) n[ \t]*\r?\n',
    ).matchAsPrefix(table, offset);
    if (row == null || int.parse(row[2]!) != reference.generation)
      _unverifiable();
    return _readObjectDictionary(file, int.parse(row[1]!), reference);
  }

  static Future<_Dictionary> _readObjectDictionary(
    RandomAccessFile file,
    int offset, [
    _Reference? reference,
  ]) async {
    final limit = math.min(_maxHeader, await file.length() - offset);
    var size = math.min(4096, limit);
    if (size <= 0) _unverifiable();
    while (true) {
      await file.setPosition(offset);
      final parser = _ObjectParser(latin1.decode(await file.read(size)));
      try {
        final object = int.tryParse(parser.take());
        final generation = int.tryParse(parser.take());
        if (object == null ||
            generation == null ||
            parser.take() != 'obj' ||
            (reference != null &&
                reference != (object: object, generation: generation))) {
          _unverifiable();
        }
        final value = parser.value();
        if (value is! _Dictionary) _unverifiable();
        return value;
      } on _IncompleteHeader {
        if (size == limit) _unverifiable();
        size = math.min(size * 2, limit);
      }
    }
  }

  static Future<PdfRewriteInspection> read(File file) async {
    final input = await file.open();
    try {
      final length = await input.length();
      final tailStart = math.max(0, length - 1024);
      await input.setPosition(tailStart);
      final tail = latin1.decode(await input.read(length - tailStart));
      final marker = RegExp(r'startxref\s+(\d+)\s+%%EOF\s*$').firstMatch(tail);
      if (marker == null) _unverifiable();
      final xref = int.parse(marker[1]!);
      if (xref >= tailStart + marker.start ||
          length - xref > 32 * 1024 * 1024) {
        _unverifiable();
      }
      await input.setPosition(xref);
      final table = latin1.decode(await input.read(length - xref));
      final section = RegExp(r'^xref\r?\n(\d+) (\d+)\r?\n').firstMatch(table);
      if (section == null) _unverifiable();

      final first = int.parse(section[1]!);
      final count = int.parse(section[2]!);
      final locations = <(_Reference, int)>[];
      final row = RegExp(r'(\d{10}) (\d{5}) ([nf])[ \t]*\r?\n');
      var cursor = section.end;
      for (var index = 0; index < count; index++) {
        final entry = row.matchAsPrefix(table, cursor);
        if (entry == null) _unverifiable();
        cursor = entry.end;
        if (entry[3] == 'n') {
          locations.add((
            (object: first + index, generation: int.parse(entry[2]!)),
            int.parse(entry[1]!),
          ));
        }
      }
      if (!table.startsWith('trailer', cursor) || locations.isEmpty) {
        _unverifiable();
      }
      final trailer = _ObjectParser(
        table.substring(cursor + 'trailer'.length),
      ).value();
      if (trailer is! _Dictionary) _unverifiable();
      locations.sort((left, right) => left.$2.compareTo(right.$2));

      final objects = <_Reference, _PdfObject>{};
      for (var index = 0; index < locations.length; index++) {
        final (reference, offset) = locations[index];
        final end = index + 1 < locations.length
            ? locations[index + 1].$2
            : xref;
        if (offset < 0 || offset >= end || end > xref) _unverifiable();
        final limit = math.min(end - offset, _maxHeader);
        var size = math.min(limit, 4096);
        while (true) {
          await input.setPosition(offset);
          final header = latin1.decode(await input.read(size));
          try {
            final parser = _ObjectParser(header);
            if (parser.take() != '${reference.object}' ||
                parser.take() != '${reference.generation}' ||
                parser.take() != 'obj') {
              _unverifiable();
            }
            final value = parser.value();
            final terminator = parser.take();
            if (terminator != 'stream' && terminator != 'endobj') {
              _unverifiable();
            }
            objects[reference] = (value: value, stream: terminator == 'stream');
            break;
          } on _IncompleteHeader {
            if (size == limit) _unverifiable();
            size = math.min(size * 2, limit);
          }
        }
      }
      return PdfRewriteInspection._(objects, trailer, xref);
    } on _IncompleteHeader {
      _unverifiable();
    } finally {
      await input.close();
    }
  }

  /// Page sizes in page-tree order, before applying the page rotation.
  /// The renderer uses the intersection of MediaBox and CropBox.
  List<ScanPageSize> scanPageSizes() {
    if (_trailer.containsKey('/Prev') || _trailer.containsKey('/XRefStm')) {
      _unverifiable();
    }
    final root = _resolve(_trailer['/Root']);
    if (root is! _Dictionary) _unverifiable();
    final sizes = <ScanPageSize>[];
    final visited = <Object>{};

    List<double> box(Object? raw) {
      final values = _resolve(raw);
      if (values is! List<Object> || values.length != 4) _unverifiable();
      return values.map((value) {
        final coordinate = double.tryParse('${_resolve(value)}');
        if (coordinate == null || !coordinate.isFinite) _unverifiable();
        return coordinate;
      }).toList();
    }

    void walk(Object? ref, Object? media, Object? crop, int depth) {
      if (depth > 128 || ref is! _Reference || !visited.add(ref))
        _unverifiable();
      final node = _resolve(ref);
      if (node is! _Dictionary) _unverifiable();
      media = node['/MediaBox'] ?? media;
      crop = node['/CropBox'] ?? crop;
      if (node['/Type'] == '/Pages') {
        final kids = _resolve(node['/Kids']);
        if (kids is! List<Object>) _unverifiable();
        for (final kid in kids) {
          walk(kid, media, crop, depth + 1);
        }
        return;
      }
      if (node['/Type'] != '/Page') _unverifiable();
      final outer = box(media);
      final inner = crop == null ? outer : box(crop);
      final left = math.max(outer[0], inner[0]);
      final bottom = math.max(outer[1], inner[1]);
      final right = math.min(outer[2], inner[2]);
      final top = math.min(outer[3], inner[3]);
      final unit = double.tryParse('${_resolve(node['/UserUnit']) ?? 1}');
      if (unit == null || !unit.isFinite || unit <= 0) _unverifiable();
      final overlaps = right > left && top > bottom;
      final width = (overlaps ? right - left : outer[2] - outer[0]) * unit;
      final height = (overlaps ? top - bottom : outer[3] - outer[1]) * unit;
      if (width <= 0 || height <= 0 || !width.isFinite || !height.isFinite) {
        _unverifiable();
      }
      sizes.add((width: width, height: height, unit: unit));
    }

    walk(root['/Pages'], null, null, 0);
    return sizes;
  }

  bool containsAnyName(Set<String> names) {
    bool contains(Object value) => switch (value) {
      _Dictionary map =>
        map.keys.any(names.contains) || map.values.any(contains),
      List<Object> list => list.any(contains),
      String name => names.contains(name),
      _ => false,
    };
    return _objects.values.any((object) => contains(object.value));
  }

  Iterable<_Dictionary> get annotations sync* {
    for (final object in _objects.values) {
      final page = object.value;
      if (page is! _Dictionary || !page.containsKey('/Annots')) continue;
      final array = _resolve(page['/Annots']);
      if (array == 'null') continue;
      if (array is! List<Object>) _unverifiable();
      for (final item in array) {
        final annotation = _resolve(item);
        if (annotation is! _Dictionary) _unverifiable();
        yield annotation;
      }
    }
  }

  bool hasNormalAppearance(_Dictionary annotation) {
    final appearance = _resolve(annotation['/AP']);
    if (appearance is! _Dictionary) return false;
    final normal = appearance['/N'];
    final stream = normal is _Reference ? _objects[normal] : null;
    final form = stream?.value;
    return (stream?.stream ?? false) &&
        form is _Dictionary &&
        _hasRectangle(form['/BBox']) &&
        _hasRectangle(annotation['/Rect']);
  }

  bool _hasRectangle(Object? value) =>
      value is List<Object> &&
      value.length == 4 &&
      value.every(
        (coordinate) =>
            coordinate is String &&
            (double.tryParse(coordinate)?.isFinite ?? false),
      );

  Object? _resolve(Object? value) =>
      value is _Reference ? _objects[value]?.value : value;
}

Never _unverifiable() => throw ArgumentError(
  'This PDF could not be checked safely. No output was saved.',
);

class _IncompleteHeader implements Exception {
  const _IncompleteHeader();
}

class _ObjectParser {
  _ObjectParser(this.text);

  final String text;
  int _cursor = 0;
  static final _whitespace = RegExp(r'[\x00\t\n\f\r ]+|%[^\r\n]*[\r\n]');
  static final _token = RegExp(
    r'<<|>>|\[|\]|/[^\x00\t\n\f\r ()<>\[\]{}/%]*|[^\x00\t\n\f\r ()<>\[\]{}/%]+',
  );
  static final _number = RegExp(r'^[0-9]+$');
  static final _escape = RegExp(r'#([0-9a-fA-F]{2})');

  String take() {
    while (true) {
      final whitespace = _whitespace.matchAsPrefix(text, _cursor);
      if (whitespace == null) break;
      _cursor = whitespace.end;
    }
    if (_cursor == text.length) throw const _IncompleteHeader();
    if (text[_cursor] == '(') {
      final start = _cursor;
      var nesting = 1;
      while (++_cursor < text.length) {
        final char = text[_cursor];
        if (char == r'\') {
          _cursor++;
        } else if (char == '(') {
          nesting++;
        } else if (char == ')' && --nesting == 0) {
          _cursor++;
          return text.substring(start, _cursor);
        }
      }
      throw const _IncompleteHeader();
    }
    if (text[_cursor] == '<' && !text.startsWith('<<', _cursor)) {
      final start = _cursor;
      final end = text.indexOf('>', _cursor + 1);
      if (end < 0) throw const _IncompleteHeader();
      _cursor = end + 1;
      return text.substring(start, _cursor);
    }
    final match = _token.matchAsPrefix(text, _cursor);
    if (match == null || match.end == text.length) {
      throw const _IncompleteHeader();
    }
    _cursor = match.end;
    final token = match[0]!;
    return token.startsWith('/')
        ? token.replaceAllMapped(
            _escape,
            (match) => String.fromCharCode(int.parse(match[1]!, radix: 16)),
          )
        : token;
  }

  Object value([int depth = 0, String? first]) {
    if (depth > 128) _unverifiable();
    final token = first ?? take();
    if (token == '<<') {
      final map = <String, Object>{};
      for (var key = take(); key != '>>'; key = take()) {
        if (!key.startsWith('/') || map.containsKey(key)) _unverifiable();
        map[key] = value(depth + 1);
      }
      return map;
    }
    if (token == '[') {
      final list = <Object>[];
      for (var item = take(); item != ']'; item = take()) {
        list.add(value(depth + 1, item));
      }
      return list;
    }
    if (_number.hasMatch(token)) {
      final saved = _cursor;
      final generation = take();
      if (_number.hasMatch(generation) && take() == 'R') {
        return (object: int.parse(token), generation: int.parse(generation));
      }
      _cursor = saved;
    }
    if (token == '>>' || token == ']') _unverifiable();
    return token;
  }
}
